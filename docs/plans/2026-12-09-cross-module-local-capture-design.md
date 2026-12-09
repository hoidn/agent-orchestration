# Cross-Module Local Capture — Design

Design (role: design; artifact: design document), 2026-12-09, against `main` `4b524528d`. Written on Opus at the
coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12.

**Status: designed, not built.** It is the fix of the Defect Table rows `cross-module-local-capture-…` of the
[backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md) and of the matching open line of
[specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references), and the precondition
of the parked Task 1 of the cross-module local identity design (that design and Task 1's code are only on branch
`worktree-agent-a4f74b150b2fb4123`, tip `a2fe716b1`, `docs/plans/2026-12-09-cross-module-local-identity-design.md`
there). Behaviour stays owned by §7.8 and by the backlog plan's Defect Table and ledger; until the tasks below
merge, `main` behaves as they record. Nothing here is copy-safe source. Every number comes from the probes and
prototypes in [What was run](#what-was-run).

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
2. **Recommended: Option B, narrow (`B1`).** A copy drops each stale row whose value is a parameter it renamed (the
   test the one-module expansion applies), and a row matches a kept owner's own parameter of the same nominal
   declaration. Two clauses keep `main`'s outcome: a row under an `if` (the copied-twice class) and a row that
   finds an equal-identity binder of the caller (a wrong value whose correction moves digests). Wider variants
   were measured and set aside for crash → wrong: renaming by binder (4), matching any binder of the declaration
   (44), deleting the reference refusal `_binders_readable_in` (16 refused → crash). Option A (copy the unexpanded
   body) turns right programs refused; Option C (alias identities in the closed build) changes three places to
   reach a program unlike the one-module one.
3. **Task 1, rule 2, now**: 830 of the 118,216 programs and 37 of the 844 computed variants go from crash to right,
   and nothing else changes (every gate 0). **Task 2, rule 3, in the `0.5.0` batch**: the rule-2 clause deleted,
   16 wrong → right, with or before binding-identity Task 3.
4. **Identity Task 1 on top:** its guards stay, with the kept-owner guard's first clause narrowed to captures that
   are not a parameter or a field of one (28 more programs right on `sub.jsonl`, identity Task 1's other outcomes
   unchanged). Each remaining guard hides a class Task 1 leaves: G2 the shapes the narrow criterion keeps
   crashing, the `ProcRef` guard site 2 (kc3 shows a `ProcRef` parameter was never the condition), G3 site 3 until
   N, the arm and `if` guards their own classes. Unguarded it exposes 278 refused → crash and 50 refused → wrong.
5. **N, K, binding-identity Task 3 and `pat2`** are untouched by Task 1: the identity design's 23 twin probes and
   site 3's 209 crashes are `main`'s, and `pat2` shares no file and no mechanism (on `pat2`, `B1` changes the same
   830 programs to the same digests).

## What was run

Trees, each an export of `main`'s `orchestrator/` (or of a branch's) with a change applied by script. Scripts,
diffs, probes and results are under
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/xmlc/`;
nothing is committed to `orchestrator/`.

| Tree | What it is | Script |
| --- | --- | --- |
| `main` | `4b524528d` | - |
| `F` | Option B's part B: a copied body loses the capture rows whose value is a renamed parameter | `apply_F.py` (`F.diff`) |
| `Fi`, `Fg`, `Fgi` | `F` with the `if` clause, the rule-2 clause, both | `apply_Fi.py`, `apply_Fg.py` |
| `B1` | `Fgi` with B-T narrowed to a kept owner's own parameter: the recommended Task 1 | `apply_T2.py` (`B1.diff`) |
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

Families. `all.jsonl`, 118,216 programs: the 114,219 of the cross-module local identity design (`clid/progs.jsonl`:
the union, the Task 3 review and re-review families, `pat2`'s, XL, BK) and 3,997 more from that design's five
review rounds (`clid3/out/rv4.jsonl`: kc, kc2, cx, mac, mac2, ko, g1, g1b and the probes ey, nest, imp, wfo, two;
`clid3/fam/kc3.jsonl`; `rv-clid/nrm.jsonl`). `computed.jsonl`, 844: the kc, kc2 and kc3 programs with the entry's
literal argument computed (`(p 2)` → `(p (+ 1 1))`). `sub.jsonl`, 10,314: the programs refused `proc_ref_unknown`
on `main` (the only ones identity Task 1 can change), the 3,997 review programs and `computed.jsonl`.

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
resolved, so Task 1 plays no part. Probes `p0.py` and `p1.py` (values; `CSC` is a crash at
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
module's typed procedures}` (`compiler.py:1749`). This module's entries are the bodies before normalization; the
program-wide table's entries are the earlier modules' procedures after their own normalization and effect
inference (`compiler.py:2024`, `_canonicalize_exported_typed_procedure`, which canonicalizes the signature only).
So a call within one module copies an unexpanded body, and a call into an earlier module copies an expanded one.

