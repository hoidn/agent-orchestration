# Plain text results implementation plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Return the final assistant text of an ordinary implicit call and preserve validation for every explicit contract.

**Architecture** — Prove terminal extraction and crash-safe turn identification independently of source admission. Carry the declaration through specialization into the checked node, then let the existing writer publish the result. Change the source default in one release with all maintained callers.

**Tech Stack** — Python, Workflow Lisp, WCC, checked closed programs, native session stores, JSONL memo, pytest.

**Spec** — L5, case 6 of [live workflows](../superpowers/specs/2026-12-26-live-workflows-design.md#untyped-calls-return-text). Read the [results design](../design/live_workflow_results.md) alongside this plan. The [roadmap](2026-12-26-live-workflows-roadmap.md) selects implementation. Task 5 controls release.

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
- [ ] Run `pytest -q tests/test_workflow_lisp_{prompt_values,closed_program_check,agent_turn_admission}.py tests/test_workflow_python_imports.py`. Require green on migrated cases.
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

- [ ] Exercise `lib::wrap` in `tests/test_workflow_evaluated_prompt_values.py` with independent reply and bundle values for omission, explicit `String` and explicit `Value`. Repeat Task 2 through the CLI. Extend retirement checks on copies of frozen completed, interrupted and failed 2.40 runs in `tests/fixtures/release_recovery/`.

```python
def test_wrapper_modes(outputs, missing_bundle):
    assert outputs == ['"yes"', "yes", {"ok": True}]
    assert missing_bundle.returncode != 0

def test_retired_accepted_edit(refused, workspace, before):
    assert "[run_target_retired]" in refused.stderr and _snapshot(workspace) == before
```

- [x] Run `pytest -q tests/test_workflow_evaluated_prompt_values.py tests/test_{one_target_admission,release_recovery}.py`. Expect old defaults or continued 2.40 runs.
- [ ] Review each maintained omission before changing headers. Preserve JSON with `-> Value` and checked literals with zero-fill `-> String` and escaped braces. Replace the old literal equivalence assertion with separate delivery checks. Migrate stdlib, generated examples, imports, children, Python defaults, REPL, LSP and fixtures together. Leave frozen records untouched.
- [x] Record installed adapter evidence for at least one ordinary and one native agent text route before changing the default. Keep unproven modes closed. Missing evidence holds the release, without any provider launches in this plan.
- [ ] Preserve frozen release recovery fixtures. Verify prior continuation and migration tests with the last compatible binary, and use the new binary to check read-only access and pre-lock refusal for the same 2.40 histories.
- [ ] Tag the last compatible build. Preserve `v0.2.1` for 2.35–2.39. Advance one package minor and one target (2.41 if replacing 2.40). Reject old source and mixed graphs with migration guidance. Test retired resume with and without accepted edits, invalidate, answer, cancel and REPL attach before lock, compilation or write. Check report, dashboard and monitor readability.
- [ ] Publish `specs/{dsl,providers,io,state,cli,versioning}.md`, `docs/{lisp_workflow_drafting_guide,python_workflow_drafting_guide,capability_status_matrix}.md` and the corresponding frontend and evaluated execution design changes together.
- [ ] Repeat the preceding selector plus `pytest -q tests/test_workflow_evaluated_{observer_cli,chat_launch,readers}.py tests/test_provider_two_turn.py`. Require green and reviewed differential, smoke and full release checks from shared verification.
- [ ] Migrate and rerun `tests/test_live_workflow_cli.py` from the [combined CLI scenario](2026-12-26-live-workflows-roadmap.md#combined-acceptance) across the target transition.
- [ ] Stage the reviewed migration inventory only. Inspect `git diff --cached --stat`, then `git commit -m "Migrate maintained calls and retire the previous target"`. Withhold the entire cut for unexplained changes, cross-mode reuse or mutated evidence.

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
