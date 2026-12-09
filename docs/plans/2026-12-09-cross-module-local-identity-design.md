# Cross-Module Local Identity — Design

Design (role: design; artifact: design document), 2026-12-09, against `main` `4b524528d`. Written on Opus at the
coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12. Revised the
same day after the independent review ("approve after revisions"), with the coordinator's rulings: Task 1 takes the
reviewer's guard set and exposes nothing; the batch deletes G3 and keeps every program right on `main` right.

**Status: Task 1 parked, not merged; Tasks 2 and 3 designed, not built. No code of this design is on `main`.**
Task 1 was built and revised through its review rounds, and every guard it took was bypassed, five times in all:
`ko` 56 refused → crash, `kc` 8, `mac` 1, `kc2` 8, and `kc3` 24, through a generic parameter `F` instantiated
to a `ProcRef`. Every bypass unmasks the same crash of `main`, `cross-module-local-capture`: Y passes a reference
over a local that captures something, and X's owner calls its own local by name. The most conservative clause (a
parameter of type-parameter type counts as a possible `ProcRef`) kept only 286 of the 744 on `progs.jsonl` and
undid Task 1's own rows. So Task 1 is folded into the batch, to land with a real fix of
`cross-module-local-capture` ([Task 1, why parked](#task-plan)). The parked branch is
`worktree-agent-a4f74b150b2fb4123` at tip `a2fe716b1`; its last measured state is every gate 0 but `kc3`, and its
own ledger rows hold the figures (the backlog plan's ledger on `main` summarises them). It is the "Next" of the
[binding-identity design](2026-12-08-binding-identity-module-and-expansion-design.md) (Task 3 parked after three
attempts) and the fix of the Defect Table rows `generic-instance-local-other-module(-passed-effect, -non-generic)`
of the [backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md). Behaviour stays owned by
[specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references) and by the backlog
plan's Defect Table and ledger; until the tasks below merge, `main` behaves as they record. Nothing here is
copy-safe source. Every number comes from the probes and prototypes in [What was run](#what-was-run).

## Decision in brief

1. **Root cause, verified.** A procedure body typed in module X and copied or instantiated in module Y names X's
   `let-proc` locals by their generated names, and Y resolves each name in its own `ProcedureCatalog`. That
   catalog holds Y's procedures, Y's locals and X's *exported* signatures, never X's locals, so the reference
   resolves only where Y declared a local of the same generated name. Such a twin can exist because the name holds
   no module: it hashes the owner's authored name, the local's name, its line and column, its types and its body.
   Generics are one way to reach it; a plain procedure calling its local by name is another. The same missing
   module lets two modules share one local, or one specialization over a value each reads from its own binder
   (F1 of the Task 3 review, and a `bind-proc` over a parameter found here).
2. **Recommended: Option 1, every module sees the program's locals by name, and each name and key holds its
   module.** Three parts:
   - **R, resolution (rule 2).** Y's catalog also holds the generated locals of the modules compiled before it,
     and a specialization Y makes of X's local takes X's key and DId in the closed build. Y never re-typechecks
     X's local. Guards keep refused every local whose use from Y would crash or give a wrong value for a reason of
     its own ([the guard set](#the-guard-set)): G3 (its owner's name is a procedure of another module, or a
     module not yet compiled has a top-level macro call), G2 (it captures a parameter of an owner a call copies), the arm and
     `if` guards (a copied owner's local capturing an arm binder or referenced under an `if`), the `ProcRef` guard
     (every local of an owner with a `ProcRef` parameter, copied or kept) and the kept-owner guard.
   - **N, the local's name (rule 3).** `let_proc_generated_name` takes the declaring module.
   - **K, specialization keys (rule 3).** `bound_value_key` appends the file that declares what the bound value
     reads: its binder's `origin`, or the value's own span for a name or field with no binder.
3. **Task 1 (R and its guards), designed to land alone under rule 2, is parked and folded into the batch** (see
   [Task 1, why parked](#task-plan); the figures below are its measured state before `kc3`). It changes only programs refused
   `proc_ref_unknown` on `main` (3,174 of 114,219): with the ko2 kept-owner guard of the re-review, 744 become
   right, the three known rows among them, 92 change refusal code, the rest stay refused; none crashes or gives a
   wrong value, and no digest moves (the narrowed guard, `G3fk`, gave 750 but let 56 programs of the re-review's
   `ko` family crash). In the backlog module exactly the three known rows flip. Parked, its value now waits for the
   batch and a fix of `cross-module-local-capture`.
4. **N and K ship with Task 3, and now with the parked Task 1, in `0.5.0`, one batch, never a standalone merge.** The batch deletes G3 and takes
   G3b (G3 kept only for an owner whose procedure writes a `bind-proc`); its kept-owner guard was measured as the
   narrowed one of `G3fk` and needs a condition of its own beside Task 1's ko2 (the batch's open items).
   Measured with `pat2` left out: no program right on `main` changes value or stops building;
   859 wrong values and 1,765 crashes become right; no refused program crashes or gives a wrong value; 1,580 digests
   move (859 corrected, 650 value unchanged, 71 in an oracle-less family); 16 wrong values become crashes, the open
   `cross-module-local-capture-*` crash that a collision masked.
5. **The closed build's identity of a local does not change.** Keys and DIds stay computed in the declaring module
   from its own expanded syntax; only a specialization Y makes of X's local reads X's entries. Option B of the
   Task 3 attempts crashed because it typechecked X's local as Y's own; nothing here does.

## What was run

Trees, each an export of `main` with a change applied by script (scripts and diffs under
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/clid/`,
nothing committed to `orchestrator/`):

| Tree | What it is | Script |
| --- | --- | --- |
| `main` | `4b524528d` (its `orchestrator/` equals `64d38ab99`'s) | - |
| `R` | Part R with G1 only | `apply_R.py` |
| `R0` | `R` without the closed build's fallback to the earlier modules' keys and DIds | `apply_R0.py` |
| `R1` | `R` with a first G2: every local capturing a parameter of its owner | `apply_R1.py` |
| `R1k` | `R` with G2 only where a call may copy the owner (`functions.kept_where_called` false): the first version's Task 1 | `apply_G2k.py` |
| `R1NK2`, `R1kNK2` | `R1`, `R1k` with Parts N and K | `apply_N.py`, `apply_K2.py` |
| `R1NK23`, `R1kNK23` | `R1NK2`, `R1kNK2` with Task 3's code (its first tip's three files: `origin` compared, Task 2's explicit comparisons deleted) | `t3.diff` |
| `T3` | `main` with Task 3's code alone (probes only) | `t3.diff` |
| `R1P` | `R1` with `pat2`'s `closed/build.py` (tip `bdf6bffa5`) | `pat2.diff` |
| `RNK` | `R` with N and a first K, which qualified the key by the compiling module where the typecheck froze it (superseded: finding 6) | `apply_K.py` |
| `RNK2` | `R` with N and K, no G2 (probes only) | - |
| `G3f` | `R1k` with the reviewer's guard set (`rv-clid/apply_G3.py --all --arm --if --g2q`) | review |
| `G3fk` | `G3f` with the kept-owner guard narrowed: Task 1 as first recommended | `apply_G4.py --fieldkept` |
| `G3fko2` | `G3fk` with the re-review's kept-owner guard (ko2): Task 1 as built | `rv-clid/apply_ko2.py` |
| `F23n` | `R1kNK23` with `G3f`'s guards less G3 (`--nog3`): the review's batch | review |
| `F23nk` | `F23n` with the narrowed kept-owner guard and G3b: the batch as recommended | `apply_G4.py --fieldkept --bindg3` |

The first prototypes are kept as patches against `main`'s `orchestrator/`: `R1k.diff` (86 lines, `compiler.py`
and `closed/frontend.py`) and `R1kNK2.diff` (133 lines, those two with `procedures.py`, `procedure_typecheck.py` and
`procedure_refs.py`); the guard set is `rv-clid/apply_G3.py` on `R1k`, then `apply_G4.py`, kept whole as
`G3fk.diff` (Task 1 as recommended, 171 lines) and `F23nk.diff` (the batch as recommended, 334 lines, Task 3's
first tip included). They are measurements, not copy-safe code. The review's scripts and results are in `../rv-clid/` (`q1.py`: twin, diamond and order
probes; `q2.py`: the K macro probe; `q3.py`: diamond and order without a twin; `rc-*.txt`, `u2-*.txt`: its
tables).

Families: 114,219 programs after removing duplicate keys (`progs.jsonl`). Each is built in process on a tree; the
programs whose build or digest differs from `main`'s are built and run with `orchestrator run` on both sides
(`measure.sh`; the columns of `t3/cmp.py`). `R`, `R1NK2` and `R1NK23` were measured on every program; the others
on the programs those change (`subset.sh`), which hold every program a guard can change: `R1`, `R1P`, `G3f` and
`G3fk` on `R`'s 3,174, `R1k` and `R1kNK2` on those of `R` and `R1NK2` (3,930), `R1kNK23`, `F23n` and `F23nk` on
those of all three (6,585). A guard only removes catalog entries that R adds, so a program it changes is one R
changes or one N, K or Task 3 changes.

| Family | Programs | Source |
| --- | --- | --- |
| The union | 88,212 | `rtx/union.jsonl`: t2gen, rv-t2, bid-review, rv-t1, elf3, cscb, csc3, ccf, rv-ccf, lpv |
| SP, CH, MC, GN, min | 3,919 | the Task 3 review's families beyond the union (`t3r/all.jsonl`) |
| NR, GP | 1,460, 600 | the Task 3 re-review's generators (`t3s/`) |
| `pat2`'s | 19,444 | `rtx/fam.jsonl`: its reviews' S, T, L, G, M, N, X, probes, via, via2, xm |
| XL | 512 | new (`gen_xl.py`): `lib`'s `p`, plain or generic, with or without a command, whose local captures nothing, the parameter, a `let*` name or an arm binder and is called, passed to a pure or an effectful procedure, or both; `m` calls `p` directly or through a third module, with no `p` of its own, a twin, a twin one column over, or another body |
| BK | 72 | new (`gen_xl.py`): `m`'s `p` passes `(bind-proc (proc-ref L.add) :n V)` over its parameter, a `let*` name, an arm binder or a literal to `lib`'s pure or effectful consumer; `lib` writes the same `bind-proc` in a `p` or a `q`, at the same position or one column over, called or not |

Probes `p1.py` to `p9.py` (run by `run.sh`), with `dumpprog.py` (a program's generated procedures and binder
origins), `keytrace.py` (its specialization keys), `capdbg.py` (the binder a capture misses), `diag.py` (a refusal's
diagnostic and frames) and `sites2.py` (the source-site manifest). `flatten.py` writes each two-module program R
changes as one module (`lib`'s forms, then `m`'s, `L.` removed; 1,610 of the 3,174 fit, the others have twins, a
third module or macros), built and run on `main`: it tells a defect the change creates from one the refusal hid.
The backlog module (`tests/test_workflow_lisp_defect_backlog.py`, 511 tests) ran on `main` and every candidate tree.

## Root cause

### The name holds no module

`procedure_typecheck._typecheck_let_proc_expr_impl` names each local with `procedures.let_proc_generated_name`
(`procedure_typecheck.py:1441`, `procedures.py:376`). The hash takes `owner_callable_name=expr.form_path[-1]`, the
owner's authored name (`p`, while the procedure itself is canonicalized to `lib::p`), the local's name, the
binding's line and column (not its file), the parameter and return types, the capture names and the body's
semantic identity. Measured (`p1.py`, `a-twin`): `m.orc`'s and `lib.orc`'s `r`, written at one line and column in
procedures `p` with one body, are both `%let-proc.p.r.2c5eb5921904`; one column over, `lib`'s is
`%let-proc.p.r.f9fa091f8cfe`.

### Where the other module looks it up

A local's signature enters only its declaring module's catalog: `_temporary_procedure_catalog`
(`procedure_typecheck.py:1240`) while its owner is typechecked, then
`compiler._procedure_catalog_with_specializations` in `_infer_stage3_effect_summaries`. Its typed definition enters
the program-wide table `typed_procedures_by_name` under the generated name (`compiler.py:2036`). A module's catalog
is `build_procedure_catalog(procedure_defs, imported_signatures=_imported_procedure_signatures(…))`
(`compiler.py:1450`, `2547`): its own procedures and its imports' *exported* signatures.

Y meets X's local by name in two places, each traced on a refusal (`probe.py` with `TRACE=2`):

- **A copy.** `_compile_stage3_graph` → `functions.normalize_resolved_inline_procedure_calls` with Y's catalog →
  `rewrite`, `LetStarExpr` branch: the `%let-proc-call.` alias of a call by name goes through
  `procedure_refs.resolve_proc_ref_value` → `resolve_proc_ref_name` → `proc_ref_unknown`. Probe `b-plain-call`.
- **An instance.** `_infer_stage3_effect_summaries` →
  `specialization_typecheck.materialize_pending_parametric_specialization` makes `%parametric-call.lib.p.<h>` from
  `lib`'s typed body (`procedure_specialization.specialize_typed_procedure` keeps it), and the next round
  re-typechecks that body (`procedure_typecheck.typecheck_procedure_definitions`) against Y's catalog:
  `typecheck_dispatch._typecheck` for a call by name, `typecheck_calls.typecheck_proc_ref_argument` for a reference
  passed to a procedure lowered on its own, then `resolve_proc_ref_name` → `proc_ref_unknown`. Probes
  `b-gen-call`, `b-gen-ape`.

What survives into a typed body as a reference by name decides which uses reach this: a call by name (its alias),
and a `proc-ref` passed to a procedure lowered on its own. A `proc-ref` passed to a pure procedure is folded, in X,
into a specialization (`%proc-ref-call.lib.ap.<h>`) that Y finds in `typed_procedures_by_name`. A procedure that
passes its local to one with an effect has an effect itself, is lowered on its own and is not copied; only an
instance re-typechecks it.

| Probe | `lib`'s `p` (local `r` capturing a `let*` name unless said) | `m` | `main` |
| --- | --- | --- | --- |
| `b-plain-call` | pure, calls `r` | `(L.p 40)` | `proc_ref_unknown` |
| `nocap-other` | pure, calls `r`, which captures nothing | `(L.p 40)` | `proc_ref_unknown` |
| `trans` | the same | `(T.q 40)`, `t`'s `q` calling `L.p` | `proc_ref_unknown` |
| `b-plain-ape` | pure, passes `r` to `ape` (a command) | `(L.p 40)` | 50 |
| `b-gen-call`, `b-gen-ape` | generic, calls `r`; passes it to `ape` | `(L.p "s" 40)` | `proc_ref_unknown` |
| `b-gen-ap` | generic, passes `r` to the pure `ap` | `(L.p "s" 40)` | 50 |
| `b-gen-call-twin`, `c-call-twin` | generic; plain; calling `r` | also a `p` with the same text at the same position | 67 |
| `c-call-shift` | plain, calling `r`, one column over | the same `p` | `proc_ref_unknown` |
| `lp-cross` | `r` captures `p`'s parameter | `(L.p z)` | `proc_ref_unknown` |
| `lp-same` | the same, in one module | `(p z)` | 12 |

### Where two modules share a definition (F1)

The same missing module makes Y use a definition X made. `a-twin` on `main` (`dumpprog.py`): `m`'s `p` passes its
local to `lib`'s pure `ap`, and `lib`'s `p`, at the same position, passes its own to `ap`. Both references name
`%proc-ref-call.lib.ap.6d680c7f6919`: the specialization name hashes the local's generated name and the capture's key
`binder:workflow-lisp/defproc/p:let:a:0` (`procedure_refs.bound_value_key`), neither with a module.
`procedure_specialization.discover_proc_ref_specializations` skips a name already among the visible typed
procedures (`record_specialization`), so `m` uses `lib`'s, whose bound `a` is read from a binder of `lib.orc`.
`main` reads `m`'s `a` because the two identities are equal (17, at `a-shift`'s digest `dbd474b049ef`); with
`origin` compared the capture finds no binder (`T3`: `a-twin` crashes at `CommandScopeContext.bind`).

### What the closed build needs

The parked Task 3 recorded that an instance finding another module's local "is blocked by
`closed/frontend.py:local_definition_keys_for_module`". It is not, as long as Y does not typecheck X's local. Keys
and DIds are made per module from its own expanded syntax (`closed/frontend.local_definition_keys_for_module`,
`local_definition_dids_for_module`) and merged by generated name (`compiler.py:1916`; `typed_program_from_graph`'s
`setdefault` for imported programs), so X's entries are present when Y's program is built. Option B crashed because
it added X's locals to Y's procedure targets: they came back among Y's typed procedures as base locals, and
`local_definition_keys_for_module(Y, …)` looked for their declarations in Y's syntax. One case needs a change: a
specialization Y makes whose base is X's local (`%proc-ref.%let_proc….<h>` over a capture). Its base is not among
Y's typed procedures, so its key and DId come from the earlier modules' entries. Without that fallback (`R0`), 12 XL
programs crash at `local_definition_keys_for_module` (a generic owner's local capturing an arm binder, passed to a
procedure with an effect); with it they build right.

## Findings

Each measured on `main` and the trees:

1. **The refusal is not about generics** (recorded by the coordinator in `4b524528d`): `b-plain-call`,
   `nocap-other`, `trans`, `c-call-shift`. Generics only add the instance path.
2. **A `bind-proc` over a parameter is keyed by its spelling** (`bound_value_key` → `_source_identity` → `name:k`;
   `keytrace.py`), with no procedure and no module. `p2.py`: `m`'s `p` writes
   `(L.ap (bind-proc (proc-ref L.add) :n k) 10)`; `lib`'s `p` writes the same `bind-proc` over its own `k`:
   - `bp-twin` (same position) and `bp-shift` (one column over): 17 on `main` at digest `1133c60a7c72`, `m`
     using `lib`'s specialization `%proc-ref-call.lib.ap.0b75a056252f`, whose bound `k` reads `lib`'s binder.
     **Task 3 crashes both** (`T3`, `CommandScopeContext.bind`), and `bp-twin-both` (67): right → crash that the
     Task 3 measurements did not include.
   - `bp-other-name` (`m`'s procedure named `q`): a crash on `main` (the shared specialization reads `p`'s binder
     inside `q`); no row records it.
   - `bp-lib-no-p`, `bp-lib-other-param` (`lib` with no such `bind-proc`, or one over `j`): 17 at `7dbb95476bdd`,
     `m`'s own specialization.
   K gives `m` its own specialization in all of them, with or without Task 3 (table below).
3. **The refusal hides open defects.** R without G2 turns 759 refused programs into crashes and 50 into wrong
   values, 704 and 48 of them a local capturing a parameter of its own procedure, the open class
   `cross-module-local-capture-*`, whose crash needs no reference (`functions._binders_readable_in` says so).
   `capdbg.py` on `lp-cross`: the capture reads `lib::p`'s `root` binder `v`, which the copy into `m`'s `run`
   bound as `__pure_procedure_param_…`; the same procedure in one module builds (`lp-same`, 12), and so does a
   capture of a `let*` name bound to `v` (`lp-cross-let`). The 48 wrong values read `m`'s parameter of the same
   name.
4. **G2 belongs to copies.** The first G2 (`R1`: every local capturing a parameter of its owner) leaves Task 1 with
   55 crashes, but under N it refuses 4 XL programs that are right on `main` (a generic `p` with an effect whose
   local captures its parameter, beside a twin in `m`; `main` resolves the twin's name): right → refused. Without
   G2 (`RNK2`) they stay right (114, 114, 114 and 163) and the copies crash as on `main` or refuse. The crash is in
   the copy; an owner lowered on its own is instantiated in Y with its parameter intact. G2 guards only an owner a
   call may copy (`R1k`); what a kept owner still needs is the kept-owner guard (finding 5).
5. **G1 and G2 alone expose defects `main` already has; the guard set exposes none.** `R1k`'s 77 crashes and 2
   wrong values, each an existing defect the refusal hid:
   - 22 with a one-module spelling give exactly that spelling's outcome on `main`: 6 `Definition.resolved_binding_name`
     (cscb, a local in an `if` branch passed to a pure procedure), 8 `CommandScopeContext.bind`, 4
     `_Checker._require_type` and 2 `Renamer.ref` (t2gen, ccf, elf3: arm binders and records captured around
     `match`), and the 2 wrong values (23230 and 19190 where 15764 and 15457 are right): a local capturing an arm
     binder `a`, called inside an inner arm that binds `a` again, the open `let-proc-arm-binder-hides-*` class
     (`p5.py`: `hid-one-module` gives 23230 on `main`);
   - 20 xm programs, a generic owner with an effect whose local reads a field of a record parameter (`b.n`): the
     non-generic spelling of each crashes on `main` at the same site (`CommandScopeContext.bind`, all 20 checked);
   - 37 with neither: 35 NR programs (three modules each defining a generic `p`: 24 `Renamer.ref`, 7
     `_Checker._require_type`, 4 `CommandScopeContext.bind`) and 2 XL programs with a twin (`_unify_type_params`).
   The review found two more ways in (`rv-clid/q1.py`), and a guard for each class. On `R`'s 3,174:

   | Guards | refused → right | refused → crash | refused → wrong |
   | --- | --- | --- | --- |
   | G1, G2 (`R1k`) | 1,724 | 77 | 2 |
   | G1, G3, G2 with its owner from the declaring file | 1,168 | 32 | 2 |
   | and the arm and `if` guards for a copied owner | 903 | 14 | 0 |
   | and the kept-owner guard (`G3f`, the review's) | 700 | 0 | 0 |
   | the same with the kept-owner guard narrowed (`G3fk`, recommended) | 750 | 0 | 0 |

   Both full sets change 94 refusal codes, all still refusals; every one of `R1k`'s 79 exposures stays refused.
   The ways in:
   - **G2 read the wrong owner.** `R1k` finds a local's owner through `local_definition_keys[name][0]`, which a
     twin compiled later overwrites. `tw-cap`: `a`'s pure `p` and `b`'s kept `p` (a command after the call) at the
     same positions, both with a local capturing `k`; `m` imports both and calls `(A.p 1)`. Refused on `main`, a
     crash at `CommandScopeContext.bind` on `R1k`. The owner must come from the local's own declaring file.
   - **A twin compiled after Y.** `xl:gen/arm/refe/twin/via/*`: `t` instantiates `lib`'s `p`, and `m`, compiled
     later, has a twin `p` (`_unify_type_params`). A same-name guard limited to the modules compiled so far still
     leaves these 2 crashes; G3 reads every module's top-level `defproc` and `defworkflow` names.
   - The 14 left before the kept-owner guard: 12 xm (the record-field class above) and 2 elf3 programs whose
     non-generic kept `cn` has a local capturing its parameter `v`, reached in `m` through a `%proc-ref-call.`
     specialization of `cn` (`Renamer.ref`).
   `c-call-shift` (G3: `m` defines a `p`) and `hid-import` (the arm guard) stay refused under the set; `trans` (42), `nocap-other`
   (41), the diamond and order probes without a twin (`q3.py`: 203, 101) build right, and every twin probe of
   `q1.py` gives `main`'s outcome (refused; `tw-h-eff` 101 at `main`'s digest).
6. **A key must be computed in one place.** The first K (`RNK`) qualified the key with the compiling module where
   the typecheck freezes it (`with_bound_value_keys`). A copy that recomputes a capture's key from its binder then
   named a specialization no module had made: 54 programs that build under R crashed with `KeyError` in
   `_compile_stage3_graph` (the new name has no type environment), in the first 71,224 programs built. K as
   recommended puts the file in `bound_value_key`, which every path calls; `p7.py`'s `loop-twice` (ccf) builds
   right under it (11825).
7. **Other refusals change code.** Under Task 1 (`G3fk`), 94 programs change refusal code: 46 to
   `proc_ref_binding_type_invalid`, 28 to `procedure_call_unknown` (the copy of `lib`'s `p` into `m` calls `lib`'s
   non-exported `apm`, which `m` cannot see; `diag.py`: "unknown procedure callee `lib::apm`") and 20 to
   `proc_ref_binding_parameter_unsupported`, diagnostics of existing classes. Each stays a refusal. (`R1k` had 470
   such changes, `name_unknown` and `record_field_unknown` among them.)
8. **The source-site manifest sees the twin.** `sites2.py` on `a-twin`, `a-shift`, `b-plain-ape`: under R the
   three manifests are byte-identical to `main`'s; under N one site of `a-twin`,
   `procedure:m::p@m.orc:3:154`, goes from `facts-unavailable` to `eligible`, as `a-shift` has it: the shared name
   left that site without its lowering facts. Generated names do not appear in a manifest.
9. **Task 3 turns 16 wrong values into crashes, with or without this design.** xm's `*/apply1/pure/same-eff/*`: `m`
   and `lib` each define `lo`, `lib`'s pure `lo` has a local capturing its parameter `k`, and `m`'s `lo` calls
   `L.lo`. `main` gives 7 where 17 is right (the copy reads `m`'s `k`, an equal identity); `T3` and `R1NK23` crash
   at `CommandScopeContext.bind`, the `cross-module-local-capture-*` crash the collision masked.
10. **The batch's own guards.** With G3 kept, the batch turns `b-gen-call-twin` and `c-call-twin` from 67 to
    refused (the review), so G3 goes when N lands. Without it (`F23n`, on the 6,585), two classes are left:
    - 1 right → refused, `xl:gen/param/both/twin/direct/cmd` (163 on `main`): a generic owner with a command whose
      local captures its `Int` parameter and is passed to a pure procedure, beside a twin. The kept-owner guard's
      second clause (a generic owner whose body holds a `%proc-ref-call.` specialization) refuses it. The class
      that clause is for (finding 5's 12 xm) reads a *field* of the captured parameter (`b.n`). Narrowed to a
      local that reads a field of a captured parameter of its owner, it keeps the XL program at 163 and `main`'s
      digest, and Task 1 still exposes nothing (750 right on `R`'s 3,174, 50 more than the review's clause).
    - 24 NR refused → crash, all `ValueError: unbound source name 'k'` at `Renamer.ref`
      (`nr:gen/<m>/<lib>/let/ape/<two|three>` with `bind` on one side): three modules each define a generic `p`,
      and one `p`'s local, binding a residual parameter with `bind-proc`, is passed to the effectful `ape`. Their
      sibling with `bind` on both sides (`nr:gen/bind/bind/let/ape/two`) crashes on `main` with the same message at
      the same site. G3b, G3 kept only for an owner name whose `defproc` in some module writes both a `let-proc`
      and a `bind-proc`, refuses all 24 (and turns 2 of those `main` crashes into refusals), and the twins without a
      `bind-proc` keep N's resolution (`b-gen-call-twin`, `c-call-twin`, `q1.py`'s `tw-h-*` build right).
11. **Gaps the guards and keys leave.**
    - G1 is unobservable and Task 1 has none (the code review, `rv-clid1/gen_g1.py`: 28 programs give the same
      outcome with and without it, as do 4 more where a generic procedure of a third module forwards its own type
      parameter). A local whose signature names a type parameter exists only in its owner's generic body, its
      generated name holding the parameter's name; another module meets a local through an instance, whose local
      is named with the instance's types, so the lookup never reaches it; and the owner's own module refuses such
      an instance (`type_mismatch`, `gen-T-own`).
    - G3 and G3b read top-level `defproc`/`defworkflow` forms, so a `defproc` written through a top-level macro
      call is missed. This was reached: the code review's `mac` family (`(defmacro emit (form) form)` writing the
      twin `p` in `m`, compiled after `t`, which instantiates `lib`'s `p`) gave 1 refused → crash at
      `_unify_type_params` on Task 1's first tip. Task 1 now takes a module not yet compiled that has a top-level
      macro call to define every name (reading the call's form would miss a macro that computes the name), which
      gives up 15 of that family's 23 refused → right; G3b, in the batch, needs the same.
    - K keys only `origin[0]`, the binder's file, not its macro-expansion frames. Two expansions of one macro in
      same-named procedures of two modules would share a key. Unreachable today: a `bind-proc` over a binder that
      a macro writes is refused `name_unknown` on every tree (`rv-clid/q2.py`); `bind-proc-macro-computed-names`'s
      expansion key closes it when it lands.

### The probes on each tree

Value (or outcome), and the first 12 hex digits of the digest where it matters; `ref` is `proc_ref_unknown`, `CSC`
a crash at `CommandScopeContext.bind`. `R1k` and `R1kNK2`, `R1kNK23` give the same on every probe below as `R1`,
`R1NK2`, `R1NK23`. Task 1 as recommended (`G3fk`) gives `R1`'s outcome on each, except `c-call-shift` and
`hid-import`, refused; the batch (`F23nk`) gives `R1NK23`'s, except `hid-import`, refused.

| Probe | `main` | `T3` | `R1` | `R1NK2` | `R1NK23` |
| --- | --- | --- | --- | --- | --- |
| `a-twin` (F1) | 17 `dbd474b049ef` | CSC | 17 `dbd474b049ef` | 17 `dbd474b049ef` | 17 `dbd474b049ef` |
| `b-plain-call`, `b-gen-call` | ref | ref | 50 | 50 | 50 |
| `b-gen-ape` | ref | ref | 50 `ape` | 50 `ape` | 50 `ape` |
| `nocap-other`, `trans` | ref | ref | 41, 42 | 41, 42 | 41, 42 |
| `c-call-twin` | 67 `bef233d948ae` | 67 `23e2a7980731` | 67 `bef233d948ae` | 67 `bef233d948ae` | 67 `23e2a7980731` |
| `c-call-shift` | ref | ref | 67 `bef233d948ae` | 67 `bef233d948ae` | 67 `23e2a7980731` |
| `bp-twin`, `bp-shift` | 17 `1133c60a7c72` | CSC | 17 `1133c60a7c72` | 17 `7dbb95476bdd` | 17 `7dbb95476bdd` |
| `bp-twin-both` | 67 `e22073956866` | CSC | 67 `e22073956866` | 67 `3dc1261cf450` | 67 `3dc1261cf450` |
| `bp-other-name` | CSC | CSC | CSC | 17 | 17 |
| `gen-T-other` (G1) | ref | ref | ref | ref | ref |
| `lp-cross` (G2) | ref | ref | ref | ref | ref |
| `lp-cross-let` | ref | ref | 12 | 12 | 12 |
| `hid-import` (right: 15764; in one module `main` gives 23230) | ref | ref | 23230 | 23230 | 23230 |

`c-call-shift` builds the twin's closed program: the closed build's identity of a local is position-free, as
designed. `T3` moves `c-call-twin`'s digest by itself (a Task 3 move of a collision program). On the four XL
programs of finding 4, `R1k`, `R1kNK2` give 114, 114, 114 and 163, as `main` does.

## Options

Each option is judged on: which programs' digests move (and so whether recorded runs resume), `source_sites` and
its manifest, the closed build's `local_definition_keys_for_module`, and the specialization keys.

### Option 1 — the program's locals visible by name; each name and key holds its module (recommended)

- **R.** In `compiler._compile_stage3_graph`, Y's `imported_procedure_signatures` (`compiler.py:1450`) also holds
  the signature of each generated local already in `typed_procedures_by_name` (modules compiled before Y; an
  imported module is always compiled first, so a transitive import is covered, `trans`), except a specialization
  and a local [the guard set](#the-guard-set) leaves out. Y's own names take precedence. In `closed/frontend.py`,
  `local_definition_keys_for_module` and `local_definition_dids_for_module` take the accumulated
  `local_definition_keys` and `local_definition_dids`, and a specialization whose base local is not in this module
  reads its base's entry from them.
  - Digests: none moves for a program that compiles on `main` (all 3,174 changes start refused).
  - Resume: no recorded run can be of a refused program. Rule 2.
  - `source_sites`: the manifests of the probes are byte-identical.
  - Closed build: every local keeps its key and DId; a specialization made in Y of X's local takes X's.
  - Specialization keys: unchanged.
- **N.** `let_proc_generated_name(…, module_name=…)` hashes `module::owner` and shows the module
  (`%let-proc.lib.p.r.<h>`); `_typecheck_let_proc_expr_impl` passes `type_env.module_name`. Consumers of the name
  test only the `%let-proc.` prefix (`functions.py:1797`, `procedure_refs.py:306`).
- **K.** `procedure_refs.bound_value_key` appends `@<file>` to a non-literal key: the binder's `origin` file
  (binding-identity Task 1 records it) for a binder key, the value's span file for a name or field key. The key
  goes only into the hash of a specialization name, as the absolute path of a computed value's position already
  does.
- **N and K together** (measured together; by construction N alone leaves the `bind-proc` sharing of finding 2,
  and K alone the shared local of a twin):
  - Digests: a generated name or a key is not a digest input (the closed program records keys and DIds; the probes
    build in a fresh temporary directory each time and `bp-lib-no-p` keeps `main`'s digest). They move the
    programs where two modules shared a local or a specialization. Measured (`R1kNK2` against `main`, on the
    programs `R` and `R1NK2` change; `R1NK2` on every program, which changes nothing else): 460 digests
    move with the value unchanged, all in families of same-named procedures (SP 288, NR 130, GP 20, XL 18, BK 4;
    the probes `bp-twin`, `bp-shift`, `bp-twin-both` and the backlog's twin control move the same way); no right
    value changes; 238 crashes
    become right (NR 156, SP 72, XL 6, BK 4) and 26 become refusals (SP 18, XL 8: a copy capturing its owner's
    parameter that found the twin's local and now meets G2); 30 NR crashes move site (`_unify_type_params` to
    `CommandScopeContext.bind`).
  - Resume: a recorded run of a moved program is refused by `resume` with `resume_program_changed`. Rule 3.
  - `source_sites`: the twin's site gets its lowering facts (finding 8).
  - Closed build: keys unchanged in content; a twin pair is two entries instead of one overwritten.
  - Specialization keys: two modules never compute one key over values read from their own binders (finding 2).

### The guard set

One small function, `_admitted_local(procedure, facts)` in `compiler.py`, with a helper per guard (complexity at
most 12 each), decides whether Y's catalog holds an earlier module's local; the batch edits only it, and the fixes
of the guarded classes delete it. A local is left out when:

- **No G1.** A local whose signature names a type parameter needs no guard (finding 11): the earlier
  prototypes' G1 changes no outcome.
- **G3 (Task 1 only).** Its owner's base name is a `defproc` or `defworkflow` of another module anywhere in the
  program, compiled yet or not: the rule of `wcc/elaborate._shared_procedure_names`, over every module's top-level
  forms; and a module not yet compiled that has a top-level macro call counts as defining every name (finding 11).
  The same-named-procedure class is what N, K and Task 3 fix.
- **G3b (the batch, in G3's place).** As G3, only for an owner name whose `defproc` in some module writes both a
  `let-proc` and a `bind-proc` (finding 10).
- **G2.** It captures a parameter of its owner, and a call may copy the owner (`not
  functions.kept_where_called(owner)`). The owner is the procedure of the local's declaring file
  (`module::owner_callable_name`), never the entry of `local_definition_keys`, which a twin overwrites.
- **The arm and `if` guards.** Its owner may be copied, and the local captures a `match` arm binder, or the owner
  references it under an `if`. The arm-binder kind is stored on `GeneratedLocalProcedure` when the typecheck
  names the local (the prototype used a process-wide table).
- **The `ProcRef` guard (the code reviews' `kc` and `kc2` findings).** Its owner, copied or lowered on its own,
  generic or not, has a `ProcRef` parameter: every local of it is left out. Given a reference over a capturing
  local of Y (`proc-ref` or `bind-proc`), such an owner calling its own local by name crashes whatever that local
  captures: at `Renamer.ref` where it is kept (`kc`, 8 refused → crash on Task 1's first tip), at
  `CommandScopeContext.bind` where Y copies it (`kc2`, 8 refused → crash on the code review's tip, which guarded
  only a non-generic kept owner). Cost: on `R`'s 3,174 none of the 744; `kc`'s 28 refused → right of the first
  tip and `kc2`'s 98 of the code review's tip. The alternative not taken (V2: no `ProcRef` guard for a generic
  kept owner, left to ko2's clauses) kept 48 of `kc2`'s 98 with every gate 0, a cost of 50 (6.7% of the 744); the
  coordinator took the single rule, since reviewers have twice bypassed the generic kept-owner clauses. The next
  review's `kc3` family bypassed this guard too (24 refused → crash), through a generic parameter `F` instantiated
  to a `ProcRef`; counting every parameter of type-parameter type as a possible `ProcRef` kept 286 of the 744 and
  undid Task 1's own rows, and Task 1 was parked ([Task 1, why parked](#task-plan)).
- **The kept-owner guard (ko2, the re-review's repair).** Its owner is generic and lowered on its own (a
  non-generic kept owner is reached in Y only through a `%proc-ref-call.` specialization over a `ProcRef`
  parameter, which the `ProcRef` guard covers), the local captures anything, and either the owner's body holds a
  `%proc-ref-call.` specialization and some capture is not a parameter of scalar type (`Int`, `String`, `Bool`,
  `Float`), or the owner's authored body writes a `bind-proc`. On `R`'s 3,174 it gives Task 1 744 programs right,
  0 crashes and 0 wrong values; on the re-review's `ko` family (520 programs: a generic kept owner's local
  capturing a record parameter read by field, passed to a procedure or through a `let*` name, an `Int` parameter,
  with or without a `bind-proc`) 0 refused → crash and 72 right. It gives up 6 admissions that are safe. The
  narrowed guard of the first revision (`G3fk`: a field read of a captured parameter) gave 750 on `R`'s 3,174 but
  let 56 `ko` programs crash (a record parameter passed to a procedure, a `let*` alias of it, a `bind-proc` over
  the local); the review's clause, with no field condition, gave 700. Its earlier non-generic clause (a local
  capturing the owner's parameter) is deleted: its removal changed no program of `R`'s 3,174 or the review
  families, since every such owner Y reaches has a `ProcRef` parameter.

The facts (the module of each source path, each base name's defining modules, the owner-name set of G3b) are
computed once per program from `graph.modules_by_name`.

### Option 2 — Y declares its own copy of X's local

Y re-typechecks X's `let-proc` form when it copies or instantiates X's procedure, registering the local under a
name of its own, as it does for its own locals. This is Option B of the Task 3 attempts made sound: the closed build
would need to find the declaration of a local that Y owns in X's syntax (a per-module declaration lookup keyed by
the binder's `origin`), since `local_definition_keys_for_module(Y, …)` reads only Y's expanded syntax.

- Digests: none for programs that compile, if the lookup is right; the parked attempt that took this road crashed,
  and the lookup is new code in the closed build.
- It does not end F1 or the `bind-proc` sharing (finding 2): the specialization names would still hold no module,
  so it needs K anyway.
- Each copy re-typechecks a body already typechecked, with Y's binders in scope, the path where the
  `cross-module-local-capture-*` crash starts.

Not prototyped beyond the parked branch: more code than Option 1's R, in the closed build, for a subset of its
effect.

### Option 3 — a local named by its definition identity

`let_proc_generated_name` returns the DId the closed build computes, (module, owner, local, ordinal), instead of a
hash. Names would hold the module (as N) and be position-free, and R's fallback would go (the name is the key). But
the ordinal is assigned by the closed frontend over expanded syntax, after the typecheck that needs the name, so the
typecheck would have to reproduce that numbering; and an instance of a generic owner whose local's signature names a
type parameter needs a name per instance, which the hash's types give today. Same outcome as Option 1 at a higher
cost; a later simplification once one numbering serves both.

## Recommendation

Option 1. The design proposed two merges, Task 1 alone under rule 2, then the batch (Tasks 2 and 3) in `0.5.0`;
after the guard bypasses Task 1 is parked and folded into the batch, with a real fix of
`cross-module-local-capture` ([Task 1, why parked](#task-plan)).

- **Task 1: R and the guard set, as designed to land alone under rule 2.** On its last measured tip it delivered
  744 programs right (the three known rows among them), moved no digest, and exposed nothing on the families
  measured then; the `kc3` family later exposed 24 refused → crash. The alternative the review raised, landing R
  inside the batch once the guarded classes are fixed, is the one now taken, for the `cross-module-local-capture`
  class at least. The guards
  are deleted by the fixes of their classes: G3 by N (in the batch), G2 and the kept-owner guard by the fix of
  `cross-module-local-capture-*` (the whole-program test `functions._binders_readable_in` makes for the same
  class), the arm and `if` guards by the arm-binder and `if`-branch fixes.
- **The batch: N, K and Task 3 together**, in `0.5.0` with `pat2` and `bind-proc-macro-computed-names`, never a
  standalone merge. Without N, Task 3 meets the shared local name (the 36 right → crash of its first attempt);
  without K, the shared `bind-proc` specialization (`bp-twin`, `bp-shift`, `bp-twin-both` right → crash, finding
  2). The batch deletes G3 and takes G3b (finding 10). Measured (`F23nk` against `main`, on the 6,585 programs any
  measured tree changes; `R1NK23` on every program): right on `main` then different 0; refused → crash 0;
  refused → wrong 0; wrong → right 859 and digests moved with a corrected value 859, as Task 3's revised tip alone
  (`t3r/qd`); crash → right 1,765; refused → right 1,255; refusal code changed 209; digests moved 1,580 (859
  corrected, 650 value unchanged, and the 71 of the oracle-less t1 family that `qd` moves too); crash → refused
  28; wrong → crash 16 (finding 9). In the backlog module it flips the ten rows of Tasks 1 and 3 and moves two
  pins (below).
- **`pat2`** changes `closed/build.py` only (a nested `ProcRef` bound argument reads its forwarded slot under the
  passing parameter's path); R changes `compiler.py` and `closed/frontend.py`, N and K the typecheck and
  `procedure_refs.py`. No file is shared. Measured: `R1P` (`R1` with `pat2`'s `closed/build.py`) gives each of
  `R`'s 3,174 programs `R1`'s build, digest, value and log; the review found `R1kNK23` with `pat2` equal to
  `R1kNK23` on the 6,585 and to `pat2` alone on `pat2`'s 985, and against `main` 859 wrong → right, 2,609 crash →
  right (1,767 and `pat2`'s 842), 0 right → different and 16 wrong → crash. `pat2`'s 19,444-program family was
  not rerun with it. The two land in either order.

## Versioning

Under [rules 2 and 3](../../specs/versioning.md#targets-and-identity):

- **Task 1: rule 2 by its own effect.** It admits source refused before and moves no identity of source that
  compiles (measured on 114,219 programs); on the parked tip it turns no refused program into a crash or a wrong
  value except `kc3`'s 24. Its entry in the change list ("Source admitted without a new target") would state the
  class: a procedure of another module whose `let-proc` local is called by name, or passed to a procedure lowered
  on its own, builds as it does where its own module calls it. Parked and folded into the batch, it lands inside
  the batch's `0.5.0` entry as a rule-2 admission; no entry for it is on `main`.
- **The batch (Tasks 2 and 3): rule 3.** N and K move the digests of the programs where two modules shared a local
  or a specialization, and Task 3 those of its collision programs, without changing what any source means. In
  package `0.5.0`, `v0.4.0` the last release that resumes them, under one compatibility-table row ("A module's
  local, `bind-proc` specialization or binder is no longer shared with a same-named procedure of another
  module"), with `pat2` and `bind-proc-macro-computed-names`, the batch the binding-identity design and `pat2`
  already propose. Its programs that start compiling (crash → right) are rule-2 admissions inside the same
  entry; its crash → refused (28) are programs that never built. Its 16 wrong → crash (finding 9) compiled to a
  wrong value and stop compiling: Task 3 alone does the same, and the entry names them as an exception, as the
  existing entry does for nine wrong values refused `name_unknown`; that exception is the owner's to accept with
  the batch.

## Task plan

Every task is measured against `main` on the families of [What was run](#what-was-run) (the union is
`rtx/union*.jsonl`) with the gates of `t3/cmp.py`: right on `main` then different, crash → wrong, refused → crash or
wrong, builds but fails at run, log differs, digests moved. Each task runs the backlog module and the probes, and
records its rows, the versioning entry and the ledger.

**Task 1 — R and the guard set. Rule 2. Parked; folded into the batch.**

**Why parked.** Each review round built a family that reached past the guard set, and each repair was bypassed by
the next: `ko` 56 refused → crash (the narrowed kept-owner guard), `kc` 8 and `mac` 1 (the ko2 tip), `kc2` 8 (the
`ProcRef` guard for a non-generic kept owner only), `kc3` 24 (the `ProcRef` guard for every owner, bypassed by a
generic parameter `F` instantiated to a `ProcRef`). Every bypass reaches one crash of `main`,
`cross-module-local-capture`: Y passes a reference over a local that captures something, and X's owner calls its
own local by name. A guard can only approximate that class from the owner's signature, and the most conservative
one (a parameter of type-parameter type counts as a possible `ProcRef`) kept 286 of the 744 on `progs.jsonl`,
past the stop rule (more than 25% of the 744 lost; it lost 61.6%), and undid Task 1's own rows. The coordinator
ruled to stop guarding: Task 1 joins the batch and lands with a real fix of `cross-module-local-capture`, which
deletes G2, the `ProcRef` guard and the kept-owner guard instead of adding to them. The parked branch,
`worktree-agent-a4f74b150b2fb4123` at tip `a2fe716b1`, holds the code, the test rows and its ledger rows (the guard history is [the guard set](#the-guard-set) and the
rows and mutations below); its
last measured state is every gate 0 but `kc3`.

- Files: `compiler.py` (the catalog, `_admitted_local` and its helpers, and the fallback,
  `_record_local_definition_entries`, which gives a specialization of an earlier module's local that local's key
  and DId and passes `closed/frontend.py`'s two functions only the module's own locals, so they are unchanged), the
  `GeneratedLocalProcedure` field for the arm-binder kind (`procedures.py`, set in `procedure_typecheck.py`).
- Rows: `generic-instance-local-other-module`, `-passed-effect`, `-non-generic` leave `KNOWN` (50, 50 with `ape`,
  50; with the ko2 kept-owner guard the only rows that flip, every other row and pin unchanged). New right rows:
  `-called-transitively` (`trans`, 42), `-no-capture` (`nocap-other`, 41), `-diamond` (`q3.py`'s `dia-no-twin`,
  203), `-import-order` (`q3.py`'s `order`, 101), and the XL program of the fallback (`xl:gen/arm/refe/none/direct/pure`,
  90: a generic owner's local capturing an arm binder, passed to a procedure with an effect). New known rows,
  refused `proc_ref_unknown` by a guard: `cross-module-local-capture-called` (`lp-cross`, wanted 12; G2), `tw-cap`
  (`q1.py`, wanted 102; G3, and G2 once G3 goes, a crash when G2 reads the owner from `local_definition_keys`), the XL twin through a third module
  (`xl:gen/arm/refe/twin/via/pure`, wanted 115; G3, a crash when G3 sees only the modules compiled so far),
  `-one-column-from-twin` (`c-call-shift`, wanted 67; G3) and `hid-import` (wanted 15764; the arm guard), each
  with the guard named; after the re-review also the `if` guard's `cscb` `L7/if-branch/pure/called/pure/literal/cross`
  (wanted 21), the kept-owner guard's `xm` `lo` (10) and `elf3` `cn` shape (14), and three `ko` shapes it must
  refuse (`Bx/direct-call/both/gen`, `Int/direct/bind/gen`, `Bx/alias/both/gen`); after the code review the
  `kc` program (`-kept-callee-calls-own-local`, wanted 14 with log `y`) and the `mac` program
  (`-twin-written-by-macro`, wanted 115 with log `ape ape`); after the code re-review the `kc2` program
  (`-copied-callee-calls-own-local`, wanted 13). The twin control keeps its pin.
- Gates: right on `main` then different 0; digests moved 0; refused → crash 0; refused → wrong 0; crash → wrong 0;
  builds but fails at run 0; log differs 0.
- Mutations: G2's owner read through `local_definition_keys`, run with G3 off (on `R1k` `tw-cap` was refused with
  the fix and crashed without it; under the full guard set it fails no test: the kept-owner guard refuses `tw-cap`
  either way, and with that guard off it crashes either way, since the catalog's entry for a shared name is the
  later twin's); G3 limited to the modules
  compiled so far (the XL via-third-module row crashes); G3 without its macro clause (the `mac` row crashes); G2
  removed (`cross-module-local-capture-called` crashes); the `ProcRef` guard removed (the `kc` and `kc2` rows and
  `-kept-callee-captures-parameter` crash); the `ProcRef` guard limited to kept owners (the `kc2` row crashes); G3 removed (`R1k`'s NR and XL crashes return); the `if`
  guard removed (the 6 `cscb` crashes at `Definition.resolved_binding_name`); the arm guard removed (the t2gen, ccf
  and elf3 crashes and the 2 wrong values; `hid-import` catches it); the kept-owner guard removed (the 12 xm and 2
  elf3 crashes, and the `ko` crashes);
  the fallback removed (`R0`'s 12 XL crashes); Y's own names not taking precedence (the twin control must keep its
  digest).

**Task 2 — N and K, and Task 3 — the binding-identity Task 3. Rule 3. One batch in `0.5.0`, never a standalone
merge.**

- Files: `procedures.py`, `procedure_typecheck.py` (N); `procedure_refs.py` (K); Task 3's own (its plan); in
  `_admitted_local`, G3 deleted and G3b added.
- Rows of N and K: `bp-twin`, `bp-shift`, `bp-twin-both` (right on `main`, their digests move to `m`'s own
  specialization's); `bp-other-name` (crash on `main`, 17); the twin control
  `let-proc-local-name-two-modules-generic` keeps 67 and its pin moves; `c-call-shift` and `q1.py`'s `tw-h-*`,
  `dia` and `chain` become right (101 or 201: G3 deleted); one SP and one NR shape that become right (crashes on
  `main`); `xl:gen/param/both/twin/direct/cmd` keeps 163 (the kept-owner guard's field condition); one NR row
  with `bind` on one side, refused by G3b (wanted 68; it crashes without G3b).
- Rows of Task 3: its plan's, and F1 (`a-twin`), `bp-twin`, `bp-shift`, `bp-twin-both` right. On `F23nk` the
  backlog module flips, beyond Task 1's three rows, seven known rows to their wanted outcomes:
  `computed-capture-same-name-helper` (24), `let-proc-arm-binder-two-modules-own-local`, `-own-local-generic`,
  `-own-local-generic-callee` (105 each), `-two-modules-tail` (57), `-two-modules-beside-command` (57, the row
  the binding-identity Task 2's guard put back in `KNOWN`) and `same-name-module-kept-callee-reads-own-parameter`
  (`[12]`); two pins move, the masked row `binder-origin-two-modules-if-condition-masked` (Task 3's planned move)
  and the twin control. No other row changes.
- Gates: right on `main` then different 0 (a digest move with the value unchanged is listed, not a failure);
  refused → crash 0; refused → wrong 0; crash → wrong 0; the 16 wrong → crash of finding 9 listed by id with their
  row; every moved digest listed by id.
- Mutations: G3 kept (`b-gen-call-twin`, `c-call-twin` refused); G3b removed (the 24 NR crashes); the kept-owner
  guard without its field condition (`xl:gen/param/both/twin/direct/cmd` refused); K computed where the
  typecheck freezes it instead of in `bound_value_key` (finding 6's `KeyError`s).
- Open, from the re-review (Task 1 depends on neither):
  - G3b reads authored text, so a `bind-proc` that a macro writes bypasses it: the family `nrm` gives 24 refused →
    crash on `F23nk`. Counting macro calls instead is too broad (25 right → refused). The batch needs a condition on
    the owner's expanded body.
  - Task 1's ko2 kept-owner guard, in its generic clause, refuses 4 programs that are right on `main` under N, so
    the batch needs a kept-owner condition of its own.
- Evidence: the whole families against Task 1's tip; the two-directory build of a moved row (one digest: the key
  holds an absolute path only inside a hash); `pat2`'s families with the batch; the owner's `ptycho-2026`
  workflows compiled unchanged or each change listed.

**Later — the guards' classes.** The fix of `cross-module-local-capture-*` deletes G2 and the kept-owner guard and
turns finding 9's 16 crashes right (the families' 704 crashes and 48 wrong values under R measure it); the
arm-binder and `if` fixes delete their guards; the fix of finding 10's `unbound source name` crash deletes G3b.

## What this makes harder

- Y's catalog holds every earlier module's locals. A change that names a local differently where it is copied
  (per instance, per expansion) turns a resolved reference back into `proc_ref_unknown` silently; the three known
  rows and the transitive row catch it.
- G2 restates, at the catalog, a class `_binders_readable_in` already tests, and reads `kept_where_called` before
  the copy runs. Both must go with the class's fix, or one keeps refusing what the other admits.
- The guard set keeps 2,330 of `R`'s 3,174 programs refused that R alone would resolve; each is refused for a
  named class until that class's fix deletes its guard. G3 and G3b read syntax (top-level forms, and for G3b
  whether a `defproc` writes `bind-proc`), so a rename of those forms needs the scan updated with it; G3 takes a
  module with a top-level macro call to define every name until it is compiled.
- A guard's figures hold for the families measured; a program shape outside them can still reach an unguarded
  defect through R. The gates of each later change to the guard function rerun the families.
- After K, a specialization name depends on absolute paths of binders' files. A cache or manifest keyed by such a
  name must not outlive a move of the source tree; none exists today.
- The closed build's fallback makes `local_definition_keys_for_module` depend on the modules compiled before;
  compiling a module alone (an incremental build) must pass those tables too.

## Rulings and open questions

Closed by the coordinator's rulings of 2026-12-09, after the review:

1. **The exposures of Task 1.** None are accepted: Task 1's gates are refused → crash 0 and refused → wrong 0,
   met by the guard set with the ko2 kept-owner guard (744 right, 0, 0). Superseded for landing by the later
   ruling below: Task 1 is parked and folded into the batch.
2. **N and K before Task 3, or with it?** With it: N, K and Task 3 are one batch in `0.5.0`, under one
   compatibility row, never a standalone merge. The batch deletes G3. It accepts no right → refused (the
   kept-owner guard's field condition keeps the one the review found right) and no refused → crash (G3b
   refuses the 24 NR programs; without it, they would go to the owner as named batch exceptions).

3. **Task 1 after `kc3`.** Parked, not merged: the guards' approach is stopped, since the most conservative
   clause lost 61.6% of the 744 (the stop rule: more than 25%). Task 1 lands in the batch with a real fix of
   `cross-module-local-capture` ([Task 1, why parked](#task-plan)).

Open, for the owner: the `0.5.0` batch, as the binding-identity design and `pat2` already ask, with its one named
exception (finding 9's 16 wrong → crash, which Task 3 produces alone too).
