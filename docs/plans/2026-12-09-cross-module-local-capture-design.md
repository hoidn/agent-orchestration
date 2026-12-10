# Cross-Module Local Capture — Design

Design (role: design; artifact: design document and measured prototypes), 2026-12-09, reassessed after three rejected
revisions, then one gate round on the candidate built on the corrected root cause. Written on Opus at xhigh at the
coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12. `L3r`, the
recommended form, is measured against `main` `7ede27b26`; the earlier forms against `5e942c1e2`.
`orchestrator/workflow_lisp/` and the backlog module are unchanged from `5e942c1e2` to the base this branch is
rebased onto, and 240 earlier `main` runs rerun on `7ede27b26` give the same digest, value and log.

**Status: folded into the `0.5.0` batch, waiting on the owner's decision.** `L3r` passes every gate on every set
([Measurements](#measurements)), the backlog module and the composition with Task 3 in both orders, identity Task 1
and `pat2` ([Composition](#composition)). Designed, not built: nothing is committed to `orchestrator/`; the measured
diff is in [The measured tree](#the-measured-tree). It is the fix of the Defect Table rows
`cross-module-local-capture-…` and `local-if-match-procedure-copied-twice` of the
[backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md), of the matching open lines of
[specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references), and the precondition
of the parked Task 1 of the [cross-module local identity design](2026-12-09-cross-module-local-identity-design.md)
(Task 1's code: branch `worktree-agent-a4f74b150b2fb4123`, tip `a2fe716b1`). Behaviour stays owned by §7.8 and by the
backlog plan's Defect Table and ledger; `main` behaves as they record until the batch lands. Every number comes from
the runs in [What was run](#what-was-run).

## Decision in brief

1. **Root cause: two defects, the second hidden behind the first.** D1: a copy of an earlier module's procedure
   keeps the capture rows its own module's normalization left, naming the procedure's parameter binders, which the
   copy binds under fresh names; the closed build crashes at `CommandScopeContext.bind`, or reads a same-named
   parameter of the caller (finding 9). D2: copies of one procedure body bind one binder identity, and in a workflow
   whose value-position branch follows the later copy the closed build reads the later copy's binder for the earlier
   copy's capture: `main` gives wrong values today (13013 where 13050 is right; the backlog row
   `local-if-match-procedure-copied-twice`, 1717 where 1725 is right). `main`'s D1 crash is an outcome of the whole
   program, so a program holding D2's wrong value and a D1 crash anywhere crashes on `main` and turns wrong under any
   fix of D1 alone. `B1`, `BB` and `BD` each guarded copies by a rule meant to keep the crash where D2 might show; each
   was bypassed by a shape the rule did not see (a branch, a kept copy, a pure intermediate module).
2. **Hypotheses.** H1 (copy-time repair is the wrong layer; give rows their creation frame) is refuted: the wrong
   value of round 3's finding 1 is D2's, not a frame's. H2 (drop finding 9's rows only in a body lowered on its own)
   is refuted as a prototype: six `x1` programs and 9 others of this reassessment's sets go crash → wrong. H3
   (binding-identity Task 3 first) is refuted: Task 3 compares `origin`, which two copies of one body share; D2 stays.
3. **The fix: four parts, each where its defect is made.** F drops a copy's row whose value is a parameter the copy
   renamed (the one-module criterion); S gives each row-named `let*` binder that a body binds more than once an
   identity of its own after normalization, so the closed build reads each copy's own binder; T matches a kept
   owner's parameter by declaration (D1's second path); R keeps the run-reference walk from resolving a binder S made
   distinct whose type holds no run reference, the walk that resolves a `select` arm's capture outside the arm
   (`closed/build.py:Definition.resolved_binding_name`). R applies to S's binders only: widened to every name (`LS`)
   it removes `main`'s own crash at that site where the crash hides a wrong value (the cscb `beside-arg` pair, 176
   where 118 is right); without R (`L3`) S's distinct binders reach that crash in one-module programs right on `main`
   (4 csc3 programs of the 118,216; 6 of `x6.py`'s).
4. **Recommendation: `L3r` (F, S, T and the narrowed R), the measured tree of
   [The measured tree](#the-measured-tree).** It passes every gate on every set: on the 118,216, 962 programs change
   (874 crash → right, 26 wrong → right, 62 digests moved with the value unchanged), and on the first review's 4,814,
   f5b, f5c, f5s, the computed variants, `adv*`, this reassessment's 122 programs and the mutation set no program goes
   crash → wrong, right → anything else, refused → crash, or builds and fails at run
   ([Measurements](#measurements)). The backlog module: 507 pass, and its 4 failures are `KNOWN` rows now right, to be
   removed. The crashes it leaves
   become known rows: the type spelling of a nominal value captured through a non-parameter binder, the name capture
   of a `bind-proc` argument, and a single copy under the caller's own `if` ([Task plan](#task-plan)). Each of F, S,
   T and R has a mutation that fails a row. `L3r` is in the `0.5.0` batch as a rule-3 change, waiting on the owner's
   decision.
5. **Composition and merge order** (on 4,941 programs). Identity Task 1 (`a2fe716b1`) and `pat2` (`bdf6bffa5`) are
   independent of `L3r`, program for program, in either order. Binding-identity Task 3 alone crashes f5s's 72 right
   programs and finding 9's 227 wrong ones; on `L3r` they build right, and only Task 3's own 10 refusals remain. So
   `L3r` merges before Task 3 or with it, never after it.
6. **Separate open option, not part of the recommendation: `L3rw`** (T widened to any binder of the row's file, the
   type-spelling fix probed as `LSw` in the previous round). Measured on `L3r`, it turns 541 more crashes right in
   `fam.jsonl` and `fam2.jsonl` but gives 40 crash → wrong on the 118,216 (`t2gen/guard`: two modules' equal
   arm-binder identities, 138 where 105 is right), so the type-spelling class stays a crash
   ([Open questions](#open-questions) 1).

## Root cause

### D1: a copy of an earlier module's procedure carries its rows

The pure-call expansion copies a procedure's typed body into its caller
(`functions.normalize_resolved_inline_procedure_calls`, the `rewrite` branch for a `ProcedureCallExpr`): the clone
binds each parameter under a fresh name (`_ordered_call_bindings`) and is renamed by name (`_rename_free_names`).
`compiler._compile_stage3_graph` hands a module the earlier modules' procedures after their own normalization, so a
call into an earlier module copies an expanded body, whose nested expansions left `let*` capture rows
(`_static_capture_row`) naming the procedure's own parameter binders. The copy renames the name and keeps the row: the
closed build finds no retained binder of that identity (`CommandScopeContext.bind`: "command capture has no retained
binder in its lexical frame") or, where the caller binds an equal identity (a procedure of the same name with a
parameter of the same name; `typecheck_proofs.BindingIdentity` compares path, kind, name and ordinal), reads the
caller's parameter (finding 9's wrong value). In one module the nested call expands inside the copy and
`_static_capture_row` makes no row for a value that `_reads_renamed_formal`. A procedure of another module lowered on
its own reaches the same site through its record parameter, retained at the exported type (`lib::Bx`,
`compiler._canonicalize_exported_typed_procedure`) while its rows keep `Bx`. The earlier rounds' controls stand
(`ctl` against `ctl-one`, `kc2-noloc`, `xm-nongeneric`); the crash sites `closed/names.py:Renamer.ref` (the open row
`effect-literal-argument-bind-proc-local`) and `closed/names.py:_unify_type_params` (the twin name, Part N of the
identity design) are other defects, untouched here.

### D2: copies of one body bind one identity

A copied body keeps its binders' identities (`LetStarExpr.binding_identities`, from the defining module's typecheck),
so two copies in one owner bind two `a0` binders of one identity, and their rows name it. The closed build freezes
each captured binder under an internal alias keyed by identity (`Builder._freeze_bound_capture`) and resolves a capture
read through the latest alias of that identity (`Definition.resolved_binding_name`). Traced (`probes/aliastrace.py`)
on `lib`'s `P ((k Int))`, with `a0` over `k` and a local `r0` over `a0` used inside `(if (> k 0) …)`, copied twice
(`d2.py`):

| Program | Owner of the two copies | Order the closed build sees | `main` |
| --- | --- | --- | --- |
| `d2-if-run` | the workflow `run` | freeze 1, freeze 2, then all six reads, each through copy 2's alias | 13013 (13050 is right) |
| `d2-if-kept` | a procedure with a command | freeze 1, two reads, freeze 2, two reads | 13050, right |
| `d2-plain-run` | `run`; no `if` in `P` | freeze 1, two reads, freeze 2, two reads | 13050, right |
| `d2-if-pure-mid` | `run`, through a pure procedure of a third module | as `d2-if-run` | 13013 |
| `d2-if-runif` | `run`, the copies under `run`'s own `if` | the `select`'s arms walked outside the arms | crash at `Definition.resolved_binding_name` |

A workflow's value-position branch is translated after the let-normalization has bound the later copy's binder in
front of it; a procedure's body is translated in lexical order. The normalization renames the hoisted names
hygienically (copy 2's `a0` becomes `a0_81b0…`) but not the identities. The backlog's one-module row
`local-if-match-procedure-copied-twice` (1717 where 1725 is right) is the same defect; in one module the cross-module
spellings are refused `proc_ref_binding_parameter_unsupported`.

### Why every per-copy rule failed

`main`'s crash is an outcome of the whole program. Where a program holds D2's wrong value and a D1 crash anywhere, a
correct fix of D1 shows D2's value. `x1.py` puts an alias-only `P` (D2's wrong value on `main`, no parameter row)
beside one copy of `lib`'s `Q`, whose parameter row crashes on `main`:

| Program | `main` | `BD` (round 3) | `H2` | `L3` and `L3r` |
| --- | --- | --- | --- | --- |
| `x1-if-run-q` (both in `run`) | crash | 13028 | 13028 | 13065, right |
| `x1-if-mid-q` (`P`'s two copies inside a pure procedure of a third module) | crash | 13028 | 13028 | 13065 |
| `x1-if-other-q` (`Q` reached through a module that does not import `lib`) | crash | 13028 | 13028 | 13065 |
| `x1-letif-run-q`, `-mid-q`, `-other-q` (the branch under a `let*`) | crash | 13028 | 13028 | 13065 |
| `x1-if-alone`, `x1-letif-alone` (no `Q`) | 13013 | 13013 | 13013 | 13050 |
| `x1-match-*` (the branch a `match`) | crash, or 13050 alone | right | right | right |

Six programs go crash → wrong on `BD` and on `H2`, as on any form that fixes D1 and leaves D2. Each round's rule
decided, at a copy site, whether that copy might later show D2, and kept the copy's crash if so. But D2's copy and
D1's crash need not be one copy, one procedure or one module; whether D2 shows depends on the owner the copies are
finally lowered in; and an intermediate pure module normalizes a body that is lowered elsewhere (round 3's finding 1).
D2 has to be fixed, not masked.

### The three hypotheses

- **H1, refuted.** On `h1-if-puremid-twice` the row `BD` dropped in `mid` is a stale finding-9 row and reads right once
  dropped (`r1` gives 60); the wrong value is `r0`'s alias row read across `lib`'s two copies in `run`
  (73 = 13 + 60, 26073 where 26120 is right). A row that records the frame it was normalized in selects the same
  rows; `x1` holds no row whose frame matters.
- **H2, refuted.** Measured as the prototype `H2` ([Measurements](#measurements)). `h1`, `h2`, `h1q` and `h3` go back to
  `main`'s crash; `x1`'s six programs stay crash → wrong; and keeping finding 9's row in a pure intermediate shows it
  where the final caller is a procedure lowered on its own beside a crash elsewhere (`c3-keptP-puremid-q`: 63125 where
  26135 is right): 15 crash → wrong in this reassessment's sets.
- **H3, refuted.** Binding-identity Task 3 compares `origin`, and two copies of one body share it. On the Task 3 tree
  `d2-if-run`, `d2-if-pure-mid`, `x1-if-alone` and `x1-letif-alone` give `main`'s 13013, and the `x1` composites
  `main`'s crash. Task 3 is neither needed nor enough.

### The crash sites and their controls

Each site was traced on `main` with a control in the first revision: a program that reaches it with no other module's
`let-proc` local resolved, so identity Task 1 plays no part. Probes `xmlc/probes/p0.py` (rerun on `main`, `LS`, `L3` and
`L3r` here) and `p1.py` (`CSC` is a crash at `closed/command_templates.py:CommandScopeContext.bind`; a digest is the
closed program's, shortened):

| Probe | Shape | `main` | `LS`, `L3` and `L3r` |
| --- | --- | --- | --- |
| `ctl` (row `cross-module-local-capture-control`) | `lib`'s pure `lo ((k Int))` passes its local `g`, capturing `k`, to the pure `apply1`; `m` runs `(L.lo 2)` | CSC (wanted 7) | 7, digest `e040a889` |
| `ctl-one` | the same in one module | 7, digest `e040a889` | the same |
| `ctl-inproc` | `m`'s procedure `q` calls `(L.lo z)` | CSC | 7 |
| `ctl-let` | `lo`'s local captures `(let* ((a k)) …)` instead of `k` | 7 | the same |
| `ctl-eff` | `lo` has a command (lowered on its own, never copied) | 7 | the same |
| `kc2-noloc` | `t`'s pure `p ((v Int))` passes its local `g` (captures `v`) to `lib`'s pure `cn`; `m` runs `(T.p 2)` | CSC (wanted 13) | 13, digest `0529ef42` |
| `kc2-noloc-direct` | the same `p` in `m` | 13, digest `0529ef42` | the same |
| `kc3-noloc`, `kc3-noloc-one` | `m`'s `p ((v Int))` passes `(bind-proc (proc-ref g) :y 1)` (`g` captures `v`) to `lib`'s generic `cn` with a command; `run` is `(p 2)`; in two modules and in one | crash at `closed/names.py:Renamer.ref` (wanted 13) | the same |
| `kc3-noloc-computed`, `kc3-one-computed` | the same, `run` is `(p (+ 1 1))` | 13, 13 | the same |
| XL `plain/arm/refe/twin/via/pure` (`p1.py`) | `m` and `lib` each define `p` at one position, whose local captures an arm binder and is passed to the effectful `ape` | crash at `closed/names.py:_unify_type_params` (wanted 115) | not rerun; 209 crashes at that site in the 118,216 on `main` and on every tree here |

So the copy builds the one-module program (`ctl` and `ctl-one`, `kc2-noloc` and `kc2-noloc-direct`: one digest
each). The `Renamer.ref` control crashes in one module and only with a literal argument: it is the open known row
`effect-literal-argument-bind-proc-local`. The `_unify_type_params` control needs the twin: it is the shared generated
name that the cross-module local identity design's Part N fixes. Neither is this design's.

## The fix of both defects

Four parts, each where its defect is made: `L3r`. F, S and T were measured alone (`L3`) and with R applied to every
name (`LS`); each of those failed one gate, which R's narrowing closes.

- **F, the stale rows (`functions.py`).** After a copied body is renamed and rewritten (after the `parameters_renamed`
  block), `_without_renamed_parameter_rows` removes the capture row of every `let*` binding whose value is a parameter
  the expansion renamed (`_reads_renamed_formal`, the criterion `_static_capture_row` applies where it makes a row).
  The value then reads the copy's fresh parameter by name, as in one module. Finding 9's row is such a row, in a branch
  or not, so finding 9 is corrected everywhere. A row whose value the copy did not rename (the name hidden by a nested
  binder of the same name, the cscb `beside-arg` shape) keeps `main`'s crash.
- **S, the copies' binders made distinct (`functions.py`).** At the end of `normalize_resolved_inline_procedure_calls`,
  `_with_distinct_copy_binders` counts the `let*` binder identities of the normalized body. For each identity that a
  capture row names and that the body binds more than once, `_rebound_identities` and `_rebound_let_star` walk the
  body lexically, give each binding occurrence an identity of its own (its `path` gains `%copy:<n>`), and make the rows
  and the `capture_origin` of the names in that binder's scope follow it. A body without such an identity is returned
  unchanged. S runs in every normalization, a pure procedure's included: a body copied again carries distinct
  identities, and the final owner's normalization separates its own copies again. Two expansions of one macro, and
  two same-named procedures of two modules written at one position, bind equal identities too; S separates those
  where a row names them.
- **T, a kept owner's parameter (`closed/command_templates.py`).** `CommandScopeContext._capture_row` also matches a
  retained procedure parameter (`kind` `root`) written in the row binder's file (`origin`) whose type names the row
  type's nominal declaration (`_own_parameter_declared_type`), as in the earlier forms.
- **R, the run-reference walk, for S's binders (`closed/build.py`).** `Builder._run_ref_context_for_binding` returns
  no producer, without resolving the name, for a binder whose identity S made distinct (its `path` holds `%copy:`)
  and whose type holds no run reference. `_run_ref_context_for_value` walks a `select`'s arms in the frame around the
  `select`, where a capture bound inside an arm has no frozen owner: resolving it there raises "retained capture
  reference has no frozen lexical owner" (`closed/build.py:Definition.resolved_binding_name`). On `main` a binder
  bound once in an `if`'s condition and once in its branch shares one identity, so the walk finds the condition's
  frozen binder, which holds the same value; once S separates the two, the branch's binder has no frozen owner in
  the walk's frame. A name whose type holds no run reference contributes no producer, so skipping it changes no
  closed program that builds (measured: every program that builds on `L3` and on `L3r` has one digest).
  R stops at S's binders because `main`'s own crash at that site (227 programs of the 118,216; `c7-if-twice-aliasonly`,
  `d2-if-runif`; the second review's finding 3) hides a wrong value in 2 of them: the cscb
  `L7/if-branch/pure-let-u/beside-arg/pure/{literal,input}/cross` pair (176 where 118 is right). There `lib`'s pure
  `p ((v Int))` passes `(bind-proc (proc-ref add) :n v)` to `cn`, whose body binds its own `v`; `lib`'s normalization
  places the bound argument `v` inside `cn`'s expanded body, so the copy in `m` cannot rename it
  (`_rename_free_names` does not cross `cn`'s binder) and it reads `cn`'s `v`. The same name capture crashes at
  `CommandScopeContext.bind` where the read carries a row (`L7/param/…/cross`, on `main` and on every tree here).
  R over every name waits for that hygiene fix ([Open questions](#open-questions) 2).

No branch clause, no rule-2 clause, no `origin`-aside test. The prototype line had three attempts on this root
cause, then one round on `L3r`. `LA`, the first,
fixed D2 in the closed build (a capture read takes the frozen binder its name is bound to, a second key of
`binding_aliases`): right on every program of the earlier rounds and on `x1`, it failed `x2.py`'s `s1-innerlet-q` and
`s4-callee-a0-q` (13028 where 13065 is right): when a binder of the alias's name (an inner `let*`, or the callee's own
`a0`) stands between the alias and the read, the read's name no longer leads to its copy. Names are not the copy's
identity; `LS`, the second, gives the copies identities of their own before the closed build moves anything, and held
R over every name; on the 118,216 it gave the 2 crash → wrong above. `L3`, the third, is `LS` without R; on the
118,216 it turned the 4 csc3 programs from right to a crash at `Definition.resolved_binding_name`. `L3r` limits R to
the binders S made distinct and passes every gate.

## The measured tree

The recommended form, `L3r`. Every `L3r` figure below was measured on the tree rebuilt from `main` `7ede27b26`'s
`orchestrator/` and this diff alone (`mktree.sh L3r main2`); the file holding exactly the block's lines has sha1
`e883cfa07940ccfebe0e5b1baf284db1a8def0e2`, and the diff regenerated from the rebuilt tree is byte-identical to it.
The backlog module, the mutations and the composition ran on trees built the same way. To rebuild:

```
git archive 7ede27b26 orchestrator | tar -x -C TREE && patch -d TREE -p1 < L3r.diff
```

Complexity (McCabe, counted on the tree): `_without_renamed_parameter_rows` 8, `_with_distinct_copy_binders` 7,
`_rebound_identities` 7, `_rebound_let_star` 8, `_own_parameter_declared_type` 5, `CommandScopeContext._capture_row`
8, `Builder._run_ref_context_for_binding` 9. `L3` is this diff without its `closed/build.py` hunk (`diffs/L3.diff`,
sha1 `800ec4750d973c4ce7a4b699e01cf645e5df97f9`); `LS` is `L3` with R's test applied to every name
(`diffs/LS.diff`).

```diff
--- a/orchestrator/workflow_lisp/closed/build.py
+++ b/orchestrator/workflow_lisp/closed/build.py
@@ -1277,6 +1277,13 @@
 
     def _run_ref_context_for_binding(self, value, d, seen):
         if isinstance(value, WccNameAtom):
+            # A copy's binder made distinct by `functions._with_distinct_copy_binders` whose type holds no run reference
+            # carries no producer. Not resolved: a `select` arm's reads are walked here in the frame around the
+            # `select`, where that binder, bound in the arm, has no frozen owner.
+            identity = value.metadata.binding_identity
+            if (identity is not None and any(str(part).startswith("%copy:") for part in identity.path)
+                    and value.metadata.type_ref is not None and not self._run_ref_type_refs(value.metadata.type_ref)):
+                return ()
             resolved_name = d.resolved_binding_name(
                 value.name, value.metadata.binding_identity)
             return (d.run_ref_names or {}).get(resolved_name, ())
--- a/orchestrator/workflow_lisp/closed/command_templates.py
+++ b/orchestrator/workflow_lisp/closed/command_templates.py
@@ -1027,6 +1027,16 @@
     return {"kind": "template", "parts": parts}
 
 
+def _own_parameter_declared_type(row, source_identity, source_type) -> bool:
+    """A retained procedure parameter written where the row's binder is, whose type names the row type's nominal
+    declaration under its exported name: a procedure of another module lowered on its own binds its parameters at
+    the canonical type (`lib::Bx`, `compiler._canonicalize_exported_typed_procedure`) while its body's capture rows
+    keep the declaring module's name (`Bx`)."""
+    definition = getattr(source_type, "definition", None)
+    return (row[1].kind == "root" and row[1].origin == source_identity.origin and definition is not None
+            and type(row[2]) is type(source_type) and getattr(row[2], "definition", None) is definition)
+
+
 @dataclass(frozen=True)
 class CommandScopeContext:
     control: object
@@ -1158,7 +1168,8 @@
         the same name in another module, or of an expansion of the same macro in another module, has an equal
         identity (`origin` is not compared)."""
         matches = (row for row in reversed(self.retained_bindings)
-            if row[1] == source_identity and row[2] == source_type)
+            if row[1] == source_identity and (row[2] == source_type or _own_parameter_declared_type(row, source_identity,
+                                                                                                    source_type)))
         return next(matches, None) or next((row for row in reversed(self.scope_rows)
             if row[1] == source_identity and row[1].origin == source_identity.origin and row[2] == source_type), None)
 
--- a/orchestrator/workflow_lisp/functions.py
+++ b/orchestrator/workflow_lisp/functions.py
@@ -2,10 +2,12 @@
 
 from __future__ import annotations
 
+from collections import Counter
 from collections.abc import Callable, Iterator, Mapping
 from contextlib import contextmanager
 from dataclasses import InitVar, dataclass, field, replace
 from hashlib import sha1
+from itertools import count
 from typing import TYPE_CHECKING
 
 from .compiler_session import CompilerSession
@@ -1451,6 +1453,7 @@
                         proc_ref_bindings=body_proc_ref_bindings,
                         workflow_ref_bindings=body_workflow_ref_bindings,
                     )
+                expanded_body = _without_renamed_parameter_rows(expanded_body, allocator.formal_names)
                 expanded = LetStarExpr(
                     bindings=(
                         *capture_prefix,
@@ -1491,23 +1494,23 @@
     if isinstance(node, TypedExpr):
         return replace(
             node,
-            expr=normalize_expanded_conditions(
+            expr=_with_distinct_copy_binders(normalize_expanded_conditions(
                 rewrite(
                     node.expr,
                     proc_ref_bindings=dict(owning_proc_ref_bindings or {}),
                     workflow_ref_bindings=dict(owning_workflow_ref_bindings or {}),
                 ),
 
-            ),
+            )),
         )
-    return normalize_expanded_conditions(
+    return _with_distinct_copy_binders(normalize_expanded_conditions(
         rewrite(
             node,
             proc_ref_bindings=dict(owning_proc_ref_bindings or {}),
             workflow_ref_bindings=dict(owning_workflow_ref_bindings or {}),
         ),
 
-    )
+    ))
 
 
 def _type_text_names(expr: ExprNode) -> frozenset[str]:
@@ -1610,6 +1613,72 @@
     return isinstance(value, NameExpr) and value.name in formal_names
 
 
+def _without_renamed_parameter_rows(expr, formal_names: set[str]):
+    """`expr`, a copied body, with no capture row on a `let*` binding whose value reads a parameter the expansion
+    renamed. A body its own module already normalized (a procedure of an earlier module) holds its nested expansions'
+    rows, each naming the binder the value read there: a parameter of the copied procedure, which the copy binds
+    under a fresh name and not under that binder. The row is dropped as `_static_capture_row` drops it where the
+    nested call is expanded live, and the value reads the fresh name, as in one module."""
+    replacements = {id(child): _without_renamed_parameter_rows(child, formal_names)
+                    for child in iter_child_exprs(expr) if isinstance(child, ExprNode)}
+    rebuilt = _rebuild_with_replacements(expr, replacements) if replacements else expr
+    if isinstance(rebuilt, LetStarExpr) and any(row is not None for row in rebuilt.binding_capture_sources):
+        rows = tuple(None if row is not None and _reads_renamed_formal(rebuilt.bindings[index][1], formal_names)
+                     else row for index, row in enumerate(rebuilt.binding_capture_sources))
+        if rows != rebuilt.binding_capture_sources:
+            rebuilt = replace(rebuilt, binding_capture_sources=rows)
+    return rebuilt
+
+
+def _with_distinct_copy_binders(expr):
+    """`expr`, a normalized body, where each `let*` binder that a capture row names and that the body binds more than
+    once takes an identity of its own, and the rows and captured names in its scope follow it. Copies of one procedure
+    body bind its binders under the identities its typecheck gave them; the closed build reads a row by identity, and
+    its let-normalization can move a later copy's binder above an earlier copy's branch, so a row read there took the
+    later copy's binder (row local-if-match-procedure-copied-twice)."""
+    bound, named = Counter(), set()
+    for node in walk_expr(expr):
+        if isinstance(node, LetStarExpr):
+            bound.update(identity for identity in node.binding_identities if identity is not None)
+            named.update(row[0] for row in node.binding_capture_sources if row is not None)
+    duplicated = {identity for identity, times in bound.items() if times > 1} & named
+    return _rebound_identities(expr, {}, duplicated, count(1)) if duplicated else expr
+
+
+def _rebound_identities(expr, renamed: Mapping[object, object], duplicated: set[object], ordinals: Iterator[int]):
+    """`expr` with each binder identity in `duplicated` it binds made its own (its path gains `%copy:<n>`), and each
+    row and captured name reading one of `renamed`'s keys in scope reading its new identity instead."""
+    if isinstance(expr, NameExpr):
+        origin = expr.capture_origin
+        return replace(expr, capture_origin=(renamed[origin[0]], origin[1])) if origin and origin[0] in renamed else expr
+    if isinstance(expr, LetStarExpr):
+        return _rebound_let_star(expr, renamed, duplicated, ordinals)
+    replacements = {id(child): _rebound_identities(child, renamed, duplicated, ordinals)
+                    for child in iter_child_exprs(expr) if isinstance(child, ExprNode)}
+    return _rebuild_with_replacements(expr, replacements) if replacements else expr
+
+
+def _rebound_let_star(expr: LetStarExpr, renamed: Mapping[object, object], duplicated: set[object],
+                      ordinals: Iterator[int]) -> LetStarExpr:
+    """`_rebound_identities` of a `let*`: each binding's row and value read the identities in scope before it; a binder
+    in `duplicated` takes its own identity for the bindings after it and for the body."""
+    bindings, identities, rows = [], list(expr.binding_identities), list(expr.binding_capture_sources)
+    inner = renamed
+    for index, (name, value) in enumerate(expr.bindings):
+        if index < len(rows) and rows[index] is not None and rows[index][0] in inner:
+            rows[index] = (inner[rows[index][0]], rows[index][1])
+        bindings.append((name, _rebound_identities(value, inner, duplicated, ordinals)))
+        identity = identities[index] if index < len(identities) else None
+        if identity in duplicated:
+            identities[index] = replace(identity, path=(*identity.path, f"%copy:{next(ordinals)}"))
+            inner = {**inner, identity: identities[index]}
+    condition = expr.condition_normalization_input
+    return replace(expr, bindings=tuple(bindings), body=_rebound_identities(expr.body, inner, duplicated, ordinals),
+                   binding_identities=tuple(identities), binding_capture_sources=tuple(rows),
+                   condition_normalization_input=None if condition is None else _rebound_identities(
+                       condition, renamed, duplicated, ordinals))
+
+
 def _reads_its_binder(name: NameExpr, visible_bindings: Mapping[str, object], formal_names: set[str]) -> bool:
     """A captured name, where a procedure is expanded, still reads the binder it was typed with (`capture_origin`):
     that binder is visible under the name, or the name is a parameter the expansion renamed."""
```

## Measurements

With `t3/cmp.py`'s columns (`stage.sh`): build-only on both trees, then the programs whose outcome or digest differs
built and run on both (`stage2.sh` reuses an earlier run of the same closed program, key and digest equal, instead of
running it again). `L3r` is built on `main` `7ede27b26`, the earlier forms on `5e942c1e2`; `main`'s side is the build of
`5e942c1e2`, whose `workflow_lisp/` is the same files, and 240 of its runs, drawn at random, rerun on `7ede27b26` with
the same digest, value and log. The gates, each 0 unless a figure is given: right on `main` then different; refused →
crash; builds but fails at run; refused → wrong; crash → wrong; log differs; refusal code changed. Listed: crash site
changed. Wrong → crash and crash → crash are admitted. "Wrong → right" moves the digest by construction; "digest moved,
value unchanged" is a program whose closed program changed and whose value did not. The two mac2 `*/param/pure/before`
programs are counted right at 114, their hand value 115 being the reviewers' generator's slip (open since round 1;
`before` uses `t_z`, whose `q` adds `(Z.filler 0)`).

### `L3r` (F, S, T, and R for S's binders: the recommendation)

| Set | Programs | Changed | Crash → right | Wrong → right | Digest moved, value unchanged | Crash site changed | Every other gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| the 118,216 | 118,216 | 962 | 874 | 26 | 62 | 0 | 0 |
| the first review's 4,814 | 4,814 | 1,029 | 845 | 182 | 2 | 0 | 0 |
| f5b | 48 | 48 | 48 | 0 | 0 | 0 | 0 |
| f5c | 240 | 240 | 192 | 48 | 0 | 0 | 0 |
| f5s | 360 | 360 | 288 | 0 | 72 (accepted in round 3) | 0 | 0 |
| the computed variants | 844 | 37 | 37 | 0 | 0 | 0 | 0 |
| `adv`, `adv2`, `adv3` | 86 | 80 | 73 | 6 | 0 | 1 (`c3-if-once`) | 0 |
| `d2`, `x1`, `x2` | 52 | 36 | 29 | 7 | 0 | 0 | 0 |
| `x3`, `x4`, `x5`, `minw` | 40 | 30 | 26 | 4 | 0 | 0 | 0 |
| `x6` (S's binders inside R) | 30 | 8 | 3 | 0 | 5 | 0 | 0 |
| the mutation set | 196 | 140 | 118 | 16 | 5 | 1 (`c3-if-once`) | 0 |
| the identity design's twin probes | 23 | 2 | 0 | 0 | 2 (`cp1:c-call-twin`, `cp1:b-gen-call-twin`, 67) | 0 | 0 |

Every gate is 0 on every row, the two mac2 programs counted right at 114. The backlog module on the `L3r` tree: 507
pass; the 4 failures are `KNOWN` rows now giving their wanted outcome (`cross-module-local-capture-control` 7,
`-input-other` 27, `c-mod-lib-local-input` 27, `local-if-match-procedure-copied-twice` 1725). `main`: 511 pass. The
controls of [The crash sites and their controls](#the-crash-sites-and-their-controls) give `L3`'s outcomes.

`L3r` against `L3`. Every program that builds on both trees has the same digest (64,903 of the 118,216, 3,868 of
`fam.jsonl`, 26 of `fam2.jsonl`): R changes no closed program that builds. It changes 49 outcomes, each a crash at
`Definition.resolved_binding_name` on `L3` that builds right on `L3r`. On the 118,216: `L3`'s 4 right → crash (csc3
`if-cond-beside|ctl-record-let|…`, now at `main`'s digest) and 6 csc3 `if-cond-beside|ctl-union-let|…` programs that
crash there on `main` too. In `fam.jsonl`, 29 of `L3`'s 30 crash-site moves (the `*/twiceif` programs, `c1` … `c5`,
`a3`, `a4b`) and 6 more `main` crashes at that site (`c7-if-twice-aliasonly`, `d2-if-runif`, `d2-plain-runif` and three
first-review `*/twiceif` programs); in `fam2.jsonl`, `L3`'s 4 crash-site moves (`x3:cond-run-q`, `x3:three-mixed-q`,
`x5:if-cond-copy-q`, `f4-twiceif`).

`x6.py`, written for this round, aims at S's renamed binders inside R: one procedure binding one name at two places
with different values (an `if`'s condition and its branch as in csc3, then and else, three `cond` clauses, two `match`
arms, nested), pure and kept owners, one and two modules, generics, copies under the caller's `if`. 12 of its 30 are
refused on `main` and on `L3r` alike (`proc_ref_binding_parameter_unsupported`, a reference to a one-module local over
a parameter; `let_proc_nested_unsupported`; `proc_ref_unknown`); the 18 that build are right on `L3r`. Without R
(`L3`) 10 of them crash at `Definition.resolved_binding_name`, 7 of those right on `main` (6 in one module:
`cb-rec-eff`, `cb-int-eff`, `cb-int-eff-pass`, `cb-int-pure-call`, `cb-int-pure-twice-call`, `cb-gen-call`). No
program reads the other binder's value.

Digest moved with the value unchanged, the same programs as on `L3`: on the 118,216, 62, of which 34 are right on
`main` (gp 22, sp 6, gn 4, xl 2), 16 wrong on `main` with the same wrong value (ch 12, gn 4: two same-named
procedures of two modules at one position, the class binding-identity Task 3 corrects; right on `T3L3r`), and 12
without a hand value (t2gen/t1); f5s's 72; two first-review programs that expand one macro twice; `x6`'s 5 one-module
programs (one procedure binding `a` at two places, which S separates); the two twin probes.

What `L3r` leaves crashing: on the 118,216, 6,529 at `CommandScopeContext.bind` (7,397 on `main`), mostly outside
this class (cscb 1,971, rv-ccf 583, ccf 557, the t2gen families 1,148, nr 388), and 221 at
`Definition.resolved_binding_name` (227 on `main`); every other site and every refusal as on `main` (209 at
`_unify_type_params`, 1,424 at `Renamer.ref`). In `fam.jsonl`, 614 at `CommandScopeContext.bind`: 537 a nominal value
captured through a binder that is not a parameter (`t3`'s 392 and the first review's 145 `*/rec/*` programs;
[Open questions](#open-questions) 1) and 77 the name capture (`*/def/rebound/*`: `t3`'s 56, the first review's 21;
[Open questions](#open-questions) 2); and `c3-if-once` at `Definition.resolved_binding_name` (one copy under the
caller's own `if`, its alias row read in the `select`'s arm; `main`'s crash at `CommandScopeContext.bind`; S does not
separate a single copy, so R does not reach it: the second review's finding 3). In `fam2.jsonl`, `x3`'s `arm-if-q`,
`arm-if-alone`, `union-alias-if-q` and `x4`'s `imported-apply1` at `CommandScopeContext.bind` (the type spelling).

### `L3` (attempt 3: F, S, T)

| Set | Programs | Changed | Crash → right | Wrong → right | Digest moved, value unchanged | Crash site changed | Every other gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| the 118,216 | 118,216 | 960 | 868 | 26 | 62 | 0 | **right on `main` → crash 4** |
| the first review's 4,814 | 4,814 | 1,026 | 819 | 182 | 2 | 23 | 0 |
| f5b | 48 | 48 | 48 | 0 | 0 | 0 | 0 |
| f5c | 240 | 240 | 192 | 48 | 0 | 0 | 0 |
| f5s | 360 | 360 | 288 | 0 | 72 (accepted in round 3) | 0 | 0 |
| the computed variants | 844 | 37 | 37 | 0 | 0 | 0 | 0 |
| `adv`, `adv2`, `adv3` | 86 | 79 | 66 | 6 | 0 | 7 | 0 |
| `d2`, `x1`, `x2` | 52 | 34 | 27 | 7 | 0 | 0 | 0 |
| `x3`, `x4`, `x5`, `minw` | 40 | 30 | 22 | 4 | 0 | 4 | 0 |
| the identity design's twin probes | 23 | 2 | 0 | 0 | 2 (`cp1:c-call-twin`, `cp1:b-gen-call-twin`, 67) | 0 | 0 |

The backlog module on the `L3` tree: 507 pass; the 4 failures are `KNOWN` rows now giving their wanted outcome
(`cross-module-local-capture-control` 7, `-input-other` 27, `c-mod-lib-local-input` 27,
`local-if-match-procedure-copied-twice` 1725). `main`: 511 pass.

`L3`'s right on `main` → crash, all four in csc3 `if-cond-beside|ctl-record-let|…` (`call|proc|twice|input` 21,
`call2|proc-twice|twice|input` 24032, `passed-pure|proc|if|lit` 18, `let-bound|lib-proc|if|input` 16), crash at
`Definition.resolved_binding_name`. They are one module: `p` binds `(let* ((a (record Bx :n k))) …)` once in an `if`'s
condition and once in its branch, each with a local capturing `a`; the two binders have one identity, so S separates
them, and the run-reference walk then resolves the branch's `a` outside the branch, where it has no frozen owner. On
`main`, and on `L3` without S, the shared identity resolves to the condition's frozen `a`, which holds the same value;
`LS`'s R and `L3r`'s narrowed R skip that walk and build them at `main`'s digest.

Wrong → right, by class. Finding 9 (a copy reading a same-named caller parameter): the 118,216's 16 xm `same-eff`
programs, the first review's 157 `sameeff` and `same` programs, f5c's 48, `b1-alone-if` and `-match` (61, `main` 51),
`f1-one-row`. D2 (two copies of one body): the 118,216's 8 cx `*/pure/let/ifpure/diamond` programs (66, `main` 29)
and `lpv`'s `…|proc-twice|…` pair (1725 and 1721, `main` 1717), the first review's 25 `twice` programs, `adv3`'s four
`h4-*-kept-twice` (26120, `main` 63110: D2 inside a kept caller, which round 3 left wrong), `d2-if-run`,
`d2-if-pure-mid`, `x1`'s and `x2`'s `*-alone` programs, `x4`'s three. Digest moved with the value unchanged, beyond
f5s's 72: 62 of the 118,216 (sp 6, ch 12, gp 22, gn 8, xl 2, t2gen/t1 12, whose two copies, or two same-named
procedures of two modules at one position, bind one identity a row names), two first-review programs that expand one
macro twice (`r:plain/pure/int/def/shadow/letif/pure/macro2`, 300; `…/alias/if/pure+alias/plain/pure2/macro2`, 302),
and the two twin probes. Crash sites moved, all from `CommandScopeContext.bind` to `Definition.resolved_binding_name`
and all a copy under the caller's own `if` or `cond` (`*/twiceif`, `c1`…`c5`, `a3`, `a4b`, `x3`'s `cond-run-q` and
`three-mixed-q`, `x5`'s `if-cond-copy-q`, `f4-twiceif`): the second review's finding 3, `main`'s crash for the alias
row reached once the stale row no longer crashes first. None on the 118,216.

What `L3` leaves crashing: on the 118,216, 6,529 at `CommandScopeContext.bind` (7,397 on `main`), mostly outside this
class (cscb 1,971, rv-ccf 583, ccf 557, the t2gen families 1,148, nr 388), and 231 at
`Definition.resolved_binding_name` (`main`'s 227 and the 4 above); every other site and every refusal as on `main`
(209 at `_unify_type_params`, 1,424 at `Renamer.ref`). In `fam.jsonl`, 614 at `CommandScopeContext.bind`: 537 a
nominal value captured through a binder that is not a parameter ([Open questions](#open-questions) 1) and 77 the name
capture (`*/def/rebound/*`), and 6 at `Definition.resolved_binding_name`.

### `LS` (attempt 2: F, S, T, R)

| Set | Programs | Changed | Crash → right | Wrong → right | Digest moved, value unchanged | Crash → wrong | Every other gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| the 118,216 | 118,216 | 1,061 | 971 | 26 | 62 | **2** | 0 |
| the first review's 4,814 | 4,814 | 1,029 | 845 | 182 | 2 | 0 | 0 |
| f5b, f5c, f5s | 648 | 648 | 528 | 48 | 72 | 0 | 0 |
| the computed variants | 844 | 37 | 37 | 0 | 0 | 0 | 0 |
| `adv`, `adv2`, `adv3`, `d2`, `x1`, `x2` | 138 | 116 | 103 | 13 | 0 | 0 | 0 |
| `x3`, `x4`, `x5`, `minw` | 40 | 30 | 26 | 4 | 0 | 0 | 0 |

`LS`'s crash → wrong: the cscb `L7/if-branch/pure-let-u/beside-arg/pure/literal/cross` and `…/input/cross` (176
where 118 is right; `main` crashes at `Definition.resolved_binding_name`), the name capture of
[The fix](#the-fix-of-both-defects). On the 118,216 `LS` changes only two crash sites' counts
(`CommandScopeContext.bind` 7,397 →
6,529, `Definition.resolved_binding_name` 227 → 122); every other site and every refusal is unchanged (209 at
`_unify_type_params` on both).

### `H2` (the third reviewer's targeted fix)

| Set | Programs | Changed | Crash → right | Wrong → right | Crash → wrong | Crash site changed | Every other gate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| the 118,216 | 118,216 | 872 | 856 | 16 | 0 | 0 | 0 |
| the first review's 4,814 | 4,814 | 637 | 481 | 156 | 0 | 0 | 0 |
| f5b, f5c, f5s | 648 | 648 | 528 | 48 | 0 | 0 | 0 (f5s's 72 digest moved, value unchanged) |
| the computed variants | 844 | 37 | 37 | 0 | 0 | 0 | 0 |
| `adv`, `adv2`, `adv3` | 86 | 52 | 40 | 6 | 0 | 6 | 0 |
| `d2`, `x1`, `x2` | 52 | 19 | 8 | 0 | 11 | 0 | 0 |
| `x3`, `x4`, `x5`, `minw` | 40 | 15 | 9 | 1 | 4 | 1 | 0 |

`H2`'s crash → wrong, 15: `x1`'s six (13028 for 13065), `x2`'s `s1-innerlet-q`, `s2-innerlet-out-q` and
`s4-callee-a0-q` (13028 for 13065), `c3-keptP-puremid-q` (63125 for 26135: finding 9 kept in a pure intermediate,
shown where the final caller is lowered on its own) and `a2-alias-chain-thrice-q` (122122137 for 121117206), `x3`'s
`twin-modules-q` (106031 for 106065), `nested-if-q` (13028), `name-and-row-q` (16068 for 16105) and `three-mixed-q`
(15013030 for 15013065). On the round-3 families `H2` gives `BD`'s figures (the 4,814: 637 changed, 481 crash → right,
156 wrong → right). It is refuted on the crash → wrong gate alone.

### `LA` (first attempt at the D2 fix)

Measured on the quick sets only (the earlier rounds' programs that reached a wrong value or moved a crash site, `d2`,
`x1`, `x2`, `x3`): right wherever `LS` is right, except `x2`'s `s1-innerlet-q` and `s4-callee-a0-q`, 13028 where 13065
is right (crash → wrong). Withdrawn; not measured on the 118,216.

### Mutations of `L3r`

Each mutation rebuilt from its diff against `L3r` and built on the mutation set (196 programs: `d2`, `x1`, `x2`, `x3`,
`x4`, `x5`, `x6`, `adv`, `adv2`, `adv3`, the cscb `beside-arg` pair, `xm-nongeneric` and the 4 csc3 programs `L3`
crashed); the programs whose build or digest differs from `L3r` run on both (`mutcls.py`):

| Mutation | Programs differing from `L3r` | Effect |
| --- | --- | --- |
| S removed (`L3rm1`): **fails if round 3's finding 1 returns** | 72 | 50 right → wrong: `h1-if-puremid-twice` 26073 (26120), `h3-if-puremid-once-x2` 46083 (46120), `h2-if-puremid-twice-x2` 208311 (208414), `d2-if-run` 13013 (13050), `x1-if-run-q` 13028 (13065), `s1-innerlet-q` and `s4-callee-a0-q` 13028 (13065), `twin-modules-q` 106031 (106065), `three-mixed-q` 15013030 (15013065), `x4:row-one` 1717 (1725), `x4:cond-else-one` 1717 (1700), …; 13 right → crash at `Definition.resolved_binding_name` (`d2-if-runif`, `c7-if-twice-aliasonly`, `x3:cond-run-q`, `x6:te-xmod-runif`, …); 9 digests moved back with the value right (`h5q-*`, `x6`'s one-module five) |
| F removed (`L3rm2`) | 118 | 111 right → crash at `CommandScopeContext.bind` (`x1-if-run-q`, `a9-composite-if`, `h1-if-puremid-twice`, `nest-kept-arg-q`, …); 6 right → wrong: `b1-alone-if` and `-match` 51 (61), `h4-*-kept-twice` 63110 (26120); `c3-if-once`'s crash back to `CommandScopeContext.bind` |
| T removed (`L3rm3`) | 1 | `xm-nongeneric` right → crash at `CommandScopeContext.bind` (`L3r`: 10 with log `ape`) |
| R removed (`L3rm4`, which is `L3`) | 26 | 26 right → crash at `Definition.resolved_binding_name`: the csc3 `if-cond-beside|ctl-record-let|…` four (right on `main`, one module), `x6`'s ten, `d2-if-runif`, `d2-plain-runif`, `c7-if-twice-aliasonly`, `x3:cond-run-q`, `x3:three-mixed-q`, … |
| R widened to every name (`L3rm5`, `LS`'s R) | 3 | the cscb `beside-arg/pure/{literal,input}/cross` pair from `main`'s crash to 176 (118 is right: crash → wrong); `c3-if-once` from the crash to 100, right |

The mutations of `L3`, measured in the previous round on the 159 programs of the set then, gave the same effects for
S, F and T, and `LS` the same effect for R widened.

## Composition

Measured with `L3r` on `comp2/comp.jsonl`: 4,941 programs, the previous round's 4,933 (a seeded sample of 2,000 of
the 118,216 and every program `LS` or `L3` changes in the 118,216, in `fam.jsonl` and in `fam2.jsonl`) and the 8
programs of `x6.py` that `L3r` changes; every program `L3r` changes in any set is in it. Each tree built in full;
every program whose build or digest differs between any two trees run once per distinct digest (`compose.py`; a run
depends on the closed program alone, so earlier runs at the same key and digest are reused); `t3/cmp.py` on each
step. `T3`, `t1` and `pat2` are rebuilt on `main` `7ede27b26` from their diffs (`xmlc/t3-orch.diff`, `t1-orch.diff`,
`pat2-orch.diff`); `T3L3r` is `L3r` on binding-identity Task 3 with T's test placed in Task 3's single loop of
`_capture_row` (`diffs/T3L3r.diff`); `t1L3r` and `pat2L3r` are `L3r.diff` applied unchanged (the regenerated diffs
are byte-identical to it).

| Step (base → tip) | Changed | Result |
| --- | --- | --- |
| `main` → `L3r` | 2,830 | 2,415 crash → right, 273 wrong → right, 141 digest moved with the value unchanged, 1 crash site moved (`c3-if-once`); the 2 mac2 programs counted right at 114 |
| `main` → `t1` (identity Task 1 alone) | 8 | 6 refused → right, 2 refused → crash (kc3's, as on its branch) |
| `t1` → `t1L3r` (`L3r` on Task 1) | 2,830 | exactly `main` → `L3r` |
| `L3r` → `t1L3r` (Task 1 on `L3r`) | 8 | exactly `main` → `t1` |
| `main` → `pat2` | 441 | 395 crash → right, 43 wrong → right, 1 digest moved with the value unchanged, 2 crash sites moved |
| `pat2` → `pat2L3r` | 2,830 | exactly `main` → `L3r` |
| `L3r` → `pat2L3r` | 441 | exactly `main` → `pat2` |
| `main` → `T3` (Task 3 alone) | 410 | 76 right → different (f5s's 72 crash, 4 gp twins refused `proc_ref_unknown`), 227 wrong → crash (finding 9's programs), 46 wrong → right, 15 crash → right, 6 crash → refused |
| `T3` → `T3L3r` (`L3r` on Task 3) | 2,766 | 2,708 crash → right, 46 wrong → right, 11 digest moved with the value unchanged, 1 crash site moved; no right program changes otherwise |
| `L3r` → `T3L3r` (Task 3 on `L3r`) | 85 | 46 wrong → right, 15 crash → right, 8 digest moved with the value unchanged, Task 3's own 10 refusals of programs `L3r` builds right: the 4 gp twins (`proc_ref_unknown`, as by Task 3 alone) and 6 `sp:param/local/apply1/own/pure/*` (`proc_ref_binding_parameter_unsupported`; crash on `main`) |
| `main` → `T3L3r` (both) | 2,877 | 2,424 crash → right, 319 wrong → right, 117 digest moved with the value unchanged, 1 crash site moved, 6 crash → refused (the `sp` six), 4 right → refused (the gp twins, Task 3's) |

Program for program (`comp2/`, one check per pair over all 4,941): for `t1` and `pat2`, every program is left alone by
one of the two steps and the composed tree gives the other step's outcome, digest included; neither pair has a
program both steps change. For `T3`, 4,578 programs follow the same rule; the 363 that both steps change are 227 of
finding 9 (wrong on `main`, crash on `T3`, right on `L3r` and on `T3L3r`), f5s's 72 (right, crash on `T3`, right on
`T3L3r`), 26 right everywhere with moved digests, 16 ch and gn programs (wrong on `main` and `L3r` with one value,
right on `T3` and `T3L3r`), 12 t2gen/t1 programs without a hand value, and Task 3's own 6 `sp` and 4 gp refusals.

**Merge order.** Identity Task 1 and `pat2` merge in either order against `L3r`. `L3r` merges before binding-identity
Task 3 or with it, never after: Task 3 alone crashes f5s's 72 right programs and finding 9's 227 wrong ones, and on
`L3r` they build right; Task 3's own 10 refusals are its gates, not `L3r`'s. N and K were not composed here: the
identity design's 23 twin probes give `L3`'s outcomes under `L3r` (two digests move with the value unchanged, listed
above), and the 209 `_unify_type_params` crashes N fixes are `main`'s on every tree.

## Versioning

`L3r` is **rule 3** ([Targets and identity](../../specs/versioning.md#targets-and-identity)), in the release batch of
the day (`0.5.0` today, with N, K, binding-identity Task 3, `pat2` and identity Task 1), `v0.4.0` the last release
that resumes the moved programs. Its moved digests, as measured on `L3r` (each a program that builds on `main`,
listed in [Measurements](#measurements)): finding 9's wrong values corrected (the xm `same-eff` programs, the first
review's `sameeff` and `same` programs, f5c's 48, `b1-alone-*`, `f1-one-row`); D2's wrong values corrected (the cx
`*/pure/let/ifpure/diamond` programs, `lpv`'s `…|proc-twice|…` pair, the first review's `twice` programs,
`h4-*-kept-twice`, the `x4` and backlog rows); right programs whose closed program changed with their value: f5s's
72, 34 of the 118,216, 2 of the 4,814, `x6`'s 5 and the two twin probes, where two copies, two expansions of one macro,
two same-named procedures of two modules, or two same-named binders of one procedure bind one identity that a row
names (sp, gp, gn, xl, `macro2`, `x6`); 16 programs wrong on `main` whose value is unchanged (ch, gn; Task 3 in the
same batch corrects them); 12 t2gen/t1 programs without a hand value, value unchanged. Two compatibility-table rows:
"A copied procedure of another module reads its own parameter, not a same-named binder of the caller" and "Two copies
of one procedure body in one owner each read their own binders".

## Task plan

**Now — the owner's decision: land `L3r` in the `0.5.0` batch.** Until then `main` behaves as the Defect Table
records. The change is `diffs/L3r.diff` as embedded in [The measured tree](#the-measured-tree): `functions.py`
(`_without_renamed_parameter_rows`, called on the copied body after the `parameters_renamed` block;
`_with_distinct_copy_binders`, `_rebound_identities`, `_rebound_let_star`, called on the normalized body at the end
of `normalize_resolved_inline_procedure_calls`), `closed/command_templates.py` (`_own_parameter_declared_type` in
`CommandScopeContext._capture_row`), `closed/build.py` (R in `Builder._run_ref_context_for_binding`); with it the
compatibility table, the versioning entry, the Defect Table, §7.8's open lines and the ledger. The rows of the
backlog module, each measured on `L3r`:

- Leaving `KNOWN`: `cross-module-local-capture-control` (7), `-input-other` (27), `c-mod-lib-local-input` (27),
  `local-if-match-procedure-copied-twice` (1725; its digest moves). `-reference`, `-reference-other`, `t4` and `t4b`
  stay known (`functions._binders_readable_in` refuses the reference, as on `main`).
- New right rows: `ctl-inproc` (7); `kc2-noloc` (13); `xm-nongeneric` (10 with log `ape`); a two-spelling row `ctl`
  against `ctl-one` with outcome `("digests", 1)`; `f1` (91 with log `pe`); `f3-composite` and `a9-composite-if` (76
  with log `pe`); `f5s:if/out/same/eff2up/none` (101 with log `pe`, the row that must not be refused); `b1-alone-if`
  (61) and `f1-one-row` (61): finding 9; `d2-if-run` (13050), `h4-if-kept-twice` (26120) and `x4:row-one` (1725):
  D2; `h1-if-puremid-twice` (26120: round 3's finding 1) and `h3-if-puremid-once-x2` (46120); `x1-if-run-q` (13065: D2
  beside a crash); `s1-innerlet-q` (13065: the shadowed alias that defeated `LA`); `twin-modules-q` (106065: equal
  identities from two modules); `x5:nest-kept-arg-q` (22087); `d2-if-runif` (13050) and `x3:cond-run-q` (13065):
  copies under the caller's `if`; the csc3 `if-cond-beside|ctl-record-let|call|proc|twice|input` (21 with log `c`,
  pinned at `main`'s digest) and `x6:cb-int-eff` (61 with log `c`): one module, right on `main`, S's binders inside R.
- Known rows for the crashes `L3r` leaves, each pinned at `L3r`'s outcome with its wanted value, their AMENDED notes
  naming this design. The name capture ([Open questions](#open-questions) 2): the cscb
  `L7/if-branch/pure-let-u/beside-arg/pure/literal/cross` (wanted 118; crash at `Definition.resolved_binding_name`, as
  on `main`), `L7/param/pure-let-u/beside-arg/pure/literal/cross` (wanted 115; `CommandScopeContext.bind`) and
  `t3:plain/pure/int/def/rebound/plain/pure/twice` (wanted 13050; `CommandScopeContext.bind`). The type spelling
  ([Open questions](#open-questions) 1): `t3:plain/pure/rec/def/alias/plain/pure/twice` (wanted 13050),
  `x3:arm-if-q` (wanted 13065) and `x4:imported-apply1` (wanted 1725), each at `CommandScopeContext.bind`. A single
  copy under the caller's own `if`: `c3-if-once` (wanted 100), at `Definition.resolved_binding_name` (`main`'s crash
  is at `CommandScopeContext.bind`; the second review's finding 3).
- Mutations, each failing a row above ([Mutations of `L3r`](#mutations-of-l3r)): F removed (`b1-alone-if` gives 51,
  `a9-composite-if` crashes); S removed (`h1-if-puremid-twice` gives 26073, the mutation that fails if round 3's
  finding 1 returns; `d2-if-run` 13013; `x4:row-one` 1717); T removed (`xm-nongeneric` crashes); R removed (the csc3
  row and `x6:cb-int-eff` crash); R widened to every name (the cscb `beside-arg` known row gives 176). The batch's
  review reruns the five on the landed code.
- Gates on the landed commit, as in [Measurements](#measurements): the 118,216, the 4,814, f5b, f5c, f5s, the
  computed variants, `adv*`, this reassessment's 122 programs, a generated differential against `main` and an
  independent review; `inv.sh` on both sides and the owner's `ptycho-2026` workflows compiled unchanged.

**Merge order.** `L3r` before binding-identity Task 3 or in the same merge, never after it
([Composition](#composition)). Identity Task 1 and `pat2` in either order; Task 1's guards stay until their own
preconditions land (the `ProcRef` guard waits for `effect-literal-argument-bind-proc-local`, G3 for N).

**Then — the remaining crashes, each its own task with its own gates:** the type spelling (after two modules' equal
binder identities are told apart; `L3rw` alone fails, [Open questions](#open-questions) 1), the name capture (2, after
which R can cover every name), and the single copy under the caller's `if` (3).

## What this makes harder

- **Two places decide whether a capture of a renamed parameter keeps its row**: `_static_capture_row`, where a nested
  call expands live, and F, where an expanded body is copied. A change to one criterion must change the other; the
  rows `ctl` and `ctl-one` (one digest) catch a divergence.
- **S rewrites identities after normalization.** Every later reader of the normalized body sees the copied binders'
  new identities: the strict recheck, the WCC elaboration, the command scope and the closed build. Readers keyed by
  identity that S does not rewrite are not consistent with it: the `if` branch proof facts (`IfExpr.true_proof_context`
  and `false_proof_context`), `match` arm and loop binders, a `bind-proc` argument's own `source_binding_identity`,
  and a kept call's reference whose capture names a copied binder. None of them changed an outcome in the measured
  families (every moved digest is listed in [Measurements](#measurements)), but a new reader keyed by identity, or a
  body with such a reader over a copied alias, would need S to rewrite it too.
- **S's `%copy:<n>` path element is visible** wherever a renamed binder's identity is printed (diagnostics; a
  `bind-proc` argument's `source_binding_identity`, which `procedure_refs.bound_value_key` prints, is not renamed and
  keeps the shared identity, as on `main`). It names no module and is not stable across edits that add or remove a
  copy: it is a lowering identity, not a source identity. It does not appear in the closed program (checked on
  `cp1:c-call-twin` and `x4:row-one`); a digest moves where S changes which internal names the closed build gives
  the copies' binders, which is why programs with two copies, two macro expansions, two twin procedures or one
  procedure binding one name at two places move digest with their value unchanged.
- **S separates `let*` binders only.** A `match` arm binder or a loop binder captured inside a copied body and read
  across two copies would keep D2's wrong value. None was found: every arm-binder capture of a copy measured here
  crashes first on the type spelling of [Open questions](#open-questions) 1, on `main` and on `L3r`, and the probe of
  that fix (`L3rw`, [Open questions](#open-questions) 1) gives `x3.py`'s `arm-if-q` and `union-alias-if-q` right but
  fails elsewhere.
- **R reads S's path element.** `closed/build.py` recognizes a binder S made distinct by the `%copy:` element of its
  identity's `path`, which `functions.py` writes: a change to how S marks its binders must change R's test with it.
  The mutation "R removed" (the csc3 row crashes) catches a divergence that drops R's effect; nothing catches a marker
  that R matches too widely except the cscb `beside-arg` known row (176 under R over every name).
- **A single copy under the caller's own `if` keeps `main`'s crash at `Definition.resolved_binding_name`**, now
  reached where a stale row crashed first at `CommandScopeContext.bind` (`c3-if-once`, the one crash-site change of
  [Measurements](#measurements)). S does not separate one copy, so R does not reach it; R over every name waits for
  the name-capture fix of [The fix](#the-fix-of-both-defects).
- **F, S, T and R expose, by design, any wrong value `main` hides behind a D1 crash elsewhere in the same program,
  or behind its crash at `Definition.resolved_binding_name` where S separated the binder.** D2 and finding 9 are the
  classes found and corrected here; another would show as crash → wrong in the batch's gates. R over every name
  showed one such class behind `main`'s other crash (the name capture), which is why R stops at S's binders.

## Open questions

1. **A nominal value captured through a binder that is not a parameter: the open option `L3rw`, measured and
   refuted; not part of the recommendation.** A copy of another module's procedure retains a `let*` alias or a
   `match` arm binder of a record or union value at the exported type (`lib::Bx`, `lib::U`) while the row keeps `Bx`
   (traced with `probes/capdbg2.py` on `t3:plain/pure/rec/def/alias/plain/pure/twice` and `x4:imported-apply1`). T
   matches a parameter only (`kind` `root`), so these crash at `CommandScopeContext.bind` on `main` and on `L3r`.
   `L3rw` is `L3r` with T's `kind` test removed, keeping the `origin` and declaration tests (round 2's match without
   them gave 44 crash → wrong, the t2gen row among them): `diffs/L3rw.diff`, sha1
   `8966186907b87c6eef75e8c142ded36d8245ea76`, measured as `L3r` was, against `main`. **It fails the crash → wrong
   gate on the 118,216, so the class stays a crash.**

   | Set | Changed | Crash → right | Wrong → right | Digest moved, value unchanged | Crash site changed | Crash → wrong |
   | --- | --- | --- | --- | --- | --- | --- |
   | the 118,216 | 1,314 | 1,174 | 26 | 62 | 12 | **40** |
   | `fam.jsonl` (6,444) | 2,367 | 2,049 | 243 | 74 | 1 | 0 |
   | `fam2.jsonl` (40) | 34 | 30 | 4 | 0 | 0 | 0 |
   | `x6` (30) | 8 | 3 | 0 | 5 | 0 | 0 |
   | the mutation set (196) | 144 | 122 | 16 | 5 | 1 | 0 |

   Against `L3r`: every program that builds on both has one digest. The 118,216's 352 differing programs (rebuilt
   alone to confirm) go from `CommandScopeContext.bind` to built (340: cx, ko, t2gen, xl, sp, mac) or to a crash at
   `Builder._prepare_reference_capture` (12 ko `Cx/reclet/*`); `fam.jsonl`'s 537 (`t3`'s 392 and the first review's
   145 `*/rec/*`) and `fam2.jsonl`'s 4 (`x3:arm-if-q`, `arm-if-alone`, `union-alias-if-q`, `x4:imported-apply1`) go
   to right. The backlog module as on `L3r`. The 40 crash → wrong are all `t2gen/guard` programs (20 also listed in
   `t2gen/s4`), 138 where 105 is right: `m` and `lib` each define `p`, whose `match` binds an arm binder `a` of a
   union `U` that each module declares, with a local over `a.n`; `m`'s local, passed into `lib`'s copied `p`, reads
   `lib`'s `a` (40) instead of its own (7). T's `origin` and declaration tests do not prevent it. A form of T for
   non-parameter binders needs the two modules' equal binder identities told apart first, and its own round, with arm
   binders read across two copies (which S does not separate); whether binding-identity Task 3, which compares
   `origin`, is enough was not measured.
2. **The name capture (R over every name waits for it).** A copy cannot rename its parameter where `lib`'s
   normalization placed a read of it under a callee's binder of the same name ([The fix](#the-fix-of-both-defects)).
   The repair belongs where the read is placed (`lib`'s expansion binds a `bind-proc` argument inside the callee's
   body) or where the copy renames (by the binder the read was written against, not by name); either moves digests and
   needs the gates. Until then the cscb `beside-arg` programs and the 77 `*/def/rebound/*` programs of `fam.jsonl`
   crash, and R stops at S's binders.
3. **A single copy under the caller's own `if`** (`c3-if-once`, the second review's finding 3). The copy's alias row
   is read in a `select` arm, where the run-reference walk resolves it outside the arm; `L3r` moves `main`'s crash
   there from `CommandScopeContext.bind`. R over every name builds it right (100, the mutation `L3rm5`), so it closes
   with item 2.
4. **Order against the effect-literal row.** Identity Task 1 can drop its `ProcRef` guard only after
   `effect-literal-argument-bind-proc-local` (the one-module `Renamer.ref` crash) is fixed. That row has no design
   yet; it needs none of this.

## What was run

Everything is under `rx/` in the scratchpad
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/`
(earlier rounds under `xmlc/`, `rv-xmlc/`, `rv-bb/`, `rv-bd/` there); nothing is committed to `orchestrator/`.

| Tree | What it is | Diff |
| --- | --- | --- |
| `main` | an export of `5e942c1e2`'s `orchestrator/`, `tests/`, `experiments/thread_m/` | - |
| `main2` | `main` `7ede27b26`'s `orchestrator/` (same `workflow_lisp/` files as `main`), `main`'s `tests/` and `experiments/`; the base of `L3r` and of this round's composition trees | - |
| `H2` | `BD` with the `None` guard, finding 9's drop only in a body lowered on its own (`lowered_on_its_own`), `_holds_capture_row` removed: the third reviewer's suggestion | `diffs/H2.diff` |
| `LA` | attempt 1: F, T, R, and the closed build resolving a capture read through the frozen binder its name is bound to (`binding_aliases` keyed by identity and wire) | `diffs/LA.diff` |
| `LS` | attempt 2: F, S, T, R | `diffs/LS.diff` |
| `L3` | attempt 3: F, S, T | `diffs/L3.diff` |
| `L3r` | the recommendation: `L3` with R limited to binders S made distinct, on `main2` | `diffs/L3r.diff` |
| `L3rm1` … `L3rm5` | `L3r` without S, F, T, R; and with R over every name | `diffs/L3rm*.diff` |
| `L3rw` | the open option: `L3r` with T's `kind` test removed | `diffs/L3rw.diff` |
| `L3m1` … `L3m3` | `L3` without S, F, T (`LSm1` … `LSm4`: `LS` without S, F, T, R) | `diffs/L3m*.diff` |
| `LSw` | the previous round's probe: `LS` with T's `kind` test removed | `diffs/LSw.diff` |
| `T3`, `t1`, `pat2` | binding-identity Task 3 (`xmlc/t3-orch.diff`), identity Task 1 (`a2fe716b1`, `xmlc/t1-orch.diff`), `pat2` (`bdf6bffa5`, `xmlc/pat2-orch.diff`) on `main2` (copies: `diffs/T3-base.diff`, `t1-base.diff`, `pat2-base.diff`) | - |
| `T3L3r`, `t1L3r`, `pat2L3r` | `L3r` on each, as `T3L3` was built | `diffs/T3L3r.diff`, `t1L3r.diff`, `pat2L3r.diff` |
| `T3L3`, `t1L3`, `pat2L3` | `L3` on each; `L3.diff` applies unchanged on `t1` and `pat2` (the generated diffs are byte-identical to it), on `T3` with T's test in Task 3's single loop of `_capture_row` | `diffs/T3L3.diff` |

`mktree.sh NAME [BASE]` writes `diffs/NAME.diff` from `stage/NAME` and rebuilds `trees/NAME` from `BASE` and that diff
alone; every tree measured was so rebuilt. `stage.sh PROGS NAME BASE TIP` is the third reviewer's `rv-bd/stage.sh` on
these trees (its `merge.py` patched `BD`'s results for the missing guard and is not needed where each tree is rebuilt
from its diff): build-only on both, the changed programs built and run on both, `t3/cmp.py`'s columns. `compose.py` and
`compstage.sh` (`compstage2.sh` for `L3r`, in `comp2/`) run the composition set judged at equal digests (a run depends
on the closed program alone, so a run made at one digest on any tree is reused). `gates.py` sums `cmp.py`'s families
into the sets below; `tab.py` prints programs side by side; `stays.py` counts the crashes a tree leaves; `mutcls.py`
classifies a mutation's differing programs; `l3rchanged.py` collects the programs `L3r` changes that the composition set
lacks.

Program sets. `all.jsonl` (118,216, `xmlc/`); `main`'s build of it is the third review's
(`rv-bd/out/all-main-build.jsonl`), whose 2,000-program seeded sample (`s2k.jsonl`) rebuilt on this `main` tree differs
in nothing. `fam.jsonl` (6,444): the first review's 4,814 (`rv-xmlc/progs.jsonl`), f5b (`rv-bb/f5b.jsonl`), f5c and f5s
(`xmlc/`), the computed variants (`xmlc/computed.jsonl`), `adv.py`, `adv2.py`, `adv3.py` (by `mk_adv.py`), and this
reassessment's `d2.py` (14: D2 by owner kind), `x1.py` (15: D2 beside a crash, by placement) and `x2.py` (23: the alias
hidden between binder and read, chains of three and four modules with pure and kept intermediates, generics, aliases
through helpers, records, mixed frames, a kept `lib` owner). `fam2.jsonl` (40): `x3.py` (10: arm binders, union aliases,
equal identities from two modules, a kept frame binding the same identity, `cond`, nested `if`, a name read beside the
row, three copies), `x4.py` (6: the copied-twice row and its widened spellings), `x5.py` (5: copies nested in arguments
and in kept callees) and the first review's `minimal.py` with its hand values (`minw.py`). `x6.jsonl` (30, `x6.py`: S's
binders inside R, described in [Measurements](#measurements)). `mutset3.jsonl` (196: `mutset.jsonl`'s 159, `x6`,
`rmd.jsonl`, `bpair.jsonl`, `xmng.jsonl`) for `L3r`'s mutations, `mutset.jsonl` (159) for `L3`'s; `ctl.jsonl` (`p0.py`)
and `twin.jsonl` (`c_p1.py`, `c_p2.py`). Tracers: `probes/aliastrace.py` (each frozen binder and each resolved capture
read of the closed build), `probes/dumpnorm.py`, `probes/capdbg2.py`, `probes/tb.py`, `probes/dumpclosed.py`. Results:
`out/cmp-*.out` (`cmp-all-main-L3r.out`, `cmp-fam-main-L3r.out`, `cmp-fam2-main-L3r.out`, `cmp-x6-main-L3r.out`,
`cmp-mutset3-main-L3r.out`, the `L3rw`, `L3`, `LS` and `H2` ones), `comp2/cmp-*.out` (`comp/` for `L3`),
`out/mut4-cls.txt` and `out/mut4[br]-*.jsonl` (`out/mut3r-*.jsonl` for `L3`), `out/backlog-*.txt`,
`out/runval-main2.jsonl` (the 240 reruns on `7ede27b26`); working notes in `notes.md`.

## History

Three forms of this design were rejected by independent review before this reassessment; each kept D1's crash as a
mask over D2 by a rule a later program shape bypassed. Their scripts, diffs and results stay under `xmlc/`, `rv-xmlc/`,
`rv-bb/` and `rv-bd/` in the scratchpad named in [What was run](#what-was-run).

- **`B1` (first revision, rule 2).** F with two keep clauses: a row whose binder the caller binds kept (so finding 9's
  digest did not move), and the rows under an `if` kept. 830 crash → right on the 118,216; the first review's 4,814
  programs gave 130 crash → wrong and 9 crash-site changes. Findings: 2 (`f1`, two captured parameters, the caller
  binding one: 81 for 91), 3 (`f2-if`, `-match`, `-cond`: the per-node clause exposed the copied-twice class, 26063 for
  26100), 4 (`f4-twiceif`, the crash moved to `Definition.resolved_binding_name`), 5 (`f3-composite`: finding 9's
  wrong value beside a part that crashes on `main`; no clause that keeps `main`'s outcome per copy prevents it).
- **`BB` (second revision, rule 3).** The branch clause decided over the whole copy, no rule-2 clause. The second
  review's finding 1: a branch holding finding 9's stale row kept it, so `a9-composite-if` gave 66 for 76 and f5b 40
  crash → wrong of 48; finding 2, the order against Task 3; finding 3, the crash-site class of a copy under the
  caller's own `if` (`c3-if-once`); finding 4, an unused parameter.
- **`BD` (third revision).** The branch clause decided over the rows the copy keeps, and finding 9's rows dropped in a
  copy kept whole. The third review's finding 1: `mid`'s pure `P` is normalized in its own frame, where the drop
  removed the mask, and then copied into `run`, where `lib`'s two copies show D2 (`h1-if-puremid-twice`: 26073 for
  26120; 16 programs crash → wrong). Finding 2: `BD.diff` was not the measured tree (it lacked a `None` guard on
  `frame_binders` and crashed 815 programs); finding 3: the previous revision's mutation figures for "the branch clause
  decided over every capture row, the mutation that fails if finding 1 returns" (66, 51, 40) were measured on `BC`
  (`apply_branch.py --all-rows` over `BC`), not on `BD`, and no mutation failed if finding 1 of the third review
  returned; finding 5: `_holds_capture_row` was defined and unused.

- **Reassessment (attempts `LA`, `LS`, `L3`).** The root cause found to be two defects, D1 and D2 above; `H1`, `H2`
  and `H3` refuted. Three forms fixing both defects each failed one gate: `LA` 2 crash → wrong in `x2.py`, `LS` 2
  crash → wrong on the 118,216 (the cscb `beside-arg` pair), `L3` 4 right → crash on the 118,216 (csc3). The
  reassessment stopped at three attempts and parked the class, naming `L3r` and probing it on 308 programs.
- **`L3r` round.** Since D1 and D2 were a new root cause, the coordinator ruled that the three-attempt limit had
  applied to the copy-time guards, and ordered one full gate round on `L3r`, the first form built on the corrected
  cause: every set, the backlog module, the composition and at least 10 new adversarial programs aimed at S's
  renamed binders inside R (`x6.py`, 30). It passed every gate, and the design returned to the `0.5.0` batch.

The answers to the third review. Finding 1 is closed by S, not by another clause: `h1-if-puremid-twice` and
`h3-if-puremid-once-x2` are right on `L3r` (26120, 46120), and the mutation "S removed" fails both
([Mutations of `L3r`](#mutations-of-l3r)). Finding 2: the diff in [The measured tree](#the-measured-tree) is the file
every `L3r` figure was measured on, and each tree was rebuilt from its diff alone before each measurement. Finding 3:
`BD`'s mutation table is withdrawn with `BD`; the mutations of `L3r` were each built and run on trees rebuilt from
their diffs against `L3r`. Finding 5: `L3r` has no branch clause and no `_holds_capture_row`.