An expanded body keeps its nested expansions' capture rows. When `lib` normalizes `lo`, the call
`(apply1 (proc-ref g) 5)` expands into `apply1`'s body, and `g`'s capture of `k` becomes a `let*` binding
`(__pure_procedure_bound_arg_… k)` whose `binding_capture_sources` row is `(root:k of lib::lo, Int)`
(`_static_capture_row`, `functions.py:1619`): the closed build is to read `k` from that binder, which `lo`'s own body
binds. `dumpnorm.py` on `ctl`:

```
m's run, after normalization (abridged)
(let* ((__pure_procedure_param_0e7e… 2))            ; the copy's parameter, a fresh let
  (let* (… (__pure_procedure_bound_arg_7d63… <cap root:k@lib::lo> __pure_procedure_param_0e7e…{cap root:k@lib::lo}) …)
    (+ … __pure_procedure_bound_param_…)))
```

The copy renamed the name `k` to the fresh parameter (`_rename_free_names` maps names only, `functions.py:2008`)
and kept the row. In `ctl-one` the same binding has no row: `m` copies `lo` unexpanded, the nested call expands
inside the copy with `renamed_binders` live, `_read_renamed_argument` reads the bound argument through the fresh
name, and `_static_capture_row` returns None for a value that `_reads_renamed_formal`.

The closed build reads the row as written. `closed/build.py:Builder._prepare_command_owner` → `_command_wcc_body`
→ `command_templates.elaborate_command_scopes` → `wcc/elaborate._elaborate_let_star` →
`CommandScopeContext.bind(capture_source=row)`, whose `_capture_row` (`command_templates.py:1157`) looks for a
retained binder whose identity equals the row's. `m`'s run binds the copy's parameter as a `let` of a fresh
name, so nothing matches and `bind` raises "command capture has no retained binder in its lexical frame"
(`command_templates.py:1141`). Where `m`'s frame holds a binder of an equal identity, the row reads it:
`BindingIdentity` (`typecheck_proofs.py:48`) compares path, kind, name and ordinal, not `origin` or `owner`, so a
procedure of `m` with the same name and parameter matches. That is the wrong value of the xm
`*/apply1/pure/same-eff/*` programs (`m`'s `lo ((k Int))` calls `(L.lo (+ k 10))`; `main` gives 7, 17 is right),
which binding-identity Task 3, by comparing `origin`, turns into this crash (the cross-module local identity
design's finding 9).

Why the neighbours run: a capture of a `let*` name (`ctl-let`) reads a binder the copied body binds itself, with
its typechecked identity; an owner with an effect (`ctl-eff`) is never copied, so its parameter binder is intact
where it is lowered. The crash needs no reference passed by the caller, which is why
`functions._binders_readable_in` (`functions.py:1790`) refuses, program-wide, a reference over a renamed parameter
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

### Option B — drop the stale rows of a copy, and match a kept owner's parameter by declaration (recommended)

Two parts, each a small change at the place the defect is made (`B1.diff`, 70 lines with comments):

- **B, the stale rows (`functions.py`).** After a copied body is renamed and rewritten (the `rewrite` branch,
  after the `parameters_renamed` block), `_without_renamed_parameter_rows` removes the capture row of every `let*`
  binding whose value is a parameter the expansion renamed (`_reads_renamed_formal`): the criterion
  `_static_capture_row` applies where it makes a row. The value then reads the copy's fresh parameter by name, as
  in one module. One helper of about 20 lines and its call (`apply_F.py`, with the clauses `apply_Fi.py`,
  `apply_Fg.py`).
- **B-T, a kept owner's parameter (`closed/command_templates.py`).** `CommandScopeContext._capture_row` also
  matches a retained binder whose type differs from the row's when the binder is a procedure parameter (`kind`
  `root`) written in the row binder's file (`origin`) and both types name one nominal declaration (the same
  `definition`): `Bx` in the rows of `lib::lo`, `lib::Bx` on its retained parameter (the second path above).
  `apply_T2.py`: one predicate of 4 lines.

