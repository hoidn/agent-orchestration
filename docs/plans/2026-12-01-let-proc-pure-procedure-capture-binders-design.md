# `let-proc` Captures In Expanded Pure Procedures: Design

## Outcome

Built and closed: Tasks 1 to 4 are on `main`, and Task 5 (records) edited the
[frontend specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references)
open-defect table, the [versioning change list](../../specs/versioning.md#source-admitted-without-a-new-target-surface-coherence),
the backlog plan's Defect Table and the roadmap's Lane D line. The authoritative account of each task is its
row of 2026-12-01 in the [backlog plan's ledger](2026-11-13-compiler-and-runtime-defect-backlog-plan.md#ledger)
("let-proc capture design, Task 1" to "Task 5"), and the row state is `tests/test_workflow_lisp_defect_backlog.py`;
where they differ from the body below, they win. No digest of a program that compiled moved. Where the build
departs from this note:

- **Task 1 (Part D)** as designed; its provider rows are named `role-model-two-calls-if-match` and
  `-match-if` (not `-two-ifs`, `-concat-then-if`). Its review found a call inside a role's model argument
  crashing (`role-model-procref-call`, `KNOWN`).
- **Task 2 (Part C)** narrowed by measurement (as written it moved 53 digests and turned 340 refusals into
  crashes): outside closed builds a `bind-proc`'s bound value that reads a procedure parameter is not kept as
  history (`_reads_procedure_parameter`), so the effectful-literal class stays refused, and in closed builds
  each effectful bound value is bound whole to a fresh name beside the binding; `T9.1-bind-proc-if-condition` and the two
  `T9.1-local-parameter-capture-if-*` rows stay `KNOWN`.
- **Task 3 (Part B)** added a refusal the note did not plan (`functions._refuse_moved_bound_value`, `main`'s
  `procedure_lowering_unresolved`) for a moved key reaching a kept call, bound inside another reference, or a
  field of a renamed parameter passed on (`T9.5-passed-kept-callee*`, `T9.5-local-capture-passed`,
  `T9.5-parameter-field-passed`, `KNOWN`); one accepted code move (`T9.5-argument-computed-let-name`,
  `name_unknown`); new open-on-`main` rows `bound-argument-consumer-parameter*`,
  `bind-proc-macro-computed-names`, `computed-capture-*`.
- **Task 4 (Part A)** stamps bare argument names only (a nested argument `bind-proc` stays refused,
  `W.nestarg.*`), refuses at a kept call with `main`'s codes, and does not read a binder of one module through
  the map while another module writes a `let-proc` local (`cross-module-local-capture-*`, `t4`, `t4b`, `KNOWN`).
  `E8-computed-parameter` stays refused (the note predicted 4). Against "the design adds no refusal": nine
  programs that ran wrong on `main` are now refused `name_unknown`; and against the gate, accepted: one
  refused-to-crash program (`c-mod-lib-local-input`) and 22 refusal-code changes. `W.arg.pl`, `.apkr` and
  `.apek` stay wrong on both sides (the by-name fallback).

**Status: design note, 2026-12-01, revised twice the same day after independent reviews; built and closed
(see [Outcome](#outcome); the body below is the note as accepted).** Written against
`main` at `8cb57dc24`, revised against `6bda32d19` (the same compiler code, release `0.4.0`). It settles the open
rows the specialization-key batch left (the
[backlog plan's ledger](2026-11-13-compiler-and-runtime-defect-backlog-plan.md#ledger), rows of 2026-12-01):
`let-proc-alias-capture-rebound-pure-parameter`, `let-proc-role-result-capture-passed-loop-in-procedure`,
`let-proc-local-result-as-role-model`, finding T9.5, `E8` and the rest of T9.1. It is a plan-directory note: the
[frontend specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references) (its
open-defect table), [`specs/versioning.md`](../../specs/versioning.md#targets-and-identity) and the code change
when the tasks below land, not before. No task here spends on a provider; every check uses stand-in commands and
the stand-in provider fixture.

**Revision.** The review of the first version (commit `55c4e5bc4`, rebased onto `6bda32d19` as `9a0aede37`)
found two faults in Part A, both reproduced
here: a parameter's binder identity names no module, so the first map read the wrong parameter when two
procedures of one name in two modules were expanded one inside the other (its Program 1: refused on `main`, 20
where 12 is wanted); and the first reader changed a read that works today (`w03`'s digest moved). Part A is
redesigned (below); Parts B, C and D keep their mechanism and take the review's smaller corrections.

**Second revision.** The review of the redesign (`fb30b270c`) found that its owner, a definition's own name, never
matched for a procedure with a `ProcRef` parameter: the procedure is expanded as its specialization (owner
`%proc-ref-call.m.outer.…`) while the bound values it reads come from rows made in the base procedure's typecheck
(owner `m::outer`), so the map missed and four programs refused on `main` crashed on the tip (`S1`, `S2`, `ap3`,
`R5`), breaking the design's own gate; and that the reader's visibility test ignored the owner. The owner is now
the base definition's name, the visibility test compares owners, a parameter pushed twice is refused where it is
read (`ap3`), and a value the map cannot reach stays refused as on `main`: a local's capture that is itself a
reference (`w02`) and a value with no binder (`w02d`). The coordinator's rulings on the review, (b) "a value
readable neither today nor through the map is refused" and (c) "a push that finds its key already live is
refused", are built in these narrower forms; their literal forms were measured and break the gate (Part A).

**Third revision.** The review of the second revision's patch found one gate break: `A13` (a local reading its own
parameter through a `let*`-bound reference passed to `apply1`) is refused on `main` and crashed on the tip,
because the bound value carries the binder the local's parameter gets in its creator's typecheck (kind `param`, no
owner) while the map holds the one the local's specialization makes (kind `root`, the local's base name); and
`A12` (the argument-position spelling) changed its refusal to `name_unknown`. The local's `param` binder now
carries the local's base name, the map keys it as its `root` twin of that owner, the argument-position stamp covers
it, and the refusal at an expanded call is the reviewer's rule (a value reading a renamed formal whose binder has
no live entry is refused). `A13` and `A12` run to 7, and the shapes the second revision kept refused for want of a
binder (`w02d`, `v8`, `v8-q`) run to 11.

## Decision in brief

1. The rows have **four causes, not one**. Only `-pure-parameter` and `E8` need the renamed parameter's binder;
   T9.5 needs the specialization key to survive the copy; the loop row and T9.1 are the condition hoister
   treating a value read from its binder as code; the role-model row is the preparation key refusing an
   unresolved `if`.
2. **Option (b), re-key during expansion, made concrete**: while a pure procedure's body is rewritten, the
   expansion maps each parameter's binder, **keyed by the base definition that owns it and its identity**, to its
   fresh name, and reads through the map **only a bound argument that cannot be read today** (its binder, owner
   included, not visible). The owner is a new field of the binder identity that is not compared, hashed or keyed.
   The `E8` refusal stays for calls the expansion keeps, for a parameter pushed twice (two specializations of one
   base nested) and for a value reading a renamed formal whose binder has no live entry in the map (a local's
   capture that is itself a reference); for every other call the expansion expands it is deleted.
3. **Plus a frozen key**: each `bind-proc` binding keeps the specialization key it was typechecked with, so a
   cloned or renamed copy names the same specialization row. Option (c) is rejected (below).
4. **Plus two local fixes**: the hoister leaves a binder-read binding alone and hoists effects of a `bind-proc`
   value beside the binding, not inside it; the preparation key abstracts an unresolved expression as opaque.
5. **Digest answer: none moves.** Measured on an experimental build of all four parts: every probe program that
   builds on `main` (63, including the review's baseline, `w03`, `z02` and a self-application) keeps its value and
   digest, none refused on `main` crashes, the invariant files are byte-identical, and only refused or crashing
   source is admitted (versioning rule 2: a change-list entry, no target, no correction owed).

## What was run and what is inferred

Run, stand-ins only, nothing spent, on an export of `main` (the base) and on this worktree carrying the
experimental change uncommitted (the tip; saved as a patch, see the coordinator's report):

- 155 probe programs, built and run on both sides with value, command log or launched models, and digest: the
  appendix rows, the reviews' Programs 1 and 2, `w03`, `z02`, `S1`, `S2`, `ap3`, `R5`, `w02`, `A12` and `A13`
  (with a workflow spelling and a called control), every program of
  the first review's baseline table (40 of its 44 rows reproduce that review's `main` digest exactly; `b36`,
  `b37`, `b38` and `y02` are respellings of its rows, same shape, other text), 30 programs with two procedures of
  one name in two modules (`c1`–`c14`, three with an effectful caller of a pure `lib::outer`, six with a
  `lib::other` control, and five `program-*`, named in the appendix where they become rows), 24 programs with a
  `ProcRef` parameter, self-application, or a local capturing or passing on a parameter (`v1`–`v9`, `w02*`), and
  9 provider programs (the second review's own programs are not on disk: `S1` is its text, `S2` and `R5` are spelled
  from its description, `ap3`, `w02` and the `v` rows are this note's programs of the shapes it names; the
  reviewer's `V1`–`V4` are not reproduced one for one; `A13` is the third review's text, `A12` its spelling);
- the backlog module, the let-proc capture, staged-authoring, D22 and TD21 differentials, and nine related modules
  (`staged_authoring`, `let_proc_bindings`, `bound_capture_identity`, `bound_capture_integrity`,
  `generic_references`, `prompt_values`, `evaluated_prompt_values`, `command_captures`, `evaluated_call_captures`):
  5,918 tests, 5,883 passed; the 35 failures are pins of the fixed behavior (listed under
  [Digest consequences](#digest-consequences));
- every staged `d5` case built and run on both sides;
- ten Part A mutants against their rows (map not read; owner dropped from the key; owner the specialized name;
  reader not narrowed; visibility test owner-blind, on the full table of the second revision; kept-call refusal
  not made; second push not marked; the reviewer's rule not applied; a local's `param` binder without its owner;
  the stamp kept to root binders), and the literal forms of rulings (b) and (c) (a general refusal in the reader,
  on the full table of the second revision; a refusal at the push);
- Part C alone (an export of `main` with only `conditionals.py` changed) on the backlog module and the four
  differentials, with the hoister's non-closed `bind-proc` path instrumented; Part B alone and Part D alone on the
  probes;
- the map reads instrumented (where they fire, and whether a static value ever comes from `value_bindings`
  alone);
- `scripts/invariants` (`digests.py`, `compile_all.py`) on base and tip.

Inferred, not run: that option (c) moves the digests named below; the cause of the effectful-literal crash class
that stays open; Parts B and D each alone in full (see [Not verified](#not-verified)).

## Root causes

Code references are to the base. "The expansion" is `functions.normalize_resolved_inline_procedure_calls`, which
copies a pure inline procedure's typed body into its caller (`_clone_function_expr` gives every node the call
site's span) and renames each parameter to a fresh `__pure_procedure_param_*` name (`_ordered_call_bindings`,
`_rename_free_names`, which does not cross binders).

### Cause 1: the renamed parameter's binder is not recorded (`-pure-parameter`, `E8`)

A `let-proc` local's capture, and a `bind-proc` argument, carry the binder the typechecker saw
(`BindProcBinding.source_binding_identity`, and `NameExpr.capture_origin` on the free names of a bound value).
For a parameter that binder is the procedure's root binder (`BindingIdentity(path=(…, "defproc", f), kind="root")`).
After expansion that binder binds nothing: the parameter is the fresh `let*` name, and the expansion's `LetStarExpr`
has no `binding_identities`.

- **`let-proc-alias-capture-rebound-pure-parameter`** (`(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) ->
  Int (+ m q))) (let* ((m 100)) (g 0))))`, called `(f 1)`). The local's capture is the `bind-proc` the typechecker
  wrote at the call `(g 0)`, value `m`, binder `f`'s `m`. The rename stops at the inner `(let* ((m 100)) …)`, so
  the value stays `m`; `_static_capture_row` makes a binder row (`m`, root of `f`), and WCC's
  `CommandScopeContext.bind` finds no retained binder with that identity: `ValueError` "command capture has no
  retained binder in its lexical frame". Without the rebinding the value is renamed and read by its fresh name
  (`_reads_renamed_formal`), which is why `D25-plain` runs. Verified: probe of `_static_capture_row` arguments.
- **`E8`** (`(defproc outer ((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) 1))`, `(outer 2)`). The
  reference is passed to a pure consumer, so the consumer's specialization row (made at typecheck, in `outer`'s
  scope) supplies the reference: its bound value is `k`, spelled in `outer`. When `apply1` is expanded inside the
  expanded `outer`, that `k` is read by spelling where nothing binds it (or, if the caller binds `k`, the caller's
  `k`: a silent wrong value). `_refuse_bound_parameter_passed_on` refuses every such shape by name. The authored
  spelling has a second gap: a `bind-proc` written as an argument is resolved by
  `typecheck_calls.typecheck_proc_ref_argument` without typing its values, so it has no binder and no
  `capture_origin` at all (the family of `E23`, `T9.2`). Verified: probes of the passed-on references.
- **A binder identity names no module** (review finding 1). The root binder's path is the body's form path,
  `("workflow-lisp", "defproc", "outer")`, the same for `m::outer` and `lib::outer`. Any table keyed by identity
  alone confuses the parameters of two procedures of one name when one is expanded inside the other. On `main` the
  `E8` refusal hides this for expanded consumers; it does not for a consumer lowered on its own, which reads the
  passed value through a visible binder of equal identity: `c13` (an `m::outer` with an effect passes
  `(bind-proc (proc-ref add) :n k)` to `lib::outer ((f …) (k Int))`, which maps `f` in a `list/map-effect` body)
  **runs wrong on `main`**, `[20]` where `[12]` is wanted. That is a separate existing defect; this design keeps
  it as it is and records it (below).
- **The owner of a binder is the base definition** (second review, finding 1). A procedure with a `ProcRef`
  parameter is expanded as its specialization, whose own typecheck makes its root binders, but the bound values
  its body reads come from specialization rows made in the base procedure's typecheck. Only the base name is
  common to both: keyed by the specialization's own name, `S1` (`(defproc outer ((g ProcRef[Int -> Int]) (k
  Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) (g 0)))`, `(outer (proc-ref increment) 2)`) misses the map
  and crashes in `CommandScopeContext.bind` where `main` refuses it.
- **A local's parameter has two binders** (third review). In the local's own typecheck (its specialization) it is
  a `root` binder, ordinal 0, of the local's base name; in its creator's typecheck, where the local's body is
  first typechecked and the specialization rows of its references are made, it is a `param` binder of the same
  path and name (`procedure_typecheck.py`, the residual parameters of a `let-proc`; its ordinal counts the names
  it shadows), with no owner. A bound value read from such a row carries the `param` binder, which the map,
  filled from the specialization, never holds: `A13` (`(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int))
  -> Int (let* ((r (bind-proc (proc-ref add) :n x))) (apply1 r k)))) (g 5)))`) crashes in
  `CommandScopeContext.bind` where `main` refuses it. The argument-position spelling (`A12`) has no origin at all,
  because the stamp covered root binders only, and is refused `name_unknown`.
- **A local's parameter spelled like the procedure's** is, in the local's own typecheck, a root binder with the
  procedure's path and name, so it is equal, as an identity, to the procedure's parameter (second review, finding
  2). The local then does not capture the procedure's parameter under a reference's bound value but the reference
  itself (traced: `w02q`, spelled otherwise, captures `m`; `w02` captures `r`); a reference read through such a
  binder row crashes (`v1`, `v4`, `v7`: `CommandScopeContext.bind`, on `main` and tip, a `KNOWN` class below).
  Passed to a consumer the expansion expands (`w02`) it is refused on `main` by the `E8` refusal, which walks into
  the captured reference.

### Cause 2: the key of a computed bound value moves under the copy (T9.5)

`procedure_refs.bound_value_key` keys a bound value by its binder when it has one, else by its spelling
(`_source_identity`): position and content for a computed value. The clone re-spans the value and the rename
changes its names, so `resolve_proc_ref_value` in the expansion computes a key no specialization row has; the
call is kept and the strict pass fails (`KeyError` in `compiler.py:_compile_stage3_graph`). Shapes: finding T9.5
called by name, `(+ 2 3)` and `(+ v 1)`; the same value passed on (`E8` with `(+ 2 3)`:
`procedure_lowering_unresolved`); a field of a parameter (`b10`, `:n b.n`, also `KeyError`). A name bound by
`let*` to the computed value has a binder and works, which is why `t95-f1-local-computed` and `E8`'s `let*`
neighbours run. Verified: probe of the specialization name looked up.

### Cause 3: the condition hoister treats a value read from its binder as code (loop row, T9.1)

`conditionals._normalize_let_value` and `_normalize_loop_body_let` normalize every binding's right side and wrap
the hoisted prefix around it (`_wrap_bindings`). Two kinds of binding must not be treated that way:

- **A binding read from its binder** (`LetStarExpr.binding_capture_sources[i]` set): the expansion keeps the
  captured value's original right side only as history; WCC reads the binder. In
  **`let-proc-role-result-capture-passed-loop-in-procedure`** the local `f` captures `r`, a role call's result,
  and is passed to `spin`, which calls it in a loop condition. Inside the condition the hoister rewrites the
  history `(role w …)` into `(let* ((__cond_effect (role w …))) __cond_effect)`; the closed control-fact walk
  (`command_templates._effectful_binding_control_fact`) then types that `let*` and fails on the generic
  `main::role` (`KeyError` in `wcc/elaborate.py:_infer_expr_type`). Passed to `each` (no condition) it runs.
  Verified: probe of `_binding_control_fact` inputs.
- **A compile-time reference binding** (a `bind-proc`): hoisting an effect out of its value wraps the binding as
  `(h (let* ((__cond_effect E)) (bind-proc … :a __cond_effect)))`, which WCC no longer recognizes as a reference
  binding and elaborates as a runtime value (`TypeError: unsupported WCC elaboration node: BindProcExpr` in
  `_elaborate_expr_to_value`). This is **T9.1** in an operand, in a `list/map-effect` body, and, for the local in
  an `if` condition, `proc_ref_literal_required` ("chosen at run time"). Verified: probe of the `let*` bindings
  WCC elaborates.
- A third case surfaced when the second was fixed: in a serial map body, `_normalize_loop_body` sends a
  `bind-proc` to the generic `_normalize_loop_body_composite`, which hoists the effect out of a **captured value**
  (history, with a binder). With the wrapping fixed and this left, the local capturing an effect's result in a map
  body runs the captured command three times instead of once. `_normalize_composite` already skips such values,
  but only when `closed_program` is set. Verified on the tip.

### Cause 4: the preparation key refuses an unresolved `if` (role-model row)

In **`let-proc-local-result-as-role-model`** `pick`'s result, `(if (g s) "haiku" "sonnet")`, is bound to `m3` and
passed to the generic `role` as `:model`. The closed build's call preparation resolves the argument through the
`let*` chain (`command_templates.CommandScopeContext.prepare_call`, `_resolve_inline_expr_value` with
`retain_expression_facts=True`). Its `IfExpr` branch returns the raw `IfExpr` when the condition is not a literal
(it also returns a raw `LetStarExpr` whose bindings do not resolve, and a raw `ProviderBundlePathExpr`; most
other unresolved expressions return `_retained_inline_child(expr)`, an opaque fact), and
`Builder._abstract_preparation_value` has no case for them: `ValueError` "preparation abstract value has no
normalized owner fact". **The local is incidental**: `(let* ((m3 (let* ((c (= "x" "x"))) (if c "haiku"
"sonnet")))) (role providers.review m3 60 (work :task "t")))` in a workflow, no procedure, no local, crashes the
same way, and so does a plain procedure with an effect taking the model, and a local returning the `String` itself
(the specification's table says that one builds; it does not on `main`). Passed to `provider-result` directly it
builds (that path reads the same value as runtime). Verified: probe of the preparation actuals, ten variants.

### Which rows share a cause

| Cause | Rows |
| --- | --- |
| 1, renamed parameter's binder | `-pure-parameter`; `E8` (with cause 2 for its computed and argument spellings) |
| 2, key moves under the copy | T9.5 called by name; `E8` with a computed value; a field of a parameter (`b10`) |
| 3, history hoisted as code | `-loop-in-procedure`; the rest of T9.1 |
| 4, preparation key | `-local-result-as-role-model` (not a `let-proc` defect) |

Already right on `main`, so the specification's `E8`/T9.5 row overstates: a `bind-proc` with a computed value
called by name in a procedure **with an effect**, or in a local with one, runs (`t95-effect-proc-literal` 3,
`t95-effect-local-literal` 6); the `let*` spelling over the parameter (`(let* ((kk (+ k 1))) …)`) passed on runs
4 (the specification says it is refused).

Not causes of these rows, found on the way and recorded, not fixed (open question 6 and the
[follow-on](#follow-on-owners-in-the-closed-build-c13)):

- **A local's parameter spelled like the procedure's** (second review, finding 2), above: `v1` (the local calls
  a reference over the procedure's parameter by name), `v4` (the same in a workflow), `v7` (the local passes it
  to `apply1` in its body) crash in `CommandScopeContext.bind` on `main` and tip. One `KNOWN` class.

- **The effectful-literal class** (review finding 3): a procedure with an effect, called with a literal, whose
  body calls a reference over its parameter by name crashes (`ValueError` `closed/names.py:Renamer.ref`, "unbound
  source name"), with no passing on at all: `y05` `(defproc p ((v Int)) -> Int (+ E(e) (let* ((r (bind-proc
  (proc-ref add) :n v))) (r 1))))`, `(p 1)`; `y10` the same through a local capturing the parameter. With a
  workflow input instead of the literal they build (`y04` 3, `e`; `y09` 3, `o`). The two `E8` shapes of the first
  version (an effectful consumer or callee, literal argument) are members.
- **`c13`**, above: a same-named parameter of another module's procedure lowered on its own is read instead of
  the passed value. Silent wrong value on `main`.
- **Program 2** of the review (an `m::outer` with an effect whose local captures `k` and is passed to the pure
  `lib::outer`): crash `ValueError` `Definition.resolved_binding_name` on `main`, and so does the same program
  with a same-module consumer (`apk`): a crash class of a local capturing a parameter passed to a pure consumer
  inside a procedure with an effect, not a collision.
- **`y01`** (review finding 5): two `bind-proc`s over a field `b.n` with `b` bound again between them key both
  rows by spelling (`field:b:n`), so the second reads the first's row: 4004 where 101004 is wanted. The
  `bind-proc-rebound-name-passed` defect for fields; the computed spelling (`(+ b.n 0)`) runs right.

## Decision

**(b), made concrete, plus the frozen key.** The expansion already knows, at the moment it renames, which binder
each parameter was; it is the only pass that can say which fresh name that binder became, and the only time the
answer is valid is while that body is rewritten. Recording it there, keyed by the base definition that owns the
binder, and reading through it the bound values that cannot be read any other way, closes cause 1 for every
consumer the expansion expands, in one small reader.

**What the first version did and this one does not.** It also gave each fresh formal binder the parameter's
identity, so the closed build could read a reference passed to a call the expansion keeps; and it read every
bound value that named a parameter binder through the map. The first reuses one identity for a second binder:
every identity-keyed table of the closed build (`Definition.binding_aliases`, `capture_binding_identities`, the
retained binders) then confuses two procedures of one name (Program 2 ran to 20 through
`Definition.resolved_binding_name`'s alias table; `c11` to `[20]`). The second changes reads that work today
(`w03`). Both are dropped: the map is read only where nothing else reads the value, and a reference over a
parameter passed to a call the expansion keeps stays refused, as on `main`.

**(c), do not expand a pure procedure that holds a local with captures, is rejected.** It changes the lowering
(a call of the procedure's own definition instead of the copied body) of every such procedure that expands today,
`D25`, `D25-plain`, `D10-input-pure`, `D10-literal-let-pure` and the string-capture row among them, so it moves
their digests (inferred: the two lowerings are different closed programs). Restricted to the shapes that fail
today, it needs exactly the information (b) records, and inside a `defun`, where expansion is required, it can only
refuse (`pure_call_representation_unsupported`).

A third option, keying everything by binder (stamping binders on every bound value), was tried and rejected:
stamping the binder of a `list/map` binder on an argument-position `bind-proc` moved the digest of a staged
differential case that builds on `main` (`d1-call-head-bind-proc`), because the expansion then reified it as a
capture. The design stamps parameter binders only.

## Mechanism

### Part A: the expansion maps renamed parameter binders by owner (`functions.py`, typecheck)

- **The owner of a binder: the base definition's name.** `typecheck_proofs.BindingIdentity` gains `owner: str |
  None`, declared `field(default=None, compare=False, hash=False, repr=False, metadata={"json_omit_always": True,
  "semantic_identity_omit": True})`: it is excluded from equality, hashing and printing, and from the JSON and
  semantic-identity forms. `typecheck_expression` takes `binding_owner` and sets it on the root binders it makes;
  root binders are made in one place (`typecheck_dispatch.py:184`), and no path copies or rebuilds an identity
  (the second review checked): every carrier of a binder (`source_binding_identity`, `capture_origin`,
  `binding_environment`) holds the same object, so every bound value carries its owner with no new field on the
  value. `typecheck_procedure_definitions` passes `specialization.base_name` when the procedure is a
  specialization and `procedure_def.name` otherwise; `typecheck_generated_procedure` passes `definition.name`.
  So `m::outer` and every specialization of it (`%proc-ref-call.m.outer.…`) own their parameters as `m::outer`,
  a local and its specializations (`%proc-ref.%let_proc.f.g.…`) as the local's base `%let-proc.f.g.…`, and
  `lib::outer` as `lib::outer`. The base name is required, not a choice: a procedure with a `ProcRef` parameter is
  expanded as its specialization, whose typecheck makes the binders the writer pushes, while the bound values its
  body reads come from rows made in the base procedure's typecheck; only the base name is common to both (keyed by
  the specialized name, `S1`, `S2` and `R5` miss the map and crash). Because the field is not compared, hashed or
  formatted, **no lookup, table or key changes**: `bound_value_key` writes `binder:{path}:{kind}:{name}:{ordinal}`
  as before, and two identities equal today stay equal. Only the map and the reader's visibility test read it.
- **A local's `param` binder has the same owner.** The `let-proc` typecheck in the creator's body
  (`procedure_typecheck.py`, the loop over `residual_signature_params`) allocates each local parameter's `param`
  binder and sets its owner to `generated_name`, the local's base name, computed a few lines above in the same
  function. It is the second and last place an owner is set; the other `param` allocation (`_prepare_local_hook_call`,
  for a parametric local's hook call) is left without one (see [Not verified](#not-verified)).
- **Data and owner of the map.** `_ExpansionNameAllocator.renamed_binders: dict[tuple[str | None,
  BindingIdentity], str]`, keyed by `_binder_key(identity)`: `(identity.owner, identity)`, except that an owned
  `param` binder keys as its `root` twin, `(owner, replace(identity, kind="root", ordinal=0))`, which is the binder
  the local's specialization makes for the same parameter (same path and name; a root binder's ordinal is always
  0, a `param` binder's counts the names it shadows). A value a fresh name or a marker for a second push. One
  allocator per normalization.
- **Writer.** The `ProcedureCallExpr` branch of `rewrite`, after `_ordered_call_bindings(role="procedure")`:
  for each call formal, `_binder_key(procedure.typed_body.binding_environment[param]) →
  call_bindings.formal_names[param]` (a parameter with no binder is skipped). The entries are added before the
  expanded body is rewritten and the previous map is restored after it (`try`/`finally`). The call's own static
  values are read before the push, in the caller's map: a bound value is evaluated where it is written. A key
  already live when it is pushed (two specializations of one base nested, as in self-application) is entered as
  the second-push marker, not as a fresh name (below).
- **Reader, narrowed and owner-aware.** One helper, `_read_renamed_argument(argument, allocator,
  visible_bindings) -> BoundProcArg`, applied to each of `selected_binding.bound_args` before they feed
  `static_value_bindings` and `bound_capture_sources`. For the binder of the value (an argument with a binder and
  a bare name), or of each free name with a `capture_origin` (a computed value), in this order:
  1. the name is a renamed formal (`allocator.formal_names`), or its binder, **owner included**, is visible under
     the name (`visible_bindings[name]` equal to the binder and of the same owner): unchanged;
  2. the binder's key is in the map: the value reads the fresh name; if the entry is the second-push marker, the
     argument is refused (`proc_ref_binding_parameter_unsupported`, ruling (c));
  3. otherwise: unchanged, today's read (the closed build looks the binder up by identity, owner-blind, as on
     `main`; `c13` keeps its value).
  An unchanged argument is the same object. `w03` is the case the narrowing exists for: its argument is already a
  renamed formal, and reading it through the map moved its digest. The value read through the map is a fresh
  formal name, so `_static_capture_row` and the rest treat it as a renamed formal today (no binder row, read by
  name; nothing binds a fresh name again).
- **Why not the other readers.** `consume_capture` needs no map read: the static values it sees are the same
  arguments, already read (instrumented with a reader there too, on the previous revision: 40 map reads in the
  backlog module and the four differentials and 24 in the probes, all at the argument reader, none at
  `consume_capture`).
  `specialization.value_bindings` is never read without an argument: a `%proc-ref` specialization's
  `value_bindings` are the bound values of the reference it was made for (`procedure_specialization.py:451`), and
  the call that reaches it selects that reference, whose `bound_args` replace every entry (instrumented: no static
  value came from `value_bindings` alone in the same runs).
- **Refusal, kept for calls the expansion keeps.** `_refuse_bound_parameter_passed_on` moves from
  `select_materialized_procedure` (every selected call) to the points where the `ProcedureCallExpr` branch keeps a
  call (the six `return replace(expr, args=rewritten_args)`, one local `kept()`), with the references selected for
  that call. A callee the expansion keeps is lowered on its own, and there it reads a passed value through any
  visible binder of equal identity; with two procedures of one name that is the callee's own parameter (the `c13`
  defect: `c11`, refused today, runs to `[20]` where `[12]` is wanted once this refusal goes). So those shapes
  stay refused as on `main`, same code and message. The code `proc_ref_binding_parameter_unsupported` keeps its
  raise site.
- **Refusal, kept for a value the map cannot reach (ruling (b), the reviewer's rule).** At
  `select_materialized_procedure`, where `main` refuses every selected reference over a renamed formal, the same
  function keeps `main`'s test, code and message, and admits an argument only when every name in it that reads a
  renamed formal (`_reads_renamed_formal`) has a binder with a live entry in the map: the argument's
  `source_binding_identity`, else the name's `capture_origin` (`_reader_binder`), whatever its kind. A local's
  capture that is itself a reference (`w02`: its binder is the `let*` binder of `r`, never pushed) is refused, and
  with the rule undone crashes in `CommandScopeContext.bind`. It is the only probe the rule refuses on the final
  patch; with the local's `param` owner undone it also refuses `A13`, `w02d` and `v8` (instead of a crash for
  `A13`). The rule tests the selected reference, whose binders come from the callee's own typecheck; the reader
  reads the specialization row's value, whose binders come from the creator's. The two agree once a local's
  `param` binder is owned, stamped and keyed as its root twin; where they do not, the rule admits and the reader
  leaves the name unread: with the owner undone, `A12` is refused `name_unknown`, not by the rule.
  Every other selected reference is admitted, and its values are read by the reader above. The ruling's general
  form, refusing in the reader any root-binder value that is neither readable today nor in the map, was measured
  and is not the mechanism: the expansion also normalizes definitions on their own (a specialization, a kept
  callee) where a parameter of another definition is unreadable and nothing lowers the result, and the general
  refusal fires there. On the table of 145 it refused 43 programs the tip builds right, 11 of them building on
  `main` (`b06`, `b15`, `b24`, `y09`, `y11`, `c13-control-other`, `c14-control-other`, `pp-loop`, `pp-role`,
  `pp-workflow`, `E8-effect-consumer-input`). The kept form applies `main`'s own test to a subset of the
  arguments `main` tests at the same call, so it should refuse nothing `main` builds (reasoned; measured: none of
  the 63 that build on `main` is refused).
- **A parameter read while two specializations of its base are live (ruling (c)).** With base-name owners, two
  specializations of one base nested in one chain (self-application) push the same key. The writer enters the
  second push as a marker, and the reader refuses an argument whose key holds the marker (same code). The ruling's
  literal form, refusing at the push, was measured and is not the mechanism: it refuses every self-application,
  including the ones that read no parameter through the map and build on `main` (`apply1-self` 6, `-bound` 8),
  and `E8-self-apply` (3). At the read, only `ap3` is refused. Without the marker the inner push overwrites the
  outer entry and `ap3` runs to 6, right here; with both activations live the map cannot tell whose parameter a
  read means, so the ruling's refusal stands.
- **Argument-position `bind-proc`.** `typecheck_proc_ref_argument` stamps `capture_origin` on each free name of a
  bound value whose binder is a root binder (a parameter of the enclosing procedure or workflow) or an owned
  `param` binder (a local's parameter, in its creator's typecheck), using the `binding_env` the dispatcher passes
  in. Values stay untyped there (`T9.2` is not touched); the key is frozen before the stamp (Part B), so it does
  not change. Without the `param` binders, `A12` is refused `name_unknown` and `w02d`, `v8`, `v8-q` by the rule.
  `z02` (an argument-position `bind-proc` over a workflow input,
  consumer expanded, callee with an effect) is reached by the stamp and keeps its digest (`6505d823669c`, 3,
  `add`); it is a pinned control.
- **Invariant relied on.** `(owner, identity)` names at most one live fresh name, or the marker: a definition is
  active at most once in one chain (`active_callees`, by the definition's own name; cycles are refused), and
  only specializations of one base share an owner, which the marker covers. The owner is the base name of the
  definition whose typecheck made the binder, the same object the writer reads. An identity with no owner (a
  typecheck that makes root binders without one) keys as `(None, identity)`, today's collision, which the marker
  then refuses rather than reading a wrong entry (with the owner dropped from the key, Program 1 is refused, not
  run to 20).
- **The owner in the visibility test** (ruling 2) is one comparison. No program of the 151 probes of the second
  revision distinguishes it from the owner-blind test (the full table under the owner-blind mutant is identical),
  so it has no pinning row; it is kept because an identity equal to a visible binder of another owner is not that
  binder.
- **Deleted.** The refusal's call in `select_materialized_procedure` for every other selected reference. Nothing
  else: no closed-build change.

### Part B: a `bind-proc` binding keeps its key (`expressions.py`, `procedure_refs.py`, typecheck)

- **Data.** `BindProcBinding.source_key: str | None`, metadata like `source_binding_identity`
  (`json_omit_always`, `semantic_identity_omit`, not compared).
- **Writer.** `procedure_refs.with_bound_value_keys(expr)`: for each binding of a `BindProcExpr` (nested ones
  included) whose value is not a reference, `source_key = bound_value_key(value, source_binding_identity)`.
  Called in the `BindProcExpr` branch of `typecheck_dispatch._typecheck` on the typed form just before it is
  resolved, and at the top of `typecheck_proc_ref_argument`: the two places a `bind-proc` is typechecked, so the
  frozen key is the key computed today.
- **Reader.** `resolve_proc_ref_value` uses `binding.source_key` when set, else computes it as today.
  `dataclasses.replace` in the clone, the rename and every rewrite keeps the field.
- **Why it moves nothing** (reasoned; the measurement agrees). For every program that builds today the expansion's
  recomputed key equals the typecheck key (a binder, a literal, an unrenamed name); where it differs no row exists
  and the build crashes or refuses.
  A frozen key makes two expansions of one textual `bind-proc` share one specialization row, as binder keys
  already do; each expansion reads its own values (Part A for values read from the row).
- **What it inherits.** The frozen key is today's key, so it keeps today's collision of keys by spelling: two
  `bind-proc`s over a field `b.n` with `b` bound again between them share a row (`y01`, 4004 where 101004 is
  wanted, the same on `main` and tip). The "two expansions share one row" argument above assumes keys that do not
  collide; this one does, before and after. Fixing it (a field keyed by the binder of its record) is out of scope
  and moves the digest of a program that runs today; `y01` becomes a `KNOWN` row in Task 3's batch.

### Part C: the hoister leaves history alone (`conditionals.py`)

One helper builds the normalized `let*` for `_normalize_let_value` and `_normalize_loop_body_let`:

- a binding with `binding_capture_sources[i]` set is not normalized (its right side is history);
- a binding whose normalized terminal is a `BindProcExpr` or `ProcRefLiteralExpr` keeps its right side as the
  binding and takes its hoisted prefix as sibling bindings before it (the author's workaround, "bind the effect's
  result with `let*` first"); the parallel per-binding tuples (`binding_labels`, `binding_identities`,
  `binding_capture_sources`) get `None` at the inserted positions; the prefix names are fresh and see exactly the
  scope the value saw;
- any other binding wraps its prefix around its right side, as today.

And `_normalize_loop_body` routes a `BindProcExpr` to the `BindProcExpr` branch of `_normalize_composite`, whose
"a value with a binder is history" rule now applies whatever `closed_program` is (nested normalization keeps the
caller's flag). **The second and third rules land together**: the splice without the routing turns T9.1's map-body
crash into a captured command run once per item plus once (measured: three runs where one is written).

**Non-closed callers.** Applying the `BindProcExpr` branch when `closed_program` is false changes the path every
non-closed caller takes for a `bind-proc` (the expansion's `normalize_expanded_conditions` among them). The two
paths differ only for a `bind-proc` whose binding value has a binder and contains an effect. Instrumented on Part C
alone, both paths computed at each non-closed `bind-proc`: in the backlog module and the four differentials 50
such normalizations, the two paths equal at every one; in the 124 probes of the previous revision 37, equal except at
`T9.1-local-if-condition` (refused on `main`, fixed). The staged-authoring cases that cover the path and build on
`main` are `d1-call-head-bind-proc`, `d1-call-head-apart-bind-proc` (each with its `-nov` spelling) and
`d1-r-d1b-local-captures-binder`, with the backlog's role-model row; they keep their digests. Task 2 pins
`d1-r-d1b-local-captures-binder` as the path's control.

### Part D: the preparation key abstracts an unresolved expression (`closed/build.py`)

`Builder._abstract_preparation_value`: an `ExprNode` that is not a literal abstracts as
`_retained_inline_child(value)` does (`["retained-expression", "opaque", …]`). That covers every raw expression
the resolver returns unresolved: an `IfExpr` whose condition is not a literal, a `LetStarExpr` whose bindings do
not resolve, and a `ProviderBundlePathExpr`. The branch is reached only where the code raised, so no build that
succeeds changes. The resolver's raw returns stay (see open question 3). Two calls whose models both abstract as
opaque keep their own models (measured, four orders, below).

### What is not changed

The closed build (`Builder._local_capture_origin`, `_retained_capture_operand`, `_callee_creation_argument`,
`_prepare_computed_capture_requests`; no `_bind_captured_references` exists on the base) apart from Part D's one
branch, `prompt_values.py`, `wcc/elaborate.py`, and the strict pass. `formal_names` and `_reads_renamed_formal`
stay: they cover values the rename already reached. Identity equality, hashing and every identity-keyed table.

## Behavior after the change

Values are of the public `run` with the defect record's stand-in command; "same digest" means equal to `main`.

| Row or shape | `main` (`6bda32d19`) | After |
| --- | --- | --- |
| `let-proc-alias-capture-rebound-pure-parameter` | crash `ValueError` `CommandScopeContext.bind` | runs, 1 (the wanted value) |
| its neighbours: rebinder a `match` arm; through `f2`; called twice (`(+ (f 1) (* 10 (f 2)))`); input argument; caller binds `m` | the same crash | 1, 1, 21, 1, 1 |
| controls: rebinder a loop state; a `let*` alias of the parameter, either name rebound; a `bind-proc` over the parameter called under the rebinding; inner binder renamed; in a workflow | 1 each | 1 each, same digest |
| `let-proc-role-result-capture-passed-loop-in-procedure` | crash `KeyError` `_infer_expr_type` | runs, one launch (the wanted outcome) |
| `let-proc-local-result-as-role-model` | crash `ValueError` `_abstract_preparation_value` | runs, model `haiku` |
| its neighbours: no local, `if` over a `let*` name in a workflow; `pick` called with the input; the result as the task; passed to a plain procedure with an effect; a local returning the `String` | the same crash | `haiku`, `sonnet`, one launch, `haiku`, `haiku` |
| two role calls, each model an unresolved expression: two `if`s (message `x`; `y`); a `string/concat` then an `if`; an `if` then a `string/concat` (message `hai`) | the same crash | `haiku, luna`; `sonnet, opus`; `haiku, sonnet`; `sonnet, haiku` |
| controls: the value passed to `provider-result`; no local with the condition a pure operator, a `let*` name or a pure call; an `if` over a literal or an input; a `string/concat` then a `match` | `haiku` each; the last `haiku, sonnet` | the same, same digest |
| T9.5 called by name: `(+ 2 3)`; `(+ v 1)`; with an input argument; caller binds `v`; called twice | crash `KeyError` `_compile_stage3_graph` | 6, 3, 6, 3, 53 |
| a field of a parameter, `(p (record Bx :n 4))` (`b10`) | the same crash | 5 |
| controls: a `let*` name over the value; the parameter itself; a field of a `let*` record; in a workflow; effect in the callee or the local | right | right, same digest |
| `y01`: two `bind-proc`s over `b.n`, `b` bound again between them | 4004 (wrong) | 4004, same digest: **open** (`KNOWN`) |
| `E8` (argument position) | refused `proc_ref_binding_parameter_unsupported` | runs, 3 (the wanted value) |
| `E8` neighbours: `let*`-bound; a local capturing `k` passed; input argument; two calls; caller binds `k`; consumer's own parameter named `k` (also rebound); `(+ k 1)` written as the argument; self-application | refused, the same code | 3, 3, 3, 63, 3, 12 and 13, 4, 3 |
| `E8` with `(+ 2 3)` passed on | refused `procedure_lowering_unresolved` | 7 |
| `E8` in an `outer` with an effect, literal or input argument | refused `name_unknown` | 3 (`o` logged once) |
| two procedures of one name in two modules, both expanded: `lib::outer ((f …) (k Int)) (f k)` given `m::outer`'s reference over its `k` (Program 1), or its local capturing `k`; `lib::f` binding its `m` again and calling `m::f`'s local; `lib::outer` passing a reference over its own `k` to `apply1` inside `m::outer` (`c6`) | refused (`proc_ref_binding_parameter_unsupported`, `name_unknown`) | 12, 12, 101, 2008 |
| a procedure with a `ProcRef` parameter calling a reference over its other parameter, expanded as its specialization: `S1`; `S2` (the `let*` spelling); with an input argument; called twice (`(+ (outer … 2) (* 10 (outer … 5)))`); `R5` (an `outer` with an effect calling it as `inner`, literal and input argument) | refused `proc_ref_binding_parameter_unsupported` | 3, 3, 3, 63; 3, `o` each |
| `ap3`: such a procedure applied to a reference to itself (two specializations of one base nested) | refused, the same code | **the same refusal** (6 wanted; ruling (c)) |
| controls: `apply1` applied to a reference to itself, the reference plain or bound | 6; 8 | the same, same digest |
| `w02`: a local whose parameter is spelled like the procedure's, capturing a reference over the procedure's parameter, passed to `apply1` | refused, the same code | **the same refusal** (11 wanted) |
| `w02`'s neighbours: the local's parameter spelled otherwise (`w02q`); a sibling local capturing the parameter, the other's parameter spelled like it or not (`w02c`, `w02c-q`) | refused, the same code | 11; 21, 21 |
| the shadowed-parameter class: the local calls a reference over the procedure's parameter by name (`v1`), in a workflow (`v4`), passes it to `apply1` in its own body (`v7`) | crash `ValueError` `CommandScopeContext.bind` | **the same crash: open** (`KNOWN`) |
| an argument-position `bind-proc` over a local's own parameter passed to `apply1`: in a procedure, spelled like its parameter (`w02d`); in a workflow, spelled like its input or not (`v8`, `v8-q`) | refused `proc_ref_binding_parameter_unsupported` | 11 each |
| `A13`: a local reading its own parameter through a `let*`-bound reference passed to `apply1`; in a workflow; `A12`, the argument-position spelling | refused, the same code | 7, 7; 7 |
| control: `A13` with the reference called by name | 7 | the same, same digest |
| its `let*` spelling in a workflow (`v9`) | refused, the same code | 11 |
| an effectful `m::outer` (kept) calling the pure `lib::outer` of `c6`, and its `lib::other` control | refused `name_unknown` | 2008, `o` each |
| controls of the class: a `let*` alias read beside the local's parameter (`v2`); the local's result fed to a sibling (`v5`); a sibling call, a reference to a sibling | 11; 22; refused `let_proc_sibling_call_unsupported`, `proc_ref_unknown` | the same, same digest |
| a reference over a parameter passed to a call the expansion keeps: `E8` with the mapping `each`; `m::outer`'s kept `each` beside `lib::outer`; `lib::outer` mapping `m::outer`'s reference or local in a `list/map-effect` body (`c11`, `c12`), and their controls with `lib::other` | refused `proc_ref_binding_parameter_unsupported` | **the same refusal** |
| controls: `let*` rebinding the parameter's own name; a computed `let*` name; consumer with an effect, input argument; `w03` (a reference over a parameter captured by a local, called in the expansion); `z02`; Program 1 with an `m::outer` with an effect (`c14`); a callee with an effect inside `lib::outer` (`c10`) | right | right, same digest |
| Program 2 (`m::outer` with an effect, its local capturing `k` passed to `lib::outer`), and its same-module control | crash `ValueError` `Definition.resolved_binding_name` | **the same crash: open** (`KNOWN`) |
| `c13`: `m::outer` with an effect passes a reference over `k` to `lib::outer`, which maps it in a `list/map-effect` body | `[20]`, `o` (wrong; `[12]`, `o` wanted) | the same, same digest: **open** (`KNOWN`) |
| the effectful-literal class: `y05`, `y10` (and `y03`, `y08`, the two first-version `E8` shapes) | crash `ValueError` `Renamer.ref` | **the same crash: open** (`KNOWN` by `y05`, `y10`) |
| T9.1 local capturing an effect's result: in an `if` condition; in a `list/map-effect` body; there with the call bound by `let*` | `proc_ref_literal_required`; crash `TypeError`; the same | 1; 2; 2, the captured command once each |
| T9.1 `bind-proc` whose value runs a command: inside an operand; as a `list/map-effect` body | crash `TypeError` `_elaborate_expr_to_value` | 8, command once; 2, command once per item |
| controls: the call in an operand; the `bind-proc` outside the operand; the effect bound first in the map body | right | right, same digest |
| `E23-input` (side effect of the argument-position stamp; dropped task TE2) | refused `name_unknown` | 2 (its wanted value) |

**Refusals.** The design adds none that `main` does not make. It keeps `proc_ref_binding_parameter_unsupported`
for a reference over a parameter passed to a call the expansion keeps, for a parameter read while two
specializations of its base are live (`ap3`) and for any value reading a renamed formal whose binder has no live
entry in the map (on the probes, a local's captured reference, `w02`), and removes it for every other call the
expansion expands. Every program the tip refuses is refused on `main` with the same code. Every admitted
shape has a sound meaning (§7.8: "A capture keeps the value it has where the `let-proc` stands"; "A bound value
is evaluated once, where the `bind-proc` is evaluated"). The open crashes stay crashes: a crash that stays a crash
moves nothing.

## Digest consequences

**None.** Measured on the tip with all four parts:

- the 155 probe programs: the 63 that build on `main` (the review's baseline among them, `w03`, `z02`, the
  same-named-module controls and the two self-applications of `apply1`) give the same value, log or models and
  the same digest; 60 are admitted, each to its wanted value; 21 keep their refusal, same code, and 11 their
  crash; **none that builds on `main` changes (0), and none refused on `main` crashes on the tip (0)**;
- `scripts/invariants`: `compile.json` `ee6a3f0c…` (687 files, 97 build) and `digests.json` `33367cb8…`
  (56 rows), byte-identical on base and tip; the digests hash is the one the specialization-key ledger row
  records (the compile corpus gained one file on `main` since, `tests/fixtures/bound_argument_v0_3_0`);
- the let-proc capture, D22 and TD21 differentials pass (the first asserts the recorded `main` digest of every
  spelling that builds there);
- the staged-authoring differential: every case that builds on `main` keeps its digest; the 27 `d5-*` cases fail
  only because their pins are refusals (`proc_ref_binding_parameter_unsupported` at an expanded call, 22, or
  `name_unknown`, 5): each now builds and runs to the right value (3; 3 with `w` for an effect; 4 and 7 for two bound values and
  two uses; `[2, 3]`, `[3, 4]`, `[5, 7]` mapped; `d5-r-d5-mid` 3, `-two-calls` 7, `-workflow-input` 2);
  `d5-r-d5-let-literal` and `-let-over-param` stay `name_unknown`;
- `test_workflow_lisp_staged_authoring.py::test_bound_reference_over_a_parameter_passed_on`: its three spellings
  pin the refusal; each now builds (3);
- the backlog module: the fixed rows above and `E23-input` leave `KNOWN` (the five failures say "now gives its
  wanted outcome"); nothing else moves.

So only refused or crashing source is admitted: [versioning rule 2](../../specs/versioning.md#targets-and-identity),
a change-list entry, no target, no correction owed. The measurement is of generated corpora, not a proof; each
task re-runs it (below).

## Implementation outline

Each task is one reviewable batch on its own branch from `main`, with the backlog module's rules: a fixed row
leaves `KNOWN` and states its wanted outcome; new rows go into `KNOWN_AT_T0`/`WANTED_AT_T0` with a ledger row;
controls are rows not in `KNOWN`. Every task runs: the backlog module, the let-proc, staged, D22 and TD21
differentials, `inv.sh` on base and tip (hashes recorded), one mutant per new rule (the rule undone, its rows fail),
and a differential of its own generated family recording right-on-both-same-digest, fixed, same-crash and
same-refusal counts, with **right on base and different on tip = 0** and **refused on base and crashing on tip =
0** as its merge gate. Task 1 is built and in its merge gate. The rest are sequential, 2 → 3 → 4 → 5: Task 2 is
being built; Task 3 branches from `main` after Task 2 merges, because its `T9.1-bind-proc-map-body` pin needs
Parts B and C; Task 4 branches after Task 3 merges.

| Task | Change | Files | Rows it pins (fails before, passes after) | Size |
| --- | --- | --- | --- | --- |
| 1 | Part D | `closed/build.py` | `let-proc-local-result-as-role-model`; new provider rows (`("models", …)`): `role-model-if-let` (workflow, no local: `haiku`), `role-model-local-input` (`pick message "x"`: `sonnet`), `role-model-local-task` (one launch), `role-model-plain-procedure` (`haiku`), `role-model-local-string` (`haiku`), `role-model-two-ifs` (message `x`: `haiku`, `luna`), `role-model-concat-then-if` (message `hai`: `haiku`, `sonnet`); controls `role-model-provider-direct`, `role-model-let-condition` | 2 h |
| 2 | Part C | `conditionals.py` | `let-proc-role-result-capture-passed-loop-in-procedure` (checked alone, below); new rows `T9.1-local-if-condition` (1, `e`), `T9.1-local-map-body` (2, `e`), `T9.1-local-map-body-bound` (2, `e`), `T9.1-bind-proc-operand` (8, `e`); controls `T9.1-bind-proc-outside-operand`, `T9.1-bind-proc-map-bound-first`, and the staged case `d1-r-d1b-local-captures-binder` (the non-closed path). Mutants: each of the three rules undone; the routing undone must make `T9.1-local-map-body` log `e` three times | 4 h |
| 3 | Part B | `expressions.py`, `procedure_refs.py`, `typecheck_dispatch.py`, `typecheck_calls.py` | new rows `T9.5-called-computed` (6), `T9.5-called-parameter` (3), `T9.5-called-input` (6), `T9.5-called-twice` (53), `T9.5-caller-binds-v` (3), `T9.5-parameter-field` (`b10`, 5), `E8-computed-literal` (7), `T9.1-bind-proc-map-body` (2, `e`, `e`: it needs Parts B and C, so Task 3 starts from a `main` that has Task 2; with C alone it is refused `procedure_lowering_unresolved`, with B alone it crashes as on `main`); new `KNOWN` row `bind-proc-rebound-field` (`y01`: value 4004, wanted 101004) with its ledger entry. Mutant: `resolve_proc_ref_value` ignoring `source_key` | 3 h |
| 4 | Part A | `functions.py`, `typecheck_proofs.py` (the owner), `typecheck_dispatch.py` (sets the owner, passes `binding_env`), `procedure_typecheck.py` (passes the owner; owns a local's `param` binders), `typecheck_calls.py` and `procedure_refs.py` (the stamp, root and owned `param` binders) | `E8`, `let-proc-alias-capture-rebound-pure-parameter`, `E23-input`; new rows `-pure-parameter-arm`, `-nested`, `-twice` (21), `-input`, `-caller-binds-m`, `E8-let`, `E8-local`, `E8-twice` (63), `E8-caller-binds-k`, `E8-consumer-parameter-k` (12, rebound 13), `E8-computed-parameter` (4), `E8-effect-outer` (literal and input, 3, `o`), `E8-self-apply` (3), `E8-same-name-module` (Program 1, 12), `E8-same-name-module-local` (12), `-pure-parameter-same-name-module` (101), `E8-same-name-module-consumer` (`c6`, 2008), `procref-parameter-bound-call` (`S1`, 3), `-let` (`S2`, 3), `-input` (3), `-twice` (63), `procref-parameter-effect-caller` (`R5`, literal and input, 3, `o`), `local-captured-reference-renamed` (`w02q`, 11), `local-sibling-captures-parameter` (`w02c`, `w02c-q`, 21), `local-parameter-bound-let-passed` (`v9`, 11), `same-name-module-effect-caller` (`c6-effect-caller`, 2008, `o`, with its `lib::other` control), `local-parameter-argument-passed` (`w02d`, `v8`, `v8-q`, 11), `local-parameter-reference-passed` (`A13`, and in a workflow, 7), `local-parameter-argument-reference-passed` (`A12`, 7); controls `local-parameter-reference-called` (7), `-pure-parameter-loop`, `-pure-parameter-let-alias`, `E8-effect-consumer-input`, `w03`, `z02`, `apply1-self` and `apply1-self-bound` (6, 8), and the refusals that stay (refused, the same code): the kept-call refusals `E8-map`, `E8-same-name-module-kept` (`c11`), `procref-parameter-self-apply` (`ap3`, ruling (c)), and `local-shadowing-captured-reference` (`w02`, ruling (b)); new `KNOWN` rows `local-parameter-shadows-procedure-parameter` (`v1`, crash `ValueError` `closed/command_templates.py:CommandScopeContext.bind`; 11 wanted) with its neighbours `v4` and `v7`, `E8-same-name-module-effect` (Program 2, crash `ValueError` `closed/build.py:Definition.resolved_binding_name`) with its same-module neighbour, `same-name-module-kept-callee-reads-own-parameter` (`c13`: value `[20]`, `o`; wanted `[12]`, `o`), `effect-literal-bound-parameter` (`y05`) and `effect-literal-local-capture` (`y10`) (crash `ValueError` `closed/names.py:Renamer.ref`, today's signature). Updates: `test_workflow_lisp_staged_authoring.py::test_bound_reference_over_a_parameter_passed_on` (its three spellings assert the value 3), `tests/fixtures/workflow_lisp/staged_authoring_differential_pins.json` regenerated by its module entry (never by hand), `E8`'s `AMENDED` entry removed; the plans that name the code keep naming it (it keeps its raise site); the roadmap's Lane D line in Task 5. Mutants: the map not read (`E8`, `-pure-parameter`, Program 1 and `S1` crash in `CommandScopeContext.bind`), the owner the specialized name instead of the base name (`S1`, `S2` and `R5` crash in `CommandScopeContext.bind`; Program 1 still 12), the owner dropped from the map key (Program 1, `-local` and `-pure-parameter-same-name-module` refused: the two procedures' keys collide and are marked as a second push), a second push not marked (`ap3` runs, to 6), the reviewer's rule not applied (`w02` crashes in `CommandScopeContext.bind`), a local's `param` binder left without its owner (`A13` refused by the rule instead of 7, `A12` refused `name_unknown`), the stamp kept to root binders (`A12` refused `name_unknown`; `w02d`, `v8`, `v8-q` refused by the rule), the reader not narrowed (`w03`'s digest moves to `c3add84f11e7`), the kept-call refusal not made (`c11` runs to `[20]`, `c12` crashes in `_prepare_reference_capture`), the stamp not restricted to root and owned `param` binders (`d1-call-*-bind-proc` digests move; measured on the first version) | 6 h |
| 5 | Records | the specification's §7.8 open-defect table (the `E8`/T9.5 row narrowed to a reference over a parameter passed to a call the expansion keeps, **keeping its clause on the effectful-literal class**, now named by `y05` and `y10`; the T9.1 row and the three `let-proc` rows removed; rows added for `c13`, Program 2 and `y01`; the stale clauses above and the role-model row's "a local returning `String`" corrected), the versioning change list (rule 2 entry), the backlog plan's ledger and Defect Table, the roadmap's Lane D line, the capability matrix if it names `E8` | 2 h |

The programs of the new rows are in the [appendix](#appendix-probe-programs). The functions carrying new logic
stay under complexity 12: Part A goes into helpers (`_binder_key`, `_same_binder`, `_read_renamed_argument`,
`_reader_binder`, the local `kept`), not into `rewrite`; the experimental patch reads its mutant switches from the
environment inline, which the build does not keep. `tests/experiments/test_mutants.py` `KINDS` needs no change: no `KNOWN` row of kind `models`
is added.

## What this makes harder

- Every typecheck entry that makes root binders for a procedure the expansion may expand must pass the **base**
  definition's name (two do today). One that does not gives `None`, today's collision, not a wrong owner; one that
  passes a specialized name makes the map miss and the program crash as `S1` did (Task 4's mutant shows it).
- A local's parameter has a binder in each of two typechecks, and the map matches them through the owner and the
  `root` twin. A new site that allocates a local's `param` binder must set the owner, or its values are refused by
  the rule (when they read a renamed formal) or left unread; the hook-call site (`_prepare_local_hook_call`) is
  such a site today.
- Two activations of one base in one expansion chain share a key. Self-application that reads a parameter of the
  base through a bound value is refused (`ap3`); admitting it needs the map keyed per activation.
- Copies of typed expressions must keep `source_key`, `capture_origin` and the identity object.
  `dataclasses.replace` does; a future pass that rebuilds a `BindProcBinding`, a `NameExpr` or a
  `BindingIdentity` field by field would silently fall back to the moving key, lose the parameter read or drop the
  owner.
- Two expansions of one textual `bind-proc` share one specialization row. That is right while every expansion
  reads its bound values at its own site; a later optimization that folds a bound value into the shared row's
  body would give the second expansion the first one's value (the `bind-proc-rebound-name-passed` defect again).
- A reference over a parameter passed to a callee the expansion keeps stays refused until a kept callee reads a
  bound value by binder and owner (the [follow-on](#follow-on-owners-in-the-closed-build-c13)).
- The expansion depends on `procedure.typed_body.binding_environment` naming each parameter's binder. Admitting
  recursive procedures would need the map keyed per activation, as self-application does.
- An argument-position `bind-proc` is now half-typed: parameter names get origins, values are still not typed
  (`T9.2`, `E23-local` stay). Typing it fully later moves keys from spelling to binder, a digest move under rule 3.
- The hoister's splice changes the binding layout of normalized `let*`s; any code indexing their parallel tuples
  must use the padded tuples.

## Open questions for the coordinator

1. **`E23-input` is admitted as a side effect** of stamping root binders on argument-position values. Accepted as
   recommended (`z02`, the stamp's digest candidate, does not move).
2. **The effectful-literal class** (finding 3) is one class with no passing on, recorded by the by-name rows
   `y05` and `y10` (Task 4), not by two `E8` rows; Task 5 keeps §7.8's clause on it. **Recommend** its own capped
   investigation (two hours; if no fix fits, a refusal by name of the literal-argument case only, which crashes
   today), outside this design. Accepted as amended.
3. **Where Part D lives**: the preparation key. Accepted.
4. **The diagnostic code `proc_ref_binding_parameter_unsupported`.** Part A ends with a refusal: the code keeps
   its raise site for calls the expansion keeps. **Recommend** keeping the function and the code; its message
   stays true.
5. **Task order.** Accepted as amended: 1 (built, in its merge gate), then 2 → 3 → 4 → 5, each branching after
   the one before merges (the specification's table edited once, in 5). Task 2's loop-row pin was checked alone: on `main` with only `conditionals.py` changed, the loop row is
   the one failure of the backlog module and the four differentials ("now gives its wanted outcome", 5,580
   passed). `T9.1-bind-proc-map-body` needs Part B as well, so its pin moves to Task 3. Task 1 alone fixes the
   role-model row and the four two-call programs; Task 3 alone the T9.5 rows, `b10` and `E8-computed-literal`;
   each alone keeps every probe that builds on `main` at its digest.
6. **`c13` and the kept-call refusal.** Ruled: `c13` stays a `KNOWN` row, and its fix is the
   [follow-on](#follow-on-owners-in-the-closed-build-c13) below, not a task of this design.
7. **Where the owner lives.** Accepted: on `BindingIdentity`, the base definition's name, excluded from equality,
   hashing and printing, not on each bound value. Root binders are made in one place
   (`typecheck_dispatch.py:184`) and no path copies or rebuilds an identity (the second review checked), so the
   one field and one writer reach every bound value.

## Follow-on: owners in the closed build (`c13`)

Not a task of this design; a separate change after Task 4, measured on its own. `c13` runs wrong on `main`: a
callee the expansion keeps is lowered on its own and reads the passed value through a visible binder of equal
identity but another procedure (`lib::outer`'s own `k` for `m::outer`'s). Comparing owners in
`_reads_its_binder` and in the reader, as the first revision proposed, does not work as written: the owners of a
procedure and of its own specialization differ wherever the owner is the definition's own name. The fix compares
base-name owners (this design's owner) in the closed build's identity tables (`_retained_capture_operand`,
`_local_capture_origin`, `CommandScopeContext.bind`, `Definition.binding_aliases`, `capture_binding_identities`),
so that a binder of `m::outer` is never found under `lib::outer`'s. That lets the kept-call refusal go (admitting
`E8-map`, `c11`, `c12` and the two `procedure-parameter/…/passed-to-a-mapping-procedure` programs of the capture
differential) and moves `c13`'s digest, a rule-3 move for a program that builds (wrongly) today, with its
versioning entry. It is measured with this design's gate and with `c13` and its `lib::other` control as pins; the
shadowed-parameter class (`v1`) is a candidate for the same change and is measured there, not assumed.

## Not verified

- Parts B and D each alone on the test modules: each was run alone on the probes only (Part B on the 124 of the
  previous revision, Part D on the provider programs); Part C alone ran the backlog module and the four
  differentials as well.
- The stamp-not-restricted mutant on this revision: it is the first version's measurement (the stamp is unchanged).
- A program that pins the owner in the reader's visibility test: none of the 151 of the second revision
  distinguishes it (not rerun on the four added in the third).
- The reviewer's own `w02` and `V1`–`V4` texts: this note's `w02` and `v` rows are of the shapes described, and
  `w02` gives the outcome the review names on `main` (refused) and on the previous tip (crash).
- That the reviewer's rule catches every value the reader cannot reach. It tests the selected reference, the
  reader the specialization row; they are made by two typechecks, and the probes found one place they disagreed
  (a local's `param` binder), now closed. Another such pair would show as `name_unknown` or a crash; the merge
  gate of Task 4 checks its own generated family for the second.
- A parametric local's hook call (`_prepare_local_hook_call`), whose `param` binders get no owner: no probe
  reaches it with a bound value over the local's parameter passed on.
- That `A13` and `A12` were measured in the reviewer's exact texts: `A13` is the text given, `A12` its
  argument-position spelling as described.
- Option (c)'s digest moves (inferred from the two lowerings).
- The cause of the effectful-literal crash class (question 2).
- The full suite on the tip; the tip ran the fourteen related modules and the probes.
- That no other typecheck entry makes root binders of a procedure the expansion expands (read from the code: the
  two procedure entries, workflows, `defun`s, the REPL and result guidance; only the first two make binders of
  procedures).

## Appendix: probe programs

In the backlog module's notation (`module(run, *definitions)`, entry `run`, target 2.40): `E(label, value, type)`
is its stand-in command, `AP` is `apply1`, `ADD` the pure `add`, `ADDE` an `add` that runs command `add` and
returns 3, `EACH` the mapping `each`; `SUB` is `(defproc sub ((a Int) (b Int)) -> Int (- a b))`, `APE` is
`(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ (f v) E("ape", 0, "Int")))`, `APK` is `(defproc apk
((f ProcRef[Int -> Int]) (k Int)) -> Int (f k))`, `Bx` is `(defrecord Bx (n Int))`, `INC` is the backlog
module's `(defproc increment ((value Int)) -> Int (+ value 1))`. A two-module row is files
`m.orc` (`(import lib :as L)`) and `lib.orc` (module `lib`, exporting the named procedure and a `run`), entry
`m::run`. Values as run on the tip.

| Row | `run` | Definitions | Value |
| --- | --- | --- | --- |
| `-pure-parameter-arm` | `() -> Int (f 1)` | `U`; `(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (match (variant U A :n 100) ((A m) (g 0)) ((B b) 7))))` | 1 |
| `-pure-parameter-nested` | `() -> Int (f2 1)` | the row's `f`; `(defproc f2 ((m Int)) -> Int (f m))` | 1 |
| `-pure-parameter-twice` | `() -> Int (+ (f 1) (* 10 (f 2)))` | the row's `f` | 21 |
| `-pure-parameter-caller-binds-m` | `() -> Int (let* ((m 50)) (f 1))` | the row's `f` | 1 |
| `-pure-parameter-loop` (control) | `() -> Int (f 1)` | `(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (loop/recur ((m 100)) :max 1 :on-exhausted 0 (done (g 0)))))` | 1 |
| `-pure-parameter-let-alias` (control) | `() -> Int (f 1)` | `(defproc f ((m Int)) -> Int (let* ((a m)) (let-proc ((g ((q Int)) -> Int (+ a q))) (let* ((m 100)) (g 0)))))` | 1 |
| `-pure-parameter-same-name-module` | `() -> Int (f 1)` | m: `(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (L.f (proc-ref g) 10)))`; lib: `(defproc f ((h ProcRef[Int -> Int]) (m Int)) -> Int (let* ((m 100)) (h m)))` | 101 |
| `T9.5-called-computed` | `() -> Int (p 1)` | `ADD`; `(defproc p ((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ 2 3)))) (r v)))` | 6 |
| `T9.5-called-parameter` | `() -> Int (p 1)` | `ADD`; `p` with `:n (+ v 1)` | 3 |
| `T9.5-called-input` | `((a Int)) -> Int (p a)`, `a=1` | as `-called-computed` | 6 |
| `T9.5-called-twice` | `() -> Int (+ (p 1) (* 10 (p 2)))` | as `-called-parameter` | 53 |
| `T9.5-caller-binds-v` | `() -> Int (let* ((v 100)) (p 1))` | as `-called-parameter` | 3 |
| `T9.5-parameter-field` (`b10`) | `() -> Int (p (record Bx :n 4))` | `ADD`, `Bx`; `(defproc p ((b Bx)) -> Int (let* ((r (bind-proc (proc-ref add) :n b.n))) (r 1)))` | 5 |
| `bind-proc-rebound-field` (`y01`, new `KNOWN`) | `() -> Int (let* ((b (record Bx :n 3)) (r1 (bind-proc (proc-ref add) :n b.n))) (let* ((b (record Bx :n 100)) (r2 (bind-proc (proc-ref add) :n b.n))) (+ (apply1 r1 1) (* 1000 (apply1 r2 1)))))` | `AP`, `ADD`, `Bx` | 4004 (101004 wanted) |
| `E8-computed-literal` | `() -> Int (outer 2)` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ 2 3)))) (apply1 r k)))` | 7 |
| `E8-let` | `() -> Int (outer 2)` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) (apply1 r 1)))` | 3 |
| `E8-local` | `() -> Int (outer 2)` | `AP`; `(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (apply1 (proc-ref g) 1)))` | 3 |
| `E8-twice` | `() -> Int (+ (outer 2) (* 10 (outer 5)))` | as `E8-let` | 63 |
| `E8-map` (control: refused) | `() -> Int (outer 2)` | `EACH`, `ADD`; `outer` as `E8-let` with `(each r (list 1 2))` | refused `proc_ref_binding_parameter_unsupported` |
| `E8-caller-binds-k` | `() -> Int (let* ((k 100)) (outer 2))` | `AP`, `ADD`; the `E8` row's `outer` | 3 |
| `E8-consumer-parameter-k` | `() -> Int (outer 2)` | `ADD`, `APK`; `(defproc outer ((k Int)) -> Int (apk (bind-proc (proc-ref add) :n k) 10))`; rebound: `apk`'s body `(let* ((k 11)) (f k))` | 12; 13 |
| `E8-computed-parameter` | `() -> Int (let* ((k 100)) (outer 2))` | `AP`, `ADD`; `outer` with `(apply1 (bind-proc (proc-ref add) :n (+ k 1)) 1)` | 4 |
| `E8-effect-outer` | `() -> Int (outer 2)`; input: `((a Int)) -> Int (outer a)`, `a=2` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (apply1 (bind-proc (proc-ref add) :n k) 1)))` | 3, `o` |
| `E8-self-apply` | `() -> Int (let* ((v 100)) (outer 2))` | `AP`, `ADD`; `(defproc outer ((v Int)) -> Int (let* ((r (bind-proc (proc-ref apply1) :f (bind-proc (proc-ref add) :n v)))) (apply1 r 1)))` | 3 |
| `E8-same-name-module` (Program 1) | `() -> Int (outer 2)` | m: `ADD`; `(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) (L.outer r 10)))`; lib: `(defproc outer ((f ProcRef[Int -> Int]) (k Int)) -> Int (f k))` | 12 |
| `E8-same-name-module-local` | as Program 1 | m: `(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (L.outer (proc-ref g) 10)))`; lib: as Program 1 | 12 |
| `E8-same-name-module-consumer` (`c6`) | `() -> Int (outer 2)` | m: `(defproc outer ((k Int)) -> Int (+ (* 1000 k) (L.outer 7)))`; lib: `ADD`, `AP`, `(defproc outer ((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) 1))` | 2008 |
| `E8-same-name-module-kept` (`c11`, control: refused) | `() -> List[Int] (outer 2)` | m: `ADD`; `(defproc outer ((k Int)) -> List[Int] (let* ((r (bind-proc (proc-ref add) :n k))) (L.outer r 10)))`; lib: `(defproc outer ((f ProcRef[Int -> Int]) (k Int)) -> List[Int] (list/map-effect ((x (list k))) :max 1 (f x)))` | refused `proc_ref_binding_parameter_unsupported` |
| `same-name-module-kept-callee-reads-own-parameter` (`c13`, new `KNOWN`) | `((a Int)) -> List[Int] (outer a)`, `a=2` | m: `ADD`; `(defproc outer ((k Int)) -> List[Int] (let* ((o E("o", 0, "Int")) (r (bind-proc (proc-ref add) :n k))) (L.outer r 10)))`; lib: as `c11` | `[20]`, `o` (`[12]`, `o` wanted; `lib::other`: `[12]`, `o`) |
| `E8-same-name-module-effect` (Program 2, new `KNOWN`) | `() -> Int (outer 2)` | m: `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (let-proc ((g ((x Int)) -> Int (+ x k))) (L.outer (proc-ref g) 10))))`; lib: as Program 1; neighbour: one module, `APK`, `(apk (proc-ref g) 10)` | crash `Definition.resolved_binding_name` (12, `o` wanted) |
| `effect-literal-bound-parameter` (`y05`, new `KNOWN`) | `() -> Int (p 1)` | `ADD`; `(defproc p ((v Int)) -> Int (+ E("e", 0, "Int") (let* ((r (bind-proc (proc-ref add) :n v))) (r 1))))` | crash `Renamer.ref` (2, `e` wanted) |
| `effect-literal-local-capture` (`y10`, new `KNOWN`) | `() -> Int (outer 2)` | `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (let-proc ((g ((x Int)) -> Int (+ x k))) (g 1))))` | crash `Renamer.ref` (3, `o` wanted) |
| `procref-parameter-bound-call` (`S1`) | `() -> Int (outer (proc-ref increment) 2)`; input: `((a Int)) -> Int (outer (proc-ref increment) a)`, `a=2`; twice: `() -> Int (+ (outer (proc-ref increment) 2) (* 10 (outer (proc-ref increment) 5)))` | `AP`, `ADD`, `INC`; `(defproc outer ((g ProcRef[Int -> Int]) (k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) (g 0)))` | 3; 3; 63 |
| `procref-parameter-bound-call-let` (`S2`) | as `S1` | `outer`'s body `(let* ((r (bind-proc (proc-ref add) :n k))) (apply1 r (g 0)))` | 3 |
| `procref-parameter-effect-caller` (`R5`) | `((a Int)) -> Int (outer a)`, `a=2`; literal: `() -> Int (outer 2)` | `AP`, `ADD`, `INC`; `S1`'s `outer` named `inner`; `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (inner (proc-ref increment) k)))` | 3, `o` (both) |
| `procref-parameter-self-apply` (`ap3`, refused) | `() -> Int (ap (bind-proc (proc-ref ap) :f (proc-ref increment)) 5)` | `AP`, `ADD`, `INC`; `(defproc ap ((f ProcRef[Int -> Int]) (v Int)) -> Int (f (apply1 (bind-proc (proc-ref add) :n v) 0)))` | refused `proc_ref_binding_parameter_unsupported` (6 wanted) |
| `apply1-self`, `-bound` (controls) | `() -> Int (apply1 (bind-proc (proc-ref apply1) :f (proc-ref increment)) 5)`; `:f (bind-proc (proc-ref add) :n 3)` | `AP`, `INC`; `AP`, `ADD` | 6; 8 |
| `local-shadowing-captured-reference` (`w02`, refused) | `() -> Int (f 1)` | `AP`, `ADD`; `(defproc f ((m Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n m))) (let-proc ((g ((m Int)) -> Int (r m))) (apply1 (proc-ref g) 10))))` | refused `proc_ref_binding_parameter_unsupported` (11 wanted) |
| `local-captured-reference-renamed` (`w02q`) | `() -> Int (f 1)` | `w02` with the local's parameter `q`: `(g ((q Int)) -> Int (r q))` | 11 |
| `local-sibling-captures-parameter` (`w02c`; `w02c-q`) | `() -> Int (f 1)` | `AP`; `(defproc f ((m Int)) -> Int (let-proc ((g ((m Int)) -> Int (* 2 m)) (h ((x Int)) -> Int (+ x m))) (apply1 (proc-ref h) (g 10))))`; `g`'s parameter `q` | 21; 21 |
| `local-parameter-shadows-procedure-parameter` (`v1`, new `KNOWN`) | `() -> Int (f 1)` | `ADD`; `(defproc f ((m Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n m))) (let-proc ((g ((m Int)) -> Int (r m))) (g 10))))` | crash `CommandScopeContext.bind` (11 wanted) |
| its neighbours (`KNOWN`) | `v4`: `((m Int)) -> Int` with `v1`'s body of `f`, `m=1`; `v7`: `v1` with `g`'s body `(apply1 r m)` | `ADD` (and `AP`) | crash, crash (11 wanted each) |
| `local-parameter-argument-passed` | `w02d`: `() -> Int (f 1)`; `v8`: `((m Int)) -> Int (let-proc ((g ((m Int)) -> Int (apply1 (bind-proc (proc-ref add) :n m) 1))) (g 10))`, `m=1`; `v8-q`: `v8` with `g`'s parameter `q` | `AP`, `ADD`; `w02d`: `(defproc f ((m Int)) -> Int (let-proc ((g ((m Int)) -> Int (apply1 (bind-proc (proc-ref add) :n m) 1))) (g 10)))` | 11 each |
| `local-parameter-reference-passed` (`A13`) | `() -> Int (outer 2)`; workflow: `((k Int)) -> Int` with `outer`'s body, `k=2` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n x))) (apply1 r k)))) (g 5)))` | 7; 7 |
| `local-parameter-argument-reference-passed` (`A12`) | as `A13` | `outer`'s local body `(apply1 (bind-proc (proc-ref add) :n x) k)` | 7 |
| `local-parameter-reference-called` (control) | as `A13` | `ADD`; the local body `(let* ((r (bind-proc (proc-ref add) :n x))) (r k))` | 7 |
| `local-parameter-bound-let-passed` (`v9`) | `((m Int)) -> Int (let-proc ((g ((m Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n m))) (apply1 r 1)))) (g 10))`, `m=1` | `AP`, `ADD` | 11 |
| `same-name-module-effect-caller` (`c6-effect-caller`) | `((a Int)) -> Int (outer a)`, `a=2` | m: `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (+ (* 1000 k) (L.outer 7))))`; lib: as `c6`; control: `lib::other` | 2008, `o` |
| `E8-effect-consumer-input` (control) | `((a Int)) -> Int (outer a)`, `a=2` | `APE`, `ADD`; `outer` as `E8-let` with `(ape r 1)` | 3, `ape` |
| `w03` (control) | `() -> Int (f 1)` | `ADD`; `(defproc f ((m Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n m))) (let-proc ((g ((z Int)) -> Int (r z))) (g 10))))` | 11 |
| `z02` (control) | `((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) 1)`, `k=2` | `AP`, `ADDE` | 3, `add` |
| `T9.1-local-if-condition` | `() -> Int (let* ((v E("e", 1, "Int"))) (let-proc ((f ((x Int)) -> Int (+ x v))) (if (> (f 1) 0) 1 0)))` | none | 1, `e` |
| `T9.1-local-map-body` | `() -> Int (let* ((v E("e", 1, "Int"))) (let-proc ((f ((x Int)) -> Int (+ x v))) (list/length (list/map-effect ((y (list 1 2))) :max 2 (f y)))))` | none | 2, `e` |
| `T9.1-local-map-body-bound` | the same with the body `(let* ((z (f y))) z)` | none | 2, `e` |
| `T9.1-bind-proc-operand` | `() -> Int (+ (let* ((h (bind-proc (proc-ref sub) :a E("e", 9, "Int")))) (h 1)) 0)` | `SUB` | 8, `e` |
| `T9.1-bind-proc-map-body` | `() -> Int (list/length (list/map-effect ((y (list 1 2))) :max 2 (let* ((h (bind-proc (proc-ref sub) :a E("e", 9, "Int")))) (h y))))` | `SUB` | 2, `e`, `e` |
| `role-model-if-let` | `ROLE_HEAD` workflow `run ((message String)) -> Result`: `(let* ((m3 (let* ((c (= "x" "x"))) (if c "haiku" "sonnet")))) (role providers.review m3 60 (work :task "t")))` | none | model `haiku` |
| `role-model-local-input` | the row's program with `(pick message "x")` | the row's `pick` | model `sonnet` |
| `role-model-local-string` | the row's program | `(defproc pick ((m String) (s String)) -> String (let-proc ((g ((t String)) -> String (if (= t m) "haiku" "sonnet"))) (g s)))` | model `haiku` |
| `role-model-two-ifs` | `ROLE_HEAD` workflow: `(let* ((m1 (let* ((c (= message "x"))) (if c "haiku" "sonnet"))) (m2 (let* ((d (= message "x"))) (if d "luna" "opus"))) (a (role providers.review m1 60 (work :task "one")))) (role providers.review m2 60 (work :task "two")))`, message `x` (and `y`) | none | models `haiku`, `luna` (`sonnet`, `opus`) |
| `role-model-concat-then-if` | the same with `m1` `(string/concat message "ku")` and `m2` the first `if`, message `hai` | none | models `haiku`, `sonnet` |
