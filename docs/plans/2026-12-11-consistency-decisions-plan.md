# Consistency Decisions Implementation Plan

> **For agentic workers** Use `superpowers:subagent-driven-development` to implement this plan task by task. Delegate bounded Python implementation and tests to Luna 6 xhigh, workflow authoring to Astra 6 xhigh, and independent code and plan review to Sol 6.1 high. The coordinator owns integration and final verification. Steps use checkboxes for tracking.

**Status** The [read-only replay](../../experiments/consistency_decisions/README.md) is implemented. The [verification ledger](#spend-and-verification-ledger) records what it established.

**Goal** Build a working, provider-free replay of the decision whether a consistency pass is warranted, using pinned repository evidence and retained unresolved questions.

**Architecture** A small experiment prepares historical evidence, runs one conditional Workflow Lisp program per reader question, and retains its typed dispositions. Python handles Git, evidence validation and durable files. ORC owns conditional investigation and action selection, while scripted providers supply explicitly exposed judgments.

**Tech stack** Existing Python standard library, Git, target 2.40 Workflow Lisp, public orchestrator CLI and pytest.

**Spec** [Approved research direction](../superpowers/specs/2026-12-11-orc-research-direction-design.md), especially “When does this need a pass”, “Replay the decision before writing the workflow” and “How to decide whether to keep it”.

## First deliverable and boundaries

The first deliverable is `experiments/consistency_decisions/`, runnable from the repository root against the pinned development cases below. It emits evidence receipts, per-question decisions, retained state and a report showing which questions justified a pass, needed investigation, remained pending or required no new work. It edits no inspected repository and invokes no consistency writer. The output is a recommendation with evidence. Patch generation comes later.

This proves conditional execution, evidence identity and recovery. It does not prove that a model can discover an obligation, judge documentation correctly or save human time. Question identities and semantic answers in this slice are exposed fixtures. No keyword rule, file-change count or link-check result substitutes for the missing semantic judgment.

Keep the first slice local to the experiment. Do not add a runtime primitive, public CLI command, dependency graph, scheduler, polling loop, notification channel or automatic merge. Do not change the seed-selection study, roadmap priorities or PtychoPINN workflows. The approved design's editing, fresh evaluation and human-use stages follow the transition described below.

The tradeoff is that discovering new questions and reconciling their identities remain untested. Promotion to live use will require those capabilities and a correction path. This deliberately small replay cannot establish unattended operation.

## Global constraints

- Read `docs/index.md` and the governing contracts before execution. Use [capability status](../capability_status_matrix.md), the [Lisp drafting guide](../lisp_workflow_drafting_guide.md) and [workflow catalog](../../workflows/README.md).
- Use target `2.40`, inline task-local prompts and existing typed `provider-result`, `command-result`, `if` and `match`. No compiler or runtime changes are selected.
- Preserve the inspected working tree, historical files and current unrelated edits. Read Git objects by full commit ID. Write only beneath an explicit experiment output directory outside the inspected repository.
- A command receipt establishes execution. A provider statement never establishes that a command ran. Missing evidence remains incomplete.
- Keep later fixes and expected dispositions out of each candidate input. These cases remain exposed development controls regardless of that separation.
- Run no real provider during implementation checks. Use stand-ins and `tests.agent_session_shims.closed_path(...)`. Do not set `ORC_TEST_ALLOW_REAL_PROVIDERS=1`.
- Do not access personal session histories. No timer determines whether a question is stale. A changed dependency, completed follow-up or explicit new event triggers reevaluation.
- Keep pending and rejected corrections visible and suppress duplicate recommendations. A scoped run cannot clear unrelated ranges or questions.
- Tests assert evidence, branch behavior, state and artifact lineage, never literal prompt wording.

## Review focus

- Missing Git objects, missing sources and failed checks must never become a clean result. Task 1 exercises these failures.
- A changed prerequisite can matter even when both versions mention the same topic. Task 2 exercises the trust-order case without a keyword evaluator.
- Duplicate events and unchanged evidence must preserve a pending obligation without another investigation. Task 2 checks call counts and retained identity.
- Follow-up completion, changed examples and diverged history can invalidate earlier evidence. Tasks 1 and 2 check invalidation and explicit reconstruction.
- Interruption or a scoped manual invocation must not clear unresolved work or repeat a provider visit already committed in the run memo. Task 3 exercises recovery and untouched state.

## Files and existing infrastructure

| File | Responsibility |
| --- | --- |
| `experiments/consistency_decisions/cases.json` | Pinned development events, stable question identities, source paths and explicitly exposed scripted answers |
| `experiments/consistency_decisions/replay.py` | Pinned Git evidence, CLI, recovery checks and reports |
| `experiments/consistency_decisions/state.py` | Receipt validation, reuse, grouping and atomic persistence |
| `experiments/consistency_decisions/visits.py` | Per-event workspaces, scripted provider installation and public CLI visits |
| `experiments/consistency_decisions/decision.orc` | Conditional assessment, optional independent reader and typed disposition |
| `experiments/consistency_decisions/commands.json` | Existing command-boundary declarations for the experiment adapter |
| `experiments/consistency_decisions/providers.json` | Assessor and reader bindings, reached only through installed stand-ins in this slice |
| `experiments/consistency_decisions/README.md` | One runnable command, output meanings, exposed-control limitation and next-stage criteria |
| `tests/experiments/test_consistency_decisions.py` | Evidence, state and public CLI integration checks |
| This plan | Execution evidence and zero-spend ledger |

Use `tests/experiments/test_seed_select_programs.py` as the public CLI and scripted provider pattern, including output-bundle delivery and call logging. Reuse `closed_path` and verify each bound executable resolves to its installed stand-in before starting the CLI. Refuse missing or unexpected paths. Consult `experiments/seed_select/development/fresh_fallback.orc` for ordinary conditional provider calls. Reuse `scripts/check_doc_links.py` for structural link facts only. Keep the adapter in one module until a second responsibility actually needs a separate owner. No exports or package dependencies change.

## Evidence and decisions

The development manifest pins six case heads and one additional parent for the no-change control.

| Commit | Question and expected disposition |
| --- | --- |
| `067f1258fc4c1d8d972ab99f384bc8a75b26ba14` | Messaging is absent from the CLI contract, so this specific messaging obligation is inactive |
| `10ccbb8afc1eb559761c423c0cbc0b7e0babd8a4` | Messaging and its example exist but the introduction describes all surfaces as read-only, so one targeted correction is justified |
| `100668ac5a388f37a70db1df9816d281278a7d98` | Recheck the still-open messaging gap on the actual parent of the policy change. Refresh its evidence without issuing the same correction twice. |
| `488cf658d586ce1fa9651c0f38838f8b00868ce4` | Messaging evidence agrees with its parent, so preserve the open messaging question without a new messaging investigation |
| `55a62b9c64b531de66f78d3167eb5236f693b81c` | The introduction distinguishes actions from views, so close this question after a reader-route check |
| `ab05ccf7e05355a03d3f1ab8435835e4c3947060` | The parent of the trust correction mentions trust but puts its prerequisite after the first launch example, so investigate and recommend a scoped correction |
| `745a75f22d739758352fac61989c58980bc93bb8` | The trust prerequisite precedes the example, so close that question after checking the route |

Inspect `docs/index.md`, `specs/cli.md`, `specs/security.md` and `docs/workflow_monitoring.md` at the appropriate tree. Extract the relevant sections with blob IDs and line ranges and retain the full selected files for context. Record each case's actual parent separately. Run two scoped sequences, messaging followed by trust. Do not infer coverage of intervening commits. The four evidence files all differ between `10ccbb8af` and `100668ac5`. Only the latter supplies a valid unchanged baseline for `488cf658d`. In particular, the policy change at `488cf658d` settles nothing about policy consistency.

Represent a question by a stable `question_id` for its reader action and governing choice, independent of wording and commit. A development event carries `event_id`, `base_commit`, `head_commit`, `scope`, `question_id`, the question, declared source paths and optional follow-up identity and status. A receipt carries the commit, path, blob ID, selected lines and command outcome. A state entry retains its disposition, receipts, unresolved dependencies, expected follow-up, reason and reopening condition. Key duplicate events by identity. A repeated event ID with different inputs is an error.

Use the design's `Finding` variants `AGREES`, `DRIFT`, `CONFLICT` and `UNCHECKED`. The assessment adds `INVESTIGATE` with a concrete reader question. The reader receives the evidence and question without a proposed fix, then returns a `Finding`. A validated `AGREES` closes or leaves inactive only that question. `DRIFT` yields `CORRECTION_READY`, grouped by governing choice and overlapping route. `CONFLICT` yields `NEEDS_DECISION`. `UNCHECKED` yields `PENDING`. An unchanged still-valid entry yields `REUSED` in the event report. Preserve its underlying disposition in state, including any open correction. A named in-flight owner yields `WAITING` with a reopening condition and visible material risk.

Receipt validation checks that cited content exists at the pinned tree and that execution claims have successful command receipts. It does not mechanically prove the cited content entails the semantic judgment. Reject malformed or unsupported evidence as incomplete, never as `AGREES`.

Durable state is a single validated JSON document written by atomic replacement inside the output directory, with the prior state retained by the run artifacts. Store the accounted range separately from question status. Advance it only after every supplied event has a durable disposition, including unresolved entries. A partial scope records only that scope. A non-ancestor base stops with `RECONSTRUCTION_REQUIRED` and preserves prior state. Successful receipt reuse requires unchanged declared inputs and no unresolved dependency or follow-up change that calls for another read.

## Task 1 — Pin and prepare genuine evidence

**Files** Create `cases.json`, the evidence preparation portion of `replay.py` and `tests/experiments/test_consistency_decisions.py`.

**Interfaces** `prepare_case(repo: Path, case: dict, out: Path) -> dict` validates full commits and paths and writes an input packet with receipts. Its result names the packet and records `READY`, `INCOMPLETE` or `RECONSTRUCTION_REQUIRED`. Candidate packets contain no expected result, scripted answer or later snapshot. The development manifest remains controller-side.

- [x] Add `test_preparation_uses_pinned_objects`, `test_preparation_excludes_later_answers` and `test_missing_evidence_is_incomplete`. Assert actual blob identities and bytes, no later correction in the earlier packet, unchanged source worktree and no clean result on missing objects or paths.
- [x] Run `pytest --collect-only -q tests/experiments/test_consistency_decisions.py`, then `pytest -q tests/experiments/test_consistency_decisions.py`. Confirm the new behavior fails before implementation.
- [x] Implement evidence preparation with read-only Git subprocess argument arrays. Reject escaping paths and output roots inside the inspected repository. Missing history produces an actionable receipt, without fetching or mutating the checkout.
- [x] Add and pass `test_nonancestor_range_requires_reconstruction` and `test_dirty_worktree_does_not_change_pinned_evidence`. Use a tiny local Git repository for adverse history and path cases, while retaining a real-repository assertion for all seven pinned trees.
- [x] Rerun the module and have an independent reviewer inspect packet separation and Git identity checks. Commit the bounded task only after integration approval, preserving unrelated working changes.

## Task 2 — Make intervention conditional and durable

**Files** Create `decision.orc`, `commands.json`, `providers.json`. Extend `replay.py` and the test module.

**Interfaces** Export `consistency_decisions::run` with one prepared `packet` path and one `state` path. Return a typed disposition containing `question_id`, action, evidence, reason and reopening condition. `load_question(packet: Path, state: Path) -> dict` validates inputs and exposes reuse and follow-up facts. `save_disposition(state: Path, event: dict, disposition: dict) -> dict` validates and atomically records the selected outcome without choosing a semantic action. Make this write idempotent by `event_id`. On a retry after replacement but before memo commit, return the same receipt for identical inputs without duplicating a recommendation. Reject conflicting content.

- [x] Add `test_conditional_reader_runs_only_for_uncertainty`, `test_duplicate_preserves_open_question` and `test_corrective_edit_closes_without_another_pass`. Assert exact assessor and reader invocation counts, typed terminal actions and one retained identity across the messaging sequence. In chronological order, give the assessor `AGREES`, `DRIFT`, `DRIFT`, no call and `AGREES` for messaging. For trust give it `INVESTIGATE` then `AGREES`, with a reader returning `DRIFT` on the first event. Include the original route check in each closing assessment.

  ```python
  assert messaging.assessor_calls == [1, 1, 1, 0, 1]
  assert messaging.reader_calls == [0, 0, 0, 0, 0]
  assert messaging.new_correction_groups == [0, 1, 0, 0, 0]
  assert trust.reader_calls == [1, 0]
  assert trust.new_correction_groups == [1, 0]
  ```

- [x] Run the new selectors and confirm failure. Author the ORC program with an early reused/waiting branch, an assessment call for changed evidence, and a reader call only for `INVESTIGATE`. Match the resulting finding to the disposition and persist it through the adapter. Keep conditional control in ORC.
- [x] Add `test_trust_order_cases_are_distinct`, `test_conflict_and_unchecked_stay_open`, `test_rejected_correction_is_not_reissued` and `test_shared_cause_groups_recommendations`. Supply explicit scripted semantic findings with real citations. Assert two separate questions on the same document cannot clear each other, and overlapping ready items produce one correction group.
- [x] Add `test_followup_resolution_reopens_without_original_file_change`, `test_changed_example_invalidates_receipt` and `test_revert_can_discharge_question`. Use labeled synthetic event/state controls where history does not supply the necessary transition. They test state mechanics only. A follow-up closing or losing its owner must cause reevaluation rather than indefinite waiting.
- [x] Add `test_unsupported_agreement_is_incomplete` and `test_scoped_run_preserves_unrelated_pending`. Assert missing receipts never clear work and untouched state entries survive byte-for-byte.
- [x] Compile through the public CLI and require diagnostic status `accepted`. Run the module with stand-ins on a closed path. Have an independent reviewer check ORC control, adapter boundaries and expected call counts before committing this task.

## Task 3 — Deliver a repeatable read-only replay

**Files** Complete `replay.py`, create `README.md`, extend the test module and update this plan's evidence ledger.

**Interfaces** Provide `python -m experiments.consistency_decisions.replay --repo . --output /tmp/consistency-decisions-replay`. Require an empty output directory on a fresh run. An explicit `--resume` resumes a recorded incomplete run with the same manifest and source identities. The command installs local scripted providers and launches ordinary orchestrator run/resume processes in an output workspace. It writes `report.json`, `report.md` and `state.json` alongside retained runtime evidence.

- [x] Add `test_public_replay_all_development_cases` and `test_replay_resume_preserves_completed_visits`. Assert public CLI terminal values, expected conditional calls, preserved pending state and no repeat of visits committed in the run memo after a deliberately interrupted stand-in. A visit interrupted before commitment can run again. Add `test_retry_after_state_replace_is_idempotent` to interrupt after state replacement and verify one saved event and one correction group after recovery. Runtime failure retains the run ID and does not manufacture a successful disposition.
- [x] Implement the replay entry point using the existing stand-in pattern. Keep scripted answers outside prompt packets and record every stand-in invocation. Retain skipped, inactive, waiting and incomplete cases in the report rather than reporting only recommended passes.
- [x] Document the command and outputs. Each decision row links to evidence and names its action, scope, outstanding dependency and reopening condition. Label judgments `scripted development control`, provider calls `0 real`, and correction output `recommendation only`. Routine no-action rows need no notification.
- [x] Run `pytest --collect-only -q tests/experiments/test_consistency_decisions.py` and `pytest -q tests/experiments/test_consistency_decisions.py`. Then run the README replay command against the real pinned history as the orchestrator smoke and end-to-end usage check. Confirm the inspected checkout has no new modifications attributable to replay.
- [x] Run `python scripts/check_doc_links.py experiments/consistency_decisions/README.md docs/plans/2026-12-11-consistency-decisions-plan.md` and require `ok`.
- [x] Use the tmux skill for `pytest -q -n 16 --dist=worksteal --sample 10`. Preserve a failing seed and fix relevant failures without weakening checks. Run `pytest -q -n 16 --dist=worksteal` once when this finished line of work is merged, as required by `AGENTS.md`.
- [x] Obtain independent whole-change review. The coordinator inspects the final diff, fresh verification and remaining limits, records them below, and commits only this task's files. No launch with a live provider or claim of measured utility belongs to completion.

## Moving from replay to fresh evaluation and human use

The [discovery plan](2026-12-11-consistency-discovery-plan.md) takes up the next question. Its calibration and comparison tranches require separate selection before provider spend. Take consecutive historical ranges without selecting on later fixes, reserve the exposed examples above for development, and independently enumerate reader obligations before recommendations are shown. Include no-documentation changes, ordinary no-ops, complete updates, cumulative drift, reversions and unresolved decisions. Hide later actions from candidates and use later fixes only as adjudication leads.

Freeze family qualification, natural model/effort difficulty comparison, separate blind evaluator controls, useful differences, uncertainty analysis, models, reasoning efforts, frozen prices and spend caps under the owner's experiment rules. Qualification work receives its own declared tranche. No quality-comparison candidate or judge calls begin before both qualification requirements pass. Use strong non-Fable workflow authors, cheap worker arms where appropriate and subscription credentials only.

Compare a file-change rule, one capable agent with the same skill and history, ORC with retained evidence, and a native script given the same decision rules and recovery opportunities. Measure the full incoming workload and the cost of deciding to skip. Blindly audit skipped and deferred groups and independently enumerate obligations on whole sampled ranges. Report sampling fractions, missed material changes, unnecessary passes, time to detection, incomplete work, active human minutes and model-aware priced compute including retries. Do not infer superiority from replay branch agreement.

For the [model behavior ledger](2026-12-11-model-behavior-ledger.md), retain
the development reader's incremental catches and false alarms on the same
questions, plus evidence of which verification steps the worker completed.
Keep the assessor's original recommendation separate from any view the
reader actually saw. Scripted replay answers and sealed evaluation cases
cannot supply observations for a workflow author.

For a later human-use trial, observe normal operator practice first, then run the qualified policy on consecutive fresh ranges. Add the consistency skill only on justified correction groups in isolated checkouts, one writer for overlapping edits, independent reader checks for concrete uncertainty, and real example/selector verification. Preserve conflicts, rejected patches and pending work. Leave merging to the operator. Compare the extra reader separately with the ordinary skill and remove it if it adds no value.

Adopt only when the operator uses the outputs and either the measured quality–cost frontier improves or a defined recurring human step disappears at fixed acceptance quality. Include setup, maintenance, exception handling and final review in human cost. If the simple agent or script matches the result, attribute no benefit to ORC. The PtychoPINN reuse-decision transfer and research-status decisions remain separate follow-on plans, with their own evidence and authority.

## Spend and verification ledger

| Stage | Models and effort | Provider cap | Actual provider spend | Evidence |
| --- | --- | --- | --- | --- |
| Plan preparation | No experiment model calls | 0 calls, $0 priced tokens | 0 calls, $0 | Seven Git commits resolved, including the policy change's parent. Both historical guide changes inspected. |
| Implementation and replay | Scripted stand-ins only | 0 calls, $0 priced tokens | 0 calls, $0 | CLI compile accepted with zero diagnostics. All 47 tests collected and passed. The README command completed seven events on the pinned history. |
| Fresh evaluation and human use | Unselected, requires a separate frozen plan | No tranche opened | 0 calls, $0 | No calibration, candidate run, judge call, edit or training launched by this plan |

### Replay evidence

The command in the [guide](../../experiments/consistency_decisions/README.md) ran against the real Git objects on 11 December 2026. Each terminal value matched its event in durable state. All seven packets and run records were reachable from the report. The inspected checkout had the same status and diff before and after replay.

| Scope | Assessor visits | Reader visits | New correction groups |
| --- | --- | --- | --- |
| Messaging | 1, 1, 1, 0, 1 | 0, 0, 0, 0, 0 | 0, 1, 0, 0, 0 |
| Trust order | 1, 1 | 1, 0 | 1, 0 |

Both groups closed on their own corrective revisions. Reuse at `488cf658d` covers only the messaging question. No claim is made about intervening commits or the policy change. Recovery tests interrupted a reader after its assessor committed, and a state write after file replacement but before memo commitment. Both resumed under their original run IDs. The retry of the state write created no second group.

Independent review caught possible cross-event resume, dropped dependency information and obsolete recommendations after a question became unresolved. Regression checks cover those transitions. The workflow installs `decision.orc` under its module name in each workspace. The state adapter and the scripted CLI launcher have separate responsibilities and files.

Document links, JSON parsing, diff and function complexity checks passed. Development-agent work supplies no experimental outcomes. The judgments here were scripted, so the replay measures neither the quality of discovery nor the cost of real review.

The 10% random suite passed on seed `931845` with 2,930 passed, 104 skipped and 14 warnings.

The full suite at `7290fc6c8` ran for 21m 41s with 29,415 passed, 1,021 skipped, two expected failures, 225 warnings and two failures. The nested public CLI test loaded an older editable installation outside the checkout and rejected target 2.40. The interactive read-write client reported a tmux cleanup failure that did not recur in isolation. Both selectors passed together with the checkout on `PYTHONPATH`. The full run remains recorded as failed.

```sh
PYTHONPATH="$PWD" pytest -q tests/test_workflow_evaluated_item_io.py::test_nested_public_orchestrator_clears_parent_coordinate_in_own_serial_launch 'tests/test_workflow_evaluated_interactive_turn.py::test_agy_hold_by_a_read_write_client_until_it_detaches[read_write]'
```

The revised guide ran through all seven events. Its separate coverage check also rejected a completed controller with seven incomplete decisions against an empty Git repository. This exposed control is recorded in the [discovery plan](2026-12-11-consistency-discovery-plan.md).
