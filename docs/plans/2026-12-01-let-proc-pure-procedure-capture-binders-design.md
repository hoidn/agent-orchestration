# `let-proc` Captures In Expanded Pure Procedures: Design

**Status: design note, 2026-12-01, not built.** Written against `main` at `8cb57dc24`. It settles the open
rows the specialization-key batch left (the
[backlog plan's ledger](2026-11-13-compiler-and-runtime-defect-backlog-plan.md#ledger), rows of 2026-12-01):
`let-proc-alias-capture-rebound-pure-parameter`, `let-proc-role-result-capture-passed-loop-in-procedure`,
`let-proc-local-result-as-role-model`, finding T9.5, `E8` and the rest of T9.1. It is a plan-directory note: the
[frontend specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references) (its
open-defect table), [`specs/versioning.md`](../../specs/versioning.md#targets-and-identity) and the code change
when the tasks below land, not before. No task here spends on a provider; every check uses stand-in commands and
the stand-in provider fixture.

## Decision in brief

1. The rows have **four causes, not one**. Only `-pure-parameter` and `E8` need the renamed parameter's binder;
   T9.5 needs the specialization key to survive the copy; the loop row and T9.1 are the condition hoister
   treating a value read from its binder as code; the role-model row is the preparation key refusing an
   unresolved `if`.
2. **Option (b), re-key during expansion, made concrete**: while a pure procedure's body is rewritten, the
   expansion maps each parameter's typechecker binder to its fresh name and reads every bound value that names
   that binder through the map; the fresh formal binder carries the parameter's binder identity for the closed
   build; the `E8` refusal is deleted.
3. **Plus a frozen key**: each `bind-proc` binding keeps the specialization key it was typechecked with, so a
   cloned or renamed copy names the same specialization row. Option (c) is rejected (below).
4. **Plus two local fixes**: the hoister leaves a binder-read binding alone and hoists effects of a `bind-proc`
   value beside the binding, not inside it; the preparation key abstracts an unresolved expression as opaque.
5. **Digest answer: none moves.** Measured on an experimental build of all four parts: the invariant files are
   byte-identical, every differential program that builds on `main` keeps its digest, and only refused or
   crashing source is admitted (versioning rule 2: a change-list entry, no target, no `0.4.0` debt).

## What was run and what is inferred

Run, on this worktree at `8cb57dc24` (the base) and on a scratch export of it carrying the experimental change
(the tip), stand-ins only, nothing spent:

- every open row of `tests/test_workflow_lisp_defect_backlog.py` (`test_program_row`, `test_provider_row`) and
  its traceback, through the module's own build and `run` helpers;
- 73 probe programs (63 programs over the stand-in command: the rows, their neighbours and adversarial shapes, a
  caller or a consumer binding the same spelling, two calls, nested expansions, a mapping consumer, effectful
  consumers and callees, self-application; and 10 provider variants of the role-model row on the stand-in
  provider), built and run on both sides with value, command log or launched model, and digest;
- the tip, part by part (each part switched off by an environment flag) to attribute each fix and each digest;
- on the tip: the backlog, `let_proc_bindings`, `let_proc_capture_differential`, `staged_authoring_differential`,
  `d22_differential`, `td21_differential`, `bound_capture_identity`, `bound_capture_integrity`,
  `generic_references`, `prompt_values`, `evaluated_prompt_values`, `command_captures` and
  `evaluated_call_captures` modules (5,858 passed; the 32 failures are listed under
  [Digest consequences](#digest-consequences)); a sampled tenth of the suite (seed 102647: 2,672 passed; apart
  from the `E8` pins its failures and errors are the `pq1c`, seed-set and long-horizon kits, which need a git
  checkout: the five re-run on an export of the base fail the same way);
- `scripts/invariants` (`digests.py`, `compile_all.py`) on full exports of base and tip.

Inferred, not run: that option (c) moves the digests named below; the cause of the two effectful-consumer
crashes that stay open; that each task passes alone in the order given (the parts were attributed by switching
them off, not built as separate commits; see [Not verified](#not-verified)).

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
- With an effect in the consumer, the reference is lowered by the closed build, which reads the row's bound
  value through the binder (`Builder._retained_capture_operand`); the same missing binder makes the two
  `procedure-parameter/name/passed-to-a-mapping-procedure/*/pure` programs of the capture differential crash
  (`Builder._prepare_reference_capture`) as soon as the refusal is removed. Verified on the tip.

### Cause 2: the key of a computed bound value moves under the copy (T9.5)

`procedure_refs.bound_value_key` keys a bound value by its binder when it has one, else by its spelling
(`_source_identity`): position and content for a computed value. The clone re-spans the value and the rename
changes its names, so `resolve_proc_ref_value` in the expansion computes a key no specialization row has; the
call is kept and the strict pass fails (`KeyError` in `compiler.py:_compile_stage3_graph`). Shapes: finding T9.5
called by name, `(+ 2 3)` and `(+ v 1)`; the same value passed on (`E8` with `(+ 2 3)`:
`procedure_lowering_unresolved`). A name bound by `let*` to the computed value has a binder and works, which is
why `t95-f1-local-computed` and `E8`'s `let*` neighbours run. Verified: probe of the specialization name looked up.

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
(every other unresolved expression returns `_retained_inline_child(expr)`, an opaque fact), and
`Builder._abstract_preparation_value` has no case for it: `ValueError` "preparation abstract value has no
normalized owner fact". **The local is incidental**: `(let* ((m3 (let* ((c (= "x" "x"))) (if c "haiku"
"sonnet")))) (role providers.review m3 60 (work :task "t")))` in a workflow, no procedure, no local, crashes the
same way, and so does a plain procedure with an effect taking the model, and a local returning the `String` itself
(the specification's table says that one builds; it does not on `main`). Passed to `provider-result` directly it
builds (that path reads the same value as runtime). Verified: probe of the preparation actuals, ten variants.

### Which rows share a cause

| Cause | Rows |
| --- | --- |
| 1, renamed parameter's binder | `-pure-parameter`; `E8` (with cause 2 for its computed and argument spellings) |
| 2, key moves under the copy | T9.5 called by name; `E8` with a computed value |
| 3, history hoisted as code | `-loop-in-procedure`; the rest of T9.1 |
| 4, preparation key | `-local-result-as-role-model` (not a `let-proc` defect) |

Already right on `main`, so the specification's `E8`/T9.5 row overstates: a `bind-proc` with a computed value
called by name in a procedure **with an effect**, or in a local with one, runs (`t95-effect-proc-literal` 3,
`t95-effect-local-literal` 6); the `let*` spelling over the parameter (`(let* ((kk (+ k 1))) …)`) passed on runs
4 (the specification says it is refused).

## Decision

**(b), made concrete, plus the frozen key.** The expansion already knows, at the moment it renames, which binder
each parameter was; it is the only pass that can say which fresh name that binder became, and the only time the
answer is valid is while that body is rewritten. Recording it there, and reading every bound value that names a
parameter binder through it, closes cause 1 for pure consumers in a few lines. The closed build reads binders by
identity already; giving the fresh formal binder the parameter's identity closes cause 1 for references the
expansion keeps as calls, with no new reader.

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

### Part A: the expansion maps renamed parameter binders (`functions.py`)

- **Data and owner.** `_ExpansionNameAllocator.renamed_binders: dict[BindingIdentity, str]`, beside the existing
  `formal_names`. One allocator per normalization, so per owning definition.
- **Writer.** The `ProcedureCallExpr` branch of `rewrite`, after `_ordered_call_bindings(role="procedure")`:
  for each call formal, `procedure.typed_body.binding_environment[param] → call_bindings.formal_names[param]`
  (skip a parameter with no binder). The entries are added before the expanded body is rewritten and the previous
  map is restored after it (`try`/`finally`, as `visible_bindings` is). The call's own static values are computed
  before the push, in the caller's map: a bound value is evaluated where it is written.
- **Readers**, one helper `_read_renamed_argument(argument, renamed_binders) -> BoundProcArg`:
  - for each `selected_binding.bound_args` before it feeds `static_value_bindings` and `bound_capture_sources`:
    a bare-name value whose `source_binding_identity` is in the map reads the fresh name; an argument with no
    binder has each free name whose `capture_origin` binder is in the map read by its fresh name (`map_expr`);
    **an argument with a binder that is not in the map is unchanged** (it keeps its binder row, as today; reading
    through the map there moved the digest of the control `-pure-parameter-let-alias`);
  - `consume_capture`: a name whose `capture_origin` binder is in the map reads the fresh name instead of being
    reified.
  The value then is a fresh formal name, so `_static_capture_row` and `_reads_its_binder` treat it as they treat
  a renamed formal today (no binder row, read by name; nothing can bind a fresh name again).
- **Formal binders carry the parameter's identity.** The expansion's `LetStarExpr` gets `binding_identities`:
  `None` for the capture prefix, the static (bound) bindings and the argument temporaries; the parameter's
  `BindingIdentity` for each call formal. Readers, unchanged: `Builder._retained_capture_operand`,
  `Builder._local_capture_origin`, `CommandScopeContext.bind`. **Only call formals**: giving the static formals of
  a local's specialization identities too created a second binder with the outer parameter's identity and moved
  the digest of the control `-pure-parameter-loop` (an alias `let` from `_freeze_bound_capture`).
- **Deleted.** `_refuse_bound_parameter_passed_on` and its call in `select_materialized_procedure`; with it the
  only raise site of `proc_ref_binding_parameter_unsupported`.
- **Argument-position `bind-proc`.** `typecheck_proc_ref_argument` stamps `capture_origin` on each free name of a
  bound value whose binder is a root binder (a parameter of the enclosing procedure or workflow), using the
  `binding_env` the dispatcher passes in. Values stay untyped there (`T9.2` is not touched); the key is frozen
  before the stamp (Part B), so it does not change.
- **Invariant relied on.** No procedure definition is active twice in one expansion chain (`active_callees`;
  procedure cycles are refused), so one parameter binder never names two live fresh names. Self-application
  (`apply1` passed a `bind-proc` of `apply1`, parameter spelled like the caller's) was probed and runs right.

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

### Part D: the preparation key abstracts an unresolved expression (`closed/build.py`)

`Builder._abstract_preparation_value`: an `ExprNode` that is not a literal abstracts as
`_retained_inline_child(value)` does (`["retained-expression", "opaque", …]`). The branch is reached only where the
code raised, so no build that succeeds changes. The resolver's raw `IfExpr` stays (see open question 3).

### What is not changed

`Builder._local_capture_origin`, `_callee_creation_argument`, `_prepare_computed_capture_requests` (no
`_bind_captured_references` exists on the base), `prompt_values.py`, `wcc/elaborate.py`,
`procedure_typecheck.py` and the strict pass. `formal_names` and `_reads_renamed_formal` stay: they cover values
the rename already reached.

## Behavior after the change

Values are of the public `run` with the defect record's stand-in command; "same digest" means equal to `main`.

| Row or shape | `main` (`8cb57dc24`) | After |
| --- | --- | --- |
| `let-proc-alias-capture-rebound-pure-parameter` | crash `ValueError` `CommandScopeContext.bind` | runs, 1 (the wanted value) |
| its neighbours: rebinder a `match` arm; through `f2`; called twice (`(+ (f 1) (* 10 (f 2)))`); input argument; caller binds `m` | the same crash | 1, 1, 21, 1, 1 |
| controls: rebinder a loop state; a `let*` alias of the parameter, either name rebound; a `bind-proc` over the parameter called under the rebinding; inner binder renamed; in a workflow | 1 each | 1 each, same digest |
| `let-proc-role-result-capture-passed-loop-in-procedure` | crash `KeyError` `_infer_expr_type` | runs, one launch (the wanted outcome) |
| `let-proc-local-result-as-role-model` | crash `ValueError` `_abstract_preparation_value` | runs, model `haiku` |
| its neighbours: no local, `if` over a `let*` name in a workflow; `pick` called with the input; the result as the task; passed to a plain procedure with an effect; a local returning the `String` | the same crash | `haiku`, `sonnet`, one launch, `haiku`, `haiku` |
| controls: the value passed to `provider-result`; no local with the condition a pure operator, a `let*` name or a pure call | `haiku` each | `haiku` each, same digest |
| T9.5 called by name: `(+ 2 3)`; `(+ v 1)`; with an input argument; caller binds `v`; called twice | crash `KeyError` `_compile_stage3_graph` | 6, 3, 6, 3, 53 |
| controls: a `let*` name over the value; the parameter itself; a field; in a workflow; effect in the callee or the local | right | right, same digest |
| `E8` (argument position) | refused `proc_ref_binding_parameter_unsupported` | runs, 3 (the wanted value) |
| `E8` neighbours: `let*`-bound; a local capturing `k` passed; input argument; two calls; mapping consumer `each`; caller binds `k`; consumer's own parameter named `k` (also rebound); `(+ k 1)` bound or written as the argument; nested through `outer2`; self-application | refused, the same code | 3, 3, 3, 63, 2, 3, 12 and 13, 4 and 4, 4, 3 |
| `E8` with `(+ 2 3)` passed on | refused `procedure_lowering_unresolved` | 7 |
| `E8` in an `outer` with an effect, literal or input argument | refused `name_unknown` | 3 (`o` logged once) |
| controls: `let*` rebinding the parameter's own name; a computed `let*` name; consumer with an effect, input argument | right | right, same digest |
| **`E8` consumer with an effect, literal argument** (`ape`); **callee with an effect, literal argument** (`add` runs a command) | crash `ValueError` `Renamer.ref` | **the same crash: open**, see question 2 |
| T9.1 local capturing an effect's result: in an `if` condition; in a `list/map-effect` body; there with the call bound by `let*` | `proc_ref_literal_required`; crash `TypeError`; the same | 1; 2; 2, the captured command once each |
| T9.1 `bind-proc` whose value runs a command: inside an operand; as a `list/map-effect` body | crash `TypeError` `_elaborate_expr_to_value` | 8, command once; 2, command once per item |
| controls: the call in an operand; the `bind-proc` outside the operand; the effect bound first in the map body | right | right, same digest |
| `E23-input` (side effect of the argument-position stamp; dropped task TE2) | refused `name_unknown` | 2 (its wanted value) |

**Refusals.** The design adds none and removes one (`proc_ref_binding_parameter_unsupported`). Every shape above
has a sound meaning (§7.8: "A capture keeps the value it has where the `let-proc` stands"; "A bound value is
evaluated once, where the `bind-proc` is evaluated"), so none is refused. The two effectful-consumer shapes keep
today's crash; they are not refused because a crash that stays a crash moves nothing, and a refusal would refuse
the same shape with a workflow input, which builds and runs today.

## Digest consequences

**None.** Measured on the tip with all four parts:

- `scripts/invariants`: `compile.json` `8b6ee826…` (686 files, 96 build) and `digests.json` `33367cb8…`
  (56 rows), byte-identical on base and tip, and equal to the hashes the specialization-key ledger row records;
- the let-proc capture differential (it asserts the recorded `main` digest of every spelling that builds there)
  and the D22 and TD21 differentials pass;
- the staged-authoring differential: every case that builds on `main` keeps its digest; the 27 `d5-*` cases fail
  only because their pins are the deleted refusal: each now builds and runs to the right value (all 44 `d5`
  cases and bound spellings run on the tip: 3, 4, 7, `[2, 3]`, `[3, 4]`, `[5, 7]`, `[6, 7]` as each program
  computes; the two that are `name_unknown` on `main` stay so);
- the backlog module: the fixed rows above and `E23-input` leave `KNOWN`; nothing else moves;
- the 73 probes: all 28 that are right on `main` keep their digest.

So only refused or crashing source is admitted: [versioning rule 2](../../specs/versioning.md#targets-and-identity),
a change-list entry, no target, no correction owed at `0.4.0`. The measurement is of generated corpora, not a
proof; each task re-runs it (below).

## Implementation outline

Each task is one reviewable batch on its own branch from `main`, with the backlog module's rules: a fixed row
leaves `KNOWN` and states its wanted outcome; new rows go into `KNOWN_AT_T0`/`WANTED_AT_T0` with a ledger row;
controls are rows not in `KNOWN`. Every task runs: the backlog module, the let-proc, staged, D22 and TD21
differentials, `inv.sh` on base and tip (hashes recorded), one mutant per new rule (the rule undone, its rows fail),
and a differential of its own generated family recording right-on-both-same-digest, fixed, same-crash and
same-refusal counts, with **right on base and different on tip = 0** and **refused on base and crashing on tip =
0** as its merge gate. Tasks 1, 2 and 3 touch disjoint files and may run in parallel; 4 needs 3.

| Task | Change | Files | Rows it pins (fails before, passes after) | Size |
| --- | --- | --- | --- | --- |
| 1 | Part D | `closed/build.py` | `let-proc-local-result-as-role-model`; new provider rows (`("models", …)`): `role-model-if-let` (workflow, no local: `haiku`), `role-model-local-input` (`pick message "x"`: `sonnet`), `role-model-local-task` (one launch), `role-model-plain-procedure` (`haiku`), `role-model-local-string` (`haiku`); controls `role-model-provider-direct`, `role-model-let-condition` | 2 h |
| 2 | Part C | `conditionals.py` | `let-proc-role-result-capture-passed-loop-in-procedure`; new rows `T9.1-local-if-condition` (1, `e`), `T9.1-local-map-body` (2, `e`), `T9.1-local-map-body-bound` (2, `e`), `T9.1-bind-proc-operand` (8, `e`), `T9.1-bind-proc-map-body` (2, `e`, `e`); controls `T9.1-bind-proc-outside-operand`, `T9.1-bind-proc-map-bound-first`. Mutants: each of the three rules undone; the routing undone must make `T9.1-local-map-body` log `e` three times | 4 h |
| 3 | Part B | `expressions.py`, `procedure_refs.py`, `typecheck_dispatch.py`, `typecheck_calls.py` | new rows `T9.5-called-computed` (6), `T9.5-called-parameter` (3), `T9.5-called-input` (6), `T9.5-called-twice` (53), `T9.5-caller-binds-v` (3), `E8-computed-literal` (7). Mutant: `resolve_proc_ref_value` ignoring `source_key` | 3 h |
| 4 | Part A | `functions.py`, `typecheck_calls.py`, `procedure_refs.py`, `typecheck_dispatch.py` (passes `binding_env`) | `E8`, `let-proc-alias-capture-rebound-pure-parameter`, `E23-input`; new rows `-pure-parameter-arm`, `-nested`, `-twice` (21), `-input`, `-caller-binds-m`, `E8-let`, `E8-local`, `E8-twice` (63), `E8-map` (2), `E8-caller-binds-k`, `E8-consumer-parameter-k` (12, rebound 13), `E8-computed-parameter` (4), `E8-effect-outer` (literal and input, 3, `o`), `E8-self-apply` (3); controls `-pure-parameter-loop`, `-pure-parameter-let-alias`, `E8-effect-consumer-input`; new `KNOWN` rows `E8-effect-consumer-literal`, `E8-effect-callee-literal` (crash `ValueError` `closed/names.py:Renamer.ref`, today's signature). Updates: `test_workflow_lisp_staged_authoring.py::test_bound_reference_over_a_parameter_passed_on` (asserts the value 3), the staged differential's pins regenerated by its module entry (never by hand), `E8`'s `AMENDED` entry removed. Mutants: the map not read (the `E8` rows refuse or crash), the formal identity not set (the two capture-differential programs crash), the stamp not restricted to root binders (`d1-call-*-bind-proc` digests move) | 6 h |
| 5 | Records | the specification's §7.8 open-defect table (rows `E8`/T9.5, T9.1 and the three `let-proc` rows removed; the two effectful-literal rows added; the stale clauses above and the role-model row's "a local returning `String`" corrected), the versioning change list (rule 2 entry), the backlog plan's ledger and Defect Table, the roadmap's Lane D line, the capability matrix if it names `E8` | 2 h |

The programs of the new rows are in the [appendix](#appendix-probe-programs). The functions carrying new logic
stay under complexity 12: Part A goes into helpers (`_read_renamed_argument`, `_parameter_binders`), not into
`rewrite`.

## What this makes harder

- Copies of typed expressions must keep `source_key` and `capture_origin`. `dataclasses.replace` does; a future
  pass that rebuilds a `BindProcBinding` or a `NameExpr` field by field would silently fall back to the moving
  key or lose the parameter read.
- Two expansions of one textual `bind-proc` share one specialization row. That is right while every expansion
  reads its bound values at its own site; a later optimization that folds a bound value into the shared row's
  body would give the second expansion the first one's value (the `bind-proc-rebound-name-passed` defect again).
- The expansion depends on `procedure.typed_body.binding_environment` naming each parameter's binder and on no
  definition being active twice in one expansion chain. Admitting recursive procedures would need the map keyed
  per activation.
- An argument-position `bind-proc` is now half-typed: parameter names get origins, values are still not typed
  (`T9.2`, `E23-local` stay). Typing it fully later moves keys from spelling to binder, a digest move under rule 3.
- The hoister's splice changes the binding layout of normalized `let*`s; any code indexing their parallel tuples
  must use the padded tuples.

## Open questions for the coordinator

1. **`E23-input` is admitted as a side effect** of stamping root binders on argument-position values (a dropped
   task's row; refused before, right after, no digest moves). Accept, or narrow the stamp to procedure parameters
   so `E23-input` stays refused? **Recommend accept**: it is the same shape as `E8` in a workflow, and narrowing
   adds a condition to keep a refusal of source with a sound meaning.
2. **The two effectful-literal `E8` shapes** (a consumer or a bound callee with an effect, the procedure called
   with a literal; with a workflow input they build) crash before and after, outside the binder cause: the closed
   build reads the consumer row's spelled `k` when the formal folds to the literal argument, and the formal's
   identity does not help (tried). **Recommend**: record them as `KNOWN` rows in Task 4 and give their cause its
   own capped investigation (two hours; if no fix fits, a refusal by name of the literal-argument case only, which
   crashes today), not part of this design.
3. **Where Part D lives.** The preparation key abstracts an unresolved expression (only reached where the build
   raised: no digest risk), or the resolver's `IfExpr` branch returns the opaque fact like every other unresolved
   expression (tidier, but it changes the value other consumers read, such as the provider model path that builds
   today; digest effect not measured). **Recommend the preparation key.**
4. **The diagnostic code `proc_ref_binding_parameter_unsupported`** has no raise site after Task 4. **Recommend**
   deleting the raise site and the function, keeping the code's past mentions in the versioning change list and
   the ledgers as history.
5. **Task order.** **Recommend** 1 and 2 first in parallel (each closes a row in one file), then 3, then 4, then 5;
   the specification's table is edited once, in 5, so it never describes a half-built state.

## Not verified

- Each task alone, in full: the parts were attributed by switching each off on one experimental tree. Part B
  alone gives the T9.5 values and digests listed, Part C alone the T9.1 ones; Part C's loop-row rule, Part D and
  Part A were checked with the other parts present.
- Option (c)'s digest moves (inferred from the two lowerings).
- The cause stated for the two effectful-literal crashes (question 2).
- The full suite on a tip; the experimental tree ran the related modules and a sampled tenth only.

## Appendix: probe programs

In the backlog module's notation (`module(run, *definitions)`, entry `run`, target 2.40): `E(label, value, type)`
is its stand-in command, `AP` is `apply1`, `ADD` the pure `add`, `ADDE` an `add` that runs command `add` and
returns 3, `EACH` the mapping `each`; `SUB` is `(defproc sub ((a Int) (b Int)) -> Int (- a b))`, `APE` is
`(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ (f v) E("ape", 0, "Int")))`. Values as run on the tip.

| Row | `run` | Definitions | Value |
| --- | --- | --- | --- |
| `-pure-parameter-arm` | `() -> Int (f 1)` | `U`; `(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (match (variant U A :n 100) ((A m) (g 0)) ((B b) 7))))` | 1 |
| `-pure-parameter-nested` | `() -> Int (f2 1)` | the row's `f`; `(defproc f2 ((m Int)) -> Int (f m))` | 1 |
| `-pure-parameter-twice` | `() -> Int (+ (f 1) (* 10 (f 2)))` | the row's `f` | 21 |
| `-pure-parameter-caller-binds-m` | `() -> Int (let* ((m 50)) (f 1))` | the row's `f` | 1 |
| `-pure-parameter-loop` (control) | `() -> Int (f 1)` | `(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (loop/recur ((m 100)) :max 1 :on-exhausted 0 (done (g 0)))))` | 1 |
| `-pure-parameter-let-alias` (control) | `() -> Int (f 1)` | `(defproc f ((m Int)) -> Int (let* ((a m)) (let-proc ((g ((q Int)) -> Int (+ a q))) (let* ((m 100)) (g 0)))))` | 1 |
| `T9.5-called-computed` | `() -> Int (p 1)` | `ADD`; `(defproc p ((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ 2 3)))) (r v)))` | 6 |
| `T9.5-called-parameter` | `() -> Int (p 1)` | `ADD`; `p` with `:n (+ v 1)` | 3 |
| `T9.5-called-input` | `((a Int)) -> Int (p a)`, `a=1` | as `-called-computed` | 6 |
| `T9.5-called-twice` | `() -> Int (+ (p 1) (* 10 (p 2)))` | as `-called-parameter` | 53 |
| `T9.5-caller-binds-v` | `() -> Int (let* ((v 100)) (p 1))` | as `-called-parameter` | 3 |
| `E8-computed-literal` | `() -> Int (outer 2)` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ 2 3)))) (apply1 r k)))` | 7 |
| `E8-let` | `() -> Int (outer 2)` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) (apply1 r 1)))` | 3 |
| `E8-local` | `() -> Int (outer 2)` | `AP`; `(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (apply1 (proc-ref g) 1)))` | 3 |
| `E8-twice` | `() -> Int (+ (outer 2) (* 10 (outer 5)))` | as `E8-let` | 63 |
| `E8-map` | `() -> Int (outer 2)` | `EACH`, `ADD`; `outer` as `E8-let` with `(each r (list 1 2))` | 2 |
| `E8-caller-binds-k` | `() -> Int (let* ((k 100)) (outer 2))` | `AP`, `ADD`; the `E8` row's `outer` | 3 |
| `E8-consumer-parameter-k` | `() -> Int (outer 2)` | `ADD`; `(defproc apk ((f ProcRef[Int -> Int]) (k Int)) -> Int (f k))`; `(defproc outer ((k Int)) -> Int (apk (bind-proc (proc-ref add) :n k) 10))` | 12 |
| `E8-computed-parameter` | `() -> Int (let* ((k 100)) (outer 2))` | `AP`, `ADD`; `outer` with `(apply1 (bind-proc (proc-ref add) :n (+ k 1)) 1)` | 4 |
| `E8-effect-outer` | `() -> Int (outer 2)` | `AP`, `ADD`; `(defproc outer ((k Int)) -> Int (+ E("o", 0, "Int") (apply1 (bind-proc (proc-ref add) :n k) 1)))` | 3, `o` |
| `E8-self-apply` | `() -> Int (let* ((v 100)) (outer 2))` | `AP`, `ADD`; `(defproc outer ((v Int)) -> Int (let* ((r (bind-proc (proc-ref apply1) :f (bind-proc (proc-ref add) :n v)))) (apply1 r 1)))` | 3 |
| `E8-effect-consumer-literal` (new `KNOWN`) | `() -> Int (outer 2)` | `APE`, `ADD`; `outer` as `E8-let` with `(ape r 1)` | crash |
| `E8-effect-callee-literal` (new `KNOWN`) | `() -> Int (outer 2)` | `AP`, `ADDE`; `outer` as `E8-let` | crash |
| `E8-effect-consumer-input` (control) | `((a Int)) -> Int (outer a)`, `a=2` | as `E8-effect-consumer-literal` | 3, `ape` |
| `T9.1-local-if-condition` | `() -> Int (let* ((v E("e", 1, "Int"))) (let-proc ((f ((x Int)) -> Int (+ x v))) (if (> (f 1) 0) 1 0)))` | none | 1, `e` |
| `T9.1-local-map-body` | `() -> Int (let* ((v E("e", 1, "Int"))) (let-proc ((f ((x Int)) -> Int (+ x v))) (list/length (list/map-effect ((y (list 1 2))) :max 2 (f y)))))` | none | 2, `e` |
| `T9.1-local-map-body-bound` | the same with the body `(let* ((z (f y))) z)` | none | 2, `e` |
| `T9.1-bind-proc-operand` | `() -> Int (+ (let* ((h (bind-proc (proc-ref sub) :a E("e", 9, "Int")))) (h 1)) 0)` | `SUB` | 8, `e` |
| `T9.1-bind-proc-map-body` | `() -> Int (list/length (list/map-effect ((y (list 1 2))) :max 2 (let* ((h (bind-proc (proc-ref sub) :a E("e", 9, "Int")))) (h y))))` | `SUB` | 2, `e`, `e` |
| `role-model-if-let` | `ROLE_HEAD` workflow `run ((message String)) -> Result`: `(let* ((m3 (let* ((c (= "x" "x"))) (if c "haiku" "sonnet")))) (role providers.review m3 60 (work :task "t")))` | none | model `haiku` |
| `role-model-local-input` | the row's program with `(pick message "x")` | the row's `pick` | model `sonnet` |
| `role-model-local-string` | the row's program | `(defproc pick ((m String) (s String)) -> String (let-proc ((g ((t String)) -> String (if (= t m) "haiku" "sonnet"))) (g s)))` | model `haiku` |