Two clauses of B keep `main`'s outcome where dropping the row would expose another defect or move a digest:

- **The `if` clause.** A row inside an `if` branch of the copied body is kept. Two copies of one body in one frame
  bind equal identities, and a row read under an `if` reads the later copy's binder: on `main`, with no parameter
  row to crash first, `cx-let-only-two-calls` (a local capturing a `let*` alias, under an `if`, `lib`'s `p` called
  twice from `m`) gives 35 where 109 is right, and in one module the same program is refused
  `proc_ref_binding_parameter_unsupported`. It is the class of the open row `local-if-match-procedure-copied-twice`.
  Without the clause, 4 cx programs (`*/two/ifpure/diamond`, `*/two/ifpure/twoargs`) go from crash to that wrong
  value (72 for 109, 16053 for 16090).
- **The rule-2 clause.** A row whose binder has an equal identity among the binders the body being normalized
  binds (`frame_binders`) is kept. On `main` such a row reads that binder: a same-named procedure of the copying
  module with a parameter of the same name, finding 9's wrong value. Dropping it corrects 16 xm values and moves
  their digests, a rule-3 change that belongs to the `0.5.0` batch.

Measured. B alone and its clause variants (`F` on the 118,216; the variants on the 624 programs `F` changes, which
hold every program they can change, since each clause only keeps rows `F` drops), and the recommended Task 1 (`B1`:
B with both clauses and B-T) on the 118,216:

| Tree | changed | crash → right | wrong → right (digest moved) | crash → wrong | other columns |
| --- | --- | --- | --- | --- | --- |
| `F` | 624 | 604 | 16 | 4 | 0 |
| `Fi` | 588 | 572 | 16 | 0 | 0 |
| `Fg` | 606 | 602 | 0 | 4 | 0 |
| `Fgi` | 570 | 570 | 0 | 0 | 0 |
| `B1` | 830 | 830 | 0 | 0 | 0 |

"Other columns" are right on `main` then different, digest moved with the value unchanged, refused → crash or
wrong, refusal code changed, builds but fails at run, log differs and crash site changed. The counts take the mac2
programs `{gen,plain}/param/pure/before` as right at 114: their hand value, 115, is wrong (the generator adds 1 for
`t`'s `q`, but that variant's `q` is `(+ (Z.filler 0) (L.p k))`; `Z.p 7` gives 24 and `T.q 40` gives 90). `F`'s
changes by family: xm 294 (278 crash → right, the 16 wrong → right), cx 108, the union's elf3 87 and cscb 38, kc2
37, ko 20, sp 12, xl 10, g1b 8, g1 4, mac2 4, mac 2; `main`'s multi-module `CommandScopeContext.bind` crashes go
from 5,917 to 5,309, the rest other classes (the imported literal binder, computed captures, arm binders, the
shapes below). The `if` clause gives up 36 cx `*/ifpure/*` programs (32 crash → right and the 4 crash → wrong).
`B1`'s changes by family: xm 406, cx 138, the union's cscb 125 (the same programs counted in ccf, csc3 and
t2impl) and elf3 87, ko 84, kc2 37, sp 12, lpv 11, xl 10, g1b 8, g1 4, mac2 4, mac 2; B-T adds the record
parameters of a kept owner (xm `rec`, ko `Bx`/`Cx` direct) to `Fgi`'s 570. Every change is a
`CommandScopeContext.bind` crash that now builds: `main`'s 7,397 such crashes on the 118,216 become 6,567, and
site 3's 209 are unchanged. On `computed.jsonl` (844) the 37 kc2 programs go from crash to right and nothing else
changes. The backlog module on `B1`: 508 pass and 3 fail, the three rows of this class now right
(`-control`, `-input-other`, `c-mod-lib-local-input`); the identity design's 23 twin probes give `main`'s outcome
and digest.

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

