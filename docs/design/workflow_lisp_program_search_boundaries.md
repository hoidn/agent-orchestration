# Workflow Lisp Program-Search Boundary Invariants

- **Status:** adopted position statement (2026-07-24, owner-directed
  extraction)
- **Kind:** permanent architectural boundaries for any future program-search,
  self-modification, or evolution feature over Workflow Lisp
- **Provenance:** extracted from the parked
  `docs/plans/2026-07-22-workflow-lisp-evolution-follow-on-roadmap.md`
  ("Program-Wide Architectural Boundaries") on the recommendation of the
  architectural critique at
  `artifacts/review/roadmap-follow-on/architectural-critique.md`. The parked
  roadmap's tranche ledger, gate lattice, and decision-record machinery are
  deliberately not extracted.
- **Authority:** these invariants constrain any future design in this space;
  this document schedules no work and activates no program.
- **Amendments:** listed in the [change note](#change-note). The amendment
  of 2026-12-09 to invariant 1 was made by the coordinating session under
  the owner's delegation, not by the owner, and is the owner's to reverse.

## Why this document exists

If this system ever searches over, mutates, or machine-generates its own
workflows, the search machinery will be the most dangerous consumer the
compiler and runtime have. These invariants were designed carefully once;
they should not be re-derived per proposal. Any future search/evolution
design must either satisfy them or amend this document first, explicitly.

## 1. Immutable generation boundaries

- A running bundle is never modified. Mutation produces a *proposed next*
  bundle or runtime binding snapshot.
- Every code candidate passes through the ordinary full compiler pipeline —
  the same elaboration, typecheck, effect, and validation path as authored
  code. No reduced "candidate mode" certification exists.
- Candidate execution starts in one of three ways, each recorded by that
  experiment's lineage record:
  1. as a new registered run: a root run launched by an external controller
     through public `run`, recorded with its run id and state root;
  2. as a child where an admitted child route exists;
  3. as the continuation of a copy: a copy of a registered run's workspace
     and run root as they stood at one point between effects, where the
     run's journal had no attempt pending, continued by public `resume`.
     The point is one the run recorded itself (a snapshot of the workspace
     taken before an attempt was reserved, with the journal's byte length
     and digest at that moment) or the state of a run that is stopped or
     completed. The copy's journal ends at that byte. A copy is made only
     while no writer holds the source run, and from a snapshot only while
     the source's journal still starts with the digested bytes.
- A continuation of a copy is bound by this invariant as a new run is:
  - It executes the program that the ordinary compiler builds from source
    in `resume`'s fresh build, and no other. The copy carries committed
    results forward as data, each reused only where the reuse rule of
    [evaluated execution](workflow_lisp_evaluated_execution.md) (C10) admits
    it under that program; the source run's stored program is the record
    those results are checked against and nothing more. Every setting of a
    call comes from the continuing program.
  - Its own writes land in the copy: the runtime's, and those of its steps
    through every path the source run gave its steps or recorded (the
    workspace's path, a path held in a committed value or in a file of the
    workspace). The source run's workspace and run root are written through
    none of these. Beyond that, what a step can reach is the workspace
    boundary of invariant 6: hygiene, not isolation, and reported as such.
  - A copy keeps the source's run id, so the run id does not identify it.
    Its lineage record is kept outside the copy's workspace and holds: what
    identifies the copy (an id, or the one directory that holds the copy
    and the record); the source run (its run id and where its workspace and
    run root lay) and, for a copy of a copy, the copy it was made from; the
    journal byte length at which the copy's journal ends and the digest of
    the journal bytes before it; and the continuing program's digest with
    what distinguishes it from the source's program.
- No `eval`, hot swap, dynamic linking, or checkpoint import ever turns
  candidate data, a recorded result or a stored artifact into executing
  code.
- An execution is `whole` when it ran from its first step under one
  program. It is `inherited` when its journal holds a result committed by
  another execution or under another program: every continuation of a copy
  is, whatever program continues it, and so is a run continued in place
  under an accepted edit. An evaluation row carries its tag from how the
  execution was started, never inferred from its result.
- No selecting read-out counts an `inherited` execution. A frontier
  computation, a finalist selection, a promotion, and any line that reports
  a candidate program as selected, confirmed or better is computed from
  `whole` executions alone. It refuses a row that has no tag or no lineage
  record, and where it leaves `inherited` rows out it says so. `inherited`
  executions are search evidence under invariant 4: they may decide which
  candidate program is run whole next, and a candidate program with no
  `whole` execution has no result.
- Executions that share a prefix digest count as one observation of that
  prefix. A statement of how often a candidate succeeds needs several
  independent prefixes and says how many it has.
- The runtime has no path that is specific to a candidate. What it offers a
  search is public and the same for every run: a limit or a hook of one
  invocation (the spend cap, workspace snapshots), and commands that make a
  copy, continue it, and refuse to continue it anywhere but where it was
  made to run. It may know that a directory is a copy of a run. It knows
  nothing of candidates, populations, scores or selection (invariant 3).
- Promotion proposes a reviewable patch. Evaluation never edits canonical
  source as a side effect.

## 2. Provider output is untrusted data

A rewrite proposal — any code, prompt, or configuration a provider produces —
is data describing an intended change. It is never executable authority, an
executable closure, or a trusted fragment. It becomes behavior only by
passing through invariant 1 in full.

## 3. Neutral substrate versus feature

Any shared substrate (variant registries, trial execution, evidence capture)
may know about: concrete operation contracts, subject manifests, rewrite
proposals and certification policy, immutable variants, registered execution
instances, and exact trial identity/budget/evidence.

It must never know about: genomes, populations, generations, crossover,
mutation probabilities, fragment archives, fitness, winners, elites, or
selection semantics. Optimizer concepts live entirely in the replaceable
feature layer, which reaches the substrate only through its public contracts.

## 4. Whole-program evidence is deployment authority

Deployment-frontier membership, finalist selection and promotion require
evidence about complete, compiled and executed candidates. Contextual
fragment observations and explicit search-value estimates may guide
experiment-side proposal targeting, parent sampling and exploratory
retention, including retention of dominated candidates. They cannot alone
establish whole-program quality, validate a replacement, or authorize
promotion. Their provenance, context, uncertainty and noncausal limitations
remain explicit.

## 5. Evidence separation

Every optimization benchmark separates: adaptive search data; validation data
used to choose among already-produced candidates; and a sealed promotion
holdout opened only after candidate generation, analysis, and selection
freeze. The holdout never feeds mutation, selection, evaluator tuning, or
benchmark choice.

## 6. Honest security boundary

A candidate workspace is an output boundary, not an OS sandbox.
Provider-in-the-loop candidate evaluation is permitted under a disclosed
workspace boundary: ordinary configured agent sessions in separate clones
behind the comparison harness's shims and bubblewrap sandbox (private
`/tmp`, `/dev/shm` and process list, empty `/var/tmp`) with its stated
non-isolation (home, network, other sessions' transcripts), its
contamination scan and adjudication ([harness design](orc_effectiveness_comparison_harness.md)),
and finite envelopes, with evaluator truth outside every tree an agent can
reach. This is hygiene, not isolation, and is reported as such; effect-free
deterministic harnesses remain preferred where they suffice.

## 7. Typed-operation parity without kind erasure

A common metadata view over operations (identity, input/output types, effect
summary, provenance) is legitimate tooling. It never makes operation kinds
interchangeable: procedures remain statically lowered reuse units, workflows
remain durable public run/resume boundaries, provider calls remain effectful
invocations with fixed bindings. Matching types alone never proves semantic
substitutability; there is no universal runtime `Callable`, no runtime
closure, and no effect-erasing adapter. This restates the reuse contract's
one-typed-model rule from the search side.

## 8. Prompt identity is role-separated

Prompt-related identity is never one ambient hash. The durable role split:

- a prompt enters a subject's identity domain only when the compiler proves
  it is an actual resolved free binding of that subject;
- a prompt program's identity covers its *used* dependencies, not unused
  imports;
- fixed captures and dependency contracts belong to a protected composition
  environment;
- per-attempt rendered bytes, dependency snapshots, and transport belong to
  the attempt's governed composition snapshot, with a complete call ledger
  distinguishing not-reached, preparation failure, dispatch, and missing
  evidence.

This role split has diagnostic value independent of any search program: it
is the identity discipline that makes provider hangs, context drift, and
prompt-provenance questions answerable in the existing system.

<a id="proposed-amendment-2026-10-17"></a>

## Change note

Amended 2026-10-18 under the owner's directive to execute the structural
search roadmap; rationale in the
[structural search driver design](orc_structural_search_driver.md).

<a id="proposed-amendment-2026-10-19"></a>

Amended 2026-10-19: invariant 4 replaced under the owner's cumulative
workflow evolution extension; rationale in the
[cumulative campaigns design](orc_structural_search_cumulative_campaigns.md).

<a id="amendment-2026-12-09"></a>

Amended 2026-12-09: the third item of invariant 1 rewritten, by the
coordinating session under the owner's standing delegation of decisions and
development rule 1 of [`AGENTS.md`](../../AGENTS.md) (proceed on the most
reasonable reading and record it). It is the owner's to reverse. The
amendment admits a third way to start a candidate execution, the
continuation of a copy, and adds what binds one: what it executes and what
the copy carries forward, where its writes land, its lineage record, the
`whole` and `inherited` tags, the rule for selecting read-outs, and
prefix-sharing executions. "The runtime is not changed" became "the runtime
has no path that is specific to a candidate". Every other item of invariant
1 and invariants 2 to 8 are unchanged. The item read:

> - Candidate execution starts as a new registered run: a root run launched
>   by an external controller through public `run`, recorded with its run id
>   and state root by that experiment's lineage record, or a child where an
>   admitted child route exists. The runtime is not changed. No `eval`, hot
>   swap, dynamic linking, or checkpoint import ever turns candidate data
>   into executing code.

The first feature built under it is [run fork and tune](run_fork_and_tune.md),
whose [conformance table](run_fork_and_tune.md#15-conformance-with-the-program-search-boundaries)
checks it clause by clause. The text started from the draft in the
[search checkpoint design](orc_search_checkpoint_controller.md#10-contracts-to-amend-when-part-1-is-built),
which lists what was changed and what was not adopted.
