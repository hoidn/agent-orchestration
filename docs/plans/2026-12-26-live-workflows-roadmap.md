# ORC roadmap for live workflows

**Selected for implementation · 26 December 2026.** This roadmap owns
the order and acceptance checks for the five live workflow plans. The
[project roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
tracks the wider program. Selection alone changes no public contract.
Check [capability status](../capability_status_matrix.md) before using a feature.
The [architecture overview](../superpowers/specs/2026-12-26-live-workflows-design.md#what-changes-in-orc)
assigns the changes to compiler, evaluator, adapters and clients. Each
of the five plans owns its tasks and eventual evidence. For runnable
workflows use the [current drafting guide](../lisp_workflow_drafting_guide.md).

## What success looks like

Start a workflow and land in the lead's conversation. While two workers
run, one asks a question. The lead answers or passes it outward. From the
same terminal, inspect the other worker and steer that exact turn. Detach
and rejoin without interrupting either. A periodic review can address
one branch by name. Publication waits for evidence that the guide is
ready. During drafting, change the next review prompt in an editor.
Reopen the finished draft after the agent has moved on. The original
exchange and workflow value still agree with the history.

Measure the mechanics with recorded events. A retry receives zero
instructions meant for its predecessor. No dependent call starts early.
No accepted edit repeats a committed call. A detached run completes
without an extra model turn. On a full replay, the adapter launch count
is zero. A change in model quality is a separate research question.

## Order and dependencies

| ID | Case and outcome | Entry condition | Evidence to leave the stage | Status |
| --- | --- | --- | --- | --- |
| L1 | **1** · [Scoped questions and steering](../design/live_workflow_interaction.md) · [plan](2026-12-26-live-interaction-plan.md) | Start with two workers and one responder on stand-ins | Both requests coexist. A nested pass and a human takeover settle once. A delayed steer cannot hit a retry. The writer recovers without resending. | In progress |
| L2 | **2, 3** · [Join and navigate](../design/live_workflow_sessions.md) · [plan](2026-12-26-live-sessions-plan.md) | Read-only projection independent. Live controls require L1. | Kill the attaching terminal, rejoin, steer the selected call, open an earlier exchange after a later turn. Show unavailable native actions honestly. | In progress |
| L3 | **5, 8** · [Waiting and periodic intervention](../design/live_workflow_timing.md) · [plan](2026-12-26-live-timing-plan.md) | L1 writer and checked branch ownership | In `(when-ready condition body)`, two negative checks leave all body operands unstarted. A positive check admits the body once. Idle ticks, retries, late reviews and restarts preserve exact scope and cap. | In progress |
| L4 | **4** · [Edit future work](../design/live_workflow_editing.md) · [plan](2026-12-26-live-editing-plan.md) | L1 writer and L2 selection plus terminal client | Change an imported literal during a blocked call. Show complete prefix reuse, refuse an earlier invalidation and recover on either side of publication. | Pending |
| L5 | **6** · [Plain text results](../design/live_workflow_results.md) · [plan](2026-12-26-live-results-plan.md) | Transport and recovery proofs independent. Public cut requires migration and release evidence. | Implicit text and explicit checked strings stay distinct through one wrapper. Retired runs remain readable and cannot be rewritten. | In progress |

**Where to start.** Write the [L1 Task 7 public scenario](2026-12-26-live-interaction-plan.md#task-7-prove-headless-operation-through-the-public-cli) first. Use a
scripted worker, a responder on a different adapter and a second worker
with the same request ID in a different turn. Try a structured question,
a permission request with identical looking options and a steer after
turn replacement. Establish the event boundaries before generalizing
the language. Keep the scenario red during local development. Integrate
only passing batches with unsupported public paths closed.

**Parallel work.** L2 Task 1 can reconstruct existing history and L5
Tasks 1–2 can probe terminal delivery alongside L1. After L1, prioritize
L2's CLI and L3's `when-ready`. L4 needs L2 Tasks 1–4, independently of native
fork support. Its [compiler work](../design/live_workflow_editing.md#from-a-source-token-to-its-uses)
connects a source selection to every lowered use before the editor can
safely offer replacement. L3 and L4 share a checkpoint rule. Never pause
the work required to settle the group being drained. Verify that interaction
again when both are present. Serialize changes to common compiler, memo
and replay code and recheck the combined build.

**Optional adapter capabilities.** Separate support for ordinary question
provenance, reply receipt, exact-turn steering, native viewing, exclusive
input, historical cloning, restricted predicate execution and exact final
text. Start with Codex for the structured interaction proof and one
independent stand-in for the lead. No production adapter inherits another
adapter's result. A safe transcript view remains useful if native attachment
is unavailable. Keep the specific native goal open until demonstrated.
Before L5 changes the default, require installed evidence for both an
ordinary provider call and a native agent turn returning text.

L3 Tasks 1–4 work with checked prompts and plain actions. Task 5 reuses
the [headless command syntax](../design/workflow_lisp_frontend_specification.md#native-provider-commands)
with a separate argument. Verify live dispatch independently. Starting a
skill in a distinct agent also needs L5 Tasks 1–2 for a receipt independent
of output instructions. Steering an existing turn needs exact native
acknowledgement. Neither requires the L5 public target change.

## Contract decisions

| Boundary | Owner and rule |
| --- | --- |
| Program order | [L1](../design/live_workflow_interaction.md#checked-representation) owns the checked scope, version 2 group, one writer and per-attempt rights. No repeated label, current tab or most recent activity selects a target. |
| Live input and inspection | [L2](../design/live_workflow_sessions.md#select-an-occurrence-first) resolves occurrences for all clients. Only the L1 writer accepts an action. CLI input is local. The dashboard can show how to join. |
| Time and readiness | [L3](../design/live_workflow_timing.md#lowering-and-proof) owns the deadline service. Only `when-ready`'s explicit body is delayed. Its value is the result. A periodic visit targets one bound source. Preserve version 1 observation. |
| Change control | [L4](../design/live_workflow_editing.md#one-publication-point) owns the editable source snapshot. Only explicit application can replace future work. Require a fresh rerun if prior effects would be lost. |
| Results | [L5](../design/live_workflow_results.md#one-public-cut) owns declaration origin, final text and compatibility. An explicit contract remains checked, including a checked string. |

Apply [targets and identity](../../specs/versioning.md#targets-and-identity).
Propose L1–L4 as additive extensions at the active target, currently 2.40,
only if every previously accepted program keeps its meaning and identity.
Preserve lexical precedence and artifact decoding. Guard changes to identity
with prior-build recovery fixtures or the documented package transition.
A source-meaning change must wait for a coordinated cut. L5 changes
meaning by design, so integrate that default last in a single target
migration. Do not keep two executable dialects. A private test fixture
is no public compatibility commitment.

## Verification

Each plan uses [repository development rules](../../AGENTS.md) and
[testing guidance](../../tests/README.md). Use subagent-driven execution
when selected. Register the failing behavioral test, collect new or
renamed tests, demonstrate the failure, implement, rerun and inspect the
scoped diff before each commit. Commands assume Bash at the repository
root. Never use live credentials in tests. Run provider stand-ins on a
closed PATH. Use tmux for long commands.

- Run each plan's narrow tests and a public CLI integration case. Retain
  a command or shim smoke such as
  `pytest -q tests/test_workflow_evaluated_invalidate_smoke.py`.
- For each merge batch run `pytest -q -n 16 --dist=worksteal --sample 10`.
  For compiler work compare generated programs against main and obtain
  independent review. Compare acceptance, diagnostics, sites, digests,
  evaluation order and results. Explain intended differences at L5.
- At a phase gate, before a release or tag and once per completed line,
  run `pytest -q -n 16 --dist=worksteal`. Reuse valid evidence for the
  same revision. Verify applicable [release checks](../release_runbook.md).
- Record revision, commands, counts, exclusions, adapter versions and
  remaining risks under the owning plan. Keep stand-in behavior,
  installed-provider proof and release qualification separate. Any live
  exercise belongs to a [separate compatibility ledger](2026-12-26-live-provider-compatibility.md)
  under the repository's spend rules. These tasks use stand-ins.

## Combined acceptance

Whichever lands last of L3 Task 4 and L4 Task 6 owns the first combined
test. Create `tests/test_live_workflow_cli.py` using L1's worker and
independent responder stand-ins, L2's pseudoterminal and L3's fake clock.
Use ordinary text steering so the test does not depend on slash commands.

1. Launch with `--join --editable`, distinct branch workspaces and four
   provider slots for two workers, the lead and a simultaneous review.
   Hold one question open and answer the other. Retry the exposed call
   while a review of the original turn is still pending.
2. Disconnect during the retry. Reconnect, inspect the earlier turn and
   propose an edit to the next call outside the group. Settle the open
   question, release the wait and let the group finish.
3. Confirm only the future edit. Kill the writer after publication,
   resume, then replay. Require zero instructions to the retry, one
   rebase, one execution of the edited call and zero new launches during
   replay. Verify usage includes service turns.

Collect with `pytest --collect-only -q tests/test_live_workflow_cli.py`.
Require `pytest -q tests/test_live_workflow_cli.py::test_live_workflow_lifecycle`
to pass. Repeat at L5 with migrated explicit prompts and one intentionally
untyped result. Keep the trace, version and exclusions with the closing plan.

If attribution, input ownership, delivery or recovery remains uncertain,
withhold the affected capability and preserve the evidence. Escalate to
the owner only for a real change of semantics, such as replacing a
completed value in place or authorizing an agent to approve permissions.
