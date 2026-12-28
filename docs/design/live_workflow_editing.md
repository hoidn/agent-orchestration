# Editing an expression during a run

**Editing architecture · L4.** The [parent design](../superpowers/specs/2026-12-26-live-workflows-design.md#editing-a-running-program)
keeps completed results fixed. The [editing plan](../plans/2026-12-26-live-editing-plan.md)
covers delivery under the [roadmap](../plans/2026-12-26-live-workflows-roadmap.md).
The [operator guide](../workflow_monitoring.md#edit-a-future-expression)
describes pinning source, checking affected uses and applying a change in a running workflow.
An ordinary run uses [edit and resume](../runtime_execution_lifecycle.md#edit-the-workflow-and-continue).
Both paths preserve the history of completed work.

## What the operator sees

While `draft` runs, select the literal in the next call from
[the navigator](live_workflow_sessions.md) and enter `edit`.
The editor contains the source token including its quotes and escapes.
Selecting the enclosing call instead opens the whole expression.

```lisp
(let* ((draft (author (write-change))))
  (reviewer (review-change :text draft :focus "Check the examples.")))
```

Changing the focus to `"Check the rollback example."` prepares a candidate
while the author keeps working. Enter `propose` to hold the next step.
The final preview shows the diff, binding, other uses of the same
definition, calls kept or affected, new effects, permissions, known costs
and the next dispatch. Read-only evaluation can identify the next effect
through a deterministic scope transition without extending the reuse proof.
The preview shows pending transitions alongside known dispatches from
other branches. When evaluation can finish without another effect, it
reports no further dispatch. Only the operator can confirm that preview
within 60 seconds. Use `cancel` to keep the current program. A steer remains
the way to change an open turn. A timer or lead cannot edit the program.

## Source and revision identity

Use the real [reader](../../orchestrator/workflow_lisp/reader.py) and
[source-site inspection](workflow_lisp_source_site_inspection.md). Build an
authored expression index alongside the executable site manifest. Cover
literal strings, including inline prompt templates, atoms in expression
positions and compound expressions. Exclude binders, import declarations,
target headers, comments, external template files, generated Python and
ambiguous expansion origins. For a macro, allow an unambiguous authored
argument or call. Never splice the expanded tree.

Pin the original source graph from the build's `SourceReadTrace` for a
new editable run, including ordered logical locators and digests of exact
bytes. Limit editable files to authorized workspace Lisp source. Pin
stdlib and immutable imports as read-only. Bind the build recipe, resolved
import graph and configuration digests. Trace typed-import producers
transitively as read-only inputs, refusing editable launch if a source
cannot be pinned. Keep credentials, external files and mutable workspace
data outside the source bundle. Avoid copying source
for every legacy run. Opt in via `run --editable`, independent of `--join`.
A later `join RUN` may edit such a run. Without the snapshot, offer
inspection and the existing offline path.

Address an authored expression by source revision, file digest, owner,
form path and half-open raw byte range. The reader counts Unicode code
points after newline normalization. Map those positions through the same
UTF-8 and CRLF/CR decoding pass, including both bytes of a normalized
CRLF. Recheck the selected slice before replacement. Preserve every
unselected byte and all logical paths. A semantic program digest elides
source positions. A result identity or line number alone cannot authorize
an edit. Selecting the fourth call of a helper edits the definition for
every use. If the first use would change, reject in-place application.

## From a source token to its uses

The compiler must retain two different facts. The reader knows which
bytes a person wrote. The middle end knows where that expression was
expanded, inlined, specialized or eliminated. The editor needs both.

| Stage | Evidence carried forward |
| --- | --- |
| Reader and frontend | Identify the authored expression before expansion by file, owner, syntax path and byte range. Bind names using the checked lexical environment. Keep the original span of an inline prompt even when it becomes a template. |
| Expansion and specialization | Link each derived occurrence to the authored argument, call or definition that produced it. Keep the expansion path and specialized owner distinct. One written argument can be duplicated. A generated temporary has no editable spelling. |
| [Workflow Core Calculus](workflow_lisp_core_calculus_middle_end.md#pipeline-provenance-and-private-contexts) (WCC) and normalization | Reuse [node metadata](../../orchestrator/workflow_lisp/wcc/model.py), including form path, span, binding identity and expansion stack. Preserve origins through generated lets and references in [A-normal form](../../orchestrator/workflow_lisp/wcc/anf.py). Add nonsemantic provenance only at a transform that loses a required distinction. |
| Closed program and run | Use [prepared owners and executable sites](../../orchestrator/workflow_lisp/source_sites.py) to enumerate zero or more static uses. Link each site to its actual activations by revision and occurrence. A pure or eliminated expression may have no effect site. |

For example, the [inlining fixture](../../tests/fixtures/workflow_lisp/source_sites/inlined_procedure.orc)
contains a literal in `bump`. [Helper inlining](../../orchestrator/workflow_lisp/functions.py)
currently gives clones the invocation's span and form path. The
[direct-call catalog](../../orchestrator/workflow_lisp/compiler.py)
covers workflows and procedures. For a pure `defun`, retain the original
occurrence **before cloning**, alongside its expansion frame. Editing
that literal must select the definition. Using the displayed position
would edit the caller. Offer inspection only if the origin is lost. Likewise,
one authored call can produce several [specialized owners](../../tests/test_workflow_lisp_source_sites_probe.py).
Show all of them under the one source selection. Keep distinct the cases
of one source with many uses and one generated node with ambiguous
sources. Only the former permits an edit.

Persist this index privately with its source revision and program digest.
It supports navigation without recompilation. Derive it again from the
pinned build for application. Exclude this data from semantic digests,
effect keys and the structural search manifest. Keep the original and
candidate indexes separate. Compare checked bindings and uses on both
sides so that a changed reference or new specialization is visible.
The full rebuild and prefix replay decide reuse. No substitution into a
live WCC node, mutation of the executing program or incremental compiler
is required.

## Private editing and checking

1. Give the authenticated operator a private regular file with just the
   selection. Run the operator's `$VISUAL`, then `$EDITOR` if unset, then
   `vi`. Split configured arguments once and use an argv launch, without
   a shell. Reject replacements whose encoded command would exceed the
   writer's 64 KiB frame limit. Keep the temporary file outside provider
   worktrees and run publication paths. Restore the terminal on exit. Reject a nonzero
   exit, symlink substitution, oversized or invalid text. Ordinary
   atomic saves by vi or nvim are permitted. Remove the temporary copy.
2. Require exactly one expression, consume only the expression span from
   the editor buffer and splice it into the original bytes. This tolerates
   an editor's final newline. Reparse the containing file to prove siblings
   were preserved. Reject a change that absorbs a neighboring token.
   A change from ordinary text to checked `String` or back changes the
   program digest. Show the affected calls before confirmation. A completed
   call cannot be reused across modes, even with the same prompt and value.
   No change, or a source-only change with identical checked program
   digest, produces no rebase. Offer the operator a diff to save separately.
3. Compile the whole graph using the ordinary frontend with a scoped source
   reader over pinned bytes and a single replacement. Preserve logical
   paths and resolver choices, including when the checkout entry or an
   import has moved. Request admission, import lookup and byte reads use
   the same pinned source map. Preserve entry, target, representation, interpreter
   pins, external manifests, frozen bindings, inputs and execution policy.
   Revalidate non-source dependencies normally. Refuse a new import, a
   changed configuration or expansion of the run's authority. A candidate
   can change future expressions within that ceiling. Keep a failed
   compilation local to the editor. No provider launches during preview.

## A safe boundary under the existing writer

Use the [same trust boundary](live_workflow_interaction.md#message-boundaries)
for editing and confirmation. A same-user socket alone cannot distinguish
a human from an unrestricted local worker. Disable application when
required separation cannot be enforced.

A preliminary diff makes no promise about the next effect. Request a hold
through the [interaction writer](live_workflow_interaction.md) **before**
preparing the final preview. The writer acknowledges the request and
reports blockers. Never acquire a competing run lock. Finish the active
serial attempt or the whole admitted group, including questions, retries
and monitor cleanup. Do not freeze a sibling required to finish the group.
Admit no next enclosing effect once the boundary is reached. A waiting
condition may therefore delay an edit. The operator can cancel the request
while waiting.

Require a nonterminal root with no outstanding attempts, unsettled
coordinators, deferred deliveries, active timers or host requests.
An enclosing lead may be idle. Freeze its input, preserve its predecessor
and verify the candidate recreates the same live binding and route at the
boundary. Refuse if equivalence cannot be proved. A terminal result
winning the race closes the proposal. A single pending proposal owns the
hold. Cancel, disconnect, error or expiry releases it. Bound confirmation
to 60 seconds from final preview. The executor keeps servicing control
requests. A lost writer never leaves a durable hold.

Use [`compute_plan`](../../orchestrator/workflow/evaluated/rebase.py) with
the candidate's provider I/O. Require `record == "rebased"`, `cut is None`,
empty cancelled, retired and unproven sets and full strict replay of the
committed prefix. Retain C8, C10 and agent protection checks. Report the
first conflict and affected occurrences. Offer an explicit fresh rerun
separately. A branch retaining sessions needs independent checkpoints.
There is no implicit rollback of files or remote effects.

Bind confirmation to the C10 token **and** writer generation, run, base
and candidate source revisions, selected range, current program, full
journal prefix digest and length, policy and recipe. Recompute under the
same writer and reject stale acceptance. A prior draft, a changed import
or another client's nonce cannot authorize a replacement.

## One publication point

Bind each source bundle to the digest of the program compiled from it.
This lets a reader verify each pair in the journal without compiling
untrusted history or opening the checkout. For an older initial bundle
without that field, only the exact pair named by the header is valid.
An edit can return to that pair.

Publish the immutable bundle and program through the retained run
directory. Verify existing artifacts on reuse. Sync their directory
entries before appending one synchronized `rebased` record. On this
path the record names the new source revision and its parent. An orphan
left by a failed publication cannot select a program.

Resolve historical turns against their original revision at the journal
offset. A switch revokes outstanding live selections. Reconstruct the
idle lead under the new revision with its proven predecessor, without
reopening a finished call. Replay checks the exact parallel group
activation even when groups share the same label. Require a fresh
selection for new input.

Before the complete record, recovery uses the previous revision and
ignores orphan artifacts. After it, the named bundle and program are
required. On uncertain sync or view failure stop dispatch and report the
existing change-in-force state. Reload authority, discard stale frames and
re-enter via checked prefix replay. Resume of an editable run reconstructs
its pinned sources even if the checkout differs. Keep the original
checkout-based rebuild and explicit edit semantics for ordinary runs.
Refuse offline `--accept-changes` against editable source to prevent a
second source lineage. A separate export can save a patch without writing
the checkout.

## Required evidence

Extend the [crash-window suite](../../tests/test_workflow_evaluated_edit_resume_kills.py)
at source publication, record append, sync and view publication. Test
multibyte imports, duplicate literals, ambiguous expansions, shared loop
bodies, new scope names, concurrent progress and writer loss. Demonstrate
editing a future literal during a real blocked stand-in call, accepting
once, reopening the run without the editor and counting launches.
Adoption requires CLI, state, I/O, security and observability contracts,
plus proof that existing runs keep their bytes and recovery behavior.
