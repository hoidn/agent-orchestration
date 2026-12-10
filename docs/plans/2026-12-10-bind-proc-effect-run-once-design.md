# `bind-proc` Effect Run Once — Design

Design (role: design; artifact: design document and measured prototype), 2026-12-10, against `main` `f8c5e382c`
(its compiler equals `d8901f70b`'s: the commit adds backlog records only). Written on Opus at xhigh at the
coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12.

**Status: root cause found; the prototype does not stand. Nothing is committed to `orchestrator/`.** The prototype
`P3` (three parts, [The fix](#the-fix-p3)) corrects 451 of the 509 programs of the scope family that run an effect
the wrong number of times on `main`, and 279 crashes and 587 refusals become right; right → different, crash →
wrong, refused → wrong and builds-but-fails-at-run are 0. It fails one required gate: 42 programs refused on `main`
crash on `P3`, each a `let-proc` local or a generic procedure reached with a reference whose bound value holds an
effect, and 33 of them crash on `main` too once their effects are written where `main`'s summary sees them
([The residual](#the-residual-refused--crash)). Three attempts were made at this one fix (`A`, `A2`, `P3`); by the
task's stop rule the fourth is not attempted, and the hypotheses for it are in [Next](#next-hypotheses-for-a-fourth-attempt).
The measured diff is in [The measured tree](#the-measured-tree). It is the fix of the Defect Table row
`bind-proc-effect-run-twice-through-procedure` of the [backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md)
and the precondition of the parked `T9.1-bind-proc-if-condition` (branch `worktree-agent-a8a532e9652d85b02`, tip
`5d8dbabb6`). Behaviour stays owned by [specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references)
and by the backlog plan's Defect Table and ledger; `main` behaves as they record. Every number comes from the runs in
[What was run](#what-was-run).

## Decision in brief

1. **Root cause: a `bind-proc` is typechecked with no effect.** `typecheck_dispatch._typecheck`, in its
   `BindProcExpr` branch, types each bound value and then returns `effect=EMPTY_EFFECT_SUMMARY`, dropping the bound
   values' effects. §7.8 says the opposite: "A bound value is evaluated once, where the `bind-proc` is evaluated
   … It is an effect of the procedure or workflow that holds the `bind-proc`." So `bindin`, whose only effect is a
   bound value, is summarized as pure and lowered `inline` (empty direct and transitive effects, measured). The
   duplication is downstream: `functions.normalize_resolved_inline_procedure_calls` expands each call of a reference
   over a pure base by copying the reference's bound values into the call site, and lets it do so when
   `contains_selected_effect` finds no effect in them; for `(bindin 1)` it reads `bindin`'s empty summary, so
   `(h 1)` becomes `(sub (bindin 1) 1)` while the binding still evaluates `(bindin 1)` for its capture slot. Not the
   pure-callee specialization as such, and not `bindin`'s base being pure: any procedure holding a `bind-proc` over an
   effect is misclassified, whatever its base.
2. **The rule.** An effectful bound value is evaluated exactly once, at the binding. The compiler copies a bound
   value into a call site only when evaluating it runs no effect, counting the effects that bound values hold,
   transitively; otherwise the call is kept and reads the capture its binding evaluated. A procedure that holds a
   `bind-proc` over an effect has that effect.
3. **Scope on `main`** (3,600 generated programs, each with its bound-first twin): of the 1,056 that build and run
   with an oracle, 509 (48%) run an effect the wrong number of times; at every depth (185, 165, 159 at depth 1, 2,
   3), with pure and effectful bases, generic bases and generic level procedures, across modules, in loops and map
   bodies, passed on, called several times and with several bound slots. With a stand-in that answers differently on
   each run, 443 of the 509 give a wrong value too: the call reads a later run's answer (the smallest case gives 107
   where 7 is right). The same root cause crashes 246 programs on `main` (`Builder._command_declaration_identity`, `KeyError`: a
   pure-classified holder owns no command); 242 of them are right on `P3`.
4. **The fix (`P3`)**: F1, the `bind-proc` typecheck merges its base's and bound values' effect summaries (the root
   fix); F2, `contains_selected_effect` counts a call of a reference whose bound value holds an effect; F3, a
   `let-proc` local's capture of such a reference passes the captured name, not the reference's form.
5. **Gates** (scope family, constant stand-in; the counting stand-in gives the same columns: 451 wrong → right, 58
   wrong → refused, no wrong value left on a program that builds): right → different 0, crash → wrong 0, refused → wrong 0,
   builds-but-fails-at-run 0, **refused → crash 42**; 58 programs wrong on `main` are refused (`procedure_call_unknown`,
   the E26/T9.17 refusal they get on `main` with the effect written visibly); 552 digests moved (451 with the value or
   log corrected, 101 with value and log unchanged). The 10,000-program corpus sample: 0 changed. Backlog module: 540
   passed. The owner's 11 workflows: identical compile output.
6. **Versioning: rule 3**, in the owner-gated `0.5.0` batch, if it is completed: digests of programs that build move,
   and outcomes of programs that build change (wrong runs corrected; T9.10 and E26 shapes refused as §7.8 already
   states). Not mergeable as measured: it fails refused → crash.
7. **Composition with T9.1**: with `P3` under T9.1's parked code, the reviewer's 34 refused → wrong programs are
   right (34 of 34), and so are T9.1's 116 refused → crash; on the reviewer's 1,500 programs `main` → `P3T` is
   refused → right 1,071, wrong → right 3, crash → right 14, every failure gate 0.

## The defect

Smallest spelling, a workflow body, with `sub` = `(defproc sub ((a Int) (b Int)) -> Int (- a b))` and
`bindin` = `(defproc bindin ((v Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (h v)))`, `E` a command
labelled `i` answering 9:

| Program | `main` | Right |
| --- | --- | --- |
| `(let* ((h (bind-proc (proc-ref sub) :a (bindin 1)))) (h 1))` | 7, log `i i` | 7, log `i` |
| the same, `(+ (h 1) (h 2))` | 13, log `i i i` | 13, log `i` |
| the same, `h` not called | 7, log `i` | the same |
| `(let* ((a (bindin 1)) (h (bind-proc (proc-ref sub) :a a))) (h 1))` (the control) | 7, log `i` | the same |
| `(sub (bindin 1) 1)`; `plainin` (the effect bound by `let*` in the callee); `sube` (a base with an effect) | 7, log `i` (`i s` for `sube`) | the same |
| the first program, a stand-in answering 100 more on each run of a label | **107**, log `i i` | 7, log `i` |
| the second program, that stand-in | **313**, log `i i i` | 13, log `i` |

## Root cause

### Where the effect is dropped

`typecheck_dispatch._typecheck`, `BindProcExpr` branch: `base_typed = recurse(expr.base_expr)` and, per binding,
`typed_binding = recurse(captured_expr)`; neither summary is used, and the branch returns
`_typed(…, effect=EMPTY_EFFECT_SUMMARY)`. Every typed body goes through this dispatcher (`recurse` is its only route),
so every holder of a `bind-proc` over an effect gets a summary without that effect: its `direct_effect_summary`
and `transitive_effect_summary` (`procedure_typecheck`, from `typed_body.effect_summary`) and the transitive closure
of its callers (`compiler._validate_procedure_effects_and_cycles`, nested `visit`). Measured on the smallest case:
`m::bindin` has empty direct and transitive effects and lowering mode `inline`, like `m::sub`.

Rule 26.17 of the [design-corpus rule ledger](../reports/2026-11-13-design-corpus-rule-ledger.md) wrote "`proc-ref`
and `bind-proc` introduce no effect … bound values hide none" and was corrected in its fix round (review M1) to the
§7.8 text above; the typechecker kept the first reading.

### Where the dropped effect does harm

Every consumer of a procedure's summary reads the holder as pure. Grep of the consumers (`transitive_effect_summary`,
`effect_summary`, and the helpers built on them):

| Consumer | What it decides | Harm on `main` |
| --- | --- | --- |
| `functions.normalize_resolved_inline_procedure_calls`, nested `contains_selected_effect` (its only caller is the same function's `rewrite`, `ProcedureCallExpr` branch, on `normalized_static_values`) | copy a reference's bound values into an expanded call, or keep the call (`kept()`) | **the double run** (with the two rows below, the 509 programs) |
| `functions._lowered_on_its_own`, `kept_where_called` (callers: `kept_where_called` → `compiler._compile_stage3_graph`'s `lowered_on_its_own=` argument; `_refuse_argument_name_unknown_in_kept_callee`; `_refuse_unread_argument_name`) | copy a procedure's body into its caller | the holder is copied, so its bound value is copied with it |
| `procedure_typecheck._capture_value_expr` (caller: `_typecheck_let_proc_expr_impl`) | what a `let-proc` local's capture passes at each call: the captured reference's defining form | the form, with its effectful bound value, is evaluated at each call of the local (`main`: 7 with `i` four times where `i` once is right) |
| closed build, `Builder._command_declaration_identity` (`procedure_owners`) | which procedures own commands | a pure-classified holder is no owner: `KeyError` (246 crashes in the scope family) |
| `procedures.validate_procedure_effects` (from `_validate_procedure_effects_and_cycles`) | an `:effects` restriction | not counted: §7.8's open row T9.10; also a call of `bindin` under `:effects ()` builds |
| the E26/T9.17 refusal (`procedure_call_unknown`, "unknown procedure callee `f`", the parameter's name); `wcc/elaborate._effectful_callees` | a reference with an effectful bound value passed to a procedure with no effect | not refused: the hidden-effect spelling runs, wrongly (`(apply1 h 1)`: 7 with `i i`) |
| pure contexts (`defun`, `list/map` bodies, conditions) | refuse an effect | caught on `main` by other checks: `defun` gives `pure_call_representation_unsupported`, `list/map` `list_map_body_effect_forbidden` |

Not the cause: `(sub (bindin 1) 1)` runs once because a plain call evaluates its argument once; `plainin` and
`sube` run once because their summaries see the effect, so the reference call is kept.

## Scope on `main`

Family (`gen.py`, seed 20261212): 3,600 programs, each with a twin. A program binds, in a context, a `bind-proc` of
a top base over a call of `inD`, a chain of `D` procedures (1-3): `in1` binds a `bind-proc` of its base over an
effect (a command, a command under `+`, or a call of a procedure with an effect) and calls it, `inK` one over a call
of `in{K-1}`. Varied: depth; each level's base (pure, effectful, two bound slots, generic in its unbound slot); level
procedures generic; levels or levels and the top procedure in another module; context (workflow, procedure called
once or twice, a loop, a map body, the reference called in a loop body or a map body, a pure `list/map`, an `if`
around the use or inside its condition); use of the reference (not called, 1-3 calls, passed to `apply1`, `twice`,
`apey` (with an effect of its own) or the generic `gap`, called in a `let-proc` local, under another `bind-proc`);
several bound slots at each level and at the top. The **twin** binds every bound value that is not a literal or a
name with `let*` first, where the `bind-proc` is: each bound value evaluated once at the binding, the meaning §7.8
gives the original, and the backlog row's control.
A program's oracle is its twin's run on `main` (value and log); 822 twins do not build on `main` (no oracle).

Constant stand-in, on `main`:

| | Programs |
| --- | --- |
| build and run with an oracle | 1,056 |
| … run an effect a wrong number of times | **509** |
| crash (`compiler_defect`) | 355, of them 246 `Builder._command_declaration_identity` |
| refused | 2,189 |

The 509 by dimension: depth 1/2/3: 185/165/159; generic level procedures 46; levels in another module 63, levels and
top procedure in another module 60; top base pure 318, two slots 96, generic 58, effectful 37; use: not called 14
(the levels' own calls), 1/2/3 calls 117/68/69, passed on 153 (`apply1` 36, `twice` 32, `apey` 26, `gap` 59), local
40, nested `bind-proc` 48; context: workflow 49, procedure 41, called twice 34, loop 50, reference called in a loop
body 111, map body 50, reference called in a map body 113, `list/map` 9, `if` around the use 46, inside its
condition 6.

Counting stand-in (each run of a label answers 100 more than the one before), on the 2,803 programs that build, or
whose twin builds, on `main` or `P3`, with their twins (the oracle is the twin's run under the same stand-in): of the
same 509, **443 give a wrong value**, the answer of a later run where the binding's is right. The 66 others keep a
right value because their result does not carry the answer: an `if` on a comparison (52), or a top reference not
called whose levels run twice (14). By dimension: depth 1/2/3: 158/146/139; generic level procedures 42; levels in
another module 58, with the top procedure 57; top base generic 44, effectful 37, two slots 84; passed on 139;
reference called in a loop body 111, in a map body 113.

## The fix (`P3`)

Three parts, each a few lines:

- **F1, the root fix** (`typecheck_dispatch._typecheck`, `BindProcExpr` branch): the result's effect is
  `merge_effect_summaries` of the base's and each bound value's summary. The holder then has the effect §7.8 gives
  it; every consumer above follows: the reference call is kept (no copy), the holder is lowered on its own and owns
  its command (no `KeyError`), `:effects ()` counts it (T9.10), and the E26/T9.17 refusal reaches it.
- **F2** (`functions.normalize_resolved_inline_procedure_calls`, `contains_selected_effect`): a call of a reference
  whose bound value holds an effect counts as an effect. Without it (`A`, first family), 43 programs crash at
  `Builder._command_declaration_identity` (25 refused on `main`, 18 that ran), `main`'s own crash `KeyError: 'h'` of
  this shape among them: `(bind-proc (proc-ref sub) :a (h 1))` with `h`'s
  bound value effectful copies `(h 1)` into the expanded call of the outer reference, a second call site of a kept
  reference that the closed build cannot resolve. `main` crashes there whenever the effect is visible (`go-cmd`,
  `wf-cmd`, `go-stepe`: crash → right with F2).
- **F3** (`procedure_typecheck._capture_value_expr`, new helper `_holds_bound_effect`): a `let-proc` local's capture
  of a reference whose bound value holds an effect (a command, a provider or workflow call, or a call of a procedure
  whose summary has an effect, through names of other references) passes the captured name, which reads the binding,
  instead of the reference's form, evaluated at each call. In a workflow body this is right where `main` ran the
  effect per call (`wf-once-in1`: 7 with `i` four times → `i` once) or crashed with a visible effect (`wf-once-cmd`:
  crash → 8). In a procedure with an effect it is not enough: see the residual.

## The measured tree

`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/bpe/bind-proc-effect-run-once.diff`,
sha1 `56085ad324a1c1659ef7e685b1bd62eac9762104`, applied with `patch -p1` to the export of `main` `f8c5e382c`; the
tree measured as `P3` was built from this file, and rebuilt from it before this report: the rebuilt tree equals `P3`
file for file, gives the same build, digest, value and log on the 74 probes, and the same compile output of the
owner's workflows (sha1 `01a10734…`, as `main`'s). It also deletes
the `KNOWN` entry of `bind-proc-effect-run-twice-through-procedure` in the backlog module (the row now gives its
wanted outcome, 7 with `i` once).

```diff
--- a/orchestrator/workflow_lisp/typecheck_dispatch.py
+++ b/orchestrator/workflow_lisp/typecheck_dispatch.py
@@ def _typecheck(
         typed_bindings = []
+        bound_effects = [base_typed.effect_summary]
         for binding in expr.bindings:
@@
             typed_binding = recurse(captured_expr)
+            bound_effects.append(typed_binding.effect_summary)
@@
         assert resolved is not None
+        # A bound value is evaluated where the `bind-proc` is: its effects are the holder's (section 7.8).
         return _typed(
             expr=expr,
             type_ref=resolved.residual_type_ref,
-            effect=EMPTY_EFFECT_SUMMARY,
+            effect=merge_effect_summaries(*bound_effects),
         )
--- a/orchestrator/workflow_lisp/functions.py
+++ b/orchestrator/workflow_lisp/functions.py
@@ def normalize_resolved_inline_procedure_calls(  (nested contains_selected_effect)
                     return True
+                # A call of a reference whose bound value holds an effect is kept, and reads the capture its
+                # binding evaluated: copied, it would be a second call of the kept reference.
+                if any(contains_selected_effect(argument.value_expr, proc_ref_bindings=proc_ref_bindings,
+                                                workflow_ref_bindings=workflow_ref_bindings)
+                       for argument in getattr(_binding, "bound_args", ())):
+                    return True
--- a/orchestrator/workflow_lisp/procedure_typecheck.py
+++ b/orchestrator/workflow_lisp/procedure_typecheck.py
@@ def _typecheck_let_proc_expr_impl(
-        capture_value_expr = _capture_value_expr(capture_name, session_state.value_expr_env)
+        capture_value_expr = _capture_value_expr(capture_name, session_state.value_expr_env, procedure_effects_by_name)
@@
-def _capture_value_expr(capture_name, value_exprs):
+def _capture_value_expr(capture_name, value_exprs, procedure_effects_by_name):
     """… A reference whose bound value holds an effect is passed by name too: its form, passed at each call,
     would run the effect again."""
-    return None if is_bound_operand(capture_name) else value_exprs.get(capture_name)
+    value = value_exprs.get(capture_name)
+    if is_bound_operand(capture_name) or _holds_bound_effect(value, value_exprs, procedure_effects_by_name):
+        return None
+    return value
+
+
+def _holds_bound_effect(value, value_exprs, procedure_effects_by_name, seen=()) -> bool:
+    """Whether `value` is a reference (a `bind-proc`, or a name of one) one of whose bound values holds an effect."""
+    from .conditionals import _EFFECT_EXPRS
+
+    if isinstance(value, NameExpr) and value.name not in seen:
+        return _holds_bound_effect(value_exprs.get(value.name), value_exprs, procedure_effects_by_name,
+                                   (*seen, value.name))
+    if not isinstance(value, BindProcExpr):
+        return False
+    for node in (n for binding in value.bindings for n in walk_expr(binding.value_expr)):
+        summary = procedure_effects_by_name.get(getattr(node, "callee_name", None))
+        if (isinstance(node, _EFFECT_EXPRS) and not isinstance(node, ProcedureCallExpr)) or (
+                summary is not None and summary.transitive_effects):
+            return True
+        if isinstance(node, ProcedureCallExpr) and node.callee_name not in seen and _holds_bound_effect(
+                value_exprs.get(node.callee_name), value_exprs, procedure_effects_by_name, (*seen, node.callee_name)):
+            return True
+    return _holds_bound_effect(value.base_expr, value_exprs, procedure_effects_by_name, seen)
--- a/tests/test_workflow_lisp_defect_backlog.py
+++ b/tests/test_workflow_lisp_defect_backlog.py
@@ KNOWN: dict[str, tuple] = {
     "bind-proc-rebound-field": value(4004),
-    "bind-proc-effect-run-twice-through-procedure": value(7, "i", "i"),
```

(`_EFFECT_EXPRS` of `conditionals` includes `ProcedureCallExpr`; F3 judges a call by its summary only.)

## Measurements

Trees: exports of `main` and of `main` plus each diff (`mktree.sh`). Each program is built in process
(`build_closed_program_bundle`) and run with `orchestrator run` against the backlog module's command stand-in;
`cmp.py` classifies (oracle: value and log). Columns as in the coordinator's gate list.

### Gate table

| Gate | Scope family (7,200, constant stand-in) | Scope family (counting stand-in) | Corpus sample (10,000) |
| --- | --- | --- | --- |
| right on `main` → different | **0** | **0** | 0 |
| digest moved | 552 | 552 | 0 |
| … value and log unchanged | 101 | 101 | 0 |
| … value or log corrected | 451 | 451 | 0 |
| refused → crash | **42** | **35** (the 42 less 7 outside the subset) | 0 |
| builds but fails at run | 0 | 0 | 0 |
| refused → wrong | 0 | 0 | 0 |
| crash → wrong | 0 | 0 | 0 |
| log differs, value the same | 451 | 55 (the other 396 differ in value too) | 0 |
| wrong → right | 451 | 451 | 0 |
| crash → right | 279 | 279 | 0 |
| refused → right | 587 | 587 | 0 |
| refusal-code changes | 343 | 313 (subset) | 0 |
| crash-site changes | 18 | 18 | 0 |
| wrong → refused (not a gate of the list; reported) | 58 | 58 | 0 |
| crash → refused | 2 | 2 | 0 |
| changed without an oracle | 50 (25 programs and their 25 twins) | 50 | 0 |

The counting column covers the 2,803 programs that build, or whose twin builds, on `main` or `P3` (with their twins);
a program that builds on neither tree has the same build outcome under both stand-ins.

- **Scope family**: of `main`'s 509 wrong programs, 451 are right on `P3` and 58 are refused with
  `procedure_call_unknown`; every one of the 58 passes the reference on (`gap` 27, `twice` 17, `apply1` 14), and
  each gives the same refusal on `main` when its levels' effects are visible to `main`'s summary (a command bound
  with `let*` in each level: 58 of 58). The 343 refusal-code changes are mostly that refusal reaching programs that
  `main` refused with `proc_ref_unknown` (145) or `proc_ref_binding_parameter_unsupported` (136) first. The 50 changed
  programs without an oracle are 25 programs and their 25 twins, the twin crashing or refused on `main` (40 of the 50
  crash there at `wcc/elaborate._infer_expr_type`, 10 are refused); all 50 build on `P3`, and each of the 25 agrees
  with its twin's run on `P3` (value and label counts), under both stand-ins. The 101 moved digests with value and log unchanged are programs that call a
  procedure holding a `bind-proc` over an effect: it is now lowered on its own instead of being copied into the caller.
- **Corpus sample**: 10,000 programs of `xmlc/all.jsonl` (seed 20261211; 4,875 hold a `bind-proc`): build outcome and
  digest identical for every program, so none is run.
- **Backlog module** on `P3`: 540 collected, 540 passed (the known row's entry removed; with it kept, that row fails,
  as the module's rules require of a fix).
- **Owner's workflows**: the 11 `.orc` files of `ptycho-2026` (copied, never run), `compile_all.py` on the exports of
  `main` and `P3` with an `orchestrator` symlink: `cmp` identical, 11 of 11 build.
- **T9.10 family** (`ceil.py`: a procedure with `:effects ()`, `((uses-command c))` or no restriction holding a
  `bind-proc` of `sub` over a command, a call of `stepe` or a call of `bindin`, called once, twice or not, from the
  workflow or through another procedure, each with its twin): the 24 `:effects ()` programs that build on `main`
  are refused `procedure_effect_ceiling_exceeded` on `P3`. For a command or `stepe` the twin is refused on `main`
  too (the effect bound by `let*` first is counted), so `P3` gives the twin's outcome; for `bindin` the twin builds
  on `main` (a call of a pure-classified holder escapes the restriction even when bound first), and `P3` refuses both:
  §7.8's T9.10 row, now giving the refusal the specification states. Of the other 84, 8 are corrected (a `bindin`
  bound value under `((uses-command c))` or no restriction: log `i i` or `i i i` → `i`, value unchanged), 34 move
  their digest with value and log unchanged (holders now lowered on their own), and 42 are unchanged.
- **Probes** (`probes.jsonl`, 74 programs without an oracle: the defect's spellings and controls, `defun`, `list/map`,
  condition and `:effects` probes, and the reductions `red1`-`red4`; `out/probes-side.txt`): the defect spellings run
  `i` once; `go-cmd`, `wf-cmd`, `go-stepe`, `wf-stepe`, `wf-local-cmd`, `wf-once-cmd`, `wf-plus-cmd` go from `main`'s
  crash to the value their source computes; the two `defun` probes change code `pure_call_representation_unsupported`
  → `pure_function_has_effect`; the two `:effects ()` probes are refused; the hidden spellings passed to `apply1` or
  `twice` are refused `procedure_call_unknown`; `x-local-in1` is refused → crash (the residual); the uncalled-local
  probes keep their run (one digest moved).

### The residual: refused → crash

The 42 programs, by shape: a `let-proc` local calling the reference (38: `(let-proc ((w ((y Int)) -> Int (h y)))
(+ (w 1) (w 2)))`, in a procedure with an effect or inside an `if` condition) and the reference passed to the generic
`gap` (4, in an `if` condition, a loop or a map body); crash sites `CommandScopeContext.bind` ("command capture has no retained binder
in its lexical frame", 32) and `Builder._prepare_reference_capture` (10). `main` refuses them (`proc_ref_unknown` 31,
`proc_ref_literal_required` 9, `procedure_lowering_unresolved` 2): it classifies the procedures that hold such
references as pure and copies them into their callers, where the copy is refused; on `P3` they are lowered on their
own and the program reaches the closed build. With every level's effect, the top procedure's and the workflow
body's written as a `let*`-bound command that `main`'s summary sees (`visible2.py`), `main` itself crashes on 33 of
the 42 (31 at the same site, 2 at `names._capture_index_mapping`); the other 9, all `let-proc` locals inside an `if`
condition, `main` still refuses with `proc_ref_literal_required`. The same class in one module crashes on `main` today with a visible effect or with the
hidden one: `(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (let-proc ((w ((y Int)) ->
Int (h y))) (w 1))))` gives `compiler_defect` at `CommandScopeContext.bind` on `main`, `A2` and `P3` alike.

## Rejected forms

| Form | What it is | Scope result (constant) | Why rejected |
| --- | --- | --- | --- |
| `A` (attempt 1) | F1 alone | first family (3,600 + twins, 1,468 of them refused by a generator error in its generic base): wrong → right 313, crash → right 138, refused → right 300, **refused → crash 49**, wrong → crash or refused 93 | the nested-reference crash (`go-in1`: wrong → crash) and the local class |
| `A2` (attempt 2) | F1 + F2 | the first 705 programs of this family and their twins (the run was stopped for `P3`): wrong → right 98, crash → right 51, refused → right 107, **refused → crash 8**, wrong → crash or refused 15 | the local class (workflow and procedure) |
| `P3` (attempt 3) | F1 + F2 + F3 | above | the local class in a procedure and the condition cases |
| `B` (narrow) | `contains_selected_effect` also asks whether the callee's body holds a `bind-proc` over an effect (`_runs_bound_value_effect`, recursive); summaries unchanged | wrong → right 181, **wrong → crash or refused 328** (183 `KeyError` at `_command_declaration_identity`, 71 `procedure_lowering_unresolved`, 56 `procedure_call_unknown`, 18 other crashes), crash → refused 8, crash-site 14, refusal-code 95; right → different, crash → wrong, refused → crash 0 | passes the three required gates, but turns 201 programs that build into `compiler_defect` crashes and fixes 181 of 509: the kept call reaches a holder the closed build still treats as pure (`main`'s 246-program crash class) |
| `A-keep` (not built) | F1 without counting bound values against `:effects` (a second summary field threaded through the summary constructors, `merge_effect_summaries`, `compiler._validate_procedure_effects_and_cycles`'s `visit` and the call summaries) | — | keeps T9.10 building, at the cost of two summaries; only needed if the owner rules that T9.10's refusal is a language change (rule 2) |

## Composition with T9.1

The reviewer's set `rv_bpif/out4/g6.jsonl` (1,500 programs with the reviewer's computed value and log), run in full
on four trees: `main`, `T` (T9.1's code alone, `d8901f70b..5d8dbabb6`, on `main`), `P3`, and `P3T` (`P3`'s diff, then
T9.1's; the two touch disjoint files, `conditionals.py` and `typecheck_proofs.py` against `typecheck_dispatch.py`,
`functions.py` and `procedure_typecheck.py`).

| From → to | Changed | Columns |
| --- | --- | --- |
| `main` → `T` | 1,071 | refused → right 921, **refused → wrong 34**, **refused → crash 116** (the review's figures, reproduced) |
| `main` → `P3` | 18 | wrong → right 3, crash → right 14, digest moved 4 (3 corrected, 1 unchanged) |
| `main` → `P3T` | 1,089 | refused → right 1,071, wrong → right 3, crash → right 14, digest moved 4 (3 corrected, 1 unchanged); every failure gate 0 |
| `P3` → `P3T` | 1,071 | refused → right 1,071 |

The 34: refused on `main` and on `P3` (`proc_ref_literal_required`: T9.1's refusal stays without T9.1), built and
wrong on `T` (the double run), **built and right on `P3T`: 34 of 34**. T9.1's 116 refused → crash, `main`'s crash of
the `chain` shapes in another procedure, are right on `P3T` as well: `P3` fixes that crash (its 14 crash → right on
this set are the `chain` and `gstep` shapes in a `match` subject, a position T9.1's condition rule does not touch).
So T9.1 composes with this fix in the order fix first, then T9.1; on this set T9.1 needs no change. The residual of this design is not exercised by `g6` (no `let-proc`
local over such a reference).

## Versioning

**Rule 3** ([Targets and identity](../../specs/versioning.md#targets-and-identity)), in the release batch of the day
(`0.5.0`, owner-gated, with N, K, binding-identity Task 3, `pat2`, identity Task 1 and `L3r`), `v0.4.0` the last
release that resumes the moved programs. Digests of programs that build move (552 in the scope family: 451 corrected
runs, 101 unchanged runs of programs calling a holder), and outcomes of programs that build change: wrong runs
corrected; 58 scope programs and the E26/T9.17 shapes refused as `main` refuses their visible spelling; T9.10's
`:effects ()` programs refused as §7.8 states. The last is a program that builds and stops building: rule 2's text
names that a target change; it is listed here as rule 3 because §7.8 already gives the refusal and `main`'s build is
the open defect T9.10, and the owner rules which reading holds (`A-keep` is the rule-2-free alternative). One
compatibility-table row: "A bound value's effect is its holder's: a procedure holding a `bind-proc` over an effect
has that effect, and a reference over it is not copied into its calls". Nothing of this is mergeable before the
residual is closed.

## Next: hypotheses for a fourth attempt

1. **H1 (supported).** The residual is `main`'s own crash for a `let-proc` local, in a procedure with an effect,
   calling a reference whose bound value holds an effect: the closed build cannot route the kept reference call in the
   copied local body to the binder of the reference's capture (`CommandScopeContext.bind`). Evidence: the one-module
   spelling crashes on `main` with a visible or a hidden effect, and 31 of the 42 crash at the same site on `main`
   once their effects are visible. F3 (the capture by name) fixes the workflow spelling only.
2. **H2 (untested).** A guard refusing that capture where the closed build cannot route it (in a procedure with an
   effect, or inside an `if` condition), with a code of its own and §7.8's remedy (bind the effect's result with
   `let*` first), would turn the 42 into refused → refused and `main`'s crashes of the class into refusals; it must
   not fire for a local that is not called (`proc-uncalled-in1` builds right on `main` and `P3`).
3. **H3 (untested).** The 9 condition cases are the T9.1 normalizer's refusal (`proc_ref_literal_required`) no longer
   reached: F3 removes the `bind-proc` form from the local's capture, so the condition reaches the closed build. A
   guard in the condition normalizer, or T9.1's own shape rule revisited after this fix, is the candidate. The 4 `gap`
   programs crash on `main` once their effects are visible (H1's kind, through a generic procedure's `ProcRef`
   parameter instead of a local).
4. **H4.** The real fix of H1 (the closed build reading a kept reference's capture from a copied local body in a
   procedure) is a design of its own; it would also fix the one-module crashes `main` has today.

## Task plan

Not executable as is: Task 0 is the fourth attempt, owner- and coordinator-gated.

0. **Close the residual** (H2 or H4), measured on this family, the 9 condition cases and the reductions `red3`/`red4`;
   required: refused → crash 0 with the other gates unchanged.
1. **Code** (F1, F2, F3 and Task 0's change), one commit; the backlog module: the known row's `KNOWN` entry deleted;
   new rows with today's signatures: `bind-proc-nested-reference-effect` (`go-cmd`: crash `KeyError` at
   `Builder._command_declaration_identity` on `main`, wanted 6 with `i`), `local-captured-reference-effect-workflow`
   (`wf-once-cmd`: crash at `names._capture_index_mapping`, wanted 8 with `i`) and its hidden spelling (`wf-once-in1`:
   7 with `i` four times, wanted `i` once), `local-captured-reference-effect-procedure` (`proc-once-cmd`, Task 0's
   outcome), `bind-proc-effect-passed-hidden` (`wf-ap-in1`: 7 with `i i` on `main`; wanted the E26 refusal,
   `procedure_call_unknown`), and a T9.10 row with a call of `bindin`; `MAIN_DIGESTS` pins for the twin spellings.
2. **Records**: §7.8's T9.10 row removed (or kept, under `A-keep`), the Defect Table row closed, `specs/versioning.md`
   change-list entry and compatibility-table row, the backlog ledger row.
3. **T9.1 revisited** on top: on `g6` its parked code needs no change once this fix is under it
   ([Composition](#composition-with-t91)); its own gate round reruns on the final tree of Task 1.

## What this makes harder

- A procedure that holds a `bind-proc` over an effect is effectful: it is lowered on its own and no longer copied
  into its callers, so every program calling one moves its digest (101 with an unchanged run here), and such a
  procedure cannot be called where an effect is refused (`defun` bodies, `:effects ()`).
- A reference over a pure base with an effectful bound value can no longer be passed to a procedure with no effect
  (E26/T9.17), where `main` ran the hidden spelling (wrongly): 58 scope programs that build stop building.
- F3 adds a second, syntactic effect test (`_holds_bound_effect`, over `value_expr_env` and procedure summaries)
  beside the typechecker's summaries; it must follow any new effect form.
- The fix exposes the local-capture crash class (H1) to every program whose effect was hidden from it.

## Known rows for what remains

On `main` today (to be entered by Task 1 or by the next records pass; signatures measured on `f8c5e382c`):

| Row | Program (module `m`, `sub` and `bindin` as above, `apply1` as in the backlog module, `E` the command `i` answering 9) | `main` | Wanted |
| --- | --- | --- | --- |
| `bind-proc-nested-reference-effect` | `(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (let* ((g (bind-proc (proc-ref sub) :a (h 1)))) (g 2))))`, `(go 1)` | crash `KeyError`, `closed/build.py:Builder._command_declaration_identity` | 6, log `i` |
| `local-captured-reference-effect-workflow` | `(let* ((h (bind-proc (proc-ref sub) :a E))) (let-proc ((w ((y Int)) -> Int (h y))) (w 1)))` | crash `ValueError`, `closed/names.py:_capture_index_mapping` | 8, log `i` |
| `local-captured-reference-effect-workflow-hidden` | the same with `(bindin 1)` for `E` | 7, log `i i i i` | 7, log `i` |
| `local-captured-reference-effect-procedure` | `(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (let-proc ((w ((y Int)) -> Int (h y))) (w 1))))`, `(go 1)` | crash `ValueError`, `closed/command_templates.py:CommandScopeContext.bind` | 8, log `i` (or Task 0's refusal) |
| `bind-proc-effect-passed-hidden` | `(let* ((h (bind-proc (proc-ref sub) :a (bindin 1)))) (apply1 h 1))` | 7, log `i i` | `procedure_call_unknown` (E26's) |
| `T9.10-hidden-call` | `(defproc q ((n Int)) -> Int :effects () (bindin n))`, `(q 1)` | 8, log `i` | `procedure_effect_ceiling_exceeded` |

Each signature above is read from a run on `main` (`out/probes-main.jsonl`, `out/red4-main.jsonl`).

## What was run

Scratch directory
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/bpe/`
(mode 700): `gen.py` (the scope family; `out/s2.jsonl`, seed 20261212; the first family `out/scope.jsonl`, seed
20261210), `oracle.py` (twin oracles and `main`'s wrong counts), `urun.py` (build and run; `--counting` for the
stand-in answering 100 more per run of a label), `cmp.py` and `changed.py` (the reviewer's classifier, unchanged),
`visible.py`/`visible2.py` and `vcmp.py` (the visible-effect variants), `noor.py` (changed programs without an
oracle against their twin), `ceil.py` (T9.10 family), `hand.py`, `hand2.py`, `red1.py`-`red4.py` (probes),
`mktree.sh`, `stage.sh`, `count.sh`, `backlog.sh`, `owner.sh`. Diffs: `A.diff` (`d8547658…`), `A2.diff`
(`4e9604f9…`), `B.diff` (`f73be6fd…`), `bind-proc-effect-run-once.diff` = `P3.diff` (`56085ad3…`), `T91.diff`
(the T9.1 branch's code, `d8901f70b..5d8dbabb6`). Outputs under `out/` (`cmp-s2-P3-const.out`, `cmp-s2-B-const.out`,
`cmp-scope-A-const.out`, `cmp-s2count-P3.out`, `probes-side.txt`, `ceil-side.txt`, `backlog-P3.txt`). Zero provider
calls; command stand-ins only.
