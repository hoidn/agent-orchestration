# Binding Identity: Module And Macro Expansion — Design

Design (role: design; artifact: design document), 2026-12-08, against `main` `d19f6f759`. Written on Opus at
the coordinator's decision: the design role runs on Fable, whose weekly limit is reached.

**Status: Designed.** Nothing here is built. The note settles how `BindingIdentity`
(`orchestrator/workflow_lisp/typecheck_proofs.py`) tells apart binders of two modules and of two macro
expansions, what that does to program digests under
[versioning rules 2 and 3](../../specs/versioning.md#targets-and-identity), and what replaces the parked
arm-binder branch `worktree-agent-a8211ca414f08ecec`. Behaviour stays owned by
[specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references) and by the
[backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md)'s Defect Table and ledger; until the tasks
below merge, `main` behaves as they record. Nothing here is copy-safe source. Every number comes from the probes
in [What was run](#what-was-run).

## Decision in brief

1. **`BindingIdentity` gets one field, `origin`**: the source file of the node a binder is allocated from, and
   the call position of each macro expansion on that node's `expansion_stack`. Each allocation site computes it
   from the node whose `form_path` it already passes; a `let-proc` local's `param` binder takes it from the
   local's body, the node its `root` twin is made from. Like `owner`, it is never printed, serialized or walked
   into a name.
2. **Compared, it corrects every collision; no lookup is edited.** Every identity-keyed table compares it
   through `__eq__` and `__hash__`. An identity never reaches closed-program text, so a build changes only where
   `main` compared as equal two identities that differ in `origin` (a *collision use*) and acted on it. Those
   programs read another module's or another expansion's binder on `main`: silent wrong values, and the same
   read hidden by an `if` condition. Correcting them moves their digests (rule 3, the owner's decision); no
   digest-neutral identity exists for them. Every other program keeps its closed program and digest.
3. **Uncompared, it is digest-neutral** (byte-identical to `main` on every program measured), and enough to
   make the parked branch sound: the branch's mechanism (`MatchArm.scope_identity`,
   `CommandScopeContext.scope_rows`, `_arm_binding_identity`) compares `origin` explicitly in its two lookups in
   place of its two span checks. F1' is gone, F5's 144 programs run, F6 and its unmasked spellings run, and no
   gate moves against `main`. Giving the rebuilt arm its identity back (the branch's first attempt) stays unsound
   even with `origin`.
4. **Order.** Rule 2 first: `origin` uncompared (Task 1), then the crash fix (Task 2). Rule 3 when the owner
   decides: `origin` compared (Task 3).
5. **Copies stay out of scope.** A procedure body copied twice keeps its binders' identity objects, and `origin`
   is equal in both copies, so copies still collide (F6's class, `local-if-match-procedure-copied-twice`).

## What was run

Trees, each an export of a revision with the change applied by script (diffs kept, trees removed):

| Tree | What it is |
| --- | --- |
| `main` | `d19f6f759` (its code equals `f54b82766`) |
| `proto` | `main` with `origin` compared (Task 3's end state without Task 2) |
| `mainlog` | `proto` with `origin` uncompared (Task 1) and a probe `__eq__` that logs each collision use (`RVLOG`) |
| `proto2` | `proto` with `conditionals.py` keeping each rebuilt arm's `binding_identity` (the branch's first attempt); `a1` the same on `main` |
| `pk` | the parked branch `57fba9189` |
| `pko` | `pk` with `origin` compared and its two span checks deleted |
| `pkb` | `pko` with `origin` uncompared and compared explicitly in `_capture_row` and `_arm_binding_identity` (Tasks 1 and 2) |

Families, each program built in process and run with `orchestrator run` against the value and command log its
generator computes (`rv_runner.py`, compared by `rv_cmp.py`):

| Family | Programs | Source |
| --- | --- | --- |
| g1 | 3,815 | the reviewer's `gen.py`, seed 20261208 (one module) |
| g2 | 3,456 | the reviewer's `gen2.py` (two modules) |
| g3 | 1,716 | the reviewer's `gen3.py` (macros X and S, copies C, nested arms N) |
| span, p3 | 10, 6 | the reviewer's `span_probe.py`, `probe3.py` |
| kinds | 104 | `gen_kinds.py`: the two-module shape for each binder kind, a macro variant, an other-name control |
| twin | 9 | `gen_twin.py`: a local whose parameter name and body come from a macro's caller, with A12's and A13's bodies |
| findings | 4 | `gen_findings.py`: the minimal programs of F1, F5, F6 and row `let-proc-arm-binder-beside-command` |

The new generators, the comparison scripts and the tree diffs are in
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/bid/`,
beside the reviewer's. `scripts/invariants` ran on the trees (`inv.sh`'s two scripts, on an export in place of a
revision). The backlog module ran on each tree.

**`main` → `proto`** ("masked": right value on both, digest moved; the last column counts programs with a
collision use logged on `main` that did not move):

| Family | wrong → right | masked | any other change | logged, not moved |
| --- | --- | --- | --- | --- |
| g1 | 0 | 0 | 0 | 8 |
| g2 | 132 | 12 | 0 | 720 |
| g3 | 80 | 0 | 0 | 476 |
| span | 2 | 0 | 0 | 8 |
| p3 | 0 | 0 | 0 | 5 |
| kinds | 17 | 0 | 0 | 14 |
| twin | 0 | 0 | 0 | — |

`mainlog` (Task 1) equals `main` in outcome, value, log and digest on every program of every family. Every
program that moved on `proto` has a collision use logged on `main`. The backlog module: 453 passed on `main` and
`mainlog`; on `proto` 452, and `same-name-module-kept-callee-reads-own-parameter` (`c13`) now gives its wanted
`[12]`. `scripts/invariants` on `main`, `mainlog`, `proto` and `pkb`: `compile.json` `45ffb78e…`,
`digests.json` `91b92f17…`. The compile corpus has collision uses in one file only,
`tests/fixtures/workflow_lisp/current_examples/kiss_backlog_item.orc` (four, in `functions.rewrite`: arm and
`let*` binders of one procedure in two expansions of the stdlib macros `with-phase` and `review-revise-loop`);
nothing moves.

## Identity

### The field

```python
# typecheck_proofs.py (as measured; Task 1 adds compare=False and hash=False, Task 3 removes them)
origin: tuple = field(default=(), repr=False,
                      metadata={"json_omit_always": True, "semantic_identity_omit": True})

def binder_origin(node) -> tuple:
    """Where a binder is written: its node's source file and each macro expansion's call position."""
    span = getattr(node, "span", None)
    return (span.start.path if span is not None else None,
            tuple((frame.call_span.start.path, frame.call_span.start.offset)
                  for frame in node.expansion_stack if isinstance(frame, ExpansionFrame)))
```

Why these parts, each seen on `main`:

- `path` names the top-level form only: every binder in `(defproc p …)` has `path == ('workflow-lisp',
  'defproc', 'p')` (an instrumented build of the Defect Table row `arm-binder-identity-two-modules`). Binders of
  one name and shadow depth in same-named procedures of two modules differ in nothing else. The node's source
  file stands for its module (one module is one file), so no module name is threaded through typecheck.
- Macro-renamed binders are `%macro__<macro>__<expansion id>__<name>` (`syntax.introduced_identifier`), and
  expansion ids are numbered per module (`macros.expand_module_forms` makes one `_ExpansionAllocator`), so the
  first expansion in each of two modules gets one name; template text keeps the template's spans
  (`syntax.clone_template_syntax`). The `ExpansionFrame` call positions separate them.
- Procedure and helper frames are left out. `functions._clone_function_expr` gives every node of a copied body
  the call's span, form path and a `ProcedureExpansionFrame`, but the arm, `let*`, loop and map sites keep an
  identity the node carries (`x.binding_identity or _allocate_binding_identity(…)`), so a kept identity never
  gets a new origin; one made fresh on a copy gets the caller's file, as its `path` is already the caller's.

### Where it is made

`_allocate_binding_identity(binding_env, *, form_path, kind, name, node)` takes `node` as a required keyword:

| Binder | Site | `node` |
| --- | --- | --- |
| parameter, workflow input (`root`) | `typecheck_dispatch.typecheck_expression` (built directly, with `owner`) | `expr` |
| `let*` | `typecheck_dispatch._typecheck`, `LetStarExpr` branch | `binding_expr` |
| `match` arm | `typecheck_proofs.typecheck_match_expr` | `arm` |
| loop state, both forms | `typecheck_loop_recur.typecheck_loop_recur_expr` | `expr` |
| `list/map`, `list/map-effect` item | `typecheck_structural_values.typecheck_structural_value_expr` (two) | `expr` |
| `let-proc` local's parameter | `procedure_typecheck._typecheck_let_proc_expr_impl`, `_prepare_local_hook_call` | the binding's `local_body` |

The last row is the one site whose node is not the one whose `form_path` it passes. `functions._binder_key`
turns a local's `param` binder into its `root` twin by `replace(identity, kind="root", ordinal=0)`, which keeps
`origin`, and the twin is made by `typecheck_expression` from the local's body. With the binding form as the node,
a local made by a macro of another module from the caller's parameter name and body
(`(defmacro mk (p body v) (let-proc ((g ((p Int)) -> Int body)) (g v)))`, with A12's or A13's body) was refused
`proc_ref_binding_parameter_unsupported` where `main` gives 7 (twin: 2 of 9); with `local_body` all 9 give 7 at
`main`'s digests.

### Where it travels, and which lookups compare it

Compared (Task 3), `origin` takes part in every lookup below through the dataclass equality and hash, and none
is edited. Uncompared (Tasks 1 and 2), only Task 2's two lookups read it.

| Pass | Identities kept or rebuilt | Lookups by identity |
| --- | --- | --- |
| Typecheck | made at the sites above; kept when the node carries one | `ProofScope.facts` |
| Copying bodies into callers (`functions.normalize_resolved_inline_procedure_calls`) | kept: `_clone_function_expr` and `dataclasses.replace` copy the identity objects | `visible_bindings`, `frame_binders`, `visible_literal_values` in `rewrite`; `_reads_its_binder`; `_static_capture_row`; `_same_binder`; `renamed_binders` by `_binder_key` |
| `conditionals.py` | `_normalize_match_value` and `_normalize_loop_body_match` rebuild each arm with no identity; a `let*` keeps its tuples (`_LET_PARALLEL_FIELDS`) | none |
| WCC (`wcc/elaborate.py`) | copied from typed nodes onto `WccNodeMetadata` and WCC binders | `_capture_read` (the parameter binder) |
| Closed build | carried on WCC nodes | `CommandScopeContext.bind` (retained rows), `binding_demand_key`; `Definition.resolved_binding_name` (`binding_aliases`, `capture_binding_identities`), `Builder._freeze_bound_capture`, `_freeze_parameter_captures`, `_retained_capture_operand`, `_local_capture_origin`, the capture scan; `closed/names.py` never sees an identity |

Untouched: `typecheck_agents` and `compiler_session` key by `id(identity)`. The collision uses logged on `main` in
the families were in `functions._same_binder` and `rewrite`, `Builder._freeze_bound_capture` and `_body_impl`,
`CommandScopeContext.bind` and `wcc._capture_read`, for `arm`, `let`, `loop` and `root` binders.

No lookup must keep the old equality. Two consumers must not *show* `origin`, because it holds absolute paths:
`source_sites._identity` (it uses `asdict`) drops it, so the inspection manifest does not change, and semantic
walks (`procedure_typecheck._semantic_identity`, `procedure_refs._stable_content`) skip it through its metadata.
`owner` stays: two sibling locals of one procedure whose parameters share a name have `param` binders, and
`root` twins, equal in every field including `origin` (an instrumented build of
`(let-proc ((g ((x Int)) …) (h ((x Int)) …)) …)`), and `_binder_key` tells them apart by `owner`.

## Digests

**An identity never reaches closed-program text.** Every identity field on expression and WCC nodes is
`repr=False`, `json_omit_always` and `semantic_identity_omit` (`expressions.py`, `wcc/model.py`); specialization
names hash `procedure_refs._source_identity` strings, not identities (`proc_ref_specialization_name`); frozen
binders get counter names (`\0lexical-capture:N`, `Builder._freeze_bound_capture`). Measured: every family
program that did not move kept `main`'s digest although `proto` built it in another temporary directory, so the
absolute paths in `origin` reached no digest.

**Uncompared, nothing moves** (Task 1): equality and hash are `main`'s; `mainlog` matched `main` everywhere.

**Compared, only collision uses can move a build** (Task 3). A compared field can only make equal identities
unequal, so an outcome changes only where two identities with equal `path`, `kind`, `name` and `ordinal` and
different `origin` were compared on `main`. A dictionary or set lookup on `main` reaches `__eq__` for exactly
such a pair (their hashes are equal), so `mainlog` logs every one. Table order may change with the new hash, but
identity hashes already hold per-process salted strings: on `main` that order varies from run to run while
digests do not, so no output depends on it. A program without a collision use keeps its closed program and
digest.

**The programs that move** (rule 3). On `main` a capture (a `let-proc` local's, or a parameter's) is read from a
binder of the same name, kind and shadow depth that belongs to a procedure of the same name in another module,
or to another expansion of the same macro in another module. Measured, `main` → `proto`:

- **Silent wrong values, now right**: the Defect Table row `arm-binder-identity-two-modules` (90 where 57 is
  right) and g2's 132 (the F2 set); each binder kind that reaches it
  ([Other binders and other collisions](#other-binders-and-other-collisions)); g3's 80 (`X/expr` 32, `X/arg` 32,
  `X/defp` 16, each with one procedure name in both modules) and span's 2 (97 where 64 is right); `c13`
  (`[20]` where `[12]` is right).
- **Masked**: g2's 12 `ifcond/ifbranch/…/True/True/…`: `m`'s `match` in an `if` condition reads `lib`'s binder
  on `main`, and both values take the same branch (value 1 on both trees, digest moved). Their closed program on
  `main` reads the wrong binder, so no identity keeps their digest and corrects the read.
- **Nothing else** in any family: no crash, refusal, refusal code, crash site or command log changes, and no
  program right on `main` changes its value.

Size: of the 9,120 generated programs, 231 wrong values and 12 masked ones move, all of them with one procedure
name, or one macro, in two modules; of the backlog module's rows, `c13`; of the tracked corpus, none.

Collision uses that move nothing exist (last column above; the corpus's four). Sibling binders of one procedure
in two expansions of one macro, as in the corpus file, compare unequal once `origin` is compared; none of the
measured programs moved for that, and the gate below would catch one that does.

## The parked branch

Its four attempts, measured again:

- **Attempt 1, the rebuilt arm keeps its identity** (`a1` on `main`, `proto2` with `origin`). On g2, `a1` turns
  120 programs right on `main` wrong and 48 crashes wrong (F1). `proto2` is right everywhere `main` is, but against
  `proto` it moves the digests of 864 programs right on both: the closed program gains a `let` in the arm (in
  span's `samename/x`, `let %6 = a`) because the arm's identity, now present, equals the capture read in its
  body and `Builder._freeze_bound_capture` freezes an alias nothing reads. Not rule 2, with or without `origin`.
- **Attempts 3 and 4, `scope_rows` and `_arm_binding_identity`**, find the binder by identity; their span checks
  (`_span_contains` in `CommandScopeContext._capture_row`, and "every read written inside the arm" in
  `_arm_binding_identity`) stood in for a module key. With `origin` compared and both checks deleted (`pko`),
  or uncompared and compared explicitly in those two places (`pkb`), against `main`:

  | Tree | span | findings | g2 | g3 |
  | --- | --- | --- | --- | --- |
  | `pk` | 2 crash → right; 4 right → 97 (F1') | beside-command 17; F1 90; F5 crash; F6 crash at `Definition.resolved_binding_name` | 288 crash → right; 144 still crash (F5) | 210 crash → right; 64 right → wrong, 16 digests moved (F1'); 4 crash-site changes (F6) |
  | `pko` | 2 crash → right; `proto`'s 2 | beside-command 17; F1 57; F5 1; F6 1 | 432 crash → right; `proto`'s 144 | 458 crash → right; `proto`'s 80 |
  | `pkb` | 2 crash → right | beside-command 17; F1 90 (as `main`); F5 1; F6 1 | 432 crash → right | 458 crash → right |

  Against its base (`proto` for `pko`, `main` for `pkb`) each gate is 0 in every family; kinds and twin do not
  change, p3 gains one crash → right, and on g1 (run on `pkb` only) 680 crashes become right. The backlog module passes on `pkb` (471: the branch's rows, its `KNOWN`
  rows still as recorded) and on `pko` with two `KNOWN` rows now right (`-two-modules-tail`, `c13`). F6's program
  ends in an `if` that masks the arm's value; its unmasked spellings, g3's
  `C/before|after/plain|two/own-arm[-passed]`, crash on `main` and give 47 or 64, right, on `pko` and `pkb`.
- **The clearing of `scope_rows` at a composition frame** stays as the branch has it (its review's F4: removing
  it turns two known rows right and no program wrong); lifting it is a later change with its own differential.

So Task 2 is the branch's code commit `acbfd70a6` with its two span checks replaced by `origin` comparisons.

## Other binders and other collisions

Each kind in the two-module shape (kinds): `m::p` binds `a` to 7 and passes a local reading `a` to `L.p`, which
binds `a` of the same kind to 40 and calls the local there; right is 57 (64 in the macro shape, where both `p`s
expand one macro of `lib` that holds the binder and the local). With `lib`'s procedure named `q` every row is
right on `main`.

| Binder | `lib`'s binder | `main` | `origin` compared |
| --- | --- | --- | --- |
| `let*` | beside a command | 90 | 57 |
| `let*` | tail, `(+ 0 …)` | `proc_ref_binding_parameter_unsupported` | same |
| `match` arm | tail, `(+ 0 …)` | 90 | 57 |
| `match` arm | beside a command (rebuilt without identity) | 57 | 57 |
| loop state, `((a k))` form | tail, `(+ 0 …)`, beside a command | 90 | 57 |
| loop state, `(fn (a) …)` form | tail, `(+ 0 …)`, beside a command | 90 | 57 |
| `list/map` item | tail | `list_map_body_effect_forbidden` | same |
| `list/map-effect` item | tail | `proc_ref_unknown` | same |
| `let-proc` parameter | any | `procedure_call_unknown` | same |
| parameter | tail, `(+ 0 …)` | 57 | 57 |
| parameter | beside a command | 90 | 57 |
| `let*`, loop, `fn`, in a macro of `lib` | any | 97 | 64 |

With a `bind-proc` bound value in place of the capture (`(L.p (bind-proc (proc-ref add) :n a) 40)`) every kind
gives 90 on both trees, also with other names: a read by name, the open `bound-argument-consumer-parameter`
class, not an identity.

Collisions this design leaves:

- **Copies of one procedure** keep their binders' identity objects, equal in both copies: F6, g3's
  `C/tail/loop/own-arm[-passed]` (44 where 47 is right on both trees), `local-if-match-procedure-copied-twice`
  (1717 where 1725 is right, unchanged on `proto`). A per-copy key means rewriting, in `_clone_function_expr`,
  every identity bound in the copy and every reference to it (`capture_origin`, `binding_capture_sources`,
  `source_binding_identity`, `binding_identities`, arm and loop identities): a design of its own.
- **Specialization keys of `bind-proc` bound values** (`procedure_refs._source_identity`) are positions without
  expansions, the same flaw in another key (row `bind-proc-macro-computed-names`, 2002 where 11002 is right).
  `binder_origin`'s expansion part fits there; it moves specialization names, a rule-3 change of its own.
- **Nested arms and nested macro arguments in one module** (g3's `N` 12 and `S/nested-arg` 12, wrong on both
  trees, no collision use logged): reads by name through a normalized arm, the known
  `let-proc-arm-binder-operand-hidden-at-call` class.

## Plan

Each task is one batch on its own branch, with the backlog module's rules (a fixed row leaves `KNOWN`, new rows
state wanted outcomes, digest pins in `MAIN_DIGESTS`), one mutation per new rule, `inv.sh` on base and tip, and
an independent review. Each differential runs g1 (a new seed), g2, g3, span, p3, kinds, twin, findings, the
13,200 earlier programs and the parked branch's placement family (`scratchpad/csc3/`), against the task's base,
with the ledger's gates: right-on-base-different, digest moved, refused-to-crash, builds-but-fails-at-run,
refused-to-wrong, crash-to-wrong, log differs, refusal-code changes, crash-site changes.

**Task 1 — `origin` recorded, not compared. Rule 2.**

- Files: `typecheck_proofs.py` (the field with `compare=False, hash=False`, `binder_origin`, `node=` on
  `_allocate_binding_identity`), `typecheck_dispatch.py` (root binders, `let*`), `typecheck_loop_recur.py`,
  `typecheck_structural_values.py`, `procedure_typecheck.py` (`local_body`), `source_sites.py` (`_identity`).
- Tests: no row changes value. Pins in `MAIN_DIGESTS`: twin's `A13/param-body-from-caller/lib` (7), span's
  `samename/x` (57) and the masked g2 program `ifcond/ifbranch/plain/call/True/True/m` (1), each multi-file (the
  branch's `_build` takes a dict of files). A test that a two-module program's arm binders have equal identities
  and different `origin`, and that a local's `param` binder and its `root` twin have one `origin`.
- Evidence: every family equal to `main` in outcome, value, log and digest; `inv.sh` identical.

**Task 2 — a local capturing an arm binder of a normalized `match`. Rule 2.**

- Files, from `acbfd70a6`: `expressions.py` (`MatchArm.scope_identity`), `conditionals.py` (the two arm
  rebuilds), `closed/command_templates.py` (`scope_rows`, `_capture_row` comparing `origin` in place of
  `_span_contains`, `arm`, the clearing), `wcc/elaborate.py` (`_arm_binding_identity`: the identity given back
  where a read equals it and has its `origin`).
- Rows: the branch's fixed rows (`let-proc-arm-binder-beside-command` 17, `-if-condition` 1, `-after-command`,
  `-beside-command-in-procedure`, `-loop-operand`, `-beside-command-hidden-at-call`, `-two-modules-beside-command`),
  its pins (`-passed-beside-command`, `-two-modules`, `-two-modules-if-condition`), its known rows; new rows for
  F5 (1), F6 (1), F6 unmasked (g3's `C/before/plain/own-arm`, 47) and F1' (span's
  `exprmacro/lib/m-tail/lib-cmd`, 64, pinned to `main`'s digest).
- Mutations: both `origin` comparisons dropped is the branch's attempt 3 (`8a6fb8ab1`), whose review found 180
  programs right on `main` changed and 48 crashes wrong; the F1' row and the `-two-modules` pins must fail. The
  identity given back with no read is attempt 1, which moved `-passed-beside-command`'s pin.
- Evidence: the differential against Task 1's tip, every gate 0 (measured on `pkb` against `main`); `inv.sh`
  identical.

**Task 3 — `origin` compared. Rule 3: the owner's version decision.**

- Files: `typecheck_proofs.py` (drop `compare=False, hash=False`); Task 2's two explicit comparisons deleted
  (now implied).
- Rows: `c13` leaves `KNOWN` (`[12]`, `o`); new `arm-binder-identity-two-modules` (57), `-let`, `-loop`, `-fn`,
  `-parameter-beside-command` (57 each), `-macro` (span's `exprmacro/lib/m-tail/lib-tail`, 64), `-macro-let`
  (64); other-name controls pinned to `main`'s digests; the Task 1 pins move to the masked row's new digest and
  stay for the other two. A test that builds the two-module row in two directories and gets one digest.
- Mutations: `origin` uncompared (the new rows fail); `origin` without its expansion part (`-macro`, `-macro-let`
  fail); the local's parameter from its binding form (the twin pin refused).
- Evidence: the differential against Task 2's tip and the collision log of its base (the `mainlog` patch, kept
  in the task's scratch): every program that moved has a logged collision use, each is wrong → right or masked
  and is listed by id in the ledger, and every other gate is 0. `inv.sh` identical. The owner's workflows (the 11
  `ptycho-2026` ones the literal-binder merge compiled) compile unchanged, or each change is a logged collision.
  A versioning entry naming the class and a compatibility-table row.

If the owner rules for Task 3 before Task 2 starts, Task 3 goes second and Task 2 drops its explicit comparisons
(`pko`).

**Records** go with each task: the Defect Table rows (`arm-binder-identity-two-modules`, `c13`, the arm-binder
row's open clauses), §7.8's open lines, the versioning change list, the ledger.

## What this makes harder

- Every new allocation site must pass the binder's node (`node` is required, so a missing one fails at the call
  with `TypeError`). A site whose node is not where the binder is written, as a local's parameter is not, must
  take the node its twin is made from, or a lookup between them misses.
- A pass that rebuilds an identity field by field instead of with `dataclasses.replace` drops `origin` to `()`,
  and its identities stop matching the originals (after Task 3).
- `origin` holds absolute paths. Any use of an identity outside one build (a cache key, a manifest, an
  incremental-compile table) must strip or relativize it.
- Until Task 3, a new lookup that must not confuse modules has to compare `origin` by hand, as Task 2's two do.
- Copies stay equal. Separating them later rewrites identities per copy and moves digests again, for the
  programs it corrects (rule 3).
- `scope_rows` is a second place where a capture finds its binder; a change to the retained rows must keep both
  in step.

## Open questions for the coordinator

1. **Rule 3.** Task 3 moves the digests of the collision programs (wrong values and masked ones). Does the owner
   take it (package `0.5.0`, `v0.4.0` the last release that resumes them, batched with other rule-3 rows such as
   `bind-proc-macro-computed-names`), or leave it open after Tasks 1 and 2?
2. **The masked programs** are counted with the rule-3 class (right value, wrong binder read). Confirm that
   reading of rule 2's "gives the right value".
3. **Copies** (F6's class, `local-if-match-procedure-copied-twice`): a design of its own, or left open?
