# `bind-proc` Effect Run Once — Design

Design (role: design; artifact: design document and measured prototype), 2026-12-10, against `main` `4c162f169`
(its compiler equals `d8901f70b`'s: the commits since add backlog records and plan text only). Written on Opus at
xhigh at the coordinator's decision: the design role runs on Fable, whose weekly limit is reached until 2026-12-12.
Revised the same day after the independent review ("approve after revisions", every claim reproduced), with the
fourth attempt the coordinator authorised.

**Status: root cause found; the fourth attempt, form `H`, passes every required gate and is the recommended fix.
Nothing is committed to `orchestrator/`: the measured diff is in [The measured tree](#appendix-the-measured-tree).**
`H` makes the compiler write what the backlog row's control writes by hand: each operand of a written `bind-proc`
that may hold an effect is bound first by `let*`, under a compiler name, and the reference reads that name
([The fix](#the-fix-h)). On the scope family it corrects all 509 programs that run an effect the wrong number of
times on `main`, and on the reviewer's family all 536; right → anything but a moved digest with an unchanged run,
crash → wrong, refused → wrong and refused → crash are 0 on every measured set, and no wrong value is left under the
counting stand-in. It also closes three rows of the backlog module (`bind-proc-effect-run-twice-through-procedure`,
`T9.1-bind-proc-if-condition`, `E26`) and §7.8's open row `T9.17`. One change needs the owner: the `:effects ()`
programs of §7.8's open row `T9.10` stop building, as §7.8 states they should ([Versioning](#versioning)). The third
attempt `P3` and its residual are kept as the record of why `H` was needed ([Earlier attempts](#earlier-attempts)).
It is the fix of the Defect Table row `bind-proc-effect-run-twice-through-procedure` of the
[backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md) and the precondition of the parked
`T9.1-bind-proc-if-condition` (branch `worktree-agent-a8a532e9652d85b02`, tip `5d8dbabb6`). Behaviour stays owned
by [specification §7.8](../design/workflow_lisp_frontend_specification.md#78-procedure-references) and by the backlog
plan's Defect Table and ledger; `main` behaves as they record. Every number comes from the runs in
[What was run](#what-was-run).

## Decision in brief

1. **Root cause: a `bind-proc` is typechecked with no effect.** `typecheck_dispatch._typecheck`, in its
   `BindProcExpr` branch, types each bound value and then returns `effect=EMPTY_EFFECT_SUMMARY`. §7.8 says: "A bound
   value is evaluated once, where the `bind-proc` is evaluated … It is an effect of the procedure or workflow that
   holds the `bind-proc`." So `bindin`, whose only effect is a bound value, is summarized as pure. Two paths then copy
   the bound value into each call: the inline expansion of reference calls, which copies a bound value whenever its
   summary says it runs no effect, and the `let-proc` capture, which passes a captured reference's defining form,
   whatever its summary ([Root cause](#root-cause)).
2. **The rule.** An effectful bound value is evaluated exactly once, at the binding.
3. **Scope on `main`.** Scope family (3,600 programs, each with its `let*`-first twin): 509 of the 1,056 that build
   run an effect the wrong number of times, 443 of them with a wrong value under a stand-in that answers differently
   on each run (107 where 7 is right); 355 crash. The reviewer's family (1,300 programs and twins): 536 of 992, 517
   with a wrong value. The review found neither the repository's workflows nor the owner's `ptycho-2026` workflows
   exposed; the owner's compile identically on the fix.
4. **The fix (`H`), two rewrites before typing, in `prompt_values.py`.** In a `let*`, every `bind-proc` written in
   the source binds each operand that may hold an effect (an effect form or a procedure call) under a compiler name
   just before the reference: the operand binding §7.8 already gives a called reference over a generic procedure,
   extended. As a procedure call's argument, such a `bind-proc` is first bound by a `let*` around the call, which then
   applies the first rewrite. A `match` subject holding either is lowered from its typed form. No summary code
   changes: the hoisted binding carries the effect into its holder's summary, and both copying paths then copy a
   name. The diff is 188 lines, two code files and the backlog module.
5. **Gates**, every one 0 on the scope family (constant and counting stand-ins), the reviewer's family (both), the
   10,000-program corpus sample, the backlog module (540 of 540 pass), the owner's 11 workflows (identical compile
   output) and the composition set with T9.1. Scope family, constant: wrong → right 509, crash → right 340, refused
   → right 1,382, digest moved with value and log unchanged 561. Reviewer's family: wrong → right 536, crash → right
   87, refused → right 98. Corpus sample: 7 changed, all to right. Composition set: refused → right 1,306.
6. **Versioning: rule 3**, in the owner-gated `0.5.0` batch: digests of building programs move and wrong runs are
   corrected. **For the owner:** `T9.10`'s `:effects ()` programs, which build on `main`, are refused
   (`procedure_effect_ceiling_exceeded`, as §7.8 states), the "stops compiling" kind; the change list's precedent is
   the `let-proc` provider-capture entry ("A program that built before and is refused now …"). `P3`'s other kind of
   it, 58 hidden-effect programs refused with E26's code, does not occur under `H`: they run right.
7. **Composition with T9.1**: on the reviewer's composition set the measured tree alone makes T9.1's 34 refused →
   wrong and 116 refused → crash right and builds 1,370 of the 1,500 programs (T9.1's code alone 1,005); T9.1's
   parked code applied on top changes no program. `T9.1-bind-proc-if-condition` is closed by `H`.

## The defect

Smallest spelling, a workflow body, with `sub` = `(defproc sub ((a Int) (b Int)) -> Int (- a b))` and
`bindin` = `(defproc bindin ((v Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (h v)))`, `E` a command
labelled `i` answering 9:

| Program | `main` | Right (and `H`) |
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

### The two paths that copy the bound value

1. **The inline expansion of reference calls.** `functions.normalize_resolved_inline_procedure_calls` expands each
   call of a reference over a pure base by copying the reference's bound values (`normalized_static_values`) into
   the call site, unless its nested `contains_selected_effect` finds an effect in them (then `kept()`: the call reads
   the capture its binding evaluated). For `(bindin 1)` it reads `bindin`'s empty summary, so `(h 1)` becomes
   `(sub (bindin 1) 1)` while the binding still evaluates `(bindin 1)` for its capture slot. A nested reference is
   the same path one level down: in `(bind-proc (proc-ref sub) :a (h 1))` with `h`'s bound value effectful, the
   expansion copies `(h 1)` into the outer reference's call, a second call site of the kept reference `h`, which
   the closed build cannot resolve (`go-cmd`: `KeyError` at `Builder._command_declaration_identity`; `P3`'s part F2).
2. **The `let-proc` capture.** `procedure_typecheck._capture_value_expr` (caller `_typecheck_let_proc_expr_impl`)
   gives a local's capture the captured name's defining form from `value_expr_env`: for a reference, its `bind-proc`
   form with the bound value in it; for a `let*` name, its bound expression. It does so whatever that form's summary
   says (only a compiler name of a pre-bound operand, `is_bound_operand`, is passed by name). The local's call alias
   (`%let-proc-call.w`, a `bind-proc` over the generated procedure whose operands are the captures) then hands the
   form to path 1 at each call. The reviewer's probe: a workflow local called twice over a reference whose bound
   value is `(L.bindin 1)` gives **913 with `i` seven times** under the counting stand-in, where 13 with one `i` is
   right (`x-local-bindin`; the one-module spelling `wf-in1` the same). With a visible effect `main` crashes there
   instead (`wf-local-cmd`: `ValueError` at `names._capture_index_mapping`).

Not the cause: `(sub (bindin 1) 1)` runs once because a plain call evaluates its argument once; `plainin` and
`sube` run once because their summaries see the effect, so the reference call is kept.

### The consumers of the dropped summary

Every consumer of a procedure's summary reads the holder as pure. Grep of the consumers (`transitive_effect_summary`,
`effect_summary`, and the helpers built on them):

| Consumer | What it decides | Harm on `main` |
| --- | --- | --- |
| `functions.normalize_resolved_inline_procedure_calls`, nested `contains_selected_effect` (its only caller is the same function's `rewrite`, `ProcedureCallExpr` branch, on `normalized_static_values`) | copy a reference's bound values into an expanded call, or keep the call (`kept()`) | path 1: **the double run** |
| `functions._lowered_on_its_own`, `kept_where_called` (callers: `kept_where_called` → `compiler._compile_stage3_graph`'s `lowered_on_its_own=` argument; `_refuse_argument_name_unknown_in_kept_callee`; `_refuse_unread_argument_name`) | copy a procedure's body into its caller | the holder is copied, so its bound value is copied with it |
| closed build, `Builder._command_declaration_identity` (`procedure_owners`) | which procedures own commands | a pure-classified holder is no owner: `KeyError` (246 crashes in the scope family) |
| `procedures.validate_procedure_effects` (from `_validate_procedure_effects_and_cycles`) | an `:effects` restriction | not counted: §7.8's open row T9.10; also a call of `bindin` under `:effects ()` builds |
| the E26/T9.17 refusal (`procedure_call_unknown`, "unknown procedure callee `f`", the parameter's name); `wcc/elaborate._effectful_callees` | a reference with an effectful bound value passed to a procedure with no effect | not refused: the hidden-effect spelling runs, wrongly (`(twice h 1)`: 314 with `i i i` under the counting stand-in) |
| pure contexts (`defun`, `list/map` bodies, conditions) | refuse an effect | caught on `main` by other checks: `defun` gives `pure_call_representation_unsupported`, `list/map` `list_map_body_effect_forbidden` |

`_capture_value_expr` (path 2) is not a consumer of the summary: it copies the form whatever the summary says.

## Scope on `main`

**Scope family** (`gen.py`, seed 20261212): 3,600 programs, each with a twin. A program binds, in a context, a
`bind-proc` of a top base over a call of `inD`, a chain of `D` procedures (1-3): `in1` binds a `bind-proc` of its
base over an effect (a command, a command under `+`, or a call of a procedure with an effect) and calls it, `inK`
one over a call of `in{K-1}`. Varied: depth; each level's base (pure, effectful, two bound slots, generic in its
unbound slot); level procedures generic; levels or levels and the top procedure in another module; context
(workflow, procedure called once or twice, a loop, a map body, the reference called in a loop body or a map body, a
pure `list/map`, an `if` around the use or inside its condition); use of the reference (not called, 1-3 calls,
passed to `apply1`, `twice`, `apey` (with an effect of its own) or the generic `gap`, called in a `let-proc` local,
under another `bind-proc`); several bound slots at each level and at the top. The **twin** binds every bound value
that is not a literal or a name with `let*` first, where the `bind-proc` is: each bound value evaluated once at the
binding, the meaning §7.8 gives the original, and the backlog row's control. A program's oracle is its twin's run on
`main` (value and log); 822 twins do not build on `main` (no oracle).

| On `main`, constant stand-in | Programs |
| --- | --- |
| build (each with an oracle) | 1,056 |
| … run an effect a wrong number of times | **509** |
| crash (`compiler_defect`) | 355, of them 246 `Builder._command_declaration_identity` |
| refused | 2,189 |

The 509 by dimension: depth 1/2/3: 185/165/159; generic level procedures 46; levels in another module 63, levels and
top procedure in another module 60; top base pure 318, two slots 96, generic 58, effectful 37; use: not called 14
(the levels' own calls), 1/2/3 calls 117/68/69, passed on 153 (`apply1` 36, `twice` 32, `apey` 26, `gap` 59), local
40, nested `bind-proc` 48; context: workflow 49, procedure 41, called twice 34, loop 50, reference called in a loop
body 111, map body 50, reference called in a map body 113, `list/map` 9, `if` around the use 46, inside its
condition 6.

Counting stand-in (each run of a label answers 100 more than the one before; the oracle is the twin's run under the
same stand-in): of the same 509, **443 give a wrong value**, the answer of a later run where the binding's is right.
The 66 others keep a right value because their result does not carry the answer: an `if` on a comparison (52), or a
top reference not called whose levels run twice (14).

**The reviewer's family** (`rv_gen.py`, 1,300 programs and their twins): a procedure ("holder") holds a `bind-proc`
over an effect (8 kinds: a command, a call of an effectful procedure, the effect under `+`, called twice, passed to
`apey`, two bound slots, a holder of a holder, a wrapper of one); a top `bind-proc` of one of three bases binds a call
of the holder (three spellings), used in nine ways in four contexts (workflow, procedure called once or twice,
another module). On `main`: 992 build; **536 run an effect a wrong number of times, 517 of them with a wrong value**
under the counting stand-in; 87 crash, 221 are refused.

**Exposure.** The 10,000-program corpus sample (`xmlc/all.jsonl`, 4,875 of them with a `bind-proc`) and the owner's
11 `ptycho-2026` workflows build and run identically on `main` and on the fix, apart from 7 corpus programs that go
from crash or refusal to right; none of the 509 or 536 shapes appears in either.

## The fix (`H`)

Two rewrites before typing and one lowering rule, all in `orchestrator/workflow_lisp/prompt_values.py`:

- **In a `let*`** (`prebind_called_references`, applied by `typecheck_dispatch._typecheck` to every `let*`): a
  `bind-proc` written in the source with an operand that may hold an effect has each such operand bound by the
  `let*` just before the reference, under a compiler name (`%bound;<name>;<slot>;<site>`), and the reference reads
  that name. The function already did this for every operand of a called reference over a generic procedure (§7.8:
  "the `let*` binds each operand that is not a literal …"); `H` extends it to effectful operands of every base. The
  result is the twin.
- **As a procedure call's argument** (`bind_effectful_reference_arguments`, called from the `ProcedureCallExpr`
  branch of `typecheck_dispatch._typecheck`): such a `bind-proc` is bound by a `let*` around the call under a
  compiler name (`%argument;<index>;<site>`), and the call passes the name; the `let*` then applies the first
  rewrite. Only when no other argument may hold an effect: the `let*` would evaluate the bound value before it.
- **A `match` subject** is lowered from its authored form unless typecheck rewrote it in a way only the typed form
  records (`lowers_only_typed`, called from `typecheck_proofs`); `_binds_an_effect_first` adds a `let*` or a call
  that either rewrite changes, as `_calls_a_generic_reference` already does for the generic operand binding.
  Without it the authored subject, still holding the operand, was lowered against the typed bindings: 45 programs of
  the composition set crashed at `wcc/elaborate._infer_expr_type`, 38 of them right on `main`.

**"May hold an effect"** (`_may_hold_effect`) is read from the form: an effect form of `conditionals._EFFECT_EXPRS`
(a command, a provider, a workflow or run-reference call, and any procedure call) or a `with-live-providers`,
`with-live-provider-peers` or `list/map-effect`, the forms `contains_selected_effect` counts. Not from the callee's
summary: a summary changes between rounds of the effect fixpoint, so a `let-proc` local typed in the first round
(callee not yet known effectful, operand not bound first) did not match the next round's, and the build crashed
(`generated local procedure has no matching base procedure`, `closed/frontend.local_definition_keys_for_module`;
the first build of `H`, see [Earlier attempts](#earlier-attempts)). The cost: an operand that calls a pure procedure
is bound first too; its run is unchanged and its digest moves.

**"Written in the source"** (`_written_with_effect`): a `let-proc` local's reference over its generated procedure
(base `%let-proc.…`, both the call alias and a local passed with `proc-ref`) is not rewritten. Its operands are the
local's captures, which path 2 fills with the captured names' defining forms; binding them first evaluated the
captured effect a second time (16 rows `let-proc-effect-capture-passed-*` of the backlog module failed, and the
twin of `proc-stepe` ran `st` three times).

**Why this is enough.** After the rewrite, a `bind-proc` it reaches has no effectful operand: each is a name bound
once by `let*`. Path 1 copies the name into each call, which reads the binding; path 2's capture of the compiler name
is passed by name (`_capture_value_expr`'s existing `is_bound_operand` rule); the holder's summary gets the effect
from the `let*` binding, so every consumer above sees it: the holder is lowered on its own, owns its command, is
counted against `:effects`, and is refused in pure contexts. No change to the `BindProcExpr` branch, to
`contains_selected_effect` or to `_capture_value_expr`.

**What it does not rewrite.** A `bind-proc` in another position: the body of a `let*`, a branch value (refused on
`main`, `type_mismatch`), or an argument beside another argument that may hold an effect. Its `BindProcExpr` still
types with no effect, as on `main`; no measured program has such a shape with an effectful operand, and the
summary's own fix (F1 of `P3`) stays available for one.

## Measurements

Trees: exports of `main` and of `main` plus the diff (`mktree.sh`). Each program is built in process
(`build_closed_program_bundle`) and run with `orchestrator run` against the backlog module's command stand-in;
`cmp.py` (scope family, corpus, composition set) and `rv_cmp.py` (reviewer's family) classify against the oracle
(value and log). The scope and reviewer's families were run in full on the first tree of `H` (without the argument
rewrite and the `match`-subject rule); the measured tree builds every one of their programs and twins to the same
outcome and digest ([The trees](#the-trees)), so those runs are its runs. Every other set was run on the measured
tree.

### Gate table

| Gate | Scope family, constant (7,200) | Scope family, counting (5,794) | Reviewer's family, constant and counting (2,600) | Corpus sample (10,000) | Composition set (1,500) |
| --- | --- | --- | --- | --- | --- |
| right on `main` → different, except a moved digest with an unchanged run | **0** | **0** | **0** | **0** | **0** |
| crash → wrong | **0** | **0** | **0** | **0** | **0** |
| refused → wrong | **0** | **0** | **0** | **0** | **0** |
| refused → crash | **0** | **0** | **0** | **0** | **0** |
| wrong value left under the counting stand-in | — | **0** | **0** | — | — |
| builds but fails at run | 0 | 0 | 0 | 0 | 0 |
| built → crash or refused | 0 | 0 | 0 | 0 | 0 |
| wrong → right | 509 | 509 (443 of them with a wrong value on `main`) | 536 (517) | 0 | 3 |
| crash → right | 340 | 340 | 87 | 6 | 14 |
| refused → right | 1,382 | 1,382 | 98 | 1 | 1,306 |
| refused → builds, no oracle (each agrees with its twin's run, or the inlined spelling's) | 119 programs, 93 twins | the same 212 | 123 programs, 123 twins | 0 | 0 |
| digest moved, value and log unchanged | 561 (450 programs, 111 twins) | 561 | 456 programs, 1,177 twins | 0 | 33 |
| refusal-code changes | 69 | — (the subset holds programs that build on either tree) | 0 | 0 | 0 |

- **Scope family.** Every one of `main`'s 509 wrong programs is right, its digest moved. `H` builds 2,897 of the
  3,600 programs (`main` 1,056) and crashes on none (`main` 355); the programs it still refuses give
  `procedure_call_unknown` 426, `proc_ref_signature_invalid` 124, `proc_ref_unknown` 68, `type_mismatch` 43,
  `list_map_body_effect_forbidden` 42. The 69 refusal-code changes: `proc_ref_unknown` → `procedure_call_unknown`
  64, the reverse 3, `procedure_lowering_unresolved` → `proc_ref_signature_invalid` 2. Of the 119 programs that
  build on `H` without an oracle (their twin does not run on `main`), 93 give their twin's value and label counts on
  `H`; the other 26 have a twin refused on `H` too (`proc_ref_literal_required` 17, `procedure_call_unknown` 9, the
  open rows `T9.1-local-*` and `let-proc-generic-capture` of the twin's spelling), and each gives the run of a third
  spelling run on `main`: the twin with its `let-proc` local replaced by the two calls it makes (`inl.py`, 26 of 26).
  The 561 moved digests with unchanged runs are programs that call a holder (now lowered on its own) or whose
  operand calls a pure procedure.
- **Reviewer's family.** Every one of the 536 is right, under both stand-ins; every program builds on `H` (`main`
  992 of 1,300). The 123 programs refused on `main` whose twin does not run there each agree with their twin's run on
  `H`, under both stand-ins. Every program calls a holder, so every digest moves: the 456 right on `main` keep their
  value and log.
- **Corpus sample** (10,000 programs of `xmlc/all.jsonl`, seed 20261211): 7 change, 6 from crash
  (`Builder._prepare_reference_capture`) and 1 from refusal (`proc_ref_binding_parameter_unsupported`) to the
  corpus's value and log; no other build outcome or digest moves.
- **Backlog module** on the measured tree: 540 collected, 540 passed, with the `KNOWN` entries of
  `bind-proc-effect-run-twice-through-procedure`, `T9.1-bind-proc-if-condition` and `E26` deleted and `E26`'s wanted
  outcome stated (value 2, log `e`: `(apply1 (bind-proc (proc-ref add2) :n E) 1)`); with any of the three entries
  kept, its row fails, as the module's rules require of a fix.
- **Owner's workflows**: the 11 `.orc` files of `ptycho-2026` (copied, never run), `compile_all.py` on the exports of
  `main` and of the measured tree with an `orchestrator` symlink: `cmp` identical (sha1 `01a10734…`), 11 of 11 exit 0.
- **T9.10 family** (`ceil.py`, 54 programs and their twins: a procedure with `:effects ()`, `((uses-command c))` or
  no restriction holding a `bind-proc` of `sub` over a command, a call of `stepe` or a call of `bindin`, called once,
  twice or not, from the workflow or through another procedure): the 18 `:effects ()` programs, which build on
  `main`, are refused `procedure_effect_ceiling_exceeded`, and so are the 6 `bindin` twins (a call of a
  pure-classified holder escapes the restriction on `main` even when bound first); the twins over a command or
  `stepe` are refused on `main` already. Of the other 36 programs, 8 are corrected (a `bindin` bound value called
  once or twice: log `i i` or `i i i` → `i`) and the rest keep their run. The same outcomes as `P3`, program for program.
- **Probes** (no oracle; `probes.jsonl`, the reviewer's 16 probes, `hp.py`, `hq.py`; outputs under `out/`): the
  defect's spellings run `i` once; of the 74 probes, 54 change, each to the run its source computes: `main`'s
  crashes of the local and nested shapes build (`proc-once-cmd` 8 with `i`, `go-cmd` 6 with `i`), the `apply1` and
  `twice` spellings refused on `main` with E26's code run (`same-ap-cmd` 8 with `i`), the `defun` probes change code
  (`pure_call_representation_unsupported` → `pure_function_has_effect`) and the two `:effects ()` probes are refused.
  The reviewer's probes: all right, `effects-none` refused (T9.10), `apply1-hidden` 107 with `i i` → 7 with `i`.
  Argument spellings (`hq.py`, counting stand-in): `(apply1 (bind-proc … :a E) 1)` refused on `main` → 8 with `i`;
  with `(bindin 1)`: `apply1` 7 with `i` on `main` and `H`; `twice` 114 with `i i` → 14 with `i`; `apey` 107 with
  `i y i` → 7 with `i y`. `T9.17` (`(twice h 1)`): refused → 16 with `i`; hidden 314 with `i i i` → 14 with `i`.
  `T9.1` (a `let*` with such a reference inside an `if` condition): refused → 1 with `i`. `T9.18`'s loop spellings
  keep their run with a visible effect and are corrected with a hidden one (207 with `i i i` → 107 with `i i`).

### The trees

`H` was built three times, each change found by a measured set:

1. **The first tree** (`H.diff`): the `let*` rewrite alone. Both families were run on it in full. Without the
   argument rewrite, a hidden-effect `bind-proc` written as an argument to a procedure with no effect, which `main`
   runs, is refused once its holder's summary sees the effect (E26's refusal): `(apply1 (bind-proc (proc-ref sub)
   :a (bindin 1)) 1)` goes from 7 with `i` (right) to `procedure_call_unknown` (`hq.py`).
2. **The second tree** (`HF.diff`): with the argument rewrite, which turns that spelling into `T9.17`'s. On the
   composition set its 45 `match`-subject programs crashed (above).
3. **The measured tree** (`HF2.diff`, the appendix): with the `match`-subject rule.

Neither family writes a `bind-proc` as an argument or a `let*` in a `match` subject: the measured tree builds all
7,200 scope programs and twins (build-only run) and all 2,600 of the reviewer's (constant run, values and logs
included) to the first tree's build outcome and digest, 0 differences. Its 74 probes, the reviewer's 16, `hp.py`'s
16, `hq.py`'s 64 and the T9.10 family give the second tree's outcomes, and the corpus sample the same 7 changes.

## Composition with T9.1

The reviewer's set `rv_bpif/out4/g6.jsonl` (1,500 programs with the reviewer's computed value and log), run in full
on four trees: `main`; `T`, T9.1's code alone (`d8901f70b..5d8dbabb6`) on `main`; the measured tree; and the
measured tree with T9.1's diff applied after it (the two touch disjoint files: `conditionals.py` and
`typecheck_proofs.py` against `prompt_values.py`, `typecheck_dispatch.py` and the backlog module).

| From → to | Changed | Columns |
| --- | --- | --- |
| `main` → `T` | 1,071 | refused → right 921, **refused → wrong 34**, **refused → crash 116** (the review's figures, reproduced) |
| `main` → measured tree | 1,356 | refused → right 1,306, crash → right 14, wrong → right 3, digest moved 36 (3 corrected, 33 unchanged); every failure gate 0 |
| `main` → measured tree, then T9.1 | 1,356 | the same, program for program |
| measured tree → measured tree, then T9.1 | 0 | — |
| `T` → measured tree, then T9.1 | 994 | wrong → right 37, crash → right 130, refused → right 235, digest moved 629 (37 corrected, 592 unchanged) |

T9.1's 34 refused → wrong and 116 refused → crash are right on the measured tree, with or without T9.1 (34 of 34, 116
of 116). The measured tree builds 1,370 of the 1,500; the other 130 are refused `proc_ref_literal_required` on every
tree measured (`main`, `T`, `P3T`, the measured tree, with T9.1), T9.1's own residual. On this set T9.1's code adds
nothing once `H` is under it: `H` binds the effectful operand first where it is written, the second remedy of
§7.8's row `T9.1-bind-proc-if-condition`, so the condition's `let*` no longer holds a `bind-proc` over an effect,
and the backlog row gives its wanted outcome on `H` alone.

## Versioning

**Rule 3** ([Targets and identity](../../specs/versioning.md#targets-and-identity)), in the release batch of the day
(`0.5.0`, owner-gated, with N, K, binding-identity Task 3, `pat2`, identity Task 1 and `L3r`), `v0.4.0` the last
release that resumes the moved programs. Digests of programs that build move (a program calling a holder over an
effect, or one whose `bind-proc` operand calls a procedure: 1,070 in the scope family, every program of the
reviewer's family, 0 in the corpus sample), and outcomes of programs that build change: wrong runs corrected (509
and 536). One compatibility-table row: "A bound value is evaluated once, at its binding: a procedure holding a
`bind-proc` over an effect has that effect, and the reference reads the value bound there".

**For the owner: programs that stop building.** One kind: `T9.10`, a procedure with an `:effects ()` restriction
(or one that does not cover the effect) holding a `bind-proc` over an effect, refused
`procedure_effect_ceiling_exceeded` where `main` builds it and runs the effect (24 programs of the T9.10 family; none
in the scope, reviewer's or corpus sets, which declare no restriction). §7.8 lists `T9.10` as an open defect whose
right outcome is that refusal, and the remedy column already gives it. Rule 2's text names a change that makes source
stop compiling a target change. The change list has the precedent of a refusal entered without a target: the entry
"A `let-proc` local that captures a `Provider` binder is refused at the local" records that "A program that built
before and is refused now holds such a local that is never called, or sits in a procedure no call reaches: it could
not be called without the refusal". `T9.10`'s programs are not of that kind: they build and run the effect their
restriction forbids. The owner chooses among: (a) the refusal in the `0.5.0` batch with a change-list entry naming
the stopped programs, on the reading that §7.8 already states the outcome; (b) a target change (rule 2); (c) `A-keep`
([Earlier attempts](#earlier-attempts)): bound values not counted against `:effects`, so `T9.10` keeps building
(two summaries; it leaves §7.8's row open). The review's second kind of this question, `P3`'s 58 programs that
pass a hidden-effect reference on and were refused with E26's code (`procedure_call_unknown`), does not arise under
`H`: those programs run right, and `E26`'s and `T9.17`'s own visible spellings go from refused to right
(rule 2 allows refused → right).

## Earlier attempts

The first three attempts changed the summaries and their consumers; the fourth (`H`) removes the effectful operand
before either is read. Each figure is from the scope family, constant stand-in, unless named.

| Form | What it is | Result | Why not |
| --- | --- | --- | --- |
| `A` (attempt 1) | F1: the `BindProcExpr` branch merges its base's and bound values' summaries | first family (3,600 + twins, 1,468 of them refused by a generator error in its generic base): wrong → right 313, crash → right 138, refused → right 300, **refused → crash 49**, wrong → crash or refused 93 | the nested-reference crash (`go-in1`: wrong → crash) and the local class |
| `A2` (attempt 2) | F1 + F2 (`contains_selected_effect` counts a call of a reference whose bound value holds an effect) | the first 705 programs and their twins: wrong → right 98, crash → right 51, refused → right 107, **refused → crash 8**, wrong → crash or refused 15 | the local class |
| `P3` (attempt 3) | F1 + F2 + F3 (a local's capture of such a reference passes the name, `_holds_bound_effect`) | wrong → right 451, crash → right 279, refused → right 587, **refused → crash 42**, wrong → refused 58, digest moved 552 (101 unchanged runs); corpus 0 changed; backlog 540 of 540; owner identical | 42 refused → crash: a `let-proc` local (38) or the generic `gap` (4) reached with a reference whose bound value holds an effect, in a procedure with an effect or an `if` condition (`CommandScopeContext.bind` 32, `Builder._prepare_reference_capture` 10); 33 of them crash on `main` too once their effects are written where `main`'s summary sees them |
| `P3+A` (not built) | `P3` and an allowlist: a `let-proc` local, or a generic procedure's `ProcRef` parameter, may take a reference whose bound value holds an effect only when the base is generic, or when the local is in a workflow body over a base with no effect; anything else refused with a code of its own and §7.8's remedy (bind the effect's result with `let*` first) | — (in the review's analysis it covers the 42 and refuses nothing right on `main`) | `H` passes every gate without a second effect test or a new refusal; `P3+A` keeps `P3`'s 58 wrong → refused. The review's findings on `P3`'s code would apply to it: `_holds_bound_effect` misses `WithLiveProvidersExpr` and `ListMapEffectExpr`, which `contains_selected_effect` counts; the defensive `getattr(_binding, "bound_args", ())` goes |
| `B` (narrow) | `contains_selected_effect` also asks whether the callee's body holds a `bind-proc` over an effect; summaries unchanged | wrong → right 181, **wrong → crash or refused 328** | turns 201 building programs into `compiler_defect`: the kept call reaches a holder the closed build still treats as pure |
| `H`, summary test | the `let*` rewrite with "may hold an effect" read from the callee's summary (`procedure_effects_by_name`) and the call alias excluded by name | `proc-stepe`, `proc-in1` and their kind: refused or crash → crash (`generated local procedure has no matching base procedure`) | the summary changes between fixpoint rounds (see [The fix](#the-fix-h)); its runs were stopped |
| `H`, first tree | the `let*` rewrite alone | both families as the measured tree; argument probes right → refused (see [The trees](#the-trees)) | E26's refusal reaches a hidden-effect argument that `main` runs right |
| `H`, second tree | with the argument rewrite | composition set: 45 `match`-subject programs crash at `wcc/elaborate._infer_expr_type` (38 right, 3 wrong and 4 crashing elsewhere on `main`) | the authored subject was lowered (see [The fix](#the-fix-h)) |
| `A-keep` (not built) | F1 without counting bound values against `:effects` (a second summary field) | — | only needed if the owner keeps `T9.10` building (option c) |

`P3`'s diff is kept in the scratch directory (`bind-proc-effect-run-once.diff`, sha1
`56085ad324a1c1659ef7e685b1bd62eac9762104`).

## Task plan

0. **Owner ruling** on `T9.10` ([Versioning](#versioning)): options (a), (b) or (c). Under (c) the plan gains
   `A-keep`'s second summary field and its own measurement.
1. **Code**: the measured diff ([appendix](#appendix-the-measured-tree)), one commit; the backlog module as in it
   (three `KNOWN` entries deleted, `E26`'s wanted outcome stated); new rows with `main`'s signatures and `H`'s
   outcomes as wanted ([Known rows](#known-rows-for-what-remains)); `MAIN_DIGESTS` pins for the twin spellings.
   Gate: the backlog module, a sampled suite run, and this document's families rerun on the commit.
2. **Records**: §7.8's open rows: `T9.17` and `T9.1-bind-proc-if-condition` removed, `E26` narrowed to an argument
   beside another argument that may hold an effect, `T9.10` per the ruling; the Defect Table row closed; a
   change-list entry and the compatibility-table row in `specs/versioning.md`; the backlog ledger row.
3. **T9.1 revisited** (branch `worktree-agent-a8a532e9652d85b02`): its backlog row is closed by `H`, and on the
   composition set its code changes nothing on top of `H` ([Composition](#composition-with-t91)). Its own gate round
   reruns on Task 1's commit to find whether it covers anything `H` does not; if nothing, the branch is retired with
   a ledger note.

## What this makes harder

- Every operand of a written `bind-proc` that holds an effect form or any procedure call is evaluated at the binding
  under a compiler name: a pure call there moves the program's digest (run unchanged).
- A procedure that holds a `bind-proc` over an effect is effectful: it is lowered on its own instead of being copied
  into its callers (every program calling one moves its digest), and it cannot be called where an effect is refused
  (`defun` bodies, `:effects ()`).
- "May hold an effect" is a syntactic list (`_EFFECT_EXPRS` and three forms); a new effect form must be added there,
  as it must to `contains_selected_effect`.
- The `BindProcExpr` branch still types a `bind-proc` with no effect: a position `H` does not rewrite keeps `main`'s
  behaviour, and a later change that puts an effectful `bind-proc` there must add F1.
- Typed bodies hold two compiler-name families more often (`%bound;…` for every effectful operand, `%argument;…`),
  which a diagnostic may print.

## Known rows for what remains

Signatures on `main` (measured on `f8c5e382c`, whose compiler is `main`'s), outcomes on the measured tree; to be
entered by Task 1 as rows with the measured tree's outcome as wanted:

| Row | Program (module `m`, `sub` and `bindin` as above, `apply1` as in the backlog module, `E` the command `i` answering 9) | `main` | `H` (wanted) |
| --- | --- | --- | --- |
| `bind-proc-nested-reference-effect` | `(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (let* ((g (bind-proc (proc-ref sub) :a (h 1)))) (g 2))))`, `(go 1)` | crash `KeyError`, `closed/build.py:Builder._command_declaration_identity` | 6, log `i` |
| `local-captured-reference-effect-workflow` | `(let* ((h (bind-proc (proc-ref sub) :a E))) (let-proc ((w ((y Int)) -> Int (h y))) (w 1)))` | crash `ValueError`, `closed/names.py:_capture_index_mapping` | 8, log `i` |
| `local-captured-reference-effect-workflow-hidden` | the same with `(bindin 1)` for `E` | 7, log `i i i i` | 7, log `i` |
| `local-captured-reference-effect-procedure` | `(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a E))) (let-proc ((w ((y Int)) -> Int (h y))) (w 1))))`, `(go 1)` | crash `ValueError`, `closed/command_templates.py:CommandScopeContext.bind` | 8, log `i` |
| `bind-proc-effect-passed-hidden` | `(let* ((h (bind-proc (proc-ref sub) :a (bindin 1)))) (apply1 h 1))` | 7, log `i i` | 7, log `i` |
| `bind-proc-effect-argument-hidden` | `(twice (bind-proc (proc-ref sub) :a (bindin 1)) 1)` (`twice` as in `hq.py`), counting stand-in | 114, log `i i` | 14, log `i` |
| `T9.10-hidden-call` | `(defproc q ((n Int)) -> Int :effects () (bindin n))`, `(q 1)` | 8, log `i` | `procedure_effect_ceiling_exceeded` (per the ruling) |

Each signature is read from a run on `main` (`out/probes-main.jsonl`, `out/red4-main.jsonl`, `out/hq-main.jsonl`).

## What was run

Scratch directory
`/tmp/claude-1000/-home-ollie-Documents-agent-orchestration/696d9b90-d6e8-4f1f-a778-ff454e4fead0/scratchpad/bpe/`
(mode 700): `gen.py` (the scope family; `out/s2.jsonl`, seed 20261212; the first family `out/scope.jsonl`, seed
20261210), `oracle.py` (twin oracles and `main`'s wrong counts), `urun.py` (build and run; `--counting` for the
stand-in answering 100 more per run of a label; `--build-only`), `cmp.py` and `changed.py` (the reviewer's
classifier, unchanged), `noor.py`, `noor2.py`, `inl.py` and `inlcmp.py` (changed programs without an oracle against
their twin and against the inlined-local spelling), `cnt.sh` and `keep.py` (the counting table), `ceil.py` (T9.10
family), `hand.py`, `hand2.py`, `red1.py`-`red4.py`, `hp.py`, `hq.py` (probes), `mktree.sh`, `stage.sh`,
`full.sh`, `backlog.sh`, `owner.sh`; the reviewer's `rv_gen.py`, `rv_run.py`, `rv_cmp.py` and `fam.jsonl` in
`../rv_bpe/`, with `fnoor.py` and `fdig.py` (its programs without an oracle, its digest moves), `same.py` (build
outcome and digest of two runs compared). Diffs: `HF2.diff` (the measured tree, the appendix), `HF.diff` (the second
tree), `H.diff` (the first tree), `bind-proc-effect-run-once.diff` = `P3.diff`, `A.diff`, `A2.diff`, `B.diff`,
`T91.diff` (the T9.1 branch's code, `d8901f70b..5d8dbabb6`), `HF2T.diff` (the measured tree, then T9.1). Outputs
under `out/`: the families on the first tree (`s2-H-const.jsonl`, `s2-H-count.jsonl`, `cmp-s2-H-const.out`,
`cmp-s2count-HF.out`, `famv2-H-const.jsonl`, `famv2-H-count.jsonl`) and their builds on the measured tree
(`s2-HF2-build.jsonl`, `famv2-HF2-const.jsonl`); `cmp-xs-HF2.out`, `backlog-HF2.txt`, `probes-HF2.jsonl`,
`hq-HF2.jsonl`, `hp-HF2.jsonl`, `rvp-HF2.jsonl`, `ceil-HF2.jsonl`, `g6-HF2.jsonl`, `g6-HF2T.jsonl`; `ow/` (the
owner's compile outputs, deleted with the trees). Zero provider calls; command stand-ins only.

## Appendix: The measured tree

`HF2.diff` in the scratch directory, sha1 `c51c16dfcfc5be57388a479fe1b760c6e4895965`, 188 lines, applied with
`patch -p1` to the export of `main` `4c162f169`. Every set but the two families' runs was measured on a tree built
from this file (those runs are the first tree's, whose builds this tree equals); the tree was rebuilt from it before
this report and equals the measured tree file for file, and the block below, cut from this document, has the same
sha1 and builds the same tree. It is reproduced whole, so that it applies from this document alone.

```diff
diff --git a/orchestrator/workflow_lisp/prompt_values.py b/orchestrator/workflow_lisp/prompt_values.py
index b56a03652..f35704380 100644
--- a/orchestrator/workflow_lisp/prompt_values.py
+++ b/orchestrator/workflow_lisp/prompt_values.py
@@ -474,8 +474,9 @@ def refuse_prompt_question(question: object, value_env: Mapping[str, TypeRef]) -
 
 def lowers_only_typed(subject: Any, context: Any) -> bool:
     """`subject` holds a call of a procedure with compile-time parameters, a provider call whose provider or
-    `:prompt` names one, or a call through a reference over a generic procedure (`_calls_a_generic_reference`):
-    each lowers only as typecheck rewrote it (the specialization's call, the argument)."""
+    `:prompt` names one, a call through a reference over a generic procedure (`_calls_a_generic_reference`), or a
+    `let*` or call whose bound effect typecheck binds first (`_binds_an_effect_first`): each lowers only as
+    typecheck rewrote it (the specialization's call, the argument, the compiler binding)."""
 
     from .expression_traversal import walk_expr
     from .expressions import NameExpr, ProcedureCallExpr, ProviderResultExpr
@@ -489,7 +490,7 @@ def lowers_only_typed(subject: Any, context: Any) -> bool:
     return any((isinstance(node, ProcedureCallExpr) and node.callee_name in signatures
                 and has_compile_time_params(signatures[node.callee_name]))
                or (isinstance(node, ProviderResultExpr) and (names_parameter(node.provider) or names_parameter(node.prompt)))
-               or _calls_a_generic_reference(node, context)
+               or _calls_a_generic_reference(node, context) or _binds_an_effect_first(node)
                for node in walk_expr(subject))
 
 
@@ -548,9 +549,11 @@ def _operand_kept(operand: object, context: Any) -> bool:
 
 def prebind_called_references(expr: Any, context: Any) -> Any:
     """`expr`, a `let*`, with each operand of a called reference over a generic procedure that is not kept as
-    written (`_operand_kept`) bound once, under a compiler name, just before the reference, which then reads that
-    name: the operand is evaluated once, at the binding and in its scope, and a name rebound before a call does
-    not change what the call reads. Applying it again changes nothing (a serial map's body is typed twice)."""
+    written (`_operand_kept`), and each operand that may hold an effect of any other `bind-proc` written in the
+    source (`_written_with_effect`), bound once, under a compiler name, just before the reference, which then
+    reads that name: the operand is evaluated once, at the binding and in its scope (section 7.8), and a name
+    rebound before a call does not change what the call reads. Applying it again changes nothing (a serial map's
+    body is typed twice)."""
 
     from dataclasses import replace
 
@@ -558,7 +561,9 @@ def prebind_called_references(expr: Any, context: Any) -> Any:
     inserted: set[int] = set()
     for index, (name, value) in enumerate(expr.bindings):
         if _generic_reference(value, context.procedure_catalog) and _called_later(expr, index, name):
-            value = _prebind_operands(name, value, context, bindings, inserted)
+            value = _prebind_operands(name, value, bindings, inserted, lambda operand: _operand_kept(operand, context))
+        elif _written_with_effect(value):
+            value = _prebind_operands(name, value, bindings, inserted, lambda operand: not _may_hold_effect(operand))
         bindings.append((name, value))
     if not inserted:
         return expr
@@ -572,6 +577,31 @@ def prebind_called_references(expr: Any, context: Any) -> Any:
                    binding_capture_sources=spread(expr.binding_capture_sources))
 
 
+def bind_effectful_reference_arguments(expr: Any) -> Any:
+    """`expr`, a procedure call, as a `let*` that first binds, under a compiler name, each argument that is a
+    `bind-proc` with an operand that may hold an effect, around the call, which passes that name: the `let*` then
+    binds the operand once (`prebind_called_references`). None when no argument is one, or when another argument
+    may hold an effect, which the `let*` would evaluate after the bound value instead of before."""
+
+    from dataclasses import replace
+
+    from .expressions import LetStarExpr, NameExpr
+
+    if not any(_written_with_effect(arg) for arg in expr.args) or any(
+            _may_hold_effect(arg) for arg in expr.args if not _written_with_effect(arg)):
+        return None
+    bindings, args = [], []
+    for index, arg in enumerate(expr.args):
+        if _written_with_effect(arg):
+            name = f"%argument{HIDDEN_SEPARATOR}{index}{HIDDEN_SEPARATOR}{_binding_site(arg)}"
+            bindings.append((name, arg))
+            arg = NameExpr(name=name, span=arg.span, form_path=arg.form_path,
+                           expansion_stack=getattr(arg, "expansion_stack", ()))
+        args.append(arg)
+    return LetStarExpr(bindings=tuple(bindings), body=replace(expr, args=tuple(args)), span=expr.span,
+                       form_path=expr.form_path, expansion_stack=getattr(expr, "expansion_stack", ()))
+
+
 def _binding_site(value: Any) -> str:
     """Where the `bind-proc` is written: its position, then the call position of each macro expansion it came from,
     innermost first. Two roles bound under one name (an inner `let*` that binds it again, two expansions of one
@@ -583,7 +613,40 @@ def _binding_site(value: Any) -> str:
     return "@".join(f"{site.start.line}.{site.start.column}" for site in sites if site is not None)
 
 
-def _prebind_operands(name: str, value: Any, context: Any, bindings: list, inserted: set[int]) -> Any:
+def _binds_an_effect_first(node: object) -> bool:
+    """`node` is a `let*` or a call that `prebind_called_references` or `bind_effectful_reference_arguments`
+    rewrites to bind a bound effect first."""
+
+    from .expressions import LetStarExpr, ProcedureCallExpr
+
+    return (isinstance(node, LetStarExpr) and any(_written_with_effect(value) for _name, value in node.bindings)) or (
+        isinstance(node, ProcedureCallExpr) and bind_effectful_reference_arguments(node) is not None)
+
+
+def _written_with_effect(value: object) -> bool:
+    """`value` is a `bind-proc` written in the source with an operand that may hold an effect. A `let-proc` local's
+    reference over its generated procedure (`%let-proc.…`) is not one: its operands are the local's captures."""
+
+    from .expressions import BindProcExpr
+
+    return (isinstance(value, BindProcExpr) and not getattr(value.base_expr, "target_name", "").startswith("%")
+            and any(_may_hold_effect(binding.value_expr) for binding in value.bindings))
+
+
+def _may_hold_effect(operand: object) -> bool:
+    """`operand` holds an effect form or a procedure call. Read from the form alone: a callee's effect summary
+    changes between rounds of the effect fixpoint, and a `let-proc` local typed in one round would not match the
+    next round's."""
+
+    from .conditionals import _EFFECT_EXPRS
+    from .expression_traversal import walk_expr
+    from .expressions import ListMapEffectExpr, WithLiveProviderPeersExpr, WithLiveProvidersExpr
+
+    return any(isinstance(node, _EFFECT_EXPRS + (WithLiveProvidersExpr, WithLiveProviderPeersExpr, ListMapEffectExpr))
+               for node in walk_expr(operand))
+
+
+def _prebind_operands(name: str, value: Any, bindings: list, inserted: set[int], kept_as_written: Any) -> Any:
     from dataclasses import replace
 
     from .expressions import NameExpr
@@ -591,7 +654,7 @@ def _prebind_operands(name: str, value: Any, context: Any, bindings: list, inser
     operands = []
     for operand in value.bindings:
         kept = operand.value_expr
-        if not _operand_kept(kept, context):
+        if not kept_as_written(kept):
             hidden = f"{_BOUND_OPERAND}{name}{HIDDEN_SEPARATOR}{operand.name}{HIDDEN_SEPARATOR}{_binding_site(value)}"
             inserted.add(len(bindings))
             bindings.append((hidden, kept))
diff --git a/orchestrator/workflow_lisp/typecheck_dispatch.py b/orchestrator/workflow_lisp/typecheck_dispatch.py
index e356403fa..4ee3a9661 100644
--- a/orchestrator/workflow_lisp/typecheck_dispatch.py
+++ b/orchestrator/workflow_lisp/typecheck_dispatch.py
@@ -67,6 +67,7 @@ from .procedure_refs import (
 )
 from .phase import PhaseScope, build_phase_scope
 from .prompt_values import (
+    bind_effectful_reference_arguments,
     mark_provider_name,
     prebind_called_references,
     refuse_prompt_application,
@@ -1106,6 +1107,8 @@ def _typecheck(
             recurse=recurse,
             typed_factory=_typed,
         )
+    if isinstance(expr, ProcedureCallExpr) and (bound := bind_effectful_reference_arguments(expr)) is not None:
+        return recurse(bound)
     if isinstance(expr, ProcedureCallExpr):
         from .procedure_typecheck import ProcedureTypecheckContext, typecheck_procedure_call_expr
 
diff --git a/tests/test_workflow_lisp_defect_backlog.py b/tests/test_workflow_lisp_defect_backlog.py
index 3b7da31e6..65b3335d6 100644
--- a/tests/test_workflow_lisp_defect_backlog.py
+++ b/tests/test_workflow_lisp_defect_backlog.py
@@ -270,11 +270,9 @@ KNOWN: dict[str, tuple] = {
     "E6": refused("name_unknown"),
     "E7-local": refused("proc_ref_unknown"),
     "let-proc-generic-capture": refused("procedure_call_unknown"),
-    "T9.1-bind-proc-if-condition": refused("proc_ref_literal_required"),
     "T9.1-local-parameter-capture-if-literal": refused("proc_ref_literal_required"),
     "T9.1-local-parameter-capture-if-input": refused("proc_ref_literal_required"),
     "bind-proc-rebound-field": value(4004),
-    "bind-proc-effect-run-twice-through-procedure": value(7, "i", "i"),
     "T9.5-passed-kept-callee": refused("procedure_lowering_unresolved"),
     "T9.5-local-capture-passed": refused("procedure_lowering_unresolved"),
     "T9.5-passed-kept-callee-workflow-ref": refused("procedure_lowering_unresolved"),
@@ -351,7 +349,6 @@ KNOWN: dict[str, tuple] = {
     "E13": ("digests", 1),
     "E23-local": refused("name_unknown"),
     "E24": refused("path_join_under_type_invalid"),
-    "E26": refused("procedure_call_unknown"),
     "E27": ("ran", 2, 0, 0, "resume_preflight_failed"),
 }
 
@@ -2066,7 +2063,7 @@ ROWS: dict[str, Row] = {
     "E24-qualified": e24("Box mk", replace_exact(E24_LIB, "(path/join-under P", "(path/join-under m/lib/P")),
     "E25": row(BUILDS, "() -> Int (if (= (list/length (list/map-effect "
                f'((r (list "a"))) :max 1 :parallel 1 :workspace r {E("p", 1, "Int")})) 1) 1 0)'),
-    "E26": row(None, f"() -> Int (apply1 (bind-proc (proc-ref add2) :n {E('e', 1, 'Int')}) 1)", AP,
+    "E26": row(value(2, "e"), f"() -> Int (apply1 (bind-proc (proc-ref add2) :n {E('e', 1, 'Int')}) 1)", AP,
                "(defproc add2 ((n Int) (x Int)) -> Int (+ n x))"),
     # Finding T9.1 (the hoister treated a value read from its binder as code, and wrapped a `bind-proc` binding
     # in its hoisted effects). A `bind-proc` evaluates its bound value once where it is written (section 7.8): in
```