- Digests: none moves for a program that compiles, with the rule-2 clause; without it, the 16 wrong → right. The
  repaired copy is the one-module program: `ctl` builds at `ctl-one`'s digest `e040a8896f23`, `kc2-noloc` at
  `kc2-noloc-direct`'s `0529ef4222ec`.
- Resume: with both clauses no recorded run can be of a changed program (each crashed at build); rule 2. Deleting
  the rule-2 clause is the rule-3 step.
- Capture routes: none added. The copy reads the parameter by name, so the closed program holds no capture slot
  for it, exactly as the one-module program; B-T changes which retained binder a row may match, not the routes.
  `pat2` is a different mechanism (Option C).
- Complexity: one helper beside `_static_capture_row`, whose criterion it repeats; one predicate in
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
  innermost alias is found first and the value is corrected, the same rule-3 move as Option B without its clause.
- Capture routes: this is the shape of `pat2`'s mechanism (a value read from a slot found under the passing
  parameter's path), applied to `let*` rows. `pat2` itself does not cover this crash: its change routes a
  reference's bound value through a kept callee's capture slot (`closed/build.py:Builder._prepare_reference_capture`,
  `owner_path`), and the `pat2` tree gives `main`'s crash on `ctl`, `ctl-inproc` and `kc2-noloc`.
- Not prototyped: Option B reaches the one-module program with less code in one file, and Option C's only
  difference is a program that differs from the one-module one.

## Recommendation

Option B, in two steps.

- **Task 1 — B with both clauses and the narrowed B-T (`B1`), rule 2, now.** It makes a cross-module copy the
  one-module program where the copy's rows read a renamed parameter, and ends the second path for a kept owner's
  own parameters. It moves no digest, and its clauses and narrowing keep `main`'s outcome exactly where a
  correction would move a digest or expose another class (the copied-twice class, a name the copy leaves
  unrenamed, an equal-identity binder of another copy). It does not wait for the owner's `0.5.0` decision. B2 is
  left out: `_binders_readable_in` hides other crash classes too.
