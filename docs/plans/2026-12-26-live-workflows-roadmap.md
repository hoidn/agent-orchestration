# ORC roadmap for live workflows

**All five plans verified locally.** The [project roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
tracks the wider program. This page records scope, order and acceptance.
Use the [capability matrix](../capability_status_matrix.md) for support
by provider and the [drafting guide](../lisp_workflow_drafting_guide.md)
for runnable workflows.

The [architecture overview](../superpowers/specs/2026-12-26-live-workflows-design.md#what-changes-in-orc)
assigns the changes to compiler, evaluator, adapters and clients. Each
of the five plans records its own tests and limitations.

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
| L1 | **1** · [Scoped questions and steering](../design/live_workflow_interaction.md) · [plan](2026-12-26-live-interaction-plan.md) | Start with two workers and one responder on stand-ins | Both requests coexist. A nested pass and a human takeover settle once. A delayed steer cannot hit a retry. The writer recovers without resending. | Verified locally |
| L2 | **2, 3** · [Join and navigate](../design/live_workflow_sessions.md) · [plan](2026-12-26-live-sessions-plan.md) | Read-only projection independent. Live controls require L1. | Kill the attaching terminal, rejoin, steer the selected call, open an earlier exchange after a later turn. Show unavailable native actions honestly. | Verified locally with adapter limits |
| L3 | **5, 8** · [Waiting and periodic intervention](../design/live_workflow_timing.md) · [plan](2026-12-26-live-timing-plan.md) | L1 writer and checked branch ownership | In `(when-ready condition body)`, two negative checks leave all body operands unstarted. A positive check admits the body once. Idle ticks, retries, late reviews and restarts preserve exact scope and cap. | Verified locally with adapter limits |
| L4 | **4** · [Edit future work](../design/live_workflow_editing.md) · [plan](2026-12-26-live-editing-plan.md) | L1 writer and L2 selection plus terminal client | Change an imported literal during a blocked call. Show complete prefix reuse, refuse an earlier invalidation and recover on either side of publication. | Verified locally |
| L5 | **6** · [Plain text results](../design/live_workflow_results.md) · [plan](2026-12-26-live-results-plan.md) | Transport and recovery proofs independent. Public cut requires migration and release evidence. | Implicit text and explicit checked strings stay distinct through one wrapper. Retired runs remain readable and cannot be rewritten. | Verified locally with adapter limits |

**Execution.** The [combined CLI check](2026-12-26-live-results-plan.md#combined-cli-scenario)
covers all five plans with stand-ins. The [installed checks](2026-12-26-live-provider-compatibility.md)
qualify individual capabilities. The [verified distributions](2026-12-26-live-results-plan.md#verified-241-build)
are for target 2.41. Publication remains separate.
To use the terminal, [join the lead or select another occurrence](../workflow_monitoring.md#launch-and-rejoin-a-workflow).
ORC shows recorded exchanges. Native in-place viewing, exclusive input
and steering a running turn with a skill remain unqualified. A completed
value stays fixed. Consult the [adapter matrix](../capability_status_matrix.md)
before relying on a provider-specific action such as a fork.

**Shared state.** Editing depends on the navigator. Its [compiler work](../design/live_workflow_editing.md#from-a-source-token-to-its-uses)
connects a source selection to every lowered use. Timing and editing
share a checkpoint rule. The writer must let a group finish while an
edit waits on that group. The combined check exercises this handoff.

**Adapter capabilities.** A provider can expose a structured question
without supporting native viewing or exclusive input. Check answer
receipts, steering, cloning, predicate execution and final text
independently for each adapter. The [ordinary call](2026-12-26-live-provider-compatibility.md#ordinary-terminal-extraction)
and [native turn](2026-12-26-live-provider-compatibility.md#codex-start-events-after-integration-review)
checks cover specific Codex paths. The [integration checks](2026-12-26-live-results-plan.md#corrections-from-roadmap-review)
cover interrupted responses, input identity and terminal output with stand-ins.

Timed actions can use a checked prompt and plain text.
[Starting a skill in a separate checker](../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument)
uses the [headless command syntax](../design/workflow_lisp_frontend_specification.md#native-provider-commands)
with a separate argument. The skill receipt is independent of output
instructions. Steering an existing turn with a skill would require
exact native acknowledgement.

## Contract decisions

| Boundary | Owner and rule |
| --- | --- |
| Program order | [L1](../design/live_workflow_interaction.md#checked-representation) owns the checked scope, version 2 group, one writer and per-attempt rights. No repeated label, current tab or most recent activity selects a target. |
| Live input and inspection | [L2](../design/live_workflow_sessions.md#select-an-occurrence-first) resolves occurrences for all clients. Only the L1 writer accepts an action. CLI input is local. The dashboard can show how to join. |
| Time and readiness | [L3](../design/live_workflow_timing.md#lowering-and-proof) owns the deadline service. Only `when-ready`'s explicit body is delayed. Its value is the result. A periodic visit targets one bound source. Preserve version 1 observation. |
| Change control | [L4](../design/live_workflow_editing.md#one-publication-point) owns the editable source snapshot. Only explicit application can replace future work. Require a fresh rerun if prior effects would be lost. |
| Results | [L5](../design/live_workflow_results.md#one-public-cut) owns declaration origin, final text and compatibility. An explicit contract remains checked, including a checked string. |

[Targets and identity](../../specs/versioning.md#targets-and-identity)
govern both source admission and recovery. L1–L4 extended target 2.40.
Its [local recovery build](2026-12-26-live-editing-plan.md#local-recovery-build)
and the [earlier release exceptions](../../specs/versioning.md#compatibility-table)
matter for saved runs. L5 changed what an omitted result declaration
means in an ordinary call. The [migration](../lisp_workflow_drafting_guide.md#migrating-from-an-older-target)
requires one target, 2.41, across the entire source graph. The successor
can inspect a 2.40 run. Use a compatible build to continue it.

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

The [combined test](../../tests/test_live_workflow_cli.py) uses L1's worker
and independent responder stand-ins, L2's pseudoterminal and L3's
controlled clock. It exercises ordinary text steering.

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
to pass. L4 exercised the checked publisher. L5 repeated the scenario
with one intentionally untyped result. The [comparison](2026-12-26-live-results-plan.md#combined-cli-scenario)
records both traces, versions and exclusions.

If attribution, input ownership, delivery or recovery remains uncertain,
withhold the affected capability and preserve the evidence. Escalate to
the owner only for a real change of semantics, such as replacing a
completed value in place or authorizing an agent to approve permissions.
