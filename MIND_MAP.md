# How an ORC workflow runs

Use this map to follow a workflow from source to a running agent and back to
a saved result. Start at the [documentation hub](docs/index.md) for task-specific
guidance. The [specifications](specs/index.md) define runtime behavior, and the
[capability matrix](docs/capability_status_matrix.md) records support and limits.

## Follow one document through review

In [panel_review.orc](workflows/examples/panel_review.orc), a writer returns a
document path. Three reviewers read the same draft in separate workspaces.
The workflow binds each reviewer once with [`std/ask`](docs/lisp_library_reference.md#roles-with-stdask).
Each returns a typed verdict with an acceptance flag and findings.

```text
                  ┌─ Claude ─┐
Task → Draft ──┬──┼─ Codex  ─┼──→ All accept? ── Yes → Return the document
               ↑  └─ Gemini ─┘         │
               │                       No
               └── Revise the draft ←──┘
```

The loop allows four review rounds. If the fourth review calls for changes,
the writer revises once more and the workflow returns that unreviewed draft
with `converged = false`. A caller can distinguish that outcome
from a failed provider call, which may require [resuming the run](docs/runtime_execution_lifecycle.md#resume).

## Trace the implementation

| Stage | What happens | Where to look |
| --- | --- | --- |
| Author | Write [Workflow Lisp](docs/lisp_workflow_drafting_guide.md) directly or generate the same `.orc` source from [typed Python](docs/python_workflow_drafting_guide.md). | [Workflow catalog](workflows/README.md) · [Library reference](docs/lisp_library_reference.md) |
| Compile | The compiler checks how values flow between steps, including the verdict fields the loop reads. It produces a checked program. | [Frontend code map](orchestrator/workflow_lisp/README.md) · [Program checks](orchestrator/contracts/closed_program/) |
| Execute | The evaluator follows the program and dispatches provider calls and commands. Each result must satisfy its declared type before downstream steps can use it. | [Evaluator](orchestrator/workflow/evaluated/machine.py) · [Runtime](orchestrator/workflow/evaluated/runtime.py) · [Providers](specs/providers.md) |
| Resume | The runtime checks which committed results it can reuse and identifies the work still due. | [Replay](orchestrator/workflow/evaluated/replay.py) · [Persistence contract](specs/state.md) |
| Inspect | The CLI and dashboard show progress, attempt evidence and costs. | [Monitoring guide](docs/workflow_monitoring.md) · [Dashboard](orchestrator/dashboard/) |

Inside [a run directory](docs/runtime_execution_lifecycle.md#run-artifacts),
`run.json` identifies the run, `closed_program.json` holds the checked program
and `memo.jsonl` records what happened. To diagnose a failed review, inspect
its attempt under `effects/`. The dashboard, report and `state.json` are derived
views. Editing them cannot change which reviews the runtime reuses.

## Choose how agents work together

| Need | Pattern | Example or guide |
| --- | --- | --- |
| Pass work to the next agent | Bind each result and pass selected fields to the next prompt. | [Draft, review, revise and execute](workflows/examples/plan_review_execute.orc) |
| Collect independent judgments | Run a bounded parallel map and combine the verdicts. | [Review panel](workflows/examples/panel_review.orc) · [Parallel execution](orchestrator/workflow/evaluated/parallel.py) |
| Decide when to intervene | A continuing reviewer follows work in progress. The interval sets when to reconsider. The reviewer decides whether a consistency pass is warranted. | [One writer](experiments/consistency_decisions/observer/live.orc) · [Several calls](experiments/consistency_decisions/observer/live-sequence.orc) · [Observer limits](experiments/consistency_decisions/README.md#observe-a-live-writer) |
| Reuse research | Pass a typed brief or fork a supported existing provider session. A shared premise can bias every reviewer. | [Session options](docs/lisp_workflow_drafting_guide.md#provider-calls-from-an-existing-session) · [Shared research proposal](docs/design/shared_research_context.md) |
| Join a workflow | Open the lead, select a worker, inspect a completed turn or preview the next call. | [Navigator](docs/workflow_monitoring.md#launch-and-rejoin-a-workflow) · [Edit an expression](docs/workflow_monitoring.md#edit-a-future-expression) |
| Wait for evidence or review on a schedule | Guard the expression that depends on a decision. Bind recurring reviews to one named branch. | [Readiness](docs/lisp_workflow_drafting_guide.md#177-wait-for-evidence-before-starting-work) · [Periodic review](docs/lisp_workflow_drafting_guide.md#178-review-a-named-branch-at-intervals) |
| Join a task yourself | Use an interactive task turn with a supported provider, including Pi. | [Live calls](docs/workflow_monitoring.md#type-into-a-live-call) · [Pi sessions](specs/providers.md#pi-transport-and-sessions) |

## Explore further

- **Try recovery** with the [first pipeline tutorial](docs/tutorial_first_pipeline.md). It uses shell commands and makes no model calls.
- **Change behavior** using the [design index](docs/design/README.md), [CLI contract](specs/cli.md) and [test guide](tests/README.md).
- **Assess a workflow** against the [roadmap](docs/plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md). Which recurring human decision can it take over, and what does that save after review and exceptions?
- **Interpret older runs** with the [historical YAML map](docs/reports/documentation-history/yaml-era-mind-map.md).