- **Task 2 — the rule-2 clause deleted, rule 3, in the `0.5.0` batch** with N, K, binding-identity Task 3 and
  `pat2`. It must land with binding-identity Task 3 or before it: Task 3 compares `origin`, so a kept row finds
  no binder (finding 9's 16 wrong → crash); deleting the clause in the same batch turns them right.
- The `if` clause goes with the fix of the copied-twice class (`local-if-match-procedure-copied-twice`): two
  copies of one body in one frame must not bind equal identities, or a row must read the copy's own binder. That
  fix is not designed here; the clause costs 36 cx programs (32 that would be right).
- B2 lands with the fixes of the classes it exposes (above), when the four reference rows become right with no
  refused → crash. The by-binder criterion and the wider B-T wait the same way: each is right once the class it
  exposes is fixed (the copy renaming every read of a parameter, and identities that tell copies and modules
  apart: binding-identity Task 3 for modules, the copied-twice fix for copies).

### Composition

**Identity Task 1** (branch `worktree-agent-a4f74b150b2fb4123`). Rebased on Task 1, each guard against the defect
it hides, measured on `sub.jsonl` (10,314 programs; build outcomes against `main`, and the changed programs run
where said):

| Tree | refused → builds | refused → crash | what the removed guard hid |
| --- | --- | --- | --- |
| `t1B1` (guards as built) | 1,301, all right | 24 (kc3, `Renamer.ref`) | - |
| `t1B1q` (kept-owner clause narrowed) | 1,329, all right | 24 | nothing: the 28 more are xm `rec` and ko `Bx`/`Cx` direct, right |
| `t1B1g` (less G2) | 1,938 | 67 | 43 `CommandScopeContext.bind`: elf3 `lp-rebound` outside an `if` 15, elf3 `*/if/pure` 20, cscb `L7/*/pure-let-u` 8 |
| `t1B1k` (less the kept-owner guard) | 1,371 | 72 | 40 `CommandScopeContext.bind` (ko `Bx`/`Cx` `alias`, `alias-call`, `reclet`), 8 `Renamer.ref` (ko `Int/*/bind`) |
| `t1B1p` (less the `ProcRef` guard) | 1,810 | 64 | 40 `Renamer.ref` (kc2 `procref/kept` 24, kc 12, elf3 and ey 4) |
| `t1B1n` (G2 to an owner with an `if`, kept-owner guard to its `bind-proc` clause) | 1,925, all right | 67 | the 43 of `t1B1g` |
| `t1uB1` (no guard) | 3,762: 3,712 right, 50 wrong (48 xm `same-eff`, finding 9's class that the rule-2 clause keeps; 2 g1/g1b loop arm binders) | 278 | 129 `CommandScopeContext.bind`, 120 `Renamer.ref`, 18 `_Checker._require_type`, 6 `Definition.resolved_binding_name`, 5 `_unify_type_params` |

On every tree Task 1's own 314 programs of `sub.jsonl` go from crash to right, and identity Task 1's own refusal
code changes (350 with its guards as built) are as on its branch: `t1B1` is `t1` (identity Task 1 on `main`) plus
those 314, with nothing else different. "All right" is from runs: every program that newly builds on `t1B1`,
`t1B1q` and `t1B1n` runs to its wanted value (refused → wrong 0; `t1B1n` measured, the others at the digests
`t1B1n` ran). The six mac2 `*/call/before` programs `t1uB1` builds count right at the corrected oracle (114 and 69),
like the two of Task 1.

- **G2** (a copied owner's local capturing its parameter, or a field of it) hides site 1. Task 1 builds the plain
  shape right, so G2 refuses programs Task 1 would build right (without it 637 more build; the 578 of them run are
  right); but it also hides three shapes Task 1 leaves crashing: a captured parameter the owner binds again before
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
- **The `ProcRef` guard** hides site 1 where the owner is copied (kc2's `CommandScopeContext.bind`, fixed by Task 1)
  and site 2 where it is kept (kc's and kc2's `Renamer.ref`, 40 programs without the guard). kc3 shows a `ProcRef`
  parameter was never the condition: the hazard is a caller specialized for a literal argument passing a `bind-proc`
  over its capturing local, whatever the callee's parameter types. It goes when
  `effect-literal-argument-bind-proc-local` is fixed; until then it stays, and kc3's 24 refused → crash stay with it
  (identity Task 1's open finding, on every tree).
- **G3** hides site 3 (the twin name): it stays until N, as designed. **The arm and `if` guards** hide their own
  classes (an arm binder hidden inside an inner arm; a local referenced under an `if`, which is also Task 1's `if`
  clause): they stay.

So identity Task 1 lands on Task 1 with its guard set unchanged (`t1B1`: identity Task 1's outcomes plus Task 1's
314 crash → right, nothing else) or with the kept-owner guard's first clause narrowed (`t1B1q`: 28 more right);
none of its guards can be deleted yet. Unguarded (278 refused → crash, 50 refused → wrong) it still exposes site 2,
site 3, the arm and `if` classes, the three G2 shapes, the kept owner's `let*` aliases and, through G2's shapes,
finding 9's class until Task 2.

**N, K and binding-identity Task 3.** Task 1 touches neither the generated name nor the specialization key: on the
identity design's 23 twin probes (`c_p1.py`, `c_p2.py`: `a-twin`, `bp-twin`, `bp-other-name`, `c-call-twin`, …)
`B1` gives `main`'s outcome and digest, and site 3's 209 crashes are unchanged. N and K land in the batch as
designed. Task 3 needs Task 2 beside it (above).

**`pat2`** changes only `closed/build.py` (a forwarded reference capture read under the passing parameter's
path); Task 1 changes `functions.py` and `closed/command_templates.py`. No file is shared, and the mechanisms
differ (`pat2` routes a reference's bound value through a kept callee's capture slot; Task 1 repairs `let*`
capture rows of a copy and the type match of a retained binder). Measured (`pat2B1` against `pat2`, on `B1`'s
830 programs and a seeded sample of 5,000 others of the 118,216): exactly the 830 change, each from the same
`CommandScopeContext.bind` crash to a build at the digest `B1` gives on `main`, so the same closed program
(run: 830 right, the two mac2 programs at 114, every other column 0); `pat2`'s own 338 changes in the sample (269
of them `Builder._prepare_reference_capture` crashes that build) are untouched, and none of the 830 is among them.

## Versioning

Under [rules 2 and 3](../../specs/versioning.md#targets-and-identity):

- **Task 1 (`B1`): rule 2.** It turns crashes into right values (830 of the 118,216 programs and 37 of the 844
  computed variants), moves no digest of a program that compiles, and turns nothing that compiled, or was refused,
  into a crash or a different value. Its entry in the change list ("Source admitted without a new target") names
  the class: a pure procedure whose `let-proc` local captures its parameter, called from another module, builds as
  it does in one module, and a procedure of another module lowered on its own whose local captures its record
  parameter or a field of it builds. It names what stays crashing: a copy whose local is used under an `if` (the
  `local-if-match-procedure-copied-twice` class), a copy whose parameter is read under a nested callee's binder of
  the same name or inside a computed value, a kept owner's record captured through a `let*` alias, and an arm
  binder captured in a procedure whose name another module also defines (306 programs the wider variants build
  right, at the cost of 48 wrong ones); and a copy whose caller binds a parameter of the same name in a procedure of
  the same name keeps its wrong value until Task 2.
- **Task 2 (the rule-2 clause deleted): rule 3**, in package `0.5.0` with N, K, binding-identity Task 3 and `pat2`,
  `v0.4.0` the last release that resumes the moved programs, one compatibility-table row ("A copied procedure of
  another module reads its own parameter, not a same-named binder of the caller"). It corrects the 16 xm values and
  moves their digests. It must not land after binding-identity Task 3 alone: with the clause kept and `origin`
  compared, the kept row finds no binder and those 16 become crashes (the identity design's finding 9).

## Task plan

Every task is measured against `main` (and the next against the tip of the previous) on `all.jsonl` (118,216)
and `computed.jsonl`, with the columns of `t3/cmp.py`, runs the backlog module, the probes of
[What was run](#what-was-run) and the identity design's twin probes, and records its rows, the versioning entry,
the Defect Table, §7.8's open line and the ledger. The gates, each 0 unless said: right on `main` then different;
digest moved (listed by id with the value, for a rule-3 task); refused → crash; builds but fails at run;
refused → wrong; crash → wrong; log differs; refusal code changed (listed with each code). Crash-site changes are
listed. The two mac2 `*/param/pure/before` programs count right at 114 once the oracle is corrected.

**Task 1 — `B1`: B with both clauses and the narrowed B-T. Rule 2. Merges now.**

- Files: `functions.py` (`_without_renamed_parameter_rows` with its two clauses, each with a `ponytail:` comment
  naming what deletes it, complexity at most 12; called on the copied body after the `parameters_renamed` block as
  prototyped) and `closed/command_templates.py` (`_own_parameter_declared_type` in `_capture_row`). Moving the
  call before the rewrite (rows the rewrite makes are already right; the walk then covers only the copied body) is
  allowed only with the families' table unchanged.
- Rows leaving `KNOWN`: `cross-module-local-capture-control` (7), `-input-other` (27), `c-mod-lib-local-input`
  (27). `-reference`, `-reference-other`, `t4` and `t4b` stay known (B2). New right rows: `ctl-inproc` (7, the copy
  inside a procedure of the caller), `kc2-noloc` (13, through a third module), `xm-nongeneric` (10 with log `ape`,
  the second path), the mac2 `plain/param/pure/before` program (114, two copies of same-named procedures, one
  emitted by a macro), and a two-spelling row `ctl` against `ctl-one` with outcome `("digests", 1)` (the copy
  builds the one-module program). New known rows, each with its wanted value, pinned at `main`'s outcome: the cx
  `plain/pure/two/ifpure/twoargs` shape (the `if` clause's kept crash, wanted 16090); `cx-let-only-two-calls` (35,
  wanted 109: the copied-twice class across modules, a wrong value `main` already gives); the finding-9 xm
  `k/pure/apply1/pure/same-eff/lit` program (7, wanted 17) with its digest pinned to `main`'s; cscb
  `L7/param/pure-let-u/beside-arg/pure/literal/cross` (crash, wanted 115: the name the copy leaves unrenamed); t2gen
  `guard:deep/tail/tail/True/hf` (crash, wanted 105: two same-named procedures' arm binders); ko
  `Cx/reclet/bind/plain` (crash, wanted 12: a record captured through a `let*` alias of a kept owner).
- Gates as above, with digest moved 0. Measured on the prototype (`B1`): 830 changed, all crash → right (the two
  mac2 programs at 114), every gate 0, no crash site changed; computed variants 37 crash → right.
- Mutations: the helper removed (the three crash rows return); the `if` clause removed (the cx known row becomes
  the wrong value 16053); the rule-2 clause removed (the finding-9 pin moves); the criterion by binder (`H`: the
  cscb `beside-arg` row gives 173); B-T removed (the `xm-nongeneric` row crashes); B-T not narrowed (`T`: the t2gen
  row gives 138, the ko row crashes at `Builder._prepare_reference_capture`).
- Evidence beside the families: `inv.sh` on both sides, the owner's `ptycho-2026` workflows compiled unchanged.

**Task 2 — the rule-2 clause deleted. Rule 3. In the `0.5.0` batch, with or before binding-identity Task 3.**

- Files: `functions.py` (the clause), the compatibility table, the versioning entry.
- Rows: the finding-9 row becomes right (17) and its pin moves; the identity design's finding 9 (16 wrong → crash
  under Task 3) becomes 16 wrong → right in the batch.
- Gates as above; digests moved: exactly the 16 xm programs, each with its value corrected.

**Then — identity Task 1 rebased on Task 1** ([Composition](#composition)). Its guard set stays, with the kept-owner
guard's first clause narrowed to captures that are not a parameter or a field of one, so the xm `rec` and ko
`Bx`/`Cx` direct programs it refused build right (28 on `sub.jsonl`). The `ProcRef` guard goes once
`effect-literal-argument-bind-proc-local` is fixed (its own task: a `bind-proc`'s capture of a parameter erased by
the literal specialization reads the literal, as `_capture_read` does for a capture), G2 once the copy renames every
read of its parameter, G3 with N. Its gates are the same, on `sub.jsonl` and `all.jsonl`; its mutations gain:
Task 1's helper removed under identity Task 1 (the kc2 and `ctl` rows crash), the narrowed clause widened back (the
record rows refused).

## What this makes harder

- The expansion now has two places that decide whether a capture of a renamed parameter keeps its row:
  `_static_capture_row` where a nested call expands live, and the new helper where an expanded body is copied. A
  change to one criterion must change the other; the backlog rows of both spellings (`ctl-one` and `ctl`, which
  share a digest) catch a divergence.
- The `if` clause keeps a crash on purpose, and the rule-2 clause keeps a wrong value on purpose. Each is marked
  `ponytail:` with the fix that deletes it (the copied-twice class; Task 2).
- An earlier module's procedure is still copied from its expanded body. Any other metadata an expansion attaches
  by binder identity (condition-normalization inputs, arm scope identities) is copied with it unrenamed, and a
  name it reads under a nested callee's binder of the same name is not renamed at all. The `if` clause and the
  `beside-arg` shape are the cases found; the gates rerun on every family are what finds the next.
- B-T lets a row match a kept owner's parameter by declaration as well as by type equality. It relies on two
  facts the families confirm today: a copy never retains the copied procedure's parameter binders, and `origin`
  tells a same-named procedure of another module apart. A change to either (a copy that retains them, an `origin`
  that loses the file) reopens the 44 crash → wrong of the unnarrowed match; the t2gen known row catches it.

## Open questions

1. **Order against the effect-literal row.** Identity Task 1 can drop the `ProcRef` guard only after
   `effect-literal-argument-bind-proc-local` is fixed (site 2). That row has no design yet; it is one module and
   needs none of this.
2. **The narrow criterion's cost.** `B1` leaves 306 programs crashing that the wider variants (`H`, `T`) build
   right, to keep 48 others from turning wrong. Each wider part waits for a fix not designed here: the copy reading
   every use of its parameter by the fresh name (the unrenamed `bind-proc` argument under a nested callee's
   binder), and identities that tell two copies apart (the copied-twice class, which also deletes the `if`
   clause and its 36 cx programs).
3. **The mac2 oracle.** The two `*/param/pure/before` programs' hand value should be corrected to 114 in the
   reviewers' generator (`rv-clid1/gen_mac2.py`, `before` uses `t_z`, whose `q` adds `(Z.filler 0)`), so the gate
   counts them right without a note.
