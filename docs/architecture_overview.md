# Architecture Overview

Status: informative conceptual front door
Normative authority: `specs/`
Fuller model: [Orchestration Start Here](orchestration_start_here.md)

`agent-orchestration` is a deterministic workflow runtime with Workflow Lisp
and typed Python authoring for agent-driven work. It treats workflows as typed
contracts over state, artifacts, provider calls, command calls, and control flow.

## One-Screen Model

```text
Workflow Lisp source (.orc) <- typed Python source generation
        |
        v
typed frontend / checked closed-program validation
        |
        v
checked program, typed contracts, effect sites and source provenance
        |
        v
evaluated runtime and effect memo
        |
        v
run header, checked artifact, memo, attempt evidence and derived views
```

## What Is Authoritative?

Normative runtime behavior lives in `specs/`, especially:

- [DSL](../specs/dsl.md)
- [Step IO](../specs/io.md)
- [Providers](../specs/providers.md)
- [State](../specs/state.md)
- [Dependencies](../specs/dependencies.md)

Within an evaluated run, the immutable header and checked program, validated
input/result values and append-only memo own execution, reuse and terminal
status. Effect sites and activation paths identify effects; source spans explain
them. Historical state/snapshot formats retain only their explicit read contract.

[Named branches](lisp_workflow_drafting_guide.md#174-named-branches)
can run in separate workspaces. The evaluator joins their values in a
pure expression. An [attempt selection](../specs/observability.md#evaluated-occurrence-history)
identifies one execution, including its retry number. A selection lets
a reader inspect that history. The [run writer](design/live_workflow_interaction.md#one-writer-and-a-responsive-lead)
checks the caller's authority and the exact open turn before forwarding
input on supported adapters. See the [capability matrix](capability_status_matrix.md)
for the available controls.

The [deadline service](design/live_workflow_timing.md) lets an expression
wait for evidence without holding a provider slot. A periodic review
uses the named branch's lifetime and addresses a specific attempt.
On an editable run the compiler records [which calls use a source
expression](design/live_workflow_editing.md#from-a-source-token-to-its-uses).
The writer lets admitted work finish before checking whether the whole
committed history can be reused. On confirmation, it publishes the
source and checked program and records the switch in the run journal.
[Recovery](runtime_execution_lifecycle.md#resume) follows that history.
The workspace copy stays unchanged.

The compiler preserves [how a prompt declares its result](design/live_workflow_results.md).
Two calls can both return a `String` through the same procedure. With no
declaration a supported adapter supplies the exact final reply. With
`-> String` the writer validates a checked string. The delivery choice
is part of the recorded inputs used to decide whether a result can be reused.

## What Is A View?

Reports, markdown summaries, stdout, prompt audits, pointer files, and
dashboards are views unless a specific contract makes one of them the artifact
value. `expanded.debug.yaml` is an intentionally historical filename for a
JSON-rendered debug projection; it is also a view and is never parsed as authored
source. A useful view may explain a decision, but workflow control should come
from validated state and contracts.

## Why Files?

The runtime intentionally exposes durable filesystem artifacts:

- runs can be resumed or inspected after process death;
- checked bundles have stable evidence paths and text results live in the journal.
- workflow steps can consume validated artifacts instead of transient process
  memory;
- downstream tools can inspect the same state the runtime uses.

Files are storage and evidence. They should not become unvalidated hidden state
or ad hoc pointers that replace structured workflow values.

## Why Types?

Typed outputs, variants, and contracts prevent common workflow mistakes:

- a review decision is distinct from a report;
- a tagged outcome must prove its variant before variant-specific values are
  consumed;
- command and provider outputs are validated before canonical state is exposed;
- migration results can be compared against preserved historical baselines
  mechanically.

## Why Workflow Lisp?

Workflow Lisp (`.orc`) is an authoring frontend for reusable typed composition.
It provides typed modules, procedures, bounded control and visible effects.
Shared typed elaboration, specialization and scope/proof analysis construct a
checked closed program, which the evaluated runtime executes against its memo.
Resume re-evaluates from the entry and reuses validated committed effects.

Public compilation and execution use one evaluated target, 2.41. It includes
named parallel groups, bounded parallel maps, bounded Agent Sessions, command-only
confined run references and inferred procedure effects with
optional restrictions and compiler-owned lowering.
Every source and import must declare 2.41. Runs from 2.35 through
2.40 remain readable. To continue one, use its [compatible build](../README.md#versions-and-compatibility).
Public confined providers remain gated. The
[evaluated design](design/workflow_lisp_evaluated_execution.md) owns that model;
the [flat-route retrospective](reports/2026-10-13-flat-route-retirement-retrospective.md)
records the retired predecessor. The [capability matrix](capability_status_matrix.md)
owns current availability, copy-safety and remaining gates for each surface.

The [Python frontend](design/python_workflow_frontend.md) generates inspectable
ordinary `.orc` for a subset of the language, using the same compiler and runtime.
Its imports and tracing execute trusted Python; the build worker is not a
sandbox. Retained snapshots let ordinary resume work without importing Python.
It also includes [typed durable host input](design/workflow_lisp_durable_host_input.md)
through Lisp `request-input` and Python `ask`; external settlement records the
reply and ordinary resume continues the run. Python defaults to target 2.41.
If neither frontend supports the required form, record a capability gap rather
than creating a lower-level or YAML workaround. Historical YAML/YML sources
remain translation and evidence inputs, not executable workflows.

## Next Reading

- [Documentation Hub](index.md): choose the right spec, guide, or design doc.
- [Capability Status Matrix](capability_status_matrix.md): check whether a
  surface is implemented, partial, library-provided, designed, future, or legacy.
- [Workflow Drafting Guide](workflow_drafting_guide.md): translate or audit
  historical YAML workflows.
- [Workflow Lisp Drafting Guide](lisp_workflow_drafting_guide.md): author `.orc`
  workflows.
- [Typed Python Workflows](python_workflow_drafting_guide.md): generate `.orc`
  and run a provider-free serial example.
- [Design Documentation Index](design/README.md): route to architecture and
  migration designs.
- [Documentation Conventions](documentation_conventions.md): keep future docs
  explicit about status, authority, examples, and trust boundaries.
