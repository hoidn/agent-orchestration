# Plain text results implementation plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Return the final assistant text of an ordinary implicit call and preserve validation for every explicit contract.

**Architecture** — Prove terminal extraction and crash-safe turn identification independently of source admission. Carry the declaration through specialization into the checked node, then let the existing writer publish the result. Change the source default in one release with all maintained callers.

**Tech Stack** — Python, Workflow Lisp, WCC, checked closed programs, native session stores, JSONL memo, pytest.

**Spec** — L5, case 6 of [live workflows](../superpowers/specs/2026-12-26-live-workflows-design.md#untyped-calls-return-text). Read the [results design](../design/live_workflow_results.md) alongside this plan. The [roadmap](2026-12-26-live-workflows-roadmap.md) selects implementation. Task 5 controls release.

For the latest local result see the [verified 2.41 build](#verified-241-build)
and [corrections from roadmap review](#corrections-from-roadmap-review). For
new workflows use the [current guide](../lisp_workflow_drafting_guide.md#plain-text-and-checked-results).

## Global Constraints

- Tasks 1–2 can start independently of the other lanes. L3 direct agent skills require both proofs. Keep [headless command dispatch](../../specs/providers.md#native-provider-commands) and live steering outside these commits.
- Use closed-path stand-ins from `tests/agent_session_shims.py`. A simulated capability cannot enable a real adapter. No live calls or prompt wording assertions.
- Preserve 2.40 source behavior on main. Tasks 1–2 may land as internal capability checks for L3 while text admission stays closed. Keep Tasks 3–4 private and integrate the language change only with Task 5. Never admit two source dialects or reinterpret saved runs.
- Run from the repository root. For each test step collect the named modules with `pytest --collect-only -q` first. Apply [shared verification](2026-12-26-live-workflows-roadmap.md#verification) at integration.

## Review Focus

1. An empty terminal string after tool activity succeeds even if progress contained text.
2. Two identical requests in the same session cannot exchange receipts.
3. A stray bundle and an inherited output variable cannot influence text delivery.
4. Two `Prompt[String]` arguments through the same imported role keep different modes.
5. A request to accept edits on a retired interrupted run must fail before touching even lock files.

---

## Integration order for the target change

An ordinary 2.40 call has no `result_mode`. Changing its shape or the
meaning of an omitted arrow would invalidate the 2.40 recovery evidence.
Use Task 3 to exercise the writer with private node copies at dispatch.
Keep the compiler, reader, actual stored programs and checked replays
unchanged. Replace the private injection with real source cases at the
cut. The mode-only edit preview also needs the new source semantics.

Review Tasks 4 and 5 in the following parts on the private results branch.
The first part changes the sole admitted target. Release these parts as
one change only after all checks pass. No second dialect, permissive
optional mode on historical nodes or alternate source flag.

1. Integrate declaration origin and strict node checks with the target
   change, package version, standard library, maintained emitters and
   direct and imported fixtures. Exercise both program generations
   through independent decoding. Check dry-run delivery and adapter
   refusals. Complete the Task 4 tests together with the wrapper,
   command, agent and replay checks from Tasks 3 and 5.
   During this cut, require each 2.41 operator turn to
   carry the generation that accepted its message. Check the original
   failure display when the writer exits before refresh and the false
   match when a new writer accepts an expired message's ID and text.
   Keep the three-field 2.40 payload readable under its original rules.
2. Exercise the read-only boundary. Use the recorded target for run
   diagnostics. Test the lock boundary, the browser and terminal
   controls, host input, REPL, monitor and report. Check both installed
   versions against the same histories. Run the earlier continuation
   checks from their own revision.
3. Preserve independent checks on historical compiler output. Keep the
   old source hashes, refusals and result pins. First verify real current
   builds and digests. Only for a historical comparison, project the
   checked copy back to the former label and checked shape and verify
   it against the retained expectation. Keep execution, the CI export
   comparison and new evidence on real programs. Account separately for
   newly implicit calls and deliberately migrated prompts.
4. Recheck examples, guidance and machine-readable routes. Repeat the
   live scenario using the untyped final publisher outside the lead and
   keep the workers, reviewers and other service turns checked. Verify
   the generated comparisons, smoke, sample, whole suite, fresh
   installations and rollback before integrating. Record limitations and
   explain every intended delta.

An annotated local `archive/` tag pins the reviewed final 2.40 candidate
(package 0.4.1) during development. Use its actual name for local
recovery. Retain `v0.2.1` for 2.35–2.39. The next package minor is 0.5.0
with target 2.41. Local verification confers no publication authority.
Follow the [release runbook](../release_runbook.md#verify-one-release-candidate)
before publishing recovery and successor releases. For a public 2.41
release, align the 2.40 diagnostic with its published recovery tag.

## File map

Use these shell variables for the paths and scoped commits below. Stage only the listed changes, including new tests. Test snippets show assertions after fixture setup.

```bash
P=orchestrator/providers
E=orchestrator/workflow/evaluated
L=orchestrator/workflow_lisp
C=orchestrator/contracts/closed_program
```

### Task 1. Identify a terminal reply

**Files** — Modify `$P/{session_transport,executor,registry}.py` and `$P/bundled/codec.py`. Test in `tests/test_provider_session_transport.py`.

**Interfaces** — Add `ProviderExecutionResult.final_text: str | None` and `verified_final_text(execution: ProviderExecutionResult) -> str` in `executor.py`. Absence is distinct from empty.

- [x] Extend the transport fixtures with split Unicode chunks, tool results, reasoning and progress before the final event. Parameterize missing, conflicting, truncated, failed, malformed and foreign completions.

```python
def test_final_text_preserves_terminal_payload(execution, terminal):
    assert verified_final_text(execution) == terminal  # "", ' "yes"\r\n', "雪", "true"

def test_final_text_requires_unique_success(invalid_execution):
    with pytest.raises(ValueError):
        verified_final_text(invalid_execution)
```

- [x] Run `pytest -q tests/test_provider_session_transport.py -k final_text`. Expect a missing extractor.
- [x] Separate terminal evidence from the accumulated activity stream. Require one successful final for the dispatched request. Check capabilities by adapter and invocation mode before launch, including open input, observation, fork and continuation. Exercise quoted slash data. Reject possible command execution or missing evidence support with adapter, mode and missing capability in the diagnostic.
- [x] Run `pytest -q tests/test_provider_{session_transport,open_input,observation}.py`. Require all green.
- [x] Commit with `git commit -m "Verify terminal assistant replies" -- $P/{session_transport,executor,registry,bundled/codec}.py tests/test_provider_session_transport.py`.

**Evidence** — The closed-input capability is opt-in. `dae664398` introduced
the extractor and `e6b97f26a`, `edd1573a4` and `7a0f1836c` closed review
findings about duplicate terminals, missing starts, unverified fallbacks,
preflight and mixed assistant content on a completion event. Stand-ins
exercised prepared Codex plain, observed, fresh and continuation routes.
The transport, open-input, observation, Claude fixture and slash modules
passed 304 tests before the last correction. After that change all 152
transport tests passed and re-review cleared it. The 10% sample on
`edd1573a4` passed 3,012 with 106 skips, seed 420124. See the
[installed evidence](2026-12-26-live-provider-compatibility.md#ordinary-terminal-extraction)
for the narrower real check. Native agent text still requires Task 2.

### Task 2. Recover one native append

**Files** — Modify the native store, request, receipt and reducer paths in the commit below. Extend the existing kill drivers and stand-ins there.

**Interfaces** — Add `correlated_turn(path: Path, *, after: NativePosition | None, generation: str, request_key: str) -> tuple[NativeTurn, str] | None` on capable store adapters. Extend `ProviderSessionRequest` with optional `request_key: str | None`. Consume Task 1's verified text.

- [x] Use private turn fixtures until Task 5. Interrupt alternating checked and text turns after native completion, after preparation, after commit and after settlement. Stop on the last text turn and count only its commits. Repeat identical prompts and swap keys, generations, positions, attempts and prepared digests.

```python
def test_correlated_resume(resumed, before, after, commits, text):
    assert resumed.returncode == 0 and after == before  # native append count
    assert [(r["value"], r["result_digest"]) for r in commits] == [(text, canonical_sha256(text))]

def test_crossed_pending_receipts(refused, new_appends, new_commits):
    assert refused.returncode != 0 and new_appends == new_commits == 0
```

- [x] Run `pytest -q tests/test_workflow_evaluated_agent_turn_recovery.py -k 'correlated or crossed'`. Expect marker-based recovery to fail.
- [x] Add `agent_turn_receipt.v2` with a unique immutable request key and generation at intent, before dispatch. Retain v1 decoding and checked marker handling. Thread the key through the executor and chosen adapter's native invocation and recover it from the store. A shim echo alone cannot enable the adapter. Require native out-of-band linkage to the exact closed successor of the recorded predecessor. Compare the live final with the native one. Never use prompt equality, process identity or a file path as proof of a text turn.
- [x] Use the same check in `_verify_completion` and `classify_pending_turn` after quiescence on recovery. Bind prepared text and canonical digest atomically to the completed receipt and existing reservation. Recover unprepared text only from that native completion. Preserve bootstrap limits and block uncertain continuations. Validate the inline proof at commit and settle from it even after store deletion.
- [x] Run `pytest -q tests/test_workflow_evaluated_agent_{turn_recovery,turns,bootstrap}.py tests/test_provider_native_store.py`. Require all green before L3 consumes this path.
- [x] Commit with `git commit -m "Correlate agent receipts without prompt markers" -- $P/{types,native_store,executor,session_transport,bundled/adapter,bundled/store}.py $E/{agent_sessions,agent_turns,agent_turn_recovery,memo_reducer_agents}.py tests/{agent_session_shims,test_workflow_evaluated_agent_turn_recovery}.py`.

**Evidence** — At `26ba303bd`, collection and
`pytest -q -n 8 --dist=worksteal tests/test_workflow_evaluated_agent_{turn_recovery,turns,bootstrap}.py tests/test_provider_native_store.py tests/test_provider_session_transport.py`
passed all 308 cases. Independent review found that a crash could lose
a live disagreement, an unsupported adapter could appear in an inline
proof and malformed protocol events could pass. Recovery now preserves
a conflict after possible dispatch. Four new setup cases proved that
a contradiction *before* release leaves an explicit retry possible.
Re-review accepted both rounds. The 10% sample at `000dfa6f1` passed
3,004 tests with 115 skips and one expected failure (seed 321163).
The installed Codex 0.180.0 evidence at `37124d35f` covers two closed
turns with the same prompt and distinct keys. One earlier attempt was
interrupted. See the [provider ledger](2026-12-26-live-provider-compatibility.md).
The executable source target is still 2.40. These tests select the new path
in private fixtures.

**Integration** — Combining session recovery and the scheduler exposed
receipt writes on worker threads. `16d1b5699` serialized those writes via
the existing writer callback. The combined selector passed 386 tests.
A second regression reproduced a hang when locator authorization failed
without a timeout. `b6016ce53` closes input before releasing any prompt
and reaps the process on that path. The three focused checks and 366
covering checks passed, and independent review cleared the fix. The
retired-run fixture now consults the shared record registry in
`9f593d978`. The 203 related checks and the repeated sample passed
(3,016 passed, 104 skipped, one expected failure, seed 180079).

### Task 2b. Keep provider preparation and settlement bounded

**Files** — `$P/executor.py` and its existing provider execution,
session transport and control tests.

- [x] Compare `prepare_invocation`, `_execute_controlled_invocation` and
  `_finalize_session_result` to `main` with Ruff F and C901 at limit 12.
  Isolate keyed admission and verified terminal extraction from ordinary
  provider handling. Reuse existing checks. No policy, mode, credential,
  timeout, error classification, signature or protocol changes.
- [x] Keep any new functions within 12, restore the complexity of the
  three affected functions to their previous level or lower and check for
  new diagnostics. Preserve terminal absence versus empty text, later
  work, native command delivery, keyed refusal and cleanup on failure.
- [x] Run `pytest -q tests/test_provider_{execution,execution_control,session_transport,open_input,observation}.py tests/test_live_{codex,pi}.py`
  and an evaluated provider CLI case. Inspect the diff, review and commit
  before changing any result default.

**Evidence** — `5cdab87ae` separates keyed admission and terminal extraction. The 510 collected tests listed above, including the evaluated CLI dispatch case, passed. `prepare_invocation` fell from 49 to 42 (main 43), `_execute_controlled_invocation` from 24 to 22 (main 23) and `_finalize_session_result` from 15 to at most 12. Independent review identified a direct coverage gap. `f99e36ff6` adds the missing positive and negative key cases. Both fail on an isolated copy with key detection disabled and pass with all 154 collected session transport tests on the feature branch. The reviewer accepted the revised coverage. This change leaves the public result default in place.

### Task 3. Publish and replay text

**Files** — Modify the evaluated execution files below. Extend `tests/test_workflow_evaluated_provider_delivery.py` with private node fixtures.

**Interfaces** — Add `ExternalOutcome.final_text: str | None` and `providers.text_result(text: str) -> tuple[EvaluatedValue, str]`. Consume Tasks 1–2 for nodes with `result_mode="text"`.

- [x] Inject an inherited output variable, conflicting stray file and control characters. Compare a mode-only edit with unchanged operands and result.

```python
def test_text_publication(env, row, text, preview, unsupported_launches):
    assert "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in env
    assert (row["value"], row["result_digest"]) == (text, canonical_sha256(text))
    assert row["input_parts"]["delivery"] == canonical_sha256("text/1")
    assert row["identity"] in preview and unsupported_launches == 0

def test_inline_has_no_bundle(fresh, reused, replayed, checked):
    assert all(v.committed_result_path is None for v in (fresh, reused, replayed))
    assert checked.committed_result_path is not None

def test_text_attempt_still_visible(run_id, directory, pid):
    assert pid in attempt_processes(run_id, [directory])[directory]
```

- [x] Run `pytest -q tests/test_workflow_evaluated_provider_delivery.py -k 'text_publication or text_attempt or inline_has_no_bundle'`. Expect bundle handling.
- [x] Render fills, documents and authorized context without output instructions, file, repair or second turn. Give orphan detection an attempt-local prompt locator. Preserve timeouts, retries, usage and caps. Escape controls only in views.
- [x] Commit inline through the writer. Reserve `result_path` solely as a locator. Suppress `committed_result_path` for text in `finish_effect`, `_reuse_effect_commit` and `committed_value`, even with a stray file. Hash the delivered prompt, operands, dependencies, policy and position-free declaration including mode through `provider_view`. Replay with recorded delivery. Refuse inconsistent modes with `effect_input_diverged` and show affected calls in rebase previews without shifting activation addresses.
- [x] Run `pytest -q tests/test_workflow_evaluated_{provider_delivery,provider_usage,spend_cap}.py tests/test_provider_call_processes.py`. Require green, including orphan detection.
- [x] Commit with `git commit -m "Publish inline text with delivery identity" -- $E/{providers,prompts,effect_execution,effect_inputs,runtime,replay,attempt_processes,memo_reducer,views}.py tests/test_workflow_evaluated_provider_delivery.py`.

**Evidence** — The private writer proof at `f47e43724` used serial dispatch
copies. It left the stored 2.40 shape, compiler and public behavior
unchanged. The focused 48 cases verified text and checked delivery
mismatches in both directions, pending starts, the process locator,
exact strings, empty terminal output and recovery at four Agent
interruption points. The adjacent run passed 587 checks and a final
465 passed after consolidating environment cleanup. Both included
the CLI lifecycle test.

Review exposed two gaps. A stray locator could still count as activity
or appear as a result link. Display summaries could emit unescaped
control characters. At `e3c89ae7f`, all 35 delivery tests passed.
The owner checks passed 380 tests, followed by 96 after an additional
notification log correction. The tests read actual run state in
the dashboard and monitor and checked output in the CLI, Markdown,
email and JSON. An independent display check covered all 230 Unicode control,
format, line and paragraph separator code points in CPython 3.11.
Decoded values matched. All launches used closed stand-ins. The [target
change](#integration-order-for-the-target-change) owns public
admission, direct and imported source tests and edit previews.

### Navigator fixes for the successor client

#### Matching a conversation to its writer

In the [2.40 verification](2026-12-26-live-editing-plan.md#delivery-when-a-response-is-late),
a dropped reply left the navigator unable to follow the submitted
conversation. At `0470079ee`, the navigator remembered the selected
lead and nonce after an uncertain send. It never retried the message.
All 53 tests in `test_live_join.py` and `test_live_workflow_cli.py`
passed at that revision.

A second operator could still reuse an unreceived nonce on a different
lead or predecessor. In pseudoterminal checks, the first client then
displayed the other operator's response. At `54cf04502` the client
matched the lead, predecessor, nonce and message. Both the original
delivery and the refusal controls passed. At `6072ae145` the merged
reader kept the writer's frontier check. All 19 selected tests for
conversations, deadlines, handoff and edit status passed.

Two independent checks showed that even these fields can match on a
replacement writer. In one, the first writer never saw the command. In
the other, it acknowledged a queue entry that expired before reservation.
A worker failed, and the run resumed with the same idle lead. A second
operator submitted the identical nonce and text. Both writers exited
before the first client refreshed. That client showed the second
operator's response. An attempted fix based on observing the reservation
while the original writer was alive hid a real failure when the writer
exited before refresh. The unpaused failure test stays in place.

Independent design review confirmed the need to identify the accepting
writer in the checked reservation. This is part of the 2.41 change.
The [2.40 recovery build](2026-12-26-live-editing-plan.md#local-recovery-build)
keeps its original operator input. Its installed wheel recorded the
expected predecessor, nonce and prompt, completed the run, and replayed
with no new calls. That older record alone cannot establish which writer
accepted the message.

At `e3cbbb78c`, the 2.41 writer records its generation with the
predecessor, nonce and prompt in the operator reservation. The navigator
matches that generation even when the writer has exited. A message
that never reached the first writer stays unresolved. Reusing its
nonce, text and predecessor under a new writer can no longer supply a
reply. The operator can still see the original failure or completion
if it happened before the first refresh.

The focused run passed 26 cases. The following command passed 224,
including the sequence that returns to the original program after
two edits.

```sh
pytest -q --tb=short -n 5 --dist=loadfile \
  tests/test_live_{join,routes,cli,recovery,memo}.py \
  tests/test_live_edit.py::test_switch_idle_lead_twice_and_return_to_first_revision
```

Nineteen independent terminal and edit cases passed. One experimental
probe still expected an unknown result after the first writer had
completed the original request. Its updated check verified both the
recorded generation and the recovered original reply. A separate
headless run refused nine altered histories, including an otherwise
valid generation that disagreed with the recorded start. Its original
history replayed without another provider launch. The checks used
stand-ins on a closed path.

#### Detaching during terminal output

During verification of the preceding change, 109 tests passed and the
combined lifecycle failed once with launcher status 120. A rerun passed.
The first failure was not instrumented. Closing a pseudoterminal while
Python had pending output reproduced that status on 3.11 and 3.15.
The detached executor completed and replayed unchanged. The local 2.40
recovery build can still return 120 when its terminal disappears.
Use the run report to check the outcome.

At `f1c0d6f40` the successor client protects the shutdown flush on dead
streams. A closed terminal after publication exits 0. An error before
publication keeps the executor's status. Independent pseudoterminal
checks covered recovery output, terminal setup, an interrupted buffered
write, a blocked large write, an output error and a missing source with
closed diagnostics.

Review at `6f66c6fe0` identified two remaining cases. A standalone
client could exit on a hangup during setup or teardown. With input
and output on different terminals, an edit handler could catch an
output error and still accept an invisible command. At `221b0985f`
both were fixed. But on a healthy terminal Ctrl-C as the launcher
started to print the rejoin command could suppress the command and
both log paths. The same test on the 2.40 tag preserved them.

The final launcher waits through this first display. After the fix,
21 independent checks on each of Python 3.11 and 3.15 passed. They
covered that Ctrl-C, standalone attachment, split terminals and exit
2 on a diagnosed failure even when its recovery message lost the
terminal. The focused run of `tests/test_live_join.py` and
`tests/test_live_workflow_cli.py` passed all 64 tests. Independent
re-review approved the change.

### Task 4. Carry declaration origin through compilation

**Files** — Modify the frontend, checker and dry-run paths below on the private integration branch. Extend the three indicated tests.

**Interfaces** — Add `prompts.result_mode(declaration: PromptDef) -> Literal["text", "checked"]`. Retain the result in `WccPerform.operation_payload` and ordinary provider and agent-turn nodes.

- [x] Exercise both call spellings, literals, named and extern prompts, source and typed imports, forwarded parameters, `std/ask` roles and Python imports. Mutate missing, unknown and contradictory modes.

```python
def test_equal_string_types_keep_origin(nodes, dry_run_modes):
    assert [n["result_mode"] for n in nodes] == dry_run_modes == ["text", "checked"]
    assert "contract" not in nodes[0] and "contract" in nodes[1]

def test_bad_result_modes(rejections, malformed_nodes):
    assert len(rejections) == len(malformed_nodes) > 0
```

- [x] Run `pytest -q tests/test_workflow_lisp_{prompt_values,closed_program_check}.py -k 'keep_origin or bad_result_modes'`. Expect missing modes.
- [x] Mark literals implicit and resolve omitted arrows to `String`. Preserve `return_contract_declared` through specialization. An expected type cannot supply an arrow. Keep extern `:inputs` and `:returns`, `prompt_return_redeclaration_forbidden`, host questions, command behavior and mandatory Python `returns=`. Reject text with `:out`, phased, two-turn or materialization options at their spans.
- [x] Skip generated contracts only for text. Independently require exactly `{"kind":"primitive","name":"String"}` there and matching contracts for checked results. Reject `provider-bundle-path` for text in `typecheck_provider_bundle_path_expr`, through aliases and specialization, and at closed `result_path` readback. Assert `text_projection_refused and forged_projection_refused and checked_projection_ok`. Preserve retired node decoding. Verify mode changes the program digest and appears in dry-run.
- [x] Run `pytest -q tests/test_workflow_lisp_{prompt_values,closed_program_check,agent_turn_admission}.py tests/test_workflow_python_imports.py`. Require green on migrated cases.
- [x] Commit with `git commit -m "Retain ordinary result declarations through checking" -- $L/{prompts,prompt_values,typecheck_effects,typecheck_agents,wcc/elaborate,closed/effects,closed/agent_effects,closed/build}.py $C/{check,check_agents}.py orchestrator/{cli/commands/evaluated,py/emit}.py tests/{test_workflow_lisp_prompt_values,test_workflow_lisp_closed_program_check,test_workflow_python_imports}.py`.

**Evidence** — Before the change, the declaration, projection and
target selection tests had 11 failures and one passing control.
All 12 then passed. `d3f833c43` introduced source and checked node
support with the only executable target set to 2.41. `86112569a`
mapped the retired releases. `5e781f8d8` closed a gap where a worker's
earlier or later turn could require a managed profile. Dry-run now
refuses both source orders, including an alias of that agent. Two
separate allocations of the same provider still ran and replayed.

The combined compiler and writer tests passed 661 cases and the
selected live tests passed seven. The Task 4 selector initially had
345 passes and 41 failures comparing new program digests with old
pins. The historical comparisons belong to Task 5. Separate public
CLI checks exercised both delivery modes through imported Lisp and
Python callers, four interruption windows and receipt disagreement.
The strict reader accepted 135 archived programs with 335 sites. It
refused 796 malformed variants crossing the target boundary.

The reviewer reproduced a candidate that ordinary launch rejected
with `--chat` but resume could accept. With an otherwise valid
headless token the failed command had already appended `rebased`.
A changed input without a program edit could likewise append
`invalidated`. At `6cb30b21d`, fresh launch, plan preview and
acceptance check the requested mode before publication. The six
regressions and 80 active tests passed. Independent checks with
`with-observer` and `watch` confirmed zero writes on refusal,
one headless acceptance and unchanged replay. Re-review approved
the correction. All CLI checks used closed-path stand-ins.

At `39ec88f04` the full four-module selector above passed 387
tests, including the 41 former digest failures and the new control
for the [historical comparison](#historical-compiler-comparisons).

### Task 5. Replace the sole target atomically

**Compatibility evidence before the cut** — From `558925061` the six
full, core and Pi wheel and source installs passed package validation,
dependency checks, import isolation and ordinary CLI compilation. These
were local checks on a development tree. In a fresh environment a separate
wheel built from tag `v0.4.0` (`6bda32d19`) passed all ten prior-build
tests on copies of the frozen runs. It could neither read nor continue a
new 2.40 named parallel group. Its report rejected `par-group` and resume
rejected `parallel` without changing the saved files. The newer build
continued it with unchanged history. The old tag therefore cannot serve
as the general 2.40 recovery release. Retain a reviewed final 2.40 build
before releasing 2.41 and follow the [tag gate](../release_runbook.md#verify-one-release-candidate).

The full pre-cut corpus comparison against `7b13da4f4` reloaded all 12
admitted exports, including 36 direct calls and four agent turns. The other
46 exports kept their retired-target refusals. The checked sites, delivery
contracts, prompts, configuration, results and position-free program
digests matched. The archived-file inventory protected 2,245 files,
including all 98 release recovery files. Recheck both after the cut.

**Verified predecessor** — The [final 2.40 recovery build](2026-12-26-live-editing-plan.md#local-recovery-build)
passed all 101 cases in `tests/test_migrate_orc_sources.py`,
`tests/test_one_target_admission.py`, `tests/test_release_recovery.py`,
`tests/test_release_frontends.py` and
`tests/test_workflow_evaluated_edit_resume_baseline.py` at the annotated
local tag `archive/last-2.40-b014f8486`. Run the old migration
checks from that checkout when comparing 2.40 compiler output.

The [ordinary](2026-12-26-live-provider-compatibility.md#ordinary-terminal-extraction)
and [keyed](2026-12-26-live-provider-compatibility.md#keyed-codex-session-after-correcting-resume)
Codex 0.180.0 checks met the two installed transport prerequisites.
Independent review at `4f3d9e98a` confirmed the scope of that evidence.
The ordinary check compared the terminal reply with a separate CLI
file. The Agent check bound each reply to its key and native turn across
a restart. Both used read-only probes. They establish extraction and
correlation on those routes. They do not qualify other workspace
settings, tool isolation or installed crash recovery. Keep managed text,
open input, forks and separate observation transports unavailable.

**Files** — Inventory with `git grep -l '2\.40' -- orchestrator workflows experiments tests scripts docs specs`. Include `pyproject.toml`, `orchestrator/__init__.py`, `$C/targets.py`, `$E/authority.py` and the tests below.

**Interfaces** — Replace the single retirement tag with `retired_release(target: str) -> str` for source and run diagnostics. Follow [targets and identity](../../specs/versioning.md#targets-and-identity).

- [x] Exercise `lib::wrap` in `tests/test_workflow_evaluated_prompt_values.py` with independent reply and bundle values for omission, explicit `String` and explicit `Value`. Repeat Task 2 through the CLI. Extend retirement checks on copies of frozen completed, interrupted and failed 2.40 runs in `tests/fixtures/release_recovery/`.

```python
def test_wrapper_modes(outputs, missing_bundle):
    assert outputs == ['"yes"', "yes", {"ok": True}]
    assert missing_bundle.returncode != 0

def test_retired_accepted_edit(refused, workspace, before):
    assert "[run_target_retired]" in refused.stderr and _snapshot(workspace) == before
```

- [x] Run `pytest -q tests/test_workflow_evaluated_prompt_values.py tests/test_{one_target_admission,release_recovery}.py`. Expect old defaults or continued 2.40 runs.
- [x] Review each maintained omission before changing headers. Preserve JSON with `-> Value` and checked literals with zero-fill `-> String` and escaped braces. Replace the old literal equivalence assertion with separate delivery checks. Migrate stdlib, generated examples, imports, children, Python defaults, REPL, LSP and fixtures together. Leave frozen records untouched.
- [x] Record installed adapter evidence for at least one ordinary and one native agent text route before changing the default. Keep unproven modes closed. Missing evidence holds the release, without any provider launches in this plan.
- [x] Preserve frozen release recovery fixtures. Verify prior continuation and migration tests with the last compatible binary, and use the new binary to check read-only access and pre-lock refusal for the same 2.40 histories.
- [x] Tag the last compatible build. Preserve `v0.2.1` for 2.35–2.39. Advance one package minor and one target (2.41 if replacing 2.40). Reject old source and mixed graphs with migration guidance. Test retired resume with and without accepted edits, invalidate, answer, cancel and REPL attach before lock, compilation or write. Check report, dashboard and monitor readability.
- [x] Publish `specs/{dsl,providers,io,state,cli,versioning}.md`, `docs/{lisp_workflow_drafting_guide,python_workflow_drafting_guide,capability_status_matrix}.md` and the corresponding frontend and evaluated execution design changes together.
- [x] Repeat the preceding selector plus `pytest -q tests/test_workflow_evaluated_{observer_cli,chat_launch,readers}.py tests/test_provider_two_turn.py`. Require green and reviewed differential, smoke and full release checks from shared verification.
- [x] Migrate and rerun `tests/test_live_workflow_cli.py` from the [combined CLI scenario](2026-12-26-live-workflows-roadmap.md#combined-acceptance) across the target transition.
- [x] Stage the reviewed migration inventory only. Inspect `git diff --cached --stat`, then `git commit -m "Migrate maintained calls and retire the previous target"`. Withhold the entire cut for unexplained changes, cross-mode reuse or mutated evidence.

#### Read-only recovery in the checkout

The first pass of the Task 5 selector had 59 passes and five failures
when the recovery tests still asked the new compiler to continue 2.40
runs. At `bbbcb714f` the same selector passed all 71. Fresh 2.41
command runs exercise continuation and accepted edits. All 98 files
in the eight frozen runs and their supporting fixtures remain intact.
The 44 focused checks included the dashboard, live navigation, monitor,
mailbox, invalidate smoke and confined child. An expanded check of
current dashboard and monitor examples exposed 12 outstanding source
migrations among 133 cases.

A 2.40 writer under the archived full wheel and the successor checkout
were exercised against the same temporary histories on Python 3.11.
The new client read the active question and the prior turns. It
could not steer, answer, open the editor connection, post a message
or fork the last Pi checkpoint. The original client settled the
question once and forked a copy in a separate test. The original
three-field conversation replayed. The reader refused an extra
generation field even when supplied a plausible value.

The interaction, readiness and timer reports preserved the original
history, results and usage. Recovery advice identified the matching
archive. The successor refused all eight attempted changes on each
run without writes. Additional checks covered host input, an applied
plan signature, acceptance and cancellation of an edit, terminal
attachment, dashboard and monitor reads. Direct execution, resume
and invalidation left all eight frozen workspace copies unchanged.
Review also found that a direct call could replace the cached view.
A second check created a fresh run directory from a retired checked
program. At `7f71e7d32` both API calls refuse before publication.
The 29 selected checks passed, as did both publication checks on
all eight archived histories.

At `e79ccfbfa` the 11 selected checks and three paired controls
confirmed the client explains why a retired run is inspection only.
Before this correction it could describe an open question as expired
or an idle lead as unavailable. Repeating the comparison on completed
interaction, readiness and timer histories confirmed the same results
and usage. Provider calls used closed-path stand-ins. These are
checkout checks. Installed results are recorded separately.

#### Source inventory and continuity checks

Two commits, `2d4405150` and `e18cdc214`, changed 426 maintained
ORC inputs and 314 Python files. Eight package inputs had already
moved. Of the 434 sources, 431 changed only the target and one also
updated a comment. Substituting the two zero-fill observer declarations
back into their call sites exactly restored both original reader trees
after header migration. All 19 excluded 2.40 source files stayed
unchanged. The prior migration tool still targets its original release.
Only the three current compiler inputs in its test module changed.
All 55 tests passed.

The 1,296-case authoring, admission and dashboard selector cleared all
12 failures from the initial wider dashboard pass. The offline campaign
selector passed 422 checks. A provider version check hit the test suite's
blocking shim on the first run. Both affected callers now provide their
own closed path. No provider ran.

Compare `tests/test_workflow_evaluated_{loops,provider_timeout,prompt_source_unreadable,output_slot_collisions,edit_resume_baseline,declaration_resume,lineage_resume,edit_resume_plan,resume_replay}.py`,
`tests/test_workflow_lisp_map_effect_general_body.py` and
`tests/test_workflow_lisp_defect_backlog.py::test_printed_remedy_row`.
The predecessor passed 269 checks. The first successor pass at
`e18cdc214` passed 273, including fresh 2.41 journaling with prior
declaration hashes and the original E27 result and control. On copies
of 23 historical runs the installed predecessor and the successor
checkout produced identical JSON reports. All nine mutation and attach
commands per run refused with `run_target_retired`. All 207 attempts
left bytes and modification times unchanged.

Review found the target comparison guard still failing and two lost
current recovery cases. At `568b3ef7d` four checks and their messages
use [the target definitions](../../orchestrator/contracts/closed_program/targets.py).
The list of remaining comparison sites shrank from 23 to 18. Across 14
target labels the six checked examples retained all 84 decisions,
diagnostics, sites and digest values. Current CLI controls verified
that a moved pending agent turn cannot resume and a missing
phased transport cannot be reconstructed. Neither dispatched.
Returning to the original workspace or restoring the reservation
allowed continuation.

The same selector exposed a timing assumption in the join tests.
When an idle lead was already available, the initial help banner
separated its action from the prompt. A later refresh placed them
together. At `ac83901ff` the tests wait for the action on a line
of its own and a prompt. Both terminal traces delivered one
follow-up. The two-lead case passed three times from a fresh
archive. The 63-test module and the 970-test group both passed.

#### Historical compiler comparisons

At `62e85c463` the [test helper](../../tests/workflow_lisp_closed_program_helpers.py)
verifies the actual program and digest, reloads a copy, changes the
single target and removes only ordinary checked mode labels. It
strictly decodes that copy before a historical comparison. The
negative checks reject text, a missing label and a stale digest. A
changed declaration still changes the digest. Execution and recorded
CLI comparisons always use the real program.

An independent comparison started with successful programs from
`b014f8486` and predicted the 2.41 digests, preserving the full
execution tree except for those same two changes. All 2,917 actual
builds matched. The first pass checked 2,914 cases. Three further
spellings of a provider value through a call shared a single prior
digest. The 41 prompt cases include those three. The 65 generated
closures also matched the predicted artifact hashes.

| Group | Successful comparisons |
| --- | ---: |
| TD21, D22 and staged authoring | 973 + 36 + 1,084 |
| Direct spellings of local captures | 491 |
| Generated and tracked effect placements | 167 + 20 |
| Prompt values and generic references | 41 + 3 |
| Defect backlog and variant fields | 18 + 10 |
| Generated closures, closure control and fork control | 65 + 1 + 1 |
| Provider usage and long-horizon seeds | 3 + 4 |

Across the 21 changed modules all 71 original digest literals
remain. The additional V1 workflow hash in
[qualification](../../experiments/orc_structural_search/qualification_measure.py)
matches the original 2.35 and 2.40 scoring sources after changing
only their header. All nine named and runtime combinations passed.
A one-byte change on either side failed. The V2 verifier and existing
receipts are unchanged. There was no model dispatch or comparison
of solution quality.

Of 8,000 selected tests, 7,999 passed and an empty fork parameter
set skipped. The seed and qualification checks passed 47 and 186
respectively. The four seeds ran on temporary copies. Separate
`compile` checks under both hash seeds verified the eight CLI
summaries and reloaded artifacts, preserving 19 providers and six
agent turns across the four programs.

Review caught a command that could overwrite the effect placement
fixture and shell variables that could select the same filename for
three records. At `39ec88f04` the obsolete writer is removed.
The [placement instructions](../../tests/test_workflow_lisp_effect_placement_corpus.py)
use a disposable checkout of `5551bb0b9` and only the compiler
from `6a646c74`. Python 3.13 reproduced the historical file byte
for byte. Python 3.11 could not parse the original grid tests.
The 435 stored grid entries are carried through by the original
writer. It rebuilt 410 programs, eight runs and 21 tracked rows.
The current comparison retains the 20 still eligible paths. Only
`phase_scope_stdlib_targets.orc` had already diverged.

All 4,951 focused cases passed after the corrections. On Python
3.11 the four Task 4 modules passed 387 tests, and the requested
wrapper, target, recovery, observer, chat, reader, two-turn and
[invalidation smoke](../../tests/test_workflow_evaluated_invalidate_smoke.py)
modules passed 206. The combined CLI case and release checks have
separate evidence below.

The shell recipes from the committed [D22](../../tests/workflow_lisp_d22_differential_cases.py),
[TD21](../../tests/workflow_lisp_td21_differential_cases.py),
[staged authoring](../../tests/workflow_lisp_staged_authoring_differential_cases.py)
and placement modules all reproduced their files in scratch on
Python 3.13. The first three matched 1,912, 1,264 and 1,168 original
outcomes, respectively. For TD21 and staged authoring, both the
changed cases (194 and 351) and bound values (87 and 340) also
matched byte for byte. The separate local capture and generated
closure recordings matched all 568 and 65 outcomes. These checks
used the original compilers with unchanged expected data.

#### Reviewed compiler changes

The independent [compiler check](../../scripts/ci/checks.py) used
`aaf60a98e` as base and `62e85c463` as the migrated tree. Both sides
used the current recorder and imported only the exported compiler.
A fresh base recording matched the original tables byte for byte.
Independent review reconstructed the digests and approved all
three [fingerprints](../../scripts/ci/expected_compiler_delta.json)
before `eff6bcc9e` recorded them.

* The 65 generated closures changed only the target in their canonical
  bytes, including the imported case. We checked both the semantic
  digests and the artifact hashes with the temporary root normalized.
* Of the 740 tracked inputs on the base, 598 kept identical refusals
  and six changed only the migration advice. Eighteen frozen 2.40 inputs
  that once compiled and one module without a workflow now refuse at
  the header. The other 117 builds changed only the program digest
  and build key in CLI output. Reloading and comparing their trees
  preserved 267 sites, including 181 checked provider calls and seven
  checked agent turns. Only target labels and explicit checked modes
  changed after excluding source positions. This accounts for all
  142 changed base rows. The new `std/timing.orc` has no standalone
  entry and correctly returns `entry_workflow_required`. New sources
  are outside the base comparison.
* All 58 corpus exports retained their outcomes. The 12 builds
  preserved all checked contracts across 36 provider calls and four
  agent turns. All 46 refusals matched. The protected file inventory
  matched on 2,245 files including all 98 recovery files.

A separate comparison with the final 2.40 build covered 220 ordinary,
36 interaction, 80 scope and 204 timing examples. All 431 successful
builds reloaded. The 109 refusals held. Twelve ordinary quoted
literals now return final text. Twelve guard checksums incorporate
a checked mode in the guarded body. Independent recomputation
confirmed each checksum and all 24 substitutions across versions
were rejected. No other normalized differences in sites, order,
diagnostics or evaluated values were found.

#### Combined CLI scenario

At `cb00500c8` the [lifecycle test](../../tests/test_live_workflow_cli.py)
and related Codex stand-in module passed 110 tests on Python 3.15. The original
2.40 program failed source admission and the first migrated stand-in
lacked the terminal phase. The corrected stand-in emits the Codex
`final_answer` event. Production extraction is unchanged.

On Python 3.11 the collected
`pytest -q tests/test_live_workflow_cli.py::test_live_workflow_lifecycle`
passed in three concurrent disposable workspaces. Independent readback
of all three journals and the three from `b014f8486` checked both
closed programs, the restart boundary and launch logs in each case.

* Two workers raised questions. The lead answered one and handed off
  the other. The terminal detached during a retry and rejoined on the
  earlier attempt. The late review expired. The retry received zero
  instructions for its predecessor.
* The guard waited and then released. Confirmation preserved nine
  commits. After `live_scope_closed` the writer published one
  `rebased` record and was killed before execution. Resume appended
  one start, one commit and the terminal record. All six journals
  had 77 rows. The original source stayed fixed.
* Each trace had three managed Codex worker attempts, four Pi
  launches and one ordinary Codex invocation. The publisher's actual
  input digest matched the edited prompt. Service usage was positive
  and complete. The eight attempts summed to 55 input, 17 output,
  18 cache reads and zero cache writes. Replay added no launches,
  usage or journal rows.

In 2.40 the publisher used a checked string. In 2.41 it is the
only text node. Four other sites still carry checked contracts.
The final JSON-shaped string kept the original whitespace in the
commit, terminal value and report. The stand-in received no bundle
path. No file appeared at the reserved result location and the
inherited stale file was unchanged. These are closed-path CLI
checks with a pseudoterminal and controlled clock. Installed adapter
claims remain limited to the [separate checks](2026-12-26-live-provider-compatibility.md).

#### Recovery builds

With the [release runbook](../release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback)
on Python 3.11, the checksums of all six archived 0.4.1
distributions matched. A fresh installation of the full wheel with
the tests from `archive/last-2.40-b014f8486` passed all ten cases
on copies of the frozen runs.

A separate fresh installation from `v0.2.1` (`b8ad856ff`,
package metadata 0.2.0) read and resumed copies of the five
completed runs at 2.35 through 2.39. Each returned 12 and retained
its original report, history and dispatch log. The only workspace
changes were the lock and guard files. No original fixture changed.
These five cases test completed replay only.

#### Remaining callers and guides

With the new delivery rules, the live selector at `6bb85c662`
exposed one failure and seven setup errors. An editor fixture still
expected file delivery from a literal. A writer-thread test tried to
inject a private mode that the compiler now declares. A separate
consumer selector also found a source offset expectation counting
a digit in the target header.

At `0902edf4b` the editor stand-in returned final text and recorded
three launches. A two-turn skill scenario checks both keyed receipts
on the writer thread. Removing that path in a disposable copy caused
both checks to fail. The editor position check now uses just the four
UTF-8 positions in the body. The five affected modules passed 142
checks. On Python 3.11

```sh
pytest -q -n 8 --dist=worksteal tests/test_live_*.py tests/test_provider_two_turn.py \
  tests/test_workflow_evaluated_{prompt_values,observer_cli,chat_launch,readers,invalidate_smoke}.py \
  tests/test_workflow_lisp_{live,timing}.py
```

passed 1,023 with one former duplicate test consolidated. The
Python 3.15 sweep of 20 modules containing direct literals and
implicit prompts passed 1,601 with one empty parameter set. A further
28 compiler and runtime modules passed 1,530 checks.

The version-table check failed when a new separator broke the reader
for recovery ranges. `49c57cd13` restored the ASCII separator and
clarified the keyed transport, the evidence required for native
recovery and which phased-call errors appear. All 39 checks passed.
The standalone table check and 32 admission cases passed again.

A wider check at `b2fa4ddd1` passed 1,719 and failed 20. The tutorial
had the retired header. Five tests had also migrated the authoring kit's
input even though its isolated environment installs `22dfb9738`.
The planner rejected the compiler's new `result_mode` before
checking roles or command flags. After updating the tutorial and
reference the focused planner and kit run still failed 33 of 142.

At `96fa2a5ca` the kit again used its 2.40 input. This reverses one
of the 314 Python header migrations above. The planner admitted
`result_mode` on provider nodes and distinguished `String [text]` and
`String [checked]` on the approval card. All 80 planner, card and
approval cases passed. In independent public CLI checks a mode-only edit
invalidated the prior approval in both directions. Restoring the
approved declaration produced one provider launch and the expected
value. Applying an approved text plan with the ineligible `codex_plain`
binding launched no worker. These checks used stand-ins on a closed
path. The first readback tried to decode streamed stdout as one JSON
document. Using the final line as documented verified exact whitespace.
The fork invocation test now enumerates the public registry instead of
reading an unpopulated cache. All 24 cases ran and passed on Python
3.15. They check argument preparation only.

The same wider set of 72 modules passed 1,741. A file guard
found concurrent editor help changes on the first passing run. The
repeat on stable code at `121bc2cbf` passed all 1,741 again. The ten guide and
integration modules passed 269 with the updated tutorial and
planner. A first guide rerun included an assertion change during the test.
The repeat passed with matching before and after hashes. After independent
review of the guides, `762b7af4a` distinguished missing checked results
by turn position and named the ordinary Agent's access policy. The five
focused error cases passed.

#### Finding and using the current route

At `121bc2cbf` the entry points, version and capability tables, recovery
instructions, editor descriptions and planner card agreed with the revised
guides. The registry check

```sh
python -m orchestrator workflow-lisp-route-readiness \
  --registry docs/workflow_lisp_route_readiness_registry.json --check
```

found no issues. The nine evaluated or preferred programs each declared
2.41. The 20 distinct registered test paths and selectors passed 31
cases. The guide, hover, reader and admission selection passed 1,122,
with 73 closed campaign cases excluded. Running
`ORCHESTRATE_CAMPAIGN_TESTS=1 pytest -q tests/experiments/test_orc_structural_search_qualification.py`
passed all 73 offline. All 1,675 links from 331 other pages into the
80 changed Markdown files resolved.

From the guides and frontend specification, 17 standalone examples
compiled. Two more blocks were a retired example and a fragment
requiring an import. Both new dry runs showed text then checked
delivery. The first checker passed the dotted declaration as an explicit
entry. Trying both spellings with both filenames and all three entry
choices confirmed the canonical `example/module::run` spelling. The
frontend specification now gives the matching path.

The two README program digests matched their source files. The first
steps ran and the illustrated fill mismatch refused as documented.
The planner and reference blocks matched their packaged assets. Five
design entries compiled and two historical blocks stayed at 2.40.
Eight periodic examples and the named command, question, readiness and
editor paths ran with stand-ins, including an actual Neovim edit.
Replay launched nothing further.

The [two 3D examples](../../workflows/README.md#the-vent-workshop) live in
a separate project at `9f3ce4633`. Both compiled with the archived 0.4.1
and were refused as retired by 0.5.0. Changing only the target in
disposable copies allowed both to compile. The scenes and the other checkout stayed untouched.


At `222c4307d`, independent review distinguished the frozen best-of-N
workflow from its test copy and the current reviewed-change example.
The capability matrix and registry record the exhausted PQ-1c budget.
All 50 focused checks passed. A further 36 registry checks passed
with the revised wording. No new experiment was run.

At `56ea5e6c8` the two-turn recipe, provider table and entry points
distinguished a fresh headless task, an eligible native terminal
task and a closed `agy` fork. Each checked contract goes to its task
session. The 24 delivery and refusal cases passed. Rechecking the
nine registered examples passed 31 cases again.

#### Tests spanning both targets

At `dc70fbec1`, sample seed 213872 passed 3,151 and skipped 102.
One dashboard comparison failed. Five P2 setup errors shared one
failure in the smoke kit. Both concerned older readers or writers.

The [P2 kit](../../experiments/p2_smoke/README.md) generates 2.40 source.
Changing the launcher alone in a disposable copy triggered the
expected refusal at its program hash. The current
[test](../../tests/test_p2_smoke_kit.py) checks the original manifest,
updates the launcher and its two criterion fields only in that copy,
and checks the resulting manifest. The generated program has 3,360 bytes.
An independent reconstruction verified both pins. Reversing just the
target digit restores the original hash. The recorded manifest and price
table remain intact. The 77 checks passed on the archive at `b014f8486`
and again with the current test at `571dfbaec`. All provider processes
were stand-ins.

On a new 2.41 run the complete 2.40 dashboard package reported an
unknown workflow. We reproduced differences in 70 of 82 completed
responses and 14 of 26 running responses. The converse check requires
a retirement warning and read-only behavior. [Recovery
tests](../../tests/test_release_recovery.py) verify those differences.
The dashboard's separate [read-only comparison](../../tests/test_dashboard_write_path.py)
needs a mutually readable run. Holding the clock fixed, both complete
2.40 packages gave the same 108 responses. Using the dashboard from
`aaf60a98e` and the current run reader also matched all 108 current
responses, including the malformed requests. Only the HTTP Date
header was excluded. At `3a974ea63`, all 70 dashboard write tests
and 19 recovery checks passed. Both comparisons also passed on
Python 3.15. Changing only the archived dashboard in a disposable copy
failed the comparison on three responses as expected.

## Integrated verification

At `3a974ea63` on Linux, the two Task 4 and 5 selectors above
passed 387 and 206 tests, including
[public invalidation](../../tests/test_workflow_evaluated_invalidate_smoke.py).
Three further concurrent lifecycle runs each passed in under 14 seconds.
Independent readback again found 77 journal rows, one rebase, one
publication, no stale instruction and the exact string result.

On Python 3.15.3 the comparison with `aaf60a98e`

```sh
python -m scripts.ci.checks compiler --base "$(git rev-parse main)" --output "$evidence"
```

reproduced the [reviewed fingerprints](../../scripts/ci/expected_compiler_delta.json)
for 65 generated, 142 compilation and 12 digest changes. All 58
recorded outcomes matched the analysis above. All 2,245 protected
files remained byte-identical, including the 98 recovery files.

Repeating `pytest -q -n 16 --dist=worksteal --sample 10` with the
retained seed 213872 passed 3,157 with 102 skipped. Subsequent lint
comparison initially treated 13 import line numbers in Ruff F811 messages
as new warnings. All 13 matched by file, symbol, exact import and use
lines and reported column. Across 542 Python paths, Ruff found no new
or increased F or C901 diagnostics with the complexity limit at 12.
All links on 80 changed pages and 1,675 incoming links from 331 other
pages resolved. These counts precede the closing evidence entry.

At the first paired commit check both interpreters passed 533 release
contract tests. Python 3.11.18 passed 18,878 changed-module checks and
failed one. Python 3.15.3 passed 18,877 and failed two. Both had 199
skips and one expected failure. On both versions an observer test tried
to insert a one-second timeout at a call that had moved to a named
prompt. The edit silently did nothing. An exact source edit now fails
if the call moves. The deadline and observation bound are unchanged.

On 3.15 a nested CLI launched outside the source tree loaded a separate
editable 0.4.0 package. The nested run failed in isolation. Installing
the 0.5.0 checkout with `python -m pip install --no-deps --no-build-isolation -e '.[dev,lsp]'`
in both dedicated environments corrected that import and updated
the stale metadata on 3.11. Both passed `pip check`, the isolated import and an import from
outside the checkout. All 13 cases in
`tests/test_workflow_evaluated_item_io.py` passed on each.

At `02b82c494` both interpreters passed all 105 observer cases in
`tests/test_workflow_evaluated_observer{,_cli,_scope}.py` and
`tests/test_workflow_lisp_observer.py`. Independent review confirmed
the failure before the change and the unchanged assertions. The 3.15
compiler check reproduced the three fingerprints after the reinstall.
A fresh local sample (seed 496068) passed 3,074 with 110 skipped.
The same lint and link checks passed again.
The release runbook sample with `--seed 496068` repeated that result,
with 100 historical opt-ins and ten live or infrastructure opt-ins skipped.

We repeated the paired commit checks on the repaired installations.

```sh
python -m scripts.ci.checks commit --base "$(git rev-parse main)" --output "$evidence"
```

Each interpreter passed 533 release contract checks and 18,879
changed-module tests. Each skipped 199 and had one expected failure.
Of the 199 skips, 180 needed the historical campaign opt-in and 18
needed live or infrastructure opt-ins. One real-session smoke
was disabled. The expected failure was the F39 byte-limit diagnostic.

The local Linux release check used CPython 3.11.18.

```sh
python -m scripts.ci.checks release --retain-distributions --output "$evidence"
```

All six clean builds and installations passed their dependency, import
and CLI checks. The 19 frozen recovery tests passed.
`pytest -q -n 16 --dist=worksteal` passed 31,227, skipped 1,026
and had two expected failures in 1,248.26 seconds. The skipped set
comprised 919 historical campaign cases, 89 live or infrastructure
opt-ins, nine guarded provider calls, three unavailable sealed
environments, two privileged device tests, two real-session smokes
and two OMP tests without a configured broker. The expected failures
were the missing observed size and cap in a refusal (F39) and a watcher
remaining on a completed run after a late refusal (F50).

### Superseded local 2.41 build

Use the [verified 2.41 build](#verified-241-build) for local checks.
This earlier build failed [final review](#corrections-from-final-review).

These are the retained Linux artifacts of
`02b82c4948591947ad9c144d8f2d92fb3cffcdde`. All six hashes
matched on retention and before installation. Compare these with the
[2.40 recovery build](2026-12-26-live-editing-plan.md#local-recovery-build)
when rehearsing rollback.

| File | SHA-256 |
| --- | --- |
| `orchestrator-0.5.0-py3-none-any.whl` | `45c1c0d30ad973725ea39627eba823293d50c77b244fecfacdef7b81a0786bbf` |
| `orchestrator-0.5.0.tar.gz` | `72eea0ca97f5e556a8ad5a52a93cd33204327873fdf63de577598143792865c5` |
| `orchestrator_core-0.5.0-py3-none-any.whl` | `e177b849e91a00726198ede051a8962cb63a23c2641184e1ead83ce316c4a871` |
| `orchestrator_core-0.5.0.tar.gz` | `2289d9ca9254b8bce1e3a10cce0c9e125a4ee92e9773a6432740fffec8cf626b` |
| `orchestrator_pi-0.5.0-py3-none-any.whl` | `056f1b462be0925c88c8c34f4bd6be37e1722190fce76225ba7f3476ac9a2267` |
| `orchestrator_pi-0.5.0.tar.gz` | `dd9b009985f2ccf6affbd6f774a129d2085367547804869ca40ca2848e146f34` |

With the [runbook](../release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback),
we separately installed the full package, core alone and core with
Pi, each from wheels and source archives. In each clean environment,
without the checkout on the import path, `pip check` and all 19
recovery tests passed. The full wheel also passed the combined CLI
scenario and seven next-dispatch previews in a tests-only directory.
It handled HUP, INT and TERM during an open question and TERM during a
pending turn in 188–202 ms. Every interrupted worker stopped, kept the
pending record and returned the matching interruption status.

The installed wheel loaded 135 archived 2.40 programs with their
original sites, artifacts and digests. All 796 changes to mode fields
were refused. The 2.41 pair of modules compiled, passed dry-run
and ran. Five prior or mixed graphs were refused before publication.
Two installed clients, 0.4.1 and 0.5.0, agreed on all 23 saved
JSON reports. The successor refused all 207 attempted changes without
altering the files or their modification times.

We repeated the 13 paired checks under [read-only recovery](#read-only-recovery-in-the-checkout)
with both wheels. In the first mailbox comparison, the successor
refused the message but the final snapshot or prompt count differed.
The original run did not isolate the changed field. We reproduced the
failure by holding the first response between receipt of the prompt
and the user message end. Only `stdout.txt` changed. The archived
writer alone made the same change before any new client ran.
The original comparison passed unchanged on repeat. Waiting for the
first user message end in the writer's log gave four passes, with no
file or timestamp changes and one prompt. The original client could
then send through the dashboard and CLI. All three inputs reached a
single attempt, and replay made no changes.

The full wheel passed 37 routing and 52 alias checks without dispatch,
and eight independent CLI and digest comparisons. Lisp and Python
callers distinguished missing declarations and checked strings. A
missing checked file still failed. Switching mode in either direction
repeated the call exactly once even with the same returned string.
Five single-session checks covering ordinary completion and restart
before and after publication recovered four turns in order. A changed
request key taken from an earlier turn failed without changing the
journal or launching a turn. A separate
operator turn kept its writer generation on replay.

These checks use stand-ins. The [provider ledger](2026-12-26-live-provider-compatibility.md)
records the separate installed evidence and remaining gaps. Hosted
checks, isolated provider host qualification and publication are
outside this local verification. No public package or tag was created.

### Corrections from final review

Final review of `dcc3353e8` closed the nine earlier minor findings and
found three problems in the results path and one inaccurate diagnostic.
We reproduced all four on the full `02b82c494` wheel with stand-ins.
**Do not use that build for new work.** The checks and hashes above
identify the previous candidate for comparison.

- Seven ordinary Codex cases completed and published downstream work
  despite contradictory metadata or ambiguous JSON. They changed the
  item or completion turn ID, supplied failure status or an error on
  the final item or completion, or repeated the text field. Matching
  explicit IDs and a stream without IDs were positive controls.
- A wrong user key initially stopped an Agent turn. On resume the
  native success overrode the contradiction. All four turns could
  commit even after the captured stream was removed. A different turn
  or thread and a second set of seven boundary, item, error and response
  conflicts also allowed new work. A transport closing without a final
  boundary was the positive recovery control.
- In the REPL, `:result` and a binding printed C1 and bidirectional
  control characters and Unicode line and paragraph separators to a
  pseudoterminal. The stored value and piped JSON were correct.
  `:where` refused the inline value with the correct code but
  incorrectly described the provider call as a computation.

We then checked incomplete streams separately. A provider can send
notifications before its response to `turn/start`. In five more cases
a contradictory notification followed by a lost response allowed
the same incorrect recovery. A clean disconnect with matching notices
correctly recovered from native evidence.

At `a49af3c96` the exec collector checks supplied identities, terminal
metadata and duplicate fields while preserving checked activity. The
bridge checks notifications as they arrive and keeps contradictions
distinct from transport loss. Recovery leaves a conflicted receipt
unresolved even if the captured stream is removed. Terminal JSON
escapes unsafe characters. Piped output and stored values stay exact.
The [REPL](../../specs/cli.md) reports no result file for inline text.

The staged regressions failed before the corresponding fixes, including
ten checks for a lost response after a contradiction. All 690 selected
tests then passed on both 3.11.18 and 3.15.3. They cover 33 conflicts
with and without captured evidence and three genuine interruptions
with and without that evidence. They also cover ordinary callers,
managed Codex, the navigator, observers, checked results and the REPL.

The scoped review confirmed all those cases and found one more order
of events. After the user input completed, an extra user start could
slip through before the assistant replied. With the original stand-in
we observed six incorrect successes on the first run. The new regression
covered a foreign or repeated request key on either side of the RPC
reply, with and without a saved capture. All eight cases failed before
the change.

At `b8e8d75ea`, [ordinary turns](../../orchestrator/providers/bundled/live_codex.py)
refuse any further user item after the initial input completes. Managed
turns retain their own checks for steering, keyed completion and
overload. An independent reviewer verified the distinction. Both
interpreters passed all 259 cases in the following selection.

```sh
pytest -q -n 8 --dist=worksteal tests/test_workflow_evaluated_agent_turn_recovery.py \
  tests/test_live_codex.py tests/test_live_workflow_cli.py
```

The repeated probes with the original stand-in confirmed refusal on
the first run and on resume. No further call ran and the journal
stayed byte-identical on resume. An initial user start followed by a
matching completion succeeded.

All earlier final-review probes also passed on this revision under
Python 3.11.18 and 3.15.3. Offline readback of the recorded Codex
0.180.0 exchanges matched the terminal file for ordinary exec and
the text, turn identity, digest and predecessor for the two keyed
turns. This check made no new provider calls.

The two Task 4 and 5 selections passed 387 and 206 checks. Three
concurrent runs of the combined CLI scenario each completed in under
19 seconds. Each produced 77 journal rows, ten commits, one expired
review, zero steering instructions on the retry, one rebase and one
execution of the replacement. Usage and the exact string agreed on
replay. The compiler comparison against `aaf60a98e` reproduced the
reviewed 65, 142 and 12 changes. All 58 recorded outcomes matched.
All 2,245 protected files were unchanged.

The 10% sample and the runbook check using `--seed 4197` both passed
3,143 with 103 skipped and one expected failure. The exclusions were
90 historical cases, 12 live or infrastructure opt-ins and one blocked
provider test. There were no new or increased Ruff F or C901 findings
at complexity 12. The documentation checks covered 80 changed pages
and 1,675 incoming links from 331 other pages.

Both Python versions passed 551 release contract checks and 18,965
changed-module cases under the same commit command as above. Both
skipped 199 cases and had one expected failure.

The local Linux release check repeated the command above at
`b8e8d75ea`. All six distributions passed clean installation, dependency,
import and CLI checks. All 19 frozen recovery tests passed. The
unsampled suite passed 31,331 with 1,026 skipped and two expected
failures in 1,243.13 seconds on CPython 3.11.18. The exclusion groups
and expected failures (F39 and F50) were the same as on the earlier
build. The paired runs above included F39 and skipped the real
Claude smoke.

Each of the six clean installations in the separate rollback rehearsal
also passed all 19 recovery cases. With the installed full wheel,
the lifecycle and seven previews passed using only the exported tests.
The four signal checks stopped the peer in 197–217 ms with the pending
record intact. The independent reply, input, recovery and REPL probes
matched the checkout. The three saved Codex exchanges decoded exactly
with the installed library.

The two installed clients agreed on 23 history reports. The successor
refused all 207 mutations without a file or timestamp change. The
13 paired checks passed, including the mailbox after synchronizing
with the original writer. The new client read all 135 archived programs
and refused the same 796 mode changes. The 2.41 graph ran and five
old or mixed graphs stopped before publication.

On the current target, all 37 routing, 52 alias and eight independent
CLI checks passed. The Lisp and Python calls preserved the two string
modes and failed on missing required bundles. Both mode switches
repeated exactly one call. The five Agent scenarios recovered four
turns in order without extra dispatch. A different predecessor key
was refused. Replaying a conversation preserved writer attribution.

These checks used local installations, stand-ins and saved evidence.
The [installed capability limits](2026-12-26-live-provider-compatibility.md)
still apply. The [publication checks](../release_runbook.md#verify-one-release-candidate)
remain separate.

### Build reviewed with the roadmap

This build failed [combined review](#corrections-from-roadmap-review).
Use the [verified build](#verified-241-build) below.

The local Linux check retained these six distributions from
`b8e8d75eaf2508a0d01e0c489bfe2219f80d9ada`. All hashes matched on retention
and before installation. A rebuild can differ.

| File | SHA-256 |
| --- | --- |
| `orchestrator-0.5.0-py3-none-any.whl` | `edb4aab413ba4ef7745699af344962e42cc81e8943d3a25bbac12f83f4129518` |
| `orchestrator-0.5.0.tar.gz` | `94108b78f686b9d1d10d8ed80ad2bcba0ad22ddb2af3886657359232749fc43f` |
| `orchestrator_core-0.5.0-py3-none-any.whl` | `c12b6340f38265e4aee05d009b2dba669e6cc0ecc68aefe2dc3d86b77c4f53c4` |
| `orchestrator_core-0.5.0.tar.gz` | `fad14db3613736ea16fe12edce96ec90e0c5df4f97003211a18589f23276c988` |
| `orchestrator_pi-0.5.0-py3-none-any.whl` | `21b900806014d0dcad2f246e3658c4c7689941fcf556a6836e2745ece9495310` |
| `orchestrator_pi-0.5.0.tar.gz` | `d35407293e33e34dc9fcc683edf56936980b282970450916f529512ace879cd5` |

### Corrections from roadmap review

The combined review found four gaps after the five plan checks.
Independent stand-ins reproduced each on the preceding wheel.
An independent reviewer verified all four corrections at `bbe6652f2`.

- Recovery could publish a closed native turn despite contradictory
  partial output. The bridge records the observed turn ID and a digest
  of final text as they arrive. Recovery checks surviving evidence
  against the native successor. It cannot reconstruct evidence lost
  before persistence.
- Ordinary keyed turns now check optional user starts, item IDs and
  any supplied text against the request. Managed success still depends
  on the keyed completion and separate proof for live input.
- Managed turns now inspect early notices and require a matching,
  successful start response before opening the controls. An early
  question can wait for that response.
- Workflow `print` escapes terminal controls, bidirectional formatting
  and line separators on a terminal. Piped output preserves the
  canonical JSON bytes.

Before the correction, 64 of 158 selected cases failed. At `bbe6652f2`,
1,206 cases passed on each of CPython 3.11.18 and 3.15.3. These
included interrupted starts in both orders and a crash before the
writer could record a conflict.

```sh
pytest -q -n 8 --dist=worksteal \
  tests/test_workflow_evaluated_agent_{turn_recovery,turns,bootstrap,observation}.py \
  tests/test_live_codex.py tests/test_workflow_lisp_print.py tests/test_live_workflow_cli.py \
  tests/test_provider_{session,slash}_transport.py \
  tests/test_live_{recovery,every,sessions,join,cli,session_capabilities}.py \
  tests/test_live_{editor,edit,edit_hold,memo,when_ready,routes,scheduler}.py \
  tests/test_workflow_evaluated_{repl,repl_introspection,prompt_values,invalidate_smoke}.py
```

The reviewer found a regression in that change. A cleanup notice
with a foreign turn ID could settle a managed overload. At `03c95e322` the
[overload check](../../specs/providers.md#managed-codex-workers) runs
after binding a start and before returning from cleanup. Two
new tests failed before this correction. An independent reviewer
checked the change and all 149 focused tests passed on both interpreters.
With one retry available, an answered request and an unknown request
each stayed pending on a foreign ID. Neither dispatched again on resume.
A matching ID and an absent optional ID each allowed one fresh retry.
Replay added no launches.

```sh
pytest -q -n 8 --dist=worksteal tests/test_live_codex.py \
  tests/test_live_cli.py::test_public_retry_after_confirmed_managed_codex_failure \
  tests/test_live_cli.py::test_resume_cannot_infer_settled_failure_from_managed_codex_capture
```

At `03c95e322` the Task 4 and 5 selections passed (387 and 206)
along with 24 transport probes across both interpreters.
Three concurrent CLI lifecycle runs each finished in under 16 seconds.
Each journal had 77 rows, ten commits, one expired review, no stale
steering on retry, one rebase and one execution of the edited call.
The 3.15 comparison with `aaf60a98e` reproduced all three reviewed
fingerprints (65, 142 and 12 changes). The 58 outcomes matched and
none of the 2,245 protected files changed.

The [Codex transport check](2026-12-26-live-provider-compatibility.md#codex-start-events-after-integration-review)
verified two keyed turns and a managed operator answer on the installed
CLI. Contradictory input, overload and crash scenarios used stand-ins.

### Local release checks after integration

The [runbook](../release_runbook.md#reproduce-the-checks) checks
used `03c95e322` on Linux with the real-provider tests disabled.
Use an empty evidence directory for each command.

- `pytest -q -n 16 --dist=worksteal --sample 10` and
  `python -m scripts.ci.checks sample --seed 5235 --output "$evidence"`
  each passed 3,125 cases. The 113 skips comprised 105 historical,
  seven opt-in and one unavailable stand-in case. One failure was
  expected.
- `python -m scripts.ci.checks commit --base aaf60a98e --output "$evidence"`
  passed all 551 release-contract checks and 19,055 changed-module
  tests on each interpreter. Each skipped 180 historical tests, 18
  opt-in tests and the Claude smoke. F39 was an expected failure.
- The same `release --retain-distributions` command as above passed
  on CPython 3.11.18. All six clean installations passed dependency,
  import and CLI checks. All 19 frozen recovery cases passed.
  The unsampled run took 1,284.67 seconds and passed 31,421 tests.
  It skipped 1,026 and had two expected failures. The skips were
  919 historical cases, 89 opt-in cases, nine tests with blocked providers,
  three unavailable stand-in environments, one host privilege check
  and five cases requiring installed services or a device node.
  F39 still omits the size and cap on a refusal. F50 can leave
  a watcher following the completed run.

Each of the six installations in the separate [rollback rehearsal](../release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback)
passed the same 19 recovery tests. The installed full wheel passed
the lifecycle and seven preview checks with a tests-only export.
Four interrupt checks stopped the peer in 241–262 ms with its
pending record intact. The installed client also passed the
transport and retry checks. It decoded the saved ordinary and
keyed Codex replies, including the two new keyed turns.

The 2.41 and [2.40 clients](2026-12-26-live-editing-plan.md#local-recovery-build)
agreed on all 23 history reports. The successor refused 207 mutations
without changing bytes or timestamps. The 13 additional checks of
older runs passed. The new reader accepted 135 archived programs and
refused 796 invalid changes to result modes. The 2.41 source graph
ran. Five old or mixed graphs failed before publication.

The current client passed 37 routing checks, 52 alias checks and
eight CLI comparisons. The Lisp and Python frontends preserved the
two result modes. Switching modes repeated one call. Agent recovery
preserved the four original turns and refused a changed predecessor.
Conversation replay preserved writer attribution. No test required
an installed provider. Hosted checks, the private isolation runner
and publication remain separate.

### Verified 2.41 build

The local Linux check retained these six distributions from
`03c95e3228745ce340fd65a5af09db51660cb234`. All hashes matched on retention
and before installation. A rebuild can differ.

| File | SHA-256 |
| --- | --- |
| `orchestrator-0.5.0-py3-none-any.whl` | `88946af199f8e10fe6f2c9ad94970305d7e87923dbfc49c5f8d072b48b49b701` |
| `orchestrator-0.5.0.tar.gz` | `264cb387403481b1d19202cc7ab8f70c5ee566adb83b1babdcb96a0320a6fa44` |
| `orchestrator_core-0.5.0-py3-none-any.whl` | `09168a175cbaa8e76a0faeb2efa0f7501978f2ea4ce8aa9c7c590e98cd40d120` |
| `orchestrator_core-0.5.0.tar.gz` | `4e3a6c2a3640baeab2ffce5b23b141cefcd72962642399954770f77553d988dd` |
| `orchestrator_pi-0.5.0-py3-none-any.whl` | `6f7c38a3c6a0a0f5c9ba0b59f5a60127fe107c478a8e655a7103b8236b2a1499` |
| `orchestrator_pi-0.5.0.tar.gz` | `b0a97af4503dd61c38767795679b5f1f6dfb82fd7d6598d8a7ecae4d677f9179` |
