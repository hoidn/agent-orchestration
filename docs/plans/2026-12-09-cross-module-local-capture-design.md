# Cross-Module Local Capture — Design

Design (role: design; artifact: design document), 2026-12-09, against `main` `4b524528d`. Written on Opus at the
coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12.

**Status: folded into the `0.5.0` batch** (the coordinator's ruling of 2026-12-09 on the first review: the fix does
not land alone under rule 2). The `0.5.0` batch itself still waits on the owner's decision; until the owner takes
it, this fix has no release to land in. Designed, not built; revised after a second review. It is the fix of the
Defect Table rows `cross-module-local-capture-…` of the
[backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md) and of the matching open line of
[specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references), and the
precondition of the parked Task 1 of the [cross-module local identity
design](2026-12-09-cross-module-local-identity-design.md) (Task 1's code is on branch
`worktree-agent-a4f74b150b2fb4123`, tip `a2fe716b1`). Behaviour stays owned by §7.8 and by the backlog plan's Defect
Table and ledger; until the batch merges, `main` behaves as they record. Nothing here is copy-safe source. Every
number comes from the probes and prototypes in [What was run](#what-was-run).

## Decision in brief

1. **Root cause, verified on `main` with controls.** Of the three crash sites only
   `closed/command_templates.py:CommandScopeContext.bind` is this defect, reached two ways. (a) A pure procedure
   of an earlier module is copied from the body its own module already normalized
   (`compiler._compile_stage3_graph`, `resolved_procedures_by_name`); that body's nested expansions carry `let*`
   capture rows naming the procedure's parameter binders, and the copy binds each parameter under a fresh name and
   renames names, not rows (`functions.normalize_resolved_inline_procedure_calls`, `_rename_free_names`), so the
   closed build looks for a binder the copy never binds, or reads a same-named procedure's parameter of the
   caller. (b) A procedure of another module lowered on its own is retained with its parameters at the exported
   type name (`lib::Bx`) while its rows keep the declaring module's name (`Bx`), and `_capture_row` requires equal
   types. In one module neither happens. `closed/names.py:Renamer.ref` (kc, kc3) is the open one-module row
   `effect-literal-argument-bind-proc-local`; `closed/names.py:_unify_type_params` is the twin's shared local
   name, Part N's class.
2. **Recommended: Option B in its batch form (`BD`), in the `0.5.0` batch (rule 3).** A copy drops each stale row
   whose value is a parameter it renamed (the test the one-module expansion applies). It keeps its rows only when
   an `if` or `match` of it (a `cond` is an `if` there) holds a row the copy keeps, one whose value is no renamed
   parameter (the copied-twice class: then the copy keeps `main`'s crash), and even then it drops each stale row
   whose binder the caller binds, `origin` aside (finding 9: the row would read the caller's same-named parameter).
   A row matches a kept owner's own parameter of the same nominal declaration. There is no rule-2 clause, so
   finding 9's wrong value is corrected and its digest moves. Wider variants were set aside for crash → wrong:
   renaming by binder (4), matching any binder of the declaration (44), deleting the reference refusal
   `_binders_readable_in` (16 refused → crash). Option A (copy the unexpanded body) turns right programs refused;
   Option C (alias identities in the closed build) changes three places to reach a program unlike the one-module
   one.
3. **Why not rule 2 (the first review).** The first form, `B1`, kept `main`'s outcome per row and per node and
   measured 830 crash → right and nothing else on the 118,216; the review's 4,814 programs gave it 130 crash →
   wrong and 9 crash-site changes. `main`'s crash is an outcome of the whole program: where one part of a program gives
   finding 9's wrong value and another crashes on a stale row, any fix of the crash exposes the wrong value (review
   finding 5). Only correcting finding 9 makes such programs right, a rule-3 change. `B1w` (both clauses decided
   over the whole copy, rule-2 clause kept) is the documented fallback: crash → wrong 0 on the 118,216 (827 crash →
   right) and on the review's 4,814 (92 crash → right), every other gate 0; only finding 5's class keeps it from 0
   (`f3-composite`: 66 for 76).
4. **Why not the earlier batch form `BB` (the second review).** `BB` kept every row of a copy one of whose
   branches held any capture row. A branch holding finding 9's stale row then kept it, so the copy read the
   caller's parameter, and wherever another part of the program crashed on `main` and `BB` repaired it, the wrong
   value appeared: the review's f5b family (finding 9 in a branch, beside a second part that crashes) gave 40 crash
   → wrong of 48, and `a9-composite-if` 66 for 76. `BD` decides the branch clause over the rows the copy keeps (a
   branch holding only stale rows drops them: f5b 48 crash → right, `b1-alone-if` and `-match` 61, right, where
   `main` gives 51) and drops finding 9's rows in a copy it keeps whole (f5c, 240 programs with a kept row in the
   branch: 192 crash → right and 48 wrong → right; without that drop 160 crash → wrong). The refusal the review
   proposed for the second case turns 60 right programs of f5s refused (the caller passes its parameter's value
   on, which `main` reads right by coincidence).
5. **Batch-form figures** (`BD` against `main`). The 118,216: 872 changed, 856 crash → right (`BB`'s 829, 3 cscb
   `plr1` arm programs and 24 cx `*/pure/{param,field}/ifpure/*` whose branches hold only stale rows) and 16 wrong →
   right with the digest moved. The first review's 4,814: 637 changed, 481 crash → right and 156 wrong → right with
   the digest moved (finding 9 inside branches; `BB` corrected 17). On both, crash → wrong 0, digest moved with the
   value unchanged 0, no crash site changed, every other gate 0. The 844 computed variants: 37 crash → right. The
   backlog module: the three rows of this class right, 508 pass. The second review's programs and this
   revision's: f5b 48 crash → right; f5c 192 crash → right and 48 wrong → right; f5s
   288 crash → right and 72 right with the digest moved (right on `main` by coincidence: the caller passes its
   parameter's value on); `adv.py` and `adv2.py` crash → wrong 0, wrong → right 2 (`b1-alone-*`), 16 crash →
   right; crash → crash with the site moved to `closed/build.py:Definition.resolved_binding_name` for 6
   programs that copy a procedure under the caller's own `if` or `cond` (finding 3's class, named in the change
   list: `main`'s own crash for a copied `let*` alias row under the caller's branch, reached once the stale row
   no longer crashes first).
6. **Composition.** Identity Task 1 (`a2fe716b1`) on `BD`, on `sub.jsonl`: with its guards as built, 1,301
   refused → right and `BD`'s 338 crash → right, refused → wrong 0, kc3's 24 refused → crash as on its branch; with
   the kept-owner guard's first clause narrowed, 1,329 refused → right, the rest the same. None of its guards can be
   deleted yet (each hides a class this fix leaves). `pat2` (`bdf6bffa5`) with `BD` changes exactly `BD`'s 872
   programs, at `BD`'s digests, and none of `pat2`'s own changes. The identity
   design's 23 twin probes and site 3's 209 crashes are `main`'s, so N and K land as designed. Binding-identity
   Task 3 (the second review's `t3.diff`, parked): the batch's outcome is the same in either order; with Task 3
   first, this fix's step is 866 crash → right and nothing else; with this fix first, Task 3's step is its own
   transitions except finding 9's 16 programs, which stay right, and 6 sp programs that this fix builds right and
   Task 3 refuses. Task 3's own 205 right → different are there in either order. The f5b, f5c, f5s and `adv`
   programs give the same outcomes and digests with Task 3 under the fix as without it.

## What was run

Trees, each an export of `main`'s `orchestrator/` (or of a branch's) with a change applied by script. Scripts,
diffs, probes and results are under
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/xmlc/`;
nothing is committed to `orchestrator/`.

| Tree | What it is | Script |
| --- | --- | --- |
| `main` | `4b524528d`; `4b3d304a4` has the same `orchestrator/`. The branch is rebased onto `5e942c1e2`, whose `orchestrator/workflow_lisp/` differs only in diagnostic messages, the no-workflow refusal and the `frozen` manifest key (a row without it keeps its digest); not re-measured | - |
| `F` | Option B's part B: a copied body loses the capture rows whose value is a renamed parameter | `apply_F.py` (`F.diff`) |
| `Fi`, `Fg`, `Fgi` | `F` with the `if` clause, the rule-2 clause, both | `apply_Fi.py`, `apply_Fg.py` |
| `B1` | `Fgi` with B-T narrowed to a kept owner's own parameter: the first form (rule 2), set aside after review | `apply_T2.py` (`B1.diff`) |
| `BB` | `F`, the branch clause decided over the whole copy (`if`, `cond`, `match`: any capture row in a branch keeps every row), no rule-2 clause, B-T narrowed: the earlier batch form, rejected by the second review | `apply_whole.py` (`BB.diff`); `apply_branch.py --all-rows` as a mutation of `BD` |
| `B1w` | `BB` with the rule-2 clause, also decided over the whole copy: the first review's variant, the rule-2 fallback | `apply_whole.py --rule2` |
| `BC` | `F` with the branch clause decided over the rows the copy keeps (a branch holding only stale rows keeps none), B-T narrowed | `apply_branch.py` |
| `BCa`, `BCb` | `BC` refusing a copy kept whole whose stale row names a binder the caller binds (option (a) of the second review); `BCb` not where the argument is a plain read of that binder | `apply_branch.py --refuse`, `--refuse,--passed` |
| `BD` | `BC` dropping, in a copy kept whole, the stale rows whose binder the caller binds, `origin` aside: the batch form, recommended | `apply_shared.py --noorigin` (`BD.diff`) |
| `T3`, `T3BD` | binding-identity Task 3 (`t3-orch.diff`, the second review's `t3.diff`); with `BD` (B-T's line adapted to Task 3's `_capture_row`) | `apply_T2t3.py` |
| `H`, `T`, `HT` | variants set aside: B by binder; B-T matching any binder of the same declaration; both | `apply_H.py`, `apply_T.py` |
| `HT2` | `HT` with B2: `functions._binders_readable_in`'s whole-program refusal deleted | `apply_F2.py` (`HT2.diff`) |
| `A` | Option A: an earlier module's procedure copied from its body before normalization (probes only) | `apply_A.py` (`A.diff`) |
| `pat2` | `main` with `pat2`'s `closed/build.py` (branch `worktree-agent-ae8d0b34673086ba0-pat2`, tip `bdf6bffa5`) | - |
| `t1` | the parked identity Task 1 as built (`a2fe716b1`'s compiler) | - |
| `t1u` | `t1` with every guard removed (`_admitted_local` admits every local that is not a specialization) | `apply_unguard.py` |
| `t1B1`, `t1uB1` | `t1`, `t1u` with `B1` | `mk.sh` |
| `t1B1g`, `t1B1k`, `t1B1p` | `t1B1` less G2; less the kept-owner guard; less the `ProcRef` guard | `apply_guards.py --no-g2`, `--no-kept`, `--no-procref` |
| `t1B1n` | `t1B1` with G2 narrowed to an owner holding an `if` and the kept-owner guard narrowed to its `bind-proc` clause | `apply_narrow.py --g2if --keptbind` |
| `t1B1q` | `t1B1` with the kept-owner guard's first clause narrowed to a capture that is not a parameter or a field of one | `apply_narrow.py --keptparam` |
| `t1BB`, `t1BBq`, `t1uBB` | `t1`, `t1B1q`'s narrowing, `t1u` on `BB` instead of `B1` | `mk.sh` |
| `t1BD`, `t1BDq` | `t1`, `t1B1q`'s narrowing, on `BD` | `mk.sh` |
| `pat2B1`, `pat2BB`, `pat2BD` | `pat2` with `B1`; with `BB`; with `BD` | `mk.sh` |

Families. `all.jsonl`, 118,216 programs: the 114,219 of the cross-module local identity design (`clid/progs.jsonl`:
the union, the Task 3 review and re-review families, `pat2`'s, XL, BK) and 3,997 more from that design's five
review rounds (`clid3/out/rv4.jsonl`: kc, kc2, cx, mac, mac2, ko, g1, g1b and the probes ey, nest, imp, wfo, two;
`clid3/fam/kc3.jsonl`; `rv-clid/nrm.jsonl`). `computed.jsonl`, 844: the kc, kc2 and kc3 programs with the entry's
literal argument computed (`(p 2)` → `(p (+ 1 1))`). `sub.jsonl`, 10,314: the programs refused `proc_ref_unknown`
on `main` (the only ones identity Task 1 can change), the 3,997 review programs and `computed.jsonl`. The review of
this design added `rv-xmlc/progs.jsonl`, 4,814 programs with hand values (`rv-xmlc/gen.py`: owners with one or two
locals capturing a parameter, an alias, two parameters, a hidden or rebound name, in plain, `if`, `match`, `cond`
and nested contexts, reached by 17 kinds of caller), and `rv-xmlc/minimal.py`, the minimal spellings of its
findings. The second review added, under `rv-bb/`, `f5b.jsonl` (`gen_f5b.py`, 48 programs: `lib`'s `P` with a
local capturing `k` read in an `if`, `match`, `cond`, `match` around an `if`, `let*` around an `if`, or plainly;
`m`'s `P`, with a command, calling `(L.P (+ k 10))` directly or through a pure `q`; beside a second part that
crashes on `main`), `adv.py` and `adv2.py` (36 adversarial programs with hand values: chains through a third module,
nested copies, macros, generics, `and`/`or`, the caller's own branch) and `known.jsonl` (the known rows' programs).
This revision added `f5c.jsonl` (`gen_f5c.py`, 240: f5b's shape with a second local `r0`, over a `let*` alias of
`k`, read in the branch, so the branch holds a row the copy keeps; `r1` over `k` outside the branch or in it; `m`'s
`P` calling `L.P` once or twice; with no second part or one of four) and `f5s.jsonl` (`gen_f5c.py … same`, 360: the
same with `m`'s `P` passing its own `k` on, `(L.P k)`, through a `let*` alias or twice, so that `main` reads the
right value through the caller's binder by coincidence wherever no second part crashes).

Each program is built in process on a tree (`clid/../t3r/urun.py`); the programs whose build or digest differs from
`main`'s are built and run with `orchestrator run` on both trees (`measure.sh`) and classified by the columns of
`t3/cmp.py` against each program's hand-computed value and log. `main`'s build of the 114,219 is the identity
design's (`clid/out/main-build.jsonl`, `4b524528d`); a sample of 1,000 rebuilt on this `main` tree differs in
nothing. Probes: `probes/p0.py` (the controls), `p1.py` (the `_unify_type_params` site), `p3.py` (the `if`
programs), `c_p1.py` and `c_p2.py` (the identity design's twin probes), `rows.py` (the backlog module's `observe`
of named rows), `xmng.jsonl` (the second path without a generic) and `uncov.jsonl` (the shapes the first round left
crashing under identity Task 1); tracers `dumpnorm.py` (every normalized body, with its `let*` capture rows and
binder identities), `capdbg2.py` (the binder and type a missing capture row names, and the retained rows),
`rentrace.py` (the closed build's procedure keys and erased formals), `tb.py` (a crash's traceback); `jl.py`
loads a `.jsonl` for them. `runset.sh` builds and runs a few programs on several trees, `trans.py` and
`difflist.py` list build transitions, `extra.py` judges a tree's new builds by another tree's runs at equal digests.
`flat-*.jsonl` (`clid/flatten.py`) writes a two-module program as one module, to tell a defect the change exposes
from one `main` already has in one module.

## Root cause

### The three crash sites are three defects

Each site was traced on `main` with a control: a program that reaches it with no other module's `let-proc` local
resolved, so identity Task 1 plays no part. Probes `p0.py` and `p1.py` (values; `CSC` is a crash at
`closed/command_templates.py:CommandScopeContext.bind`, `ref` the refusal `proc_ref_unknown`):

| Probe | Shape | `main` |
| --- | --- | --- |
| `ctl` (row `cross-module-local-capture-control`) | `lib`'s pure `lo ((k Int))` passes its local `g`, capturing `k`, to the pure `apply1`; `m` runs `(L.lo 2)` | CSC (wanted 7) |
| `ctl-one` | the same in one module | 7, digest `e040a8896f23` |
| `ctl-inproc` | `m`'s procedure `q` calls `(L.lo z)` | CSC |
| `ctl-let` | `lo`'s local captures `(let* ((a k)) …)` instead of `k` | 7 |
| `ctl-eff` | `lo` has a command (lowered on its own, never copied) | 7 |
| `kc2-noloc` | kc2 with `cn`'s local removed: `t`'s pure `p ((v Int))` passes its local `g` (captures `v`) to `lib`'s pure `cn`; `m` runs `(T.p 2)` | CSC (wanted 13) |
| `kc2-noloc-direct` | the same `p` in `m` | 13, digest `0529ef4222ec` |
| `kc3-noloc` | kc3 with `cn`'s local removed: `m`'s `p ((v Int))` passes `(bind-proc (proc-ref g) :y 1)` (`g` captures `v`) to `lib`'s generic `cn` with a command; `run` is `(p 2)` | crash at `closed/names.py:Renamer.ref` (wanted 13) |
| `kc3-noloc-one` | the same in one module | `Renamer.ref` |
| `kc3-noloc-computed`, `kc3-one-computed` | the same, `run` is `(p (+ 1 1))` | 13, 13 |
| XL `plain/arm/refe/twin/via/pure` | `m` and `lib` each define `p` at one position, whose local captures an arm binder `a` (`a.n`) and is passed to the effectful `ape`; `t`'s `q` calls `L.p`; `m` calls `p` and `T.q` | crash at `closed/names.py:_unify_type_params` (wanted 115) |
| `unify-twin-local-removed`, `-shifted`, `unify-no-twin` | the same with `m`'s `p` holding no local, moved one column, or absent | 115 each |

So only the first site is the defect this design fixes. The `Renamer.ref` control crashes in one module and only
with a literal argument: it is the open known row `effect-literal-argument-bind-proc-local`. The
`_unify_type_params` control needs the twin: it is the shared generated name that the cross-module local identity
design's Part N fixes. The brief's premise that each site has a control with "the colliding local removed" holds
for the first two sites (the kc2 and kc3 controls remove `cn`'s local) and not for the third, whose crash goes
away when the colliding local is removed.

### Site 1: a copy of an earlier module's procedure carries capture rows of its own module

The pure-call expansion copies a procedure's typed body into its caller
(`functions.normalize_resolved_inline_procedure_calls`, the `rewrite` branch for a `ProcedureCallExpr`):
`_clone_function_expr` clones `procedure.typed_body.expr`, `_ordered_call_bindings` binds each parameter under a
fresh name (`__pure_procedure_param_…`), and inside `allocator.parameters_renamed(…)` the clone is renamed
(`_rename_free_names`) and rewritten, so the nested calls it holds expand in turn.

Which body is copied depends on where the callee was compiled. `compiler._compile_stage3_graph` normalizes a
module's procedures and workflows against `resolved_procedures_by_name = {**typed_procedures_by_name, **this
module's typed procedures}`. This module's entries are the bodies before normalization; the
program-wide table's entries are the earlier modules' procedures after their own normalization and effect
inference (the same function stores each through `_canonicalize_exported_typed_procedure`, which canonicalizes the
signature only).
So a call within one module copies an unexpanded body, and a call into an earlier module copies an expanded one.

An expanded body keeps its nested expansions' capture rows. When `lib` normalizes `lo`, the call
`(apply1 (proc-ref g) 5)` expands into `apply1`'s body, and `g`'s capture of `k` becomes a `let*` binding
`(__pure_procedure_bound_arg_… k)` whose `binding_capture_sources` row is `(root:k of lib::lo, Int)`
(`functions._static_capture_row`): the closed build is to read `k` from that binder, which `lo`'s own body
binds. `dumpnorm.py` on `ctl`:

```
m's run, after normalization (abridged)
(let* ((__pure_procedure_param_0e7e… 2))            ; the copy's parameter, a fresh let
  (let* (… (__pure_procedure_bound_arg_7d63… <cap root:k@lib::lo> __pure_procedure_param_0e7e…{cap root:k@lib::lo}) …)
    (+ … __pure_procedure_bound_param_…)))
```

The copy renamed the name `k` to the fresh parameter (`functions._rename_free_names` maps names only)
and kept the row. In `ctl-one` the same binding has no row: `m` copies `lo` unexpanded, the nested call expands
inside the copy with `renamed_binders` live, `_read_renamed_argument` reads the bound argument through the fresh
name, and `_static_capture_row` returns None for a value that `_reads_renamed_formal`.

The closed build reads the row as written. `closed/build.py:Builder._prepare_command_owner` → `_command_wcc_body`
→ `command_templates.elaborate_command_scopes` → `wcc/elaborate._elaborate_let_star` →
`CommandScopeContext.bind(capture_source=row)`, whose `CommandScopeContext._capture_row` looks for a
retained binder whose identity equals the row's. `m`'s run binds the copy's parameter as a `let` of a fresh
name, so nothing matches and `bind` raises "command capture has no retained binder in its lexical frame". Where `m`'s frame holds a binder of an equal identity, the row reads it:
`typecheck_proofs.BindingIdentity` compares path, kind, name and ordinal, not `origin` or `owner`, so a
procedure of `m` with the same name and parameter matches. That is the wrong value of the xm
`*/apply1/pure/same-eff/*` programs (`m`'s `lo ((k Int))` calls `(L.lo (+ k 10))`; `main` gives 7, 17 is right),
which binding-identity Task 3, by comparing `origin`, turns into this crash (the cross-module local identity
design's finding 9).

Why the neighbours run: a capture of a `let*` name (`ctl-let`) reads a binder the copied body binds itself, with
its typechecked identity; an owner with an effect (`ctl-eff`) is never copied, so its parameter binder is intact
where it is lowered. The crash needs no reference passed by the caller, which is why
`functions._binders_readable_in` refuses, program-wide, a reference over a renamed parameter
whenever some module other than the binder's writes a `let-proc` local: "that crash needs no reference … `main`'s
refusal of the reference kept such programs from reaching it". It is that refusal that keeps
`cross-module-local-capture-reference`, `-reference-other`, `t4` and `t4b` refused
`proc_ref_binding_parameter_unsupported`.

### Site 1, second path: a procedure of another module lowered on its own, with a record parameter

The same site is reached without a copy. `xm-nongeneric` (`probes/xmng.jsonl`): `lib`'s `lo ((b Bx))` has a
command, so it is lowered on its own, and its local `g` captures `b.n` and is passed to `ape` and to `apply1`;
`m` runs `(L.lo (L.mk 2))`. `main` crashes at `CommandScopeContext.bind`. `capdbg2.py` shows the missing row:
the binder `root:b` of `lib::lo` *is* retained, but with type `RecordTypeRef(name='lib::Bx')`, while the row
says `RecordTypeRef(name='Bx')`, and `_capture_row` requires `row[2] == source_type`. The program-wide table holds
each procedure with its signature canonicalized to the exported type names
(`compiler._canonicalize_exported_typed_procedure`: "downstream specializations and call sites must see the
exported type names"); the rows in its body keep the declaring module's names. Both name one declaration (the same
`RecordDef`). In one module there is no exported name, so the types are equal. The generic spellings (the xm `rec`
and ko `Bx`/`Cx` programs that identity Task 1's kept-owner guard refuses) reach it through the instance another
module makes, which binds `b` at the canonical type too.

### Site 2: a literal argument erases a parameter a `bind-proc`'s capture still reads (`Renamer.ref`)

`kc3-noloc-one` is one module. `run` calls `(p 2)`; the effect-literal fix of 2026-12-07 builds `p` as a
specialization with `value_bindings {v: 2}` (traced in `rentrace.py`: the `ProcedureCallableSpecialization` of
`m::p`), whose key holds the closed value row `v` (`closed/names.py:_definition_key`, the closed-values rows), and
`closed/build.py:Builder._build_procedure` erases every formal named by such a row (`erased_formals`), so `v` is
not in `p`'s names. `p`'s body passes `(bind-proc (bind-proc (proc-ref g) :v v) :y 1)` (`dumpnorm.py`): the
local's capture of `v` is a `bind-proc` argument written by name. The specialization reads the literal for a
captured name and a field of it (`wcc/elaborate._capture_read`, `_compile_time_literal`), not for this argument,
so `closed/names.py:Renamer.ref` raises "unbound source name 'v'". With `run` calling `(p (+ 1 1))` no
specialization is made and the program runs (13); renaming `cn`'s or `p`'s parameter changes nothing. The backlog
row `effect-literal-argument-bind-proc-local` records exactly this ("the local under an argument `bind-proc` keeps
the argument's crash (an authored argument keeps its name read); with an input … it runs"). The kc families reach
it the same way: on `main` kc has 44 and kc2 24 `Renamer.ref` crashes, and their spellings with a computed argument
(`computed.jsonl`, 844 programs) have none. kc3 bypassed identity Task 1's `ProcRef` guard because the hazard is in
the caller (`p`, specialized for its literal), not in the type of `cn`'s parameters: kc3's 24 refused → crash on
identity Task 1 are the shapes where `cn` takes the reference as a type parameter `F` and `p` passes a `bind-proc`.

### Site 3: a twin's shared local name (`_unify_type_params`)

`closed/names.py:_procedure_reference_key` → `_unify_type_params` raises "resolved signature changes a nominal
variant case": `m`'s `p` and `lib`'s `p`, written at one line and column, name their locals
`%let-proc.p.r.<one hash>` (`procedures.let_proc_generated_name` holds no module), so the specialization made for
one module's local serves the other, whose captured arm binder is of the other module's `U`. Moving the twin one
column, or removing its local, makes the program right; nothing about captures of parameters is involved. On
`main` 209 of the 118,216 programs crash here; each of the 190 among the identity design's 114,219 (nr 124, sp 60,
xl 6) has a procedure (164) or a workflow (26, `run` with the local) of one name in two modules. Part N of the
cross-module local identity design (the module in the local's name) is the fix; under identity Task 1 its guard G3
keeps the generic spelling refused. No option below changes this site (every tree gives `main`'s 209).

## Options

Each option is judged on: digests (versioning rule 2, which admits only source refused before and moves no
identity of source that compiles, or rule 3, a moved identity with resume refused and a compatibility-table row:
[Targets and identity](../../specs/versioning.md#targets-and-identity)), resume, the closed program's capture
routes, and complexity.

### Option A — copy the body as it was before normalization

Keep each module's procedure bodies from before normalization program-wide, and copy an earlier module's procedure
from that body (`apply_A.py`: 8 lines in `compiler.py`, `resolved_procedures_by_name` taking the kept body). The
nested calls then expand inside the copy with the renamed parameters live, as in one module.

- Measured on the probes, on `main`: `ctl`, `ctl-inproc`, `kc2-noloc` and `ctl-let` are refused
  `proc_ref_unknown`; `ctl-let` builds right on `main`, so right → refused. The unexpanded body names its module's
  `let-proc` locals and specializations by generated name, which the copying module's catalog does not hold (the
  refusal identity Task 1 exists to lift). On `t1u` (identity Task 1, no guards) `ctl`, `ctl-inproc` and
  `kc2-noloc` are right, and `ctl-let` and `kc2-loc` are refused `proc_ref_binding_parameter_unsupported`: the
  re-expansion runs the copying module's refusals (`_binders_readable_in`) on the other module's body.
- Digests: generated `let*` names are not digest inputs (under Option B `ctl` takes `ctl-one`'s digest with other
  names), so the copy itself moves none; but every refusal an earlier module's body passed is decided again in the
  copying module, with its catalog (the identity design's finding 7: `procedure_call_unknown` for a callee the
  copying module cannot see). Right → refused breaks rule 2 and is not a rule-3 move.
- Resume: programs that compiled stop compiling; recorded runs of them could not be resumed by any later release.
- Capture routes: none new; the copy is lowered as in one module.
- Complexity: small code, a large surface: it needs identity Task 1 and visibility of other modules' private
  procedures. Rejected.

### Option B — drop a copy's stale rows, keep a copy whole only for a kept row in a branch, and match a kept owner's parameter by declaration (recommended, batch form)

Four parts, each a small change at the place the defect is made (`BD.diff`, 86 lines with comments):

- **B, the stale rows (`functions.py`).** After a copied body is renamed and rewritten (the `rewrite` branch,
  after the `parameters_renamed` block), `_without_renamed_parameter_rows` removes the capture row of every `let*`
  binding whose value is a parameter the expansion renamed (`_reads_renamed_formal`): the criterion
  `_static_capture_row` applies where it makes a row. The value then reads the copy's fresh parameter by name, as
  in one module (`apply_F.py`).
- **The branch clause, decided over the rows the copy keeps (`functions.py`).** `_without_stale_rows` keeps the
  copy's rows when an `if` or `match` of the copied body holds a row the copy keeps (`_holds_kept_row`: a capture
  row whose value is no renamed parameter, such as a local's capture of a `let*` alias), so that copy keeps
  `main`'s crash. Two copies of one body in one frame bind equal identities, and a kept row read in a branch reads
  the later copy's binder: on `main`, with no parameter row to crash first, `cx-let-only-two-calls` (a local
  capturing a `let*` alias, under an `if`, `lib`'s `p` called twice from `m`'s `run`) gives 35 where 109 is right,
  and in one module the same program is refused `proc_ref_binding_parameter_unsupported`: the class of the open row
  `local-if-match-procedure-copied-twice`. Dropping only some of such a copy's rows exposes it (first review,
  findings 3 and 4 below). A branch that holds only stale rows does not keep the copy whole: those rows read a
  parameter, which the copy binds under a fresh name, so dropping them reads it by name as in one module (second
  review, finding 1 below). `cond` reaches the expansion as an `if`: the `f2-cond` and `f2-if` spellings build one
  closed program, and the clause without `CondExpr` gives the same outcomes, so the `if` test covers it.
- **Finding 9's rows in a copy kept whole (`functions.py`).** Where the branch clause keeps the copy's rows, it
  still drops each stale row whose binder is, `origin` aside, among the binders the body being normalized binds
  (`frame_binders`: on `main` that row would read a same-named parameter of the caller, finding 9's wrong value).
  The row's value then reads the copy's own parameter; every other row is kept, so `main`'s crash stays where no
  binder of the caller matches. `origin` is set aside so that the test still finds the caller's binder once
  binding-identity Task 3 makes identities compare `origin` (on `main`, where they do not, the outcome is the
  same; see [Composition](#composition)). `frame_binders` holds `None` for a binding with no identity, which the
  comparison skips (the first prototype crashed on it in the backlog row
  `let-proc-arm-binder-if-condition-passed-other-module`). `_without_renamed_parameter_rows` takes the set of
  binders whose rows it may drop; `_without_stale_rows` and `_holds_kept_row` are 8 lines without their docstrings
  (`apply_branch.py`, `apply_shared.py --noorigin`).
- **B-T, a kept owner's parameter (`closed/command_templates.py`).** `CommandScopeContext._capture_row` also
  matches a retained binder whose type differs from the row's when the binder is a procedure parameter (`kind`
  `root`) written in the row binder's file (`origin`) and both types name one nominal declaration (the same
  `definition`): `Bx` in the rows of `lib::lo`, `lib::Bx` on its retained parameter (the second path above).
  `apply_T2.py`: one predicate of 4 lines.

There is no rule-2 clause. A stale row whose binder has an equal identity among the binders the body being
normalized binds (`frame_binders`: a same-named procedure of the copying module with a parameter of the same name)
is dropped in every copy, kept whole or not, so the value reads the copy's own parameter: finding 9's wrong value
is corrected and its digest moves, which is why the fix belongs to the `0.5.0` batch (rule 3).

**The first recommendation and the first review.** The first form of this design (`B1`, under rule 2) decided its two
keep clauses per row (the rule-2 clause: keep a row whose binder the caller binds) and per node (keep the rows
under an `if`). It measured 830 crash → right and nothing else on the 118,216, but `main`'s crash is an outcome of
the whole program, and the review's 4,814 programs (`rv-xmlc/gen.py`, with hand values; minimal spellings in
`rv-xmlc/minimal.py`) gave 130 crash → wrong and 9 crash-site changes:

- **Finding 2** (`f1`): `lib`'s `P ((k Int) (j Int))` has a local capturing both; `m`'s own `P ((k Int))`, with a
  command, calls `(L.P (+ k 10) 3)`. The rule-2 clause keeps `k`'s row (it reads `m`'s `k`) and drops `j`'s: 81
  for 91, where `main` crashes on `j`'s row.
- **Finding 3** (`f2-if`, `f2-match`, `f2-cond`): `lib`'s `P` has a local `r0` capturing a `let*` alias of `k`,
  used in an `if`, `match` or `cond`, and a local `r1` capturing `k` outside it; `m` copies `P` twice. The per-node
  clause kept `r0`'s row (under the `if`, which a `cond` becomes) and dropped `r1`'s, exposing the copied-twice
  class: 26063 for 26100. A `match` was not covered at all, with the same result.
- **Finding 4** (`f4-twiceif`): the same `P` copied twice under an `if` of the caller: the crash moves to
  `closed/build.py:Definition.resolved_binding_name` (9 programs).
- **Finding 5** (`f3-composite`): `m`'s `P` (with a command, kept) reads its own `k` through the copied `L.P`'s
  stale row, finding 9's wrong value (51 for 61), while `lib`'s `Q`, copied into `run`, crashes on `main`. Any fix
  of `Q`'s crash exposes the wrong value elsewhere in the program (66 for 76); no clause that keeps `main`'s
  outcome per copy can prevent it. Correcting finding 9 (no rule-2 clause) makes it right.

The earlier batch form `BB` answered findings 3 and 4 by deciding the branch clause over the whole copy, with
`cond` and `match` covered, and findings 2 and 5 by deleting the rule-2 clause. `B1w`, the first review's variant
that decides both clauses over the whole copy and keeps the rule-2 clause, is the
[rule-2 fallback](#fallback-b1w-under-rule-2).

**The second review.** It rejected `BB` (its own gate table on the 118,216 and the 4,814 matched this design's):

- **Finding 1** (blocking). `BB`'s clause kept every row of a copy whose branch held any capture row, finding 9's
  stale row included, so the copy read the caller's same-named parameter, and where another part of the program
  crashed on `main` and `BB` repaired it, the wrong value appeared: `a9-composite-if` (`lib`'s `P ((k Int))` reads
  a local capturing `k` inside an `if`; `m`'s own `P`, with a command, calls `(L.P (+ k 10))`; `run` also calls
  `lib`'s `Q`, which crashes on `main`) gave 66 where 76 is right, and the f5b family 40 crash → wrong of 48.
  `b1-alone-if` and `-match` (the same without `Q`) gave 51 on `main` and on `BB` at one digest: `BB` did not correct
  finding 9 inside a branch. `BD`'s branch clause looks only at the rows the copy keeps, so a branch holding only
  finding 9's stale row no longer keeps the copy whole: f5b 48 crash → right, `a9-composite-if` and its `match` and
  three-module spellings 76, `b1-alone-if` and `-match` 61. Where the branch also holds a kept row (f5c), the
  copy stays whole, and the clause alone (`BC`) keeps finding 9's row there: 160 crash → wrong of 240. `BD` drops
  that row in the kept copy as well: 192 crash → right and 48 wrong → right.
- **Finding 2** (order). With Task 3 on top of `BB`, `a9` went crash → crash and `b1` wrong → crash; with `BB`
  before Task 3, the state between the two merges held finding 1's crash → wrong. "Lands in either order" was
  wrong. For `BD`, see [Composition](#composition).
- **Finding 3** (crash sites outside the families). A branch-free copy under the caller's own `if` or `cond`
  moves `main`'s crash from `CommandScopeContext.bind` to `closed/build.py:Definition.resolved_binding_name`, even
  with one copy (`c3-if-once`: `(if (> 1 0) (L.P 40) 0)`; also `a3-caller-if-plain`, `a4b-chain-midif-twice`,
  `c1-then-else`, `c4-cond-twice`, `c5-if-false-branch`). Its root is `main`'s own crash on a copied `let*` alias
  row under the caller's branch (`c7-if-twice-aliasonly` crashes there on `main`): once the stale row no longer
  crashes first, the alias row does. The clause looks at the copied body, not at the frame the copy lands in. `BD`
  gives the same moves (crash → crash); they are named in the change list, not fixed: telling where a copy lands
  is a second criterion, and the crash it would keep is the same program's.
- **Finding 4.** `_without_stale_rows` took `frame_binders` and did not use it. `BD` uses it for finding 9's rows.

The review proposed three ways to close finding 1: (a) refuse, or force a crash for, a copy kept whole whose stale
row names a binder of the caller; (b) handle branches so that stale rows in them are dropped correctly; (c) make
the fix depend on Task 3 and merge the two together. `BD` is (b) for a branch that holds only stale rows, and
drops finding 9's rows in a copy it keeps whole instead of refusing it:

- (a), measured as `BCa`, closes f5c (160 crash → refused, 40 wrong → refused) but turns 60 programs of f5s that
  are right on `main` refused: `m`'s `P` passes its own `k` on, so the row that reads the caller's `k` reads the
  right value by coincidence. Exempting a call that passes the same-named parameter as a plain read (`BCb`) still
  refuses 40 of them (through a `let*` alias of `k`, or through a pure procedure of `m`): the value cannot be
  compared at compile time. Right → refused is not acceptable.
- (c), measured as `T3BC` (Task 3 with the clause alone), turns f5c's 200 kept copies into crashes (160 crash →
  crash, 40 wrong → crash) where `BD` makes them right, and Task 3 is parked after three attempts; tying this fix
  to it would park it too.
- Dropping finding 9's row in a kept copy changes only that row's read, from the caller's binder to the copy's
  own parameter, which is that row's right value; the copy's other rows are kept, so the copied-twice crash is
  kept wherever no binder of the caller matches. Finding 9 needs a caller that is a procedure lowered on its own
  (a pure caller is copied and binds fresh names: `b4-composite-if-purecaller` crashes on `main`), and f5c's
  programs that copy `L.P` twice into such a caller show no copied-twice wrong value there (`main` gives 100111
  for 100121: both copies' alias reads are right and only finding 9's row is off; `BD` gives 100121, and 100136
  beside a second part, right).

Measured against `main`: B alone and its first-form clause variants (`F` on the 118,216; the variants on the 624
programs `F` changes, which hold every program they can change, since each clause only keeps rows `F` drops); the
first form `B1`; the earlier batch form `BB`; the batch form `BD`; the fallback `B1w`. "Review" is the first
review's 4,814 programs (`rv-xmlc/progs.jsonl`, `B1`'s row as the review measured it).

| Tree | set | changed | crash → right | wrong → right (digest moved, value corrected) | digest moved, value unchanged | crash → wrong | other columns |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `F` | 118,216 | 624 | 604 | 16 | 0 | 4 | 0 |
| `Fi` | 118,216 | 588 | 572 | 16 | 0 | 0 | 0 |
| `Fg` | 118,216 | 606 | 602 | 0 | 0 | 4 | 0 |
| `Fgi` | 118,216 | 570 | 570 | 0 | 0 | 0 | 0 |
| `B1` | 118,216 | 830 | 830 | 0 | 0 | 0 | 0 |
| `B1` | review | 328 | 189 | 0 | 0 | 130 | 9 crash sites changed |
| `BB` | 118,216 | 845 | 829 | 16 | 0 | 0 | 0 |
| `BB` | review | 202 | 185 | 17 | 0 | 0 | 0 |
| `B1w` | 118,216 | 827 | 827 | 0 | 0 | 0 | 0 |
| `B1w` | review | 92 | 92 | 0 | 0 | 0 | 0 |
| `BD` | 118,216 | 872 | 856 | 16 | 0 | 0 | 0 |
| `BD` | review | 637 | 481 | 156 | 0 | 0 | 0 |

"Other columns" are right on `main` then different, refused → crash or wrong, refusal code changed, builds but fails
at run, log differs and crash site changed.

The second review's families and this revision's, built and run on each tree (`runset.sh`, `lost.py`; outcomes
against the hand values; `main` gives f5b 48 crashes, f5c 192 crashes and 48 wrong, f5s 288 crashes and 72 right,
and on `adv.py` with `adv2.py` 30 crashes, 2 wrong and 6 refusals):

| Tree | f5b (48) | f5c (240) | f5s (360) | `adv.py`, `adv2.py` (38) |
| --- | --- | --- | --- | --- |
| `BB` | 40 crash → wrong, 8 crash → right | - | - | 4 crash → wrong (`a9`, `a9b`, `a9c`, `b3`: 66), `b1-*` wrong at `main`'s digest |
| `BC` | 48 crash → right | 160 crash → wrong, 40 wrong at `main`'s digest, 40 → right | - | as `BD` |
| `BCa` | - | 160 crash → refused, 40 wrong → refused, 40 → right | 60 right → refused, 240 crash → refused, 48 crash → right | - |
| `T3BC` | - | 160 crash → crash, 40 wrong → crash, 40 → right | - | - |
| `T3` | 48 crash → crash | 192 crash → crash, 48 wrong → crash | 288 crash → crash, 72 right → crash | 30 crashes unchanged, `b1-*` wrong → crash |
| `BD` | 48 crash → right | 192 crash → right, 48 wrong → right | 288 crash → right; 72 right, digest moved | 16 crash → right, 2 wrong → right; 6 crash sites moved (finding 3), 8 crashes and 6 refusals unchanged |
| `T3BD` | 48 crash → right | as `BD`, at `BD`'s digests | as `BD`, at `BD`'s digests | as `BD`, at `BD`'s digests |

`BCb` (the refusal not where the caller passes the same-named parameter as a plain read) refuses 40 of f5s's 72
right programs. f5s's 72 programs that are right on `main` stay right on `BD` with their digest moved: `main`'s
copy reads the caller's `k`, whose value the caller passed on, and `BD`'s reads its own parameter, the one-module
program. No compile-time test can keep `main`'s digest for all of them (the value passes through a `let*` alias or
a pure procedure of `m`), and Task 3 alone crashes all 72; they are listed under the rule-3 entry with finding 9's
corrected programs. The counts take the mac2 programs `{gen,plain}/param/pure/before` as
right at 114: their hand value, 115, is wrong (the generator adds 1 for `t`'s `q`, but that variant's `q` is
`(+ (Z.filler 0) (L.p k))`; `Z.p 7` gives 24 and `T.q 40` gives 90).

`BD`'s changes by family on the 118,216: xm 424 (408 crash → right, the 16 finding-9 programs wrong → right), cx
162, the union's cscb 125 (the same programs counted in ccf, csc3 and t2impl) and elf3 87, ko 84, kc2 37, sp 12, lpv
11, xl 10, g1b 8, g1 4, mac2 4, mac 2. It is `BB`'s 845 and 27 more, all crash → right: the 3 cscb `plr1:*|arm|*`
programs `BB` gave up (a `match` of the copy holds only a stale row) and 24 cx `*/pure/{param,field}/ifpure/*`
(a local capturing the parameter read under an `if`). On the first review's 4,814: r 129, t1 100, t2 36, t3 372.
Against `B1`, `BB` gave up the same 3 cscb programs and the deleted rule-2 clause added the 16 finding-9 xm programs
and 2 xm `rec` `same-eff` programs (crash → right); `B1w` is `B1` less the same 3. Every crash → right is a
`CommandScopeContext.bind` crash: `main`'s 7,397 such crashes on the 118,216 become 6,541 on `BD` (6,568 on `BB`,
6,570 on `B1w`), and site 3's 209 and the 227 `Definition.resolved_binding_name` crashes are unchanged. On
`computed.jsonl` (844) the 37 kc2 programs go from crash to right on `BD`, `BB` and `B1w`, and nothing else
changes. The backlog module on `BD` (as on `BB` and `B1w`): 508 pass and 3 fail, the three rows of this class now
right (`-control`, `-input-other`, `c-mod-lib-local-input`); the identity design's 23 twin probes give `main`'s
outcome and digest on `BD`. `B1`'s changes by family were xm 406, cx 138, cscb 125, elf3 87, ko 84, kc2 37, sp 12,
lpv 11, xl 10, g1b 8, g1 4, mac2 4, mac 2; the per-node `if` clause of the first form gave up 36 cx `*/ifpure/*`
programs (32 crash → right and the 4 crash → wrong of `F`).

Three wider variants were measured and set aside, each for crash → wrong:

- **B by binder (`H`, `apply_H.py`).** Instead of the value test, drop every row whose binder has an entry in the
  live map of renamed binders and rename the value's names whose `capture_origin` is that binder. It also builds
  elf3 `lp-rebound` (a captured parameter hidden by a later `let*` of the owner) and cscb `L7/param/pure-let-u`
  (a parameter read inside a computed value), but turns 4 cscb `L7/*/pure-let-u/beside-arg/pure/*/cross` programs
  from crash to wrong (173 for 115): `lib`'s `p ((v Int))` passes its local `g` (capturing `v`) and
  `(bind-proc (proc-ref add) :n v)` to `cn`, whose body binds `v` in a `let*`. In `lib`'s expanded body the
  `bind-proc`'s bound argument reads `v` by name, with no row, under `cn`'s `let*`; the copy does not rename it (it
  is not free there), so once `g`'s row stops crashing the program reads `cn`'s `v`. In one module the program is
  right (115): the nested call expands inside the copy with the fresh name. The value test keeps `g`'s row,
  because the copy left its value unrenamed, and with it `main`'s crash.
- **B-T unnarrowed (`T`, `apply_T.py`).** Matching any retained binder of the same declaration turns 44 programs
  from crash to wrong: 40 t2gen/rv-t2 `guard` and `mixed` programs (`*/tail/tail/True/*`, 138 for 105: `m`'s and
  `lib`'s same-named `p` each match on their own `U` and capture the arm binder `a`; a row of `m`'s `a` reads the
  copied `lib` `p`'s `a`, of equal identity) and 4 cx `*/pure/alias/ifpure/*` (29 for 66: the copied-twice class
  through a `let*` alias), and moves 12 ko `Cx/reclet/*/plain` crashes to
  `closed/build.py:Builder._prepare_reference_capture` ("retained reference capture has no current lexical or
  creation owner"; one module builds). The narrowed match takes only a parameter of the owner being lowered, which
  a copy never retains (it binds fresh names) and a same-named procedure of another module does not share
  (`origin`).
- **B2, the reference refusal deleted (`apply_F2.py`).** The whole-program test of
  `functions._binders_readable_in` refuses a reference over a renamed parameter wherever some other module writes
  a `let-proc` local; its docstring names this crash as its reason. Deleted on top of `H` and `T`, it builds
  `cross-module-local-capture-reference`, `-reference-other`, `t4` and `t4b` at their wanted 27, 27, 19 and 27, and
  24 xl, cx, mac, mac2 and kc2 programs right, but it hides more than this crash: 12 cscb
  `X8/lib/*/other/*/pure-v/name/param` go from refused to a `CommandScopeContext.bind` crash (`m`'s `other ((v
  Int))` passes `(bind-proc (proc-ref add) :n v)` to `lib`'s `cn ((f …) (v Int))`, the shape of the open row
  `bound-argument-consumer-parameter`; the one-module spelling crashes on `main` too), 4 cx `*/pure/*/ifpure/withown`
  go to the `if` clause's kept crash, and 1 xl program changes its refusal code (`proc_ref_unknown`). It waits for
  those classes' fixes.

- Digests: the programs in which a copy read a same-named binder of the caller move: 16 of the 118,216 and 156 of
  the first review's 4,814, each with its value corrected, and f5s's 72, whose caller passed the same value on, with
  the value unchanged; no other digest of a program that compiles moves. The
  repaired copy is the one-module program: `ctl` builds at `ctl-one`'s digest `e040a8896f23`, `kc2-noloc` at
  `kc2-noloc-direct`'s `0529ef4222ec`.
- Resume: a recorded run of a finding-9 program cannot be resumed across the move (rule 3, `v0.4.0` the last
  release that resumes it); every other changed program crashed at build on `main`, so no run of it exists.
- Capture routes: none added. The copy reads the parameter by name, so the closed program holds no capture slot
  for it, exactly as the one-module program; B-T changes which retained binder a row may match, not the routes.
  `pat2` is a different mechanism (Option C).
- Complexity: three helpers beside `_static_capture_row`, whose criterion the row filter repeats; one predicate in
  `_capture_row`.

### Option C — bind the copy's parameter under the identity its rows name

The expansion records, on each formal binding of a copy, the parameter binder it stands for, and the closed build's
`CommandScopeContext._capture_row` matches a retained binding by that alias, so a stale row finds the copy's
parameter.

- It needs the alias to survive the stage-3 typecheck of the normalized body, which stamps fresh `let` identities
  on it (`[let:__pure_procedure_arg_…]` in `dumpnorm.py`), a new field on `let*` bindings or on WCC operands, and a
  match rule in the closed elaboration: three places (expansion, typecheck stamping, closed elaboration) where
  Option B touches one.
- The cross-module copy would then lower to a capture read where the one-module program reads a name: a closed
  program, and digest, different from the one-module spelling's, for no difference in meaning.
- Digests: none for programs that crash today; where the copying module binds an equal identity (finding 9), the
  innermost alias is found first and the value is corrected, the same rule-3 move as Option B's batch form.
- Capture routes: this is the shape of `pat2`'s mechanism (a value read from a slot found under the passing
  parameter's path), applied to `let*` rows. `pat2` itself does not cover this crash: its change routes a
  reference's bound value through a kept callee's capture slot (`closed/build.py:Builder._prepare_reference_capture`,
  `owner_path`), and the `pat2` tree gives `main`'s crash on `ctl`, `ctl-inproc` and `kc2-noloc`.
- Not prototyped: Option B reaches the one-module program with less code in one file, and Option C's only
  difference is a program that differs from the one-module one.

## Recommendation

Option B in its batch form (`BD`), one task in the `0.5.0` batch (rule 3), beside N, K, binding-identity Task 3,
`pat2` and the parked identity Task 1. The batch waits on the owner's decision.

- It makes a cross-module copy the one-module program where the copy's rows read a renamed parameter, ends the
  second path for a kept owner's own parameters, and corrects finding 9's wrong value, inside a branch of the
  copy as well (`b1-alone-if` and `-match`: 61, where `main` gives 51). Where a branch of the copy holds a row the
  copy keeps, it keeps `main`'s crash, so the copied-twice class stays a crash and not a wrong value; finding 9's
  rows in such a copy are still dropped.
- Finding 9's branch programs, honestly: corrected where the branch holds only the stale row (f5b and `b1`) and
  where it also holds a kept row in a caller lowered on its own (f5c); not otherwise. The families hold no program
  that copies a procedure twice into a caller binding an equal identity and reads a kept row wrong there; such a
  program, if one exists, would keep the copied-twice wrong value, and with a second part that crashes on `main`
  it would be a crash → wrong that no family has shown.
- Order against binding-identity Task 3 (see [Composition](#composition)): the batch's outcome is the same in
  either order. With Task 3 first, this fix's step is 866 crash → right and nothing else. With this fix first,
  Task 3's step is Task 3's own transitions, except that finding 9's 16 xm programs stay right (Task 3 alone
  crashes them) and 6 sp programs this fix builds right are refused by Task 3 (as Task 3 alone refuses them from
  `main`'s crash): Task 3's gate would list them as right → refused. Task 3 has its own 205 right → different
  either way. Landing this fix first is the recommendation; Task 3 is parked.
- The branch clause goes with the fix of the copied-twice class (`local-if-match-procedure-copied-twice`): two
  copies of one body in one frame must not bind equal identities, or a row must read the copy's own binder. That
  fix is not designed here.
- Finding 3's crash-site class stays: a copy under the caller's own `if` or `cond` whose stale row crashed first
  on `main` now crashes at `Definition.resolved_binding_name` on its `let*` alias row (crash → crash, named in the
  change list; under the caller's `match`, `a3-caller-match-plain` builds right). Keeping `main`'s site would need
  the clause to test where a copy lands, a second criterion for the same crash.
- B2, the by-binder criterion and the wider B-T wait for the classes they expose (above): the copy renaming every
  read of a parameter, and identities that tell copies and modules apart.
- If the batch is not taken, the [fallback](#fallback-b1w-under-rule-2) `B1w` can land alone under rule 2 only with
  its finding-5 programs accepted as crash → wrong, which the coordinator's rule forbids; it stays documented, not
  recommended.

### Fallback: B1w under rule 2

`B1w` is B with both keep clauses decided over the whole copy and B-T narrowed (`apply_whole.py --rule2`): a copy
keeps every row when a branch of it holds a row, or when any of its stale rows names a binder the caller binds with
an equal identity. It moves no digest of a program that compiles. Measured: on the 118,216, 827 changed, all
crash → right (the two mac2 programs at 114), every gate 0; on the review's 4,814, 92 changed, all crash → right,
every gate 0; on the computed variants, 37 crash → right; the backlog module as on `BB`. Nothing in either family
keeps its crash → wrong from 0. Finding 5's program does (`f3-composite`: 66 for 76), and its class cannot be
excluded by any clause that decides per copy: a program in which finding 9's wrong value, which `main` gives, sits
beside a copy that crashes on a stale row. Against the batch form `BD`, `B1w` gives up 45 programs of the 118,216
(the 16 of finding 9, 2 xm `rec` `same-eff`, the 3 cscb and 24 cx programs whose branches hold only stale rows) and
545 of the first review's 637 (finding 2's shapes and finding 9 inside branches among them). It stays documented,
not recommended.

### Composition

**Identity Task 1** (`a2fe716b1`'s code), on `sub.jsonl` (10,314 programs), the changed programs built and run
against `main`. On the batch form `BD` (and, for comparison, on the earlier `BB`):

| Tree | changed | refused → right | crash → right | refused → crash | refused → wrong | refusal code changed | other columns |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `t1BD` (guards as built) | 2,013 | 1,301 | 338 | 24 (kc3, `Renamer.ref`) | 0 | 350 | 0 |
| `t1BDq` (kept-owner guard's first clause narrowed) | 2,053 | 1,329 | 338 | 24 | 0 | 362 | 0 |
| `t1BB`, `t1BBq` | 1,989, 2,029 | 1,301, 1,329 | 314 | 24 | 0 | 350, 362 | 0 |

Crash → right counts the two mac2 `*/param/pure/before` programs at 114. `t1BD` is identity Task 1 on `main`
(`t1`: 1,301 refused → right, 350 refusal codes changed, kc3's 24 `Renamer.ref` crashes) plus the batch form's 338
programs of `sub.jsonl` (`BB`'s 314 and 24 cx `ifpure` programs), nothing else; `t1BDq` adds the 28 xm `rec` and ko
`Bx`/`Cx` direct programs the narrowed clause admits, all right. The 16 finding-9 programs are not in `sub.jsonl`
(they build on `main`); on the 118,216 the batch form moves them with identity Task 1 or without it, since identity
Task 1 changes only programs refused `proc_ref_unknown` on `main`.

Each guard against the defect it hides, measured on the first form `B1` (build outcomes on `sub.jsonl`; the
programs `t1B1`, `t1B1q` and `t1B1n` newly build all run right, measured on `t1B1n` and judged at equal digests for
the others). The batch form differs from `B1` on `sub.jsonl` in nothing identity Task 1 admits: `t1BB` and `t1B1`
give the same build outcome and digest for every program, and `t1BD` differs from `t1BB` only in the 24 cx
`ifpure` programs, crash → builds as on `BD` alone.

| Tree | refused → builds | refused → crash | what the removed guard hid |
| --- | --- | --- | --- |
| `t1B1` (guards as built) | 1,301, all right | 24 (kc3, `Renamer.ref`) | - |
| `t1B1q` (kept-owner clause narrowed) | 1,329, all right | 24 | nothing: the 28 more are xm `rec` and ko `Bx`/`Cx` direct, right |
| `t1B1g` (less G2) | 1,938 | 67 | 43 `CommandScopeContext.bind`: elf3 `lp-rebound` outside an `if` 15, elf3 `*/if/pure` 20, cscb `L7/*/pure-let-u` 8 |
| `t1B1k` (less the kept-owner guard) | 1,371 | 72 | 40 `CommandScopeContext.bind` (ko `Bx`/`Cx` `alias`, `alias-call`, `reclet`), 8 `Renamer.ref` (ko `Int/*/bind`) |
| `t1B1p` (less the `ProcRef` guard) | 1,810 | 64 | 40 `Renamer.ref` (kc2 `procref/kept` 24, kc 12, elf3 and ey 4) |
| `t1B1n` (G2 to an owner with an `if`, kept-owner guard to its `bind-proc` clause) | 1,925, all right | 67 | the 43 of `t1B1g` |
| `t1uB1` (no guard) | 3,762: 3,712 right, 50 wrong (48 xm `same-eff`, finding 9's class that `B1`'s rule-2 clause keeps, right on the batch form; 2 g1/g1b loop arm binders) | 278 | 129 `CommandScopeContext.bind`, 120 `Renamer.ref`, 18 `_Checker._require_type`, 6 `Definition.resolved_binding_name`, 5 `_unify_type_params` |

On every tree Task 1's own 314 programs of `sub.jsonl` go from crash to right, and identity Task 1's own refusal
code changes (350 with its guards as built) are as on its branch: `t1B1` is `t1` (identity Task 1 on `main`) plus
those 314, with nothing else different. "All right" is from runs: every program that newly builds on `t1B1`,
`t1B1q` and `t1B1n` runs to its wanted value (refused → wrong 0; `t1B1n` measured, the others at the digests
`t1B1n` ran). The six mac2 `*/call/before` programs `t1uB1` builds count right at the corrected oracle (114 and 69),
like the two of `B1`.

- **G2** (a copied owner's local capturing its parameter, or a field of it) hides site 1. This fix builds the plain
  shape right, so G2 refuses programs it would build right (without it 637 more build; the 578 of them run are
  right); but it also hides three shapes the fix leaves crashing: a captured parameter the owner binds again before
  the call (elf3 `lp-rebound`, 15), a parameter read inside a computed `let*` value (cscb `L7/*/pure-let-u`, 8),
  and a local referenced under an `if` (elf3 `*/if/pure`, 20, the copied-twice class). G2 stays until the
  by-binder criterion can land (a copy that renames every read of its parameter); narrowing it to the shapes above
  is possible but is a second shape guard.
- **The kept-owner guard** (a generic owner lowered on its own: a capture that is not a scalar parameter beside a
  `%proc-ref-call.`, or any capture in an owner that writes `bind-proc`) hides site 1's second path and site 2.
  With B-T, a capture of a record parameter or of its field is right, so the first clause narrows to "a capture
  that is not a parameter or a field of one" (`t1B1q`: 28 more build, all right, nothing more crashes). Captures
  through a `let*` alias of a record (ko `Bx`/`Cx` `alias`, `alias-call`, `reclet`, 40) still crash, and the
  `bind-proc` clause hides site 2 (ko `Int/*/bind`).
- **The `ProcRef` guard** hides site 1 where the owner is copied (kc2's `CommandScopeContext.bind`, fixed here)
  and site 2 where it is kept (kc's and kc2's `Renamer.ref`, 40 programs without the guard). kc3 shows a `ProcRef`
  parameter was never the condition: the hazard is a caller specialized for a literal argument passing a `bind-proc`
  over its capturing local, whatever the callee's parameter types. It goes when
  `effect-literal-argument-bind-proc-local` is fixed; until then it stays, and kc3's 24 refused → crash stay with it
  (identity Task 1's open finding, on every tree).
- **G3** hides site 3 (the twin name): it stays until N, as designed. **The arm and `if` guards** hide their own
  classes (an arm binder hidden inside an inner arm; a local referenced under an `if`, which is also this fix's branch
  clause): they stay.

So identity Task 1 lands on the batch form with its guard set unchanged (`t1BD`) or with the kept-owner guard's
first clause narrowed (`t1BDq`); none of its guards can be deleted yet. Unguarded (`t1uB1`: 278 refused → crash, 50
refused → wrong) it still exposes site 2, site 3, the arm and `if` classes, the three G2 shapes and the kept owner's
`let*` aliases. Of the 50 wrong, the earlier batch form corrects 48: on the unguarded tree with `BB` (`t1uBB`, run
on those 56 programs) the 48 xm `same-eff` programs are right, the six mac2 `*/call/before` give the corrected oracle's
values, and the 2 g1/g1b loop arm binders stay wrong (the arm guard's class).

**N, K and binding-identity Task 3.** The fix touches neither the generated name nor the specialization key: on
the identity design's 23 twin probes (`c_p1.py`, `c_p2.py`: `a-twin`, `bp-twin`, `bp-other-name`, `c-call-twin`,
…) `BD` (and `BB`, `B1`) give `main`'s outcome and digest, and site 3's 209 crashes are unchanged. N and K land
in the batch as designed.

**Binding-identity Task 3** (the second review's `t3.diff`, `bid-task3-origin-equality`: identities compare
`origin`). Task 3 changes what an identity equals, and this fix tests identities twice: B-T's match, which already
requires an equal `origin`, and finding 9's rows in a kept copy, which `BD` compares with `origin` aside for that
reason. Measured on the whole 118,216, both orders (each step's changed programs built and run on both sides; the
steps' runs taken from the measured runs at equal digests, `derive.py`):

| Step | changed | crash → right | wrong → right (digest moved) | right → different | built → crash or refused | crash → refused | crash → wrong | digest moved, value unchanged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Task 3 on `main` (Task 3 alone) | 3,778 | 1,839 | 859 | 205 | 16 | 70 | 1 | 567 |
| `BD` on Task 3 (Task 3 first) | 866 | 866 | 0 | 0 | 0 | 0 | 0 | 0 |
| Task 3 on `BD` (`BD` first) | 3,762 | 1,839 | 859 | 211 | 0 | 64 | 1 | 567 |
| Task 3 with `BD` against `main` (the batch) | 4,628 | 2,687 | 875 | 205 | 0 | 70 | 3 | 567 |

The crash → wrong programs are mac2 `before` programs at 114, the oracle error (one is `plain/arm/eff/before`, a
`_unify_type_params` crash that Task 3 builds). `BD` on Task 3 is `BD`'s 872 programs less 6 sp
`param/local/apply1/own/pure/*` programs that Task 3 refuses `proc_ref_binding_parameter_unsupported`, all crash →
right (the two mac2 at 114), and nothing else. Task 3 on `BD` is Task 3 alone with two differences: finding 9's 16
xm programs, which Task 3 alone turns from wrong to crash, stay right (the `origin`-aside test), and the 6 sp
programs go from right to refused instead of from crash to refused. The rest of each Task 3 row is Task 3's own
(its 205 right → different are 201 programs refused `proc_ref_unknown` and 4 bk `param/ap/same/*` crashes, with or
without this fix) and is Task 3's to settle; it is parked after three attempts. The batch's outcome is the same in
either order. With finding 9's test comparing `origin` (the `apply_shared.py` mutation without `--noorigin`), the
40 f5c `if` programs crash under Task 3 instead of building right.

**`pat2`** changes only `closed/build.py` (a forwarded reference capture read under the passing parameter's
path); this fix changes `functions.py` and `closed/command_templates.py`. No file is shared, and the mechanisms
differ (`pat2` routes a reference's bound value through a kept callee's capture slot; this fix repairs `let*`
capture rows of a copy and the type match of a retained binder). Measured (`pat2BD` against `pat2`, on `BD`'s
872 programs and a seeded sample of 5,000 others of the 118,216): exactly the 872 change, each to a build at the
digest `BD` gives on `main`, so the same closed program (run: 856 crash → right, the two mac2 programs at 114, and
the 16 finding-9 programs wrong → right with the digest moved; every other column 0); `pat2`'s own 335 changes in
the sample (274 of them crashes that build) are untouched, and none of the 872 is among them. (On the earlier
forms: `pat2BB` against `pat2` changed exactly `BB`'s 845, and `pat2B1` exactly `B1`'s 830, at their digests.)

## Versioning

Under [rules 2 and 3](../../specs/versioning.md#targets-and-identity):

- **The batch task (`BD`): rule 3**, in package `0.5.0` with N, K, binding-identity Task 3, `pat2` and identity
  Task 1, `v0.4.0` the last release that resumes the moved programs; the batch waits on the owner's decision. One
  compatibility-table row: "A copied procedure of another module reads its own parameter, not a same-named binder
  of the caller" (finding 9's value corrected, in a branch of the copy too). Digests moved, each with its value
  corrected: 16 of the 118,216 (the xm `same-eff` programs), 156 of the first review's 4,814, 48 of f5c and the
  two `b1-alone-*`; digest moved with the value unchanged: f5s's 72, whose caller passes its parameter's value on
  (right on `main` by coincidence, crashed by Task 3 alone), none in the other families. Its change-list entry
  names the class: a pure procedure whose `let-proc` local captures its parameter, called from another module, builds as it does in one
  module, and a procedure of another module lowered on its own whose local captures its record parameter or a
  field of it builds. It names what stays crashing: a copy one of whose branches (`if`, `cond`, `match`) holds a
  capture row the copy keeps, such as a capture of a `let*` alias (the `local-if-match-procedure-copied-twice`
  class), a copy whose parameter is read under a nested callee's binder of the same name or inside a computed
  value, a kept owner's record captured through a `let*` alias, and an arm binder captured in a procedure whose
  name another module also defines. It names one crash-site class: a copy placed under the caller's own `if` or
  `cond`, whose `let*` alias row now crashes at `closed/build.py:Definition.resolved_binding_name` where its stale
  row crashed first at `CommandScopeContext.bind` (`c3-if-once`; `main`'s crash for the alias row alone,
  `c7-if-twice-aliasonly`).
- **The fallback (`B1w`) would be rule 2** only if crash → wrong were 0; it is not (finding 5's class), so it is
  no rule-2 change under the coordinator's rule.

## Task plan

Every task is measured against `main` (and the next against the tip of the previous) on `all.jsonl` (118,216),
the first review's `progs.jsonl` (4,814), `computed.jsonl`, the second review's `f5b.jsonl`, `adv.py` and `adv2.py`,
and this design's `f5c.jsonl` and `f5s.jsonl`, with the columns of `t3/cmp.py`, runs the backlog module, the probes
of [What was run](#what-was-run) and the identity design's twin probes, and records its rows, the versioning entry,
the Defect Table, §7.8's open line and the ledger. The gates, each 0 unless said: right on `main` then different;
digest moved (listed by id with the value, for a rule-3 task); refused → crash; builds but fails at run;
refused → wrong; crash → wrong; log differs; refusal code changed (listed with each code). Wrong → crash and crash
→ crash are admitted; crash-site changes are listed. The two mac2 `*/param/pure/before` programs count right at 114
once the oracle is corrected.

**The batch task — `BD`. Rule 3. In the `0.5.0` batch.**

- Files: `functions.py` (`_without_renamed_parameter_rows`, taking the binders whose rows it may drop;
  `_holds_kept_row`; `_without_stale_rows`, the branch clause with a `ponytail:` comment naming the copied-twice fix
  that deletes it, and finding 9's rows dropped in a kept copy with `origin` aside; complexity at most 12 each;
  called on the copied body after the `parameters_renamed` block with `frame_binders`, as prototyped) and
  `closed/command_templates.py` (`_own_parameter_declared_type` in `_capture_row`); the compatibility table and the
  versioning entry.
- Rows leaving `KNOWN`: `cross-module-local-capture-control` (7), `-input-other` (27), `c-mod-lib-local-input`
  (27). `-reference`, `-reference-other`, `t4` and `t4b` stay known (B2).
- New right rows: `ctl-inproc` (7, the copy inside a procedure of the caller); `kc2-noloc` (13, through a third
  module); `xm-nongeneric` (10 with log `ape`, the second path); the mac2 `plain/param/pure/before` program (114);
  a two-spelling row `ctl` against `ctl-one` with outcome `("digests", 1)` (the copy builds the one-module program);
  review finding 2, `f1` (91 with log `pe`: two captured parameters, the caller binding one); review finding 5,
  `f3-composite` (76 with log `pe`); and finding 9, `f1-one-row` (61 with log `pe`, 51 and another digest on
  `main`) and the xm `k/pure/apply1/pure/same-eff/lit` program (17, 7 on `main`). From the second review:
  `a9-composite-if` (76 with log `pe`: finding 9 in a branch of the copy beside a part that crashes on `main`; `BB`
  gives 66) and its `match` spelling `a9b-composite-match` (76); `b1-alone-if` and `b1-alone-match` (61 with log
  `pe`, 51 and another digest on `main`: finding 9 corrected inside a branch); and from this revision
  `f5c:if/out/once/eff/q` (136 with log `pe`: finding 9's row in a copy kept whole, beside a part that crashes on
  `main`; `BC` gives 126) and `f5s:if/out/same/eff2up/none` (101 with log `pe`, right on `main` by coincidence: the
  row that must not be refused).
- New known rows, each with its wanted value, pinned at its crash: finding 3 of the second review, `c3-if-once`
  (100: one copy of a branch-free procedure under the caller's `if`, pinned at
  `closed/build.py:Definition.resolved_binding_name`, where `main` crashes at `CommandScopeContext.bind`). Pinned
  at `main`'s crash: review finding 3, `f2-if`, `f2-match` and
  `f2-cond` (26100: a local capturing a `let*` alias in the branch beside one capturing the parameter outside it,
  the procedure copied twice); review finding 4, `f4-twiceif` (26100, the two copies under the caller's `if`); the
  cx `plain/pure/two/ifpure/twoargs` shape (16090); cscb `L7/param/pure-let-u/beside-arg/pure/literal/cross` (115:
  the name the copy leaves unrenamed); t2gen `guard:deep/tail/tail/True/hf` (105: two same-named procedures' arm
  binders); ko `Cx/reclet/bind/plain` (12: a record captured through a `let*` alias of a kept owner); and
  `cx-let-only-two-calls` (35 on `main`, wanted 109: the copied-twice class across modules, a wrong value `main`
  already gives, its digest pinned).
- Gates as above. Digests moved: only programs in which a copy read a same-named binder of the caller (finding
  9's class), each listed with its value, corrected or, where the caller passes the same value on, unchanged (f5s's
  72; Task 3 alone crashes them); no other digest moves. Measured on the prototype (`BD`): on the 118,216, 872
  changed, 856 crash → right (the two mac2 programs at 114) and 16 wrong → right with the digest moved; on the first review's 4,814, 637
  changed, 481 crash → right and 156 wrong → right with the digest moved; on the computed variants 37 crash →
  right; on f5b 48 crash → right; on f5c 192 crash → right and 48 wrong → right; on f5s 288 crash → right and 72
  right with the digest moved; on `adv.py` and `adv2.py` 16 crash → right, 2 wrong → right and 6 crash sites moved
  (finding 3's class); every other gate 0 on every set, crash → wrong 0 included.
- Mutations: the helper removed (the three crash rows return); the branch clause removed (`f2-if`, `f2-match` and
  `f2-cond` give 26063, `f4-twiceif` crashes at `Definition.resolved_binding_name`); the branch clause decided per
  node, as in `B1` (the same); the branch clause without `match` (`f2-match` gives 26063); **the branch clause
  decided over every capture row, as in `BB`, the mutation that fails if finding 1 returns** (`a9-composite-if` and
  `a9b-composite-match` give 66, `b1-alone-if` and `-match` 51, and f5b 40 crash → wrong); finding 9's rows kept in
  a kept copy, as in `BC` (`f5c:if/out/once/eff/q` gives 126; f5c 160 crash → wrong); finding 9's rows compared
  with `origin` under Task 3 (the f5c rows crash under Task 3); a refusal in their place, as in `BCa` (the f5s row
  is refused); the rule-2 clause restored as in `B1w` (`f1` crashes, `f3-composite` gives 66, `f1-one-row` 51); the
  criterion by binder (`H`: the cscb `beside-arg` row gives 173); B-T removed (the `xm-nongeneric` row crashes); B-T
  not narrowed (`T`: the t2gen row gives 138, the ko row crashes at `Builder._prepare_reference_capture`).
- Evidence beside the families: `inv.sh` on both sides, the owner's `ptycho-2026` workflows compiled unchanged.

**Then, in the same batch — identity Task 1 rebased on this task** ([Composition](#composition)). Its guard set
stays, with the kept-owner guard's first clause narrowed to captures that are not a parameter or a field of one, so
the xm `rec` and ko `Bx`/`Cx` direct programs it refused build right (28 on `sub.jsonl`). The `ProcRef` guard goes
once `effect-literal-argument-bind-proc-local` is fixed (its own task: a `bind-proc`'s capture of a parameter erased
by the literal specialization reads the literal, as `_capture_read` does for a capture), G2 once the copy renames
every read of its parameter, G3 with N. Its gates are the same, on `sub.jsonl` and `all.jsonl`; its mutations gain:
this task's helper removed under identity Task 1 (the kc2 and `ctl` rows crash), the narrowed clause widened back
(the record rows refused).

## What this makes harder

- The expansion now has two places that decide whether a capture of a renamed parameter keeps its row:
  `_static_capture_row` where a nested call expands live, and the new helpers where an expanded body is copied. A
  change to one criterion must change the other; the backlog rows of both spellings (`ctl-one` and `ctl`, which
  share a digest) catch a divergence.
- The branch clause keeps a crash on purpose, for the whole copy: it gives up the copies whose branches hold a
  kept row even where the copy alone would be right. It is marked `ponytail:` with the fix that deletes it (the
  copied-twice class).
- Inside a kept copy, finding 9's rows are dropped while the copy's other rows are kept. That rests on one
  observation, not a proof: in a caller lowered on its own, the only frame where finding 9 arises, two copies of
  one body read their kept rows right (f5c's twice programs). A copied-twice wrong value in such a frame would keep
  its wrong value under `BD`, and beside a part that crashes on `main` it would show as crash → wrong in the gates.
- Finding 9's test compares identities with `origin` aside, against binding-identity Task 3's direction; it is
  the one place this fix asks for the same-named binder of a same-named procedure, and the comment says so. A
  change to which fields `_origin_aside` clears, or to what `frame_binders` holds, reopens finding 1 under Task 3;
  the f5c row and the Task 3 mutation catch it.
- An earlier module's procedure is still copied from its expanded body. Any other metadata an expansion attaches
  by binder identity (condition-normalization inputs, arm scope identities) is copied with it unrenamed, and a
  name it reads under a nested callee's binder of the same name is not renamed at all. The branch clause and the
  `beside-arg` shape are the cases found; the gates rerun on every family, the review's included, are what finds
  the next.
- The fix exposes, by design, the wrong values `main` masks behind a stale-row crash elsewhere in the same program
  (finding 5 of the first review, finding 1 of the second); the batch form corrects the only such class found
  (finding 9, in and out of branches). Another masked wrong value would show as crash → wrong in the batch's
  gates, not in this task's own rows.
- B-T lets a row match a kept owner's parameter by declaration as well as by type equality. It relies on two
  facts the families confirm today: a copy never retains the copied procedure's parameter binders, and `origin`
  tells a same-named procedure of another module apart. A change to either (a copy that retains them, an `origin`
  that loses the file) reopens the 44 crash → wrong of the unnarrowed match; the t2gen known row catches it.

## Open questions

1. **Order against the effect-literal row.** Identity Task 1 can drop the `ProcRef` guard only after
   `effect-literal-argument-bind-proc-local` is fixed (site 2). That row has no design yet; it is one module and
   needs none of this.
2. **The narrow criterion's cost.** The batch form leaves about 300 programs crashing that the wider variants
   (`H`, `T`) build right (306 against `B1`, measured before `BD`), to keep 48 others from turning wrong, and
   its branch clause keeps whole the copies whose branch holds a kept row. Each wider part waits for a fix not
   designed here: the copy reading every use of its parameter
   by the fresh name (the unrenamed `bind-proc` argument under a nested callee's binder), and identities that tell
   two copies apart (the copied-twice class, which also deletes the branch clause).
3. **The mac2 oracle.** The two `*/param/pure/before` programs' hand value should be corrected to 114 in the
   reviewers' generator (`rv-clid1/gen_mac2.py`, `before` uses `t_z`, whose `q` adds `(Z.filler 0)`), so the gate
   counts them right without a note.
4. **Task 3's own right → crash.** Binding-identity Task 3 alone turns f5s's 72 right programs into crashes (and
   finding 9's 16 xm programs from wrong to crash, its finding 9). With this fix under it they stay right. If Task 3
   is revived before this fix lands, its gate on f5s would fail; that is Task 3's to record, and an argument for
   landing this fix first.
