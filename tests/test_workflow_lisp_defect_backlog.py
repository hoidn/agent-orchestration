"""The compiler and runtime defect backlog: every reproduction, and the list of known defects.

Source: `docs/plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md` (its Defect Table and
Reproductions). A row is one program with the outcome wanted for it. A row that does not give that
outcome today is in `KNOWN` with today's signature, read from a run:

    ("crash", class, "file.py:qualified.name")
                                              `compiler_defect`: the class of its cause and the innermost
                                              function under `orchestrator/` in the cause's traceback that
                                              is not a raising helper (`crash_signature`)
    ("traceback", class, "file.py:qualified.name")
                                              the exception left the build uncaught (exit 1 on the command line)
    ("refused", code, ...)                    the diagnostic codes
    ("builds",)                               the public build wrote a closed program
    ("value", value, command labels...)       the result of the public `run` and its command log
    ("digests", n)                            n distinct program digests among the row's two spellings
    ("ran", exit code, launches, leaks, code...)
                                              a provider row: requests the stand-in received, how many of
                                              them carried the text of a file outside the workspace, and
                                              the diagnostic codes a failed run prints
    ("models", model...)                      a provider row that states it: the `--model` of each request, in
                                              order, of a run that exited 0

Rules, each enforced here:
- a known row must still give exactly its signature. A fix makes its row fail. The fixer then (1)
  deletes the row's entry from `KNOWN`, and only that; (2) states the wanted outcome where the row
  has none, never as the signature it was known by; (3) removes the row's `AMENDED` entry if it has
  one. `KNOWN_AT_T0` and `WANTED_AT_T0` are not touched;
- `KNOWN` only shrinks: its ids are in `KNOWN_AT_T0`, which also freezes each signature. A known row's
  signature differs from the frozen one only through `AMENDED` (the new signature and a reason naming
  the date of the plan's ledger row). An amendment is for the same defect under a moved key: another
  function of a crash or traceback of the same class, a traceback that became a coded crash, another
  code of a refusal. A row that moved to a different wrong outcome is not amended;
- no row is deleted: every id is in `WANTED_AT_T0`. Deleting one is an `AMENDED` entry too. A new
  defect is added to `KNOWN`, `KNOWN_AT_T0` and `WANTED_AT_T0`, with a ledger row;
- a wanted outcome changes only by a decision recorded in the plan's ledger: it may be made stricter
  freely (an outcome stated where there was none, a value where there was `builds`); any other change
  needs an `AMENDED_WANTED` entry with a dated reason, for known rows, controls and pins;
- a known row that builds, commits or gives a value where a refusal is wanted, and every row of
  `PAIRED`, names a control row, not in `KNOWN`, that exercises the guard it gets past (`CONTROLS`);
  every key of `PAIRED` and `CONTROLS` is a row.

A row whose wanted outcome is `None` is owned by another decision (the one-target cut, or a fix that
chooses a code): only today's outcome is recorded.

No program, listed only (plan row id):

    | Row  | Why there is no row here                                                          |
    | ---- | --------------------------------------------------------------------------------- |
    | A1   | missing prompt `input_file`: branch `fix/missing-prompt-file` carries its tests   |
    | E16  | bare `[Errno 2]` for a missing prompt file: the same branch                       |
    | E3   | the `variant_ref_unproved` message: a message is not asserted                     |
    | E14  | `TimestampNs` documented as a type: closed by the documentation, no program       |
    | E17  | dead prompt identity code: a `grep`, not a program                                |
    | E21  | a pure operand renames the effects beside it: not re-run, no program              |
    | E22  | local names are part of the program digest: a property the cut decides            |

Rows D21, D21-continue, D22 and E27 are the roadmap's tenth batch; the plan's Defect Table does not hold them yet. Rows
B7-*, D23, D24 and D25 (the eleventh batch, found by the call-site fix) and D25-plain to D29 (found by the
bound-value review) are in the Defect Table.
Rows D5-binder-hidden, D5-binder-hidden-match, D5-if-whole and D5-if-whole-return, found by the review of
TD2, D5-if-match and D20-map-argument, found by its re-review, D4-subject-match and D4-subject-loop, found by the
differential corpus of TD1, and D4-subject-argument and D20-let-proc-subject, found by its second re-review, are
not in it either. Row D14 has the program of finding T8.1 of the corpus rule ledger (a list in a `match` subject),
which the Defect Table does not have; rows E7-local (a `let-proc` local written in a serial map body) and
match-arm-binder (a `match` arm whose value is its binder) were found by Task 0b of the staged-authoring plan, and
let-proc-generic-capture (a local capturing a generic call's result) and let-proc-effect-capture (a local
capturing the result of a procedure with an effect and calling one) and D20-subject-tag (a `match` subject that is
an `if` on a variant test) by its review, and D20-let-proc-branch (an `if` on an `and` or `or` with a `let-proc`
branch, in a subject that lowers typed) by its re-review. Row request-input-subject (a `request-input` with a
prompt question as a `match` subject) was found by the review of that plan's Task P1.
Rows let-proc-provider-capture (a `let-proc` local calling a reference with a provider extern bound) and
let-proc-role-capture (the same through a reference over a generic procedure, the role idiom) were found by
that plan's Task P3. Row role-provider-parameter-shadowed (a role bound from a `Provider` parameter whose name an
inner `let*` binds again before the call) was found by the review of that plan's documents task, and row
let-proc-provider-parameter-capture (a local that captures a `Provider` parameter and binds a role from it) by the
fix of these three rows, and row let-proc-alias-capture-rebound (a local with an effect capturing an alias whose
source is bound again before the call) by its revision, and row let-proc-provider-parameter-capture-forwarded (the
provider forwarded through one more procedure) by the re-check of that revision. Their fix (2026-12-01) added the
rows let-proc-alias-capture-rebound-* and let-proc-provider-parameter-capture-* (neighbours, fixed with them but for
the open let-proc-alias-capture-rebound-pure-parameter) and found row let-proc-effect-capture-passed; its review
added the let-proc-provider-parameter-capture-chain-* and -passed-forwarded rows and the open rows
let-proc-provider-parameter-capture-second-capture, -map-body, -map-body-forwarded, -extern-let and -extern-rebound.
The fix of row let-proc-effect-capture-passed (2026-12-01) added its neighbours let-proc-effect-capture-passed-*,
let-proc-effect-local-called-twice and the four rows of a captured provider or role result passed to a mapping
procedure, fixed with it, and its differential found the open rows let-proc-effect-capture-if-called(-twice) and
let-proc-role-result-capture-passed-loop-in-procedure; it fixed D7 and D7-hoisted too. Its review found the
loop rows it fixed as well: loop-body-effect-outside-loop* (a loop as an operand or a map body ran its body's
command outside the loop) and loop-head-order-operand(-fn) (a loop in an operand ran `:max` before `:state`).
The section 7.8 rows' fix (2026-12-01) refuses a local capturing a `Provider` binder where its captures are typed,
which fixed -second-capture, -map-body, -map-body-forwarded, -extern-let and -extern-rebound; it added
let-proc-provider-parameter-capture-passed and -uncalled, and its differential found the open row
let-proc-string-capture-in-provider-procedure; its review, the open row let-proc-extern-role-uncalled. Row
let-proc-effect-capture-procedure-called (a local's capture bound to a procedure's result) was owed by the review of
the if-called fix, which had fixed it. Rows bind-proc-rebound-name-passed and bind-proc-rebound-name-passed-models (a
name bound again between two `bind-proc`s of one procedure, both passed on) and the row
let-proc-local-result-as-role-model were found by the review of the specialization-key fix (2026-12-01); its fix
(Part D of the let-proc capture design, 2026-12-01) added the role-model-* rows; its review found the open row
role-model-procref-call (a call inside a role's model argument), entered by the design's records task; its fix
(2026-12-10: an effect's operand whose value elaboration leaves bindings before it, such as an inlined pure
procedure's `let*`, is bound before the call) added the rows of its spellings and of the siblings that crashed the same
way: role-timeout-*, procedure-*-defproc-call, workflow-call-binding-*, command-argv-* and effect-procedure-*;
its review added the `and`/`or`/`if` condition rows and effect-procedure-record-argument-procref-rename (a `let*`
that only renames a reference leaves no binding: the program keeps its digest).
Row bind-proc-effect-run-twice-through-procedure (an effect run once more per call: a `bind-proc` of a pure procedure
over a call of a procedure that binds a `bind-proc` over an effect), its control and its pins -plain and -effect-base
were found by the fourth review of the T9.1-bind-proc-if-condition fix (2026-12-10), which they park.
Row T9.1-bind-proc-match-subject-pure-twice (a `bind-proc` over a computed pure value in a procedure's `match`
subject) and its control were entered when its fix was parked (2026-12-10); the rows match-subject-let-bound-match
and let-proc-local-calls-bind-proc-over-computed (`main`'s own crashes that fix uncovered) and their controls with it.
Rows T9.1-* (finding T9.1 of the corpus rule ledger: a local capturing an effect's result in a condition or a map
body, a `bind-proc` over an effect in an operand or a map body) were entered by the fix of the condition hoister
(2026-12-01), Part C of the let-proc capture binders design; rows T9.5-*, E8-computed-literal (finding T9.5: a
`bind-proc` over a computed value in an expanded pure procedure) and bind-proc-rebound-field (finding 5 of that
design's review) by its Part B, the frozen specialization key; its differential found rows T9.5-passed-kept-callee,
T9.5-local-capture-passed and their workflow spellings computed-capture-kept-callee and computed-capture-local-passed;
its review, T9.5-passed-kept-callee-workflow-ref, T9.5-parameter-field-passed, T9.5-argument-computed-let-name and the
open rows bound-argument-consumer-parameter-* (an argument-position `bind-proc` read through the consumer's parameter)
and bind-proc-macro-computed-names (two macro expansions sharing one key). Its Part A, the map of renamed parameter
binders, fixed E8, E23-input and let-proc-alias-capture-rebound-pure-parameter and entered the rows of its outline's
Task 4 (the -pure-parameter-*, E8-*, procref-parameter-*, local-* and same-name-module-* rows, w03, z02, apply1-self*,
and the open rows E8-computed-parameter, same-name-module-kept-callee-reads-own-parameter, E8-same-name-module-effect*,
effect-literal-*, procref-parameter-self-apply, local-shadowing-captured-reference and
local-parameter-shadows-procedure-parameter*); its build added let-proc-capture-parameter-field-* and the open rows
bound-argument-consumer-parameter-procedure-renamed and -local-renamed, and its differential the open rows
local-shadowing-captured-reference-self and bound-argument-consumer-kept-each; its review, the open rows W.nestarg.*
(a nested argument `bind-proc`), W.arg.* (an argument `bind-proc` over a workflow input, read by name in a consumer
that binds it again), cross-module-local-capture-* (a module's `let-proc` local capturing its own parameter, expanded
by another module) and kept-callee-*-binds-name-input (a kept callee binding the name only in its body, silently
wrong on `main`), kept-callee-expanded-parameter, and the row same-module-local-capture-reference; its second
review, the open rows t4, t4b, c-mod-lib-local-input, W.arg.kmn and W.arg.ploop and the row t2.
Row bound-argument-loop-state (a loop state that reuses the name of an argument `bind-proc` bound) and its
control were found by the review of the language-server go-to-definition coverage plan, and the rest of its class
(bound-argument-fn-state, bound-argument-macro-loop-state, bound-argument-arm-binder, proc-ref-parameter-loop-state,
each with a control) by the probe of that class.
Row D18 (a provider extern used as a value in reached code, design D7 of the staged-authoring design) was listed
without a program until that plan's Task P1 gave it one and fixed it.
Rows D10-input-pure, D10-field, D10-field-pure, D10-literal-let, D10-literal-let-pure and D10-rebound-*
(the twelfth batch, found by the TD6 review and its fix round) are in the Defect Table.
Rows effect-literal-if-condition, -map-body, -bool, -cross-module, -rebound, bound-record-field-effect and the open
rows effect-literal-argument-bind-proc and effect-literal-argument-consumer-parameter were found by the differential
of the effect-literal fix (2026-12-07); rows effect-literal-argument-consumer-computed(-local, -procedure),
effect-literal-local-passed-effect-consumer(-let) and bound-literal-procedure-local-capture by its review, and
effect-literal-argument-consumer-match-arm by its re-review. Rows effect-literal-local-passed-consumer-parameter,
-passed-map-consumer and the open row effect-literal-argument-bind-proc-local were found by the differential of the
passed-local fix (2026-12-07), and the open rows effect-literal-local-passed-beside-uncalled-argument and let-proc-arm-binder-field-capture by its review.
Rows let-proc-literal-binder-passed-* (a local capturing a `let*` name bound to a literal, passed to a procedure with
an effect) were entered by the fix of that `CommandScopeContext.bind` crash (2026-12-07), and the row
let-proc-literal-binder-pure-consumer-rebinds-name and the open row
let-proc-literal-binder-passed-beside-consumer-parameter by its differential; the open rows
let-proc-literal-binder-imported(-*) by its review. Rows computed-capture-* past -local-passed (a `bind-proc` over a
computed value passed to a procedure with an effect, or captured by a workflow's local) were entered by the fix of
that crash's computed-value group (2026-12-08), with the open row computed-capture-local-passed-effect-consumer.
Rows let-proc-arm-binder-nested-field, -passed-effect-consumer, -nested-match, -in-procedure, -imported-union and
the digest pin let-proc-arm-field-let-in-procedure were entered by the fix of let-proc-arm-binder-field-capture
(2026-12-08), the open rows let-proc-arm-binder-hides-let and local-if-match-procedure-copied-twice by its
differential, and the open rows let-proc-arm-binder-hides-int-passed, -beside-command and -if-condition by its review.
The digest pins binder-origin-local-from-other-module-macro, -same-named-files and -two-modules-if-condition-masked
were entered by Task 1 of the binding-identity design (2026-12-08).
Rows let-proc-arm-binder-after-command, -beside-command-in-procedure, -loop-operand, -beside-command-hidden-at-call
and the digest pin let-proc-arm-binder-passed-beside-command were entered by the fix of -beside-command (2026-12-08),
the open rows let-proc-arm-binder-operand-hidden-at-call(-passed), with the control -hidden-at-call-tail, and
let-proc-arm-binder-in-match-subject by its differential; rows let-proc-arm-binder-two-modules(-beside-command,
-if-condition) and the open rows -two-modules-tail, -loop-state-hidden-at-call and -operand-loop-composition by its
review; that fix, parked, was re-applied by Task 2 of the binding-identity design (2026-12-08), which entered rows
let-proc-arm-binder-if-condition-passed-other-module, -copy-in-own-arm(-beside-command) and the digest pins
-macro-two-modules-command-in-lib and -nested-macro-two-modules, and its differential the open row
let-proc-arm-binder-two-modules-own-local; its guard (an arm in a procedure whose name two modules define keeps
`main`'s behaviour) put -two-modules-beside-command back in KNOWN, and its review entered the open rows
-two-modules-own-local-generic(-callee). The re-review of that design's Task 3 (parked, 2026-12-08) found the open
rows generic-instance-local-other-module(-passed-effect, -non-generic) and the twin control
let-proc-local-name-two-modules-generic (digest pinned).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import pytest

from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from tests import test_workflow_evaluated_prompt_source_unreadable as prompt_file_fixture
from tests import test_workflow_evaluated_providers as provider_fixture
from tests import test_workflow_lisp_run_ref_workflow_program as run_ref_fixture
from tests.agent_session_shims import closed_path
from tests.workflow_lisp_closed_program_helpers import build_outcome
from tests.source_edits import replace_exact

REPO = Path(__file__).resolve().parents[1]
BUILDS = ("builds",)


def refused(*codes: str) -> tuple:
    return ("refused", *codes)


def value(result, *log: str) -> tuple:
    return ("value", result, *log)


def crash(error: str, where: str) -> tuple:
    return ("crash", error, where)


# ---------------------------------------------------------------------------------------------
# The known defects. Signatures were read from runs on `main`, never typed from the plan.

ELABORATE = "workflow_lisp/wcc/elaborate.py"
NO_ELABORATION = crash("TypeError", f"{ELABORATE}:_elaborate_expr_to_value")
OPERAND = crash("TypeError", f"{ELABORATE}:_body_to_prefix_and_value")
BINDER_OUT_OF_SCOPE = crash("KeyError", f"{ELABORATE}:_infer_expr_type")
NO_NARROWING = crash("TypeError", f"{ELABORATE}:_infer_expr_type")
CAPTURED_COMMAND = crash("ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind")
CAPTURED_PROVIDER_INPUT = crash("TypeError", "workflow/evaluated/provider_io.py:ProviderIOContext.bind")
CAPTURE_REQUESTS = "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>."
LAUNCHED_WITH_OUTSIDE_TEXT = ("ran", 0, 1, 1)

KNOWN: dict[str, tuple] = {
    "A2-C": BUILDS, "A2-G": BUILDS, "A2-M": BUILDS,
    "A4-abs": LAUNCHED_WITH_OUTSIDE_TEXT, "A4-dotdot": LAUNCHED_WITH_OUTSIDE_TEXT,
    "A4-symlink": LAUNCHED_WITH_OUTSIDE_TEXT,
    "B2-let": value(2), "B2-arm": value(2), "B3": value(100), "B3-print": value(1), "B4": value(10),
    "B5": value(6), "B5-ref": value(6),
    "C1": value(7, "libw"),
    "D5-binder-hidden": NO_NARROWING, "D5-binder-hidden-match": NO_NARROWING,
    "D5-if-whole": NO_NARROWING, "D5-if-whole-return": NO_NARROWING, "D5-if-match": NO_NARROWING,
    "D4-subject-match": NO_ELABORATION, "D4-subject-loop": NO_ELABORATION,
    "D4-subject-argument": OPERAND, "D20-let-proc-subject": OPERAND,
    "D6": crash("CheckedFormError", "contracts/closed_program/check.py:_Checker._field_type"),
    "D12-entry": crash("CanonicalNameError", "workflow_lisp/closed/names.py:canonical_type_descriptor.<locals>.build"),
    "D12-literal": NO_ELABORATION,
    "D12-name": BINDER_OUT_OF_SCOPE,
    "D13": crash("CheckedFormError", "contracts/closed_program/check.py:_Checker._value"),
    "match-arm-binder": crash("CheckedFormError", "contracts/closed_program/check.py:_Checker._require_type"),
    "D20-subject-tag": BINDER_OUT_OF_SCOPE, "D20-let-proc-branch": OPERAND,
    "D10-field": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-loop": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-continue": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-fn": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-let": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-let-in-loop": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-arm": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-macro": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-parameter": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-two-roles": crash("ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D27": crash("CheckedFormError", "contracts/closed_program/check.py:_Checker._check_effect_node"),
    "D28": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-free-eff": crash("ValueError", CAPTURE_REQUESTS + "register_request"), "B7-free-pure": CAPTURED_COMMAND,
    "B7-free-arg": crash("ValueError", CAPTURE_REQUESTS + "register_request"),
    "B7-same-written": refused("procedure_lowering_unresolved"), "B7-same-ref": refused("procedure_lowering_unresolved"),
    "B7-macro-if": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-let": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-match": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-loop": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-or": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-defun": crash("ValueError", CAPTURE_REQUESTS + "visit_reference_owner"),
    "B7-macro-if-pure": value(303),
    "B7-macro-not-pure": value(404),
    "B7-macro-and-pure": value(1010),
    "B7-macro-record-call-pure": value(505),
    "B7-macro-record-map-pure": value(2424),
    "E1-and": refused("variant_ref_unproved"), "E1-or": refused("variant_ref_unproved"),
    "E2": refused("variant_ref_unproved"),
    "E4": refused("variant_tag_union_mismatch"),
    "E6": refused("name_unknown"),
    "E7-local": refused("proc_ref_unknown"),
    "let-proc-generic-capture": refused("procedure_call_unknown"),
    "T9.1-bind-proc-if-condition": refused("proc_ref_literal_required"),
    "T9.1-local-parameter-capture-if-literal": refused("proc_ref_literal_required"),
    "T9.1-local-parameter-capture-if-input": refused("proc_ref_literal_required"),
    "bind-proc-rebound-field": value(4004),
    "bind-proc-effect-run-twice-through-procedure": value(7, "i", "i"),
    "T9.1-bind-proc-match-subject-pure-twice": crash("KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "match-subject-let-bound-match": OPERAND,
    "let-proc-local-calls-bind-proc-over-computed": CAPTURED_COMMAND,
    "T9.5-passed-kept-callee": refused("procedure_lowering_unresolved"),
    "T9.5-local-capture-passed": refused("procedure_lowering_unresolved"),
    "T9.5-passed-kept-callee-workflow-ref": refused("procedure_lowering_unresolved"),
    "T9.5-parameter-field-passed": refused("procedure_lowering_unresolved"),
    "computed-capture-local-passed-effect-consumer": CAPTURED_COMMAND,
    "computed-capture-same-name-helper": CAPTURED_COMMAND,
    "computed-capture-imported-record-via": refused("type_unknown"),
    "computed-capture-macro-written": CAPTURED_COMMAND,
    "T9.5-argument-computed-let-name": refused("name_unknown"),
    "bound-argument-consumer-parameter": value(14, "ape"), "bound-argument-consumer-parameter-computed": value(15, "ape"),
    "bound-argument-consumer-parameter-renamed": refused("name_unknown"),
    "bind-proc-macro-computed-names": value(2002),
    "E8-computed-parameter": refused("proc_ref_binding_parameter_unsupported"),
    "same-name-module-kept-callee-reads-own-parameter": value([20], "o"),
    "effect-literal-argument-bind-proc": crash("ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "effect-literal-argument-consumer-parameter": refused("proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed": refused("proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed-local": refused("proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed-procedure": refused("proc_ref_binding_parameter_unsupported"),
    "bound-literal-procedure-local-capture": crash("ValueError", "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "effect-literal-argument-bind-proc-local": crash("ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "effect-literal-local-passed-beside-uncalled-argument": refused("proc_ref_binding_parameter_unsupported"),
    "let-proc-literal-binder-passed-beside-consumer-parameter": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-consumer-parameter": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-consumer-parameter-input": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-library-consumer": CAPTURED_COMMAND,
    "let-proc-arm-binder-hides-let": refused("proc_ref_binding_type_invalid"),
    "let-proc-arm-binder-hides-int-passed": refused("record_field_unknown"),
    "local-if-match-procedure-copied-twice": value(1717),
    "let-proc-arm-binder-operand-hidden-at-call": value(190),
    "let-proc-arm-binder-operand-hidden-at-call-passed": value(190, "y"),
    "let-proc-arm-binder-in-match-subject": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-tail": value(90),
    "let-proc-arm-binder-loop-state-hidden-at-call": CAPTURED_COMMAND,
    "let-proc-arm-binder-operand-loop-composition": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-beside-command": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local-generic": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local-generic-callee": CAPTURED_COMMAND,
    "generic-instance-local-other-module": ("refused", "proc_ref_unknown"),
    "generic-instance-local-other-module-passed-effect": ("refused", "proc_ref_unknown"),
    "generic-instance-local-other-module-non-generic": ("refused", "proc_ref_unknown"),
    "effect-literal-argument-consumer-match-arm": crash("CheckedFormError",
                                                        "contracts/closed_program/check.py:_Checker._validate_closed_body"),
    "procref-parameter-self-apply": refused("proc_ref_binding_parameter_unsupported"),
    "local-shadowing-captured-reference": refused("proc_ref_binding_parameter_unsupported"),
    "local-shadowing-captured-reference-self": refused("proc_ref_binding_parameter_unsupported"),
    "bound-argument-consumer-kept-each": refused("name_unknown"),
    "local-parameter-shadows-procedure-parameter": CAPTURED_COMMAND,
    "local-parameter-shadows-procedure-parameter-passed": CAPTURED_COMMAND,
    "bound-argument-consumer-parameter-procedure-renamed": refused("name_unknown"),
    "bound-argument-consumer-parameter-local-renamed": refused("name_unknown"),
    "W.nestarg.pl": refused("name_unknown"),
    "W.nestarg.apek": refused("name_unknown"),
    "W.arg.pl": value(1001),
    "W.arg.apkr": value(22),
    "W.arg.apek": value(20, "apek"),
    "cross-module-local-capture-reference": refused("proc_ref_binding_parameter_unsupported"),
    "cross-module-local-capture-reference-other": refused("proc_ref_binding_parameter_unsupported"),
    "cross-module-local-capture-input-other": CAPTURED_COMMAND,
    "cross-module-local-capture-control": CAPTURED_COMMAND,
    "kept-callee-let-binds-name-input": refused("name_unknown"),
    "kept-callee-map-binds-name-input": refused("name_unknown"),
    "kept-callee-expanded-parameter": refused("proc_ref_binding_parameter_unsupported"),
    "t4": refused("proc_ref_binding_parameter_unsupported"),
    "t4b": refused("proc_ref_binding_parameter_unsupported"),
    "c-mod-lib-local-input": CAPTURED_COMMAND,
    "W.arg.kmn": refused("name_unknown"),
    "W.arg.ploop": refused("name_unknown"),
    "E9": refused("procedure_call_unknown"), "E9-local": refused("procedure_call_unknown"),
    "E11": refused("workflow_signature_mismatch"),
    "E12": BUILDS,
    "E13": ("digests", 1),
    "E23-local": refused("name_unknown"),
    "E24": refused("path_join_under_type_invalid"),
    "E26": refused("procedure_call_unknown"),
    "E27": ("ran", 2, 0, 0, "resume_preflight_failed"),
}

# Frozen at T0, spelled out and never edited: the signature each known row had when it was entered. A row
# added later for a new defect is entered here too, with a row in the plan's ledger.
KNOWN_AT_T0: dict[str, tuple] = {
    "A2-C": ("builds",),
    "A2-G": ("builds",),
    "A2-M": ("builds",),
    "A3-path": ("ran", 1, 1, 0, "provider_result_invalid"),
    "A3-string": ("ran", 1, 1, 0, "provider_result_invalid"),
    "A4-abs": ("ran", 0, 1, 1),
    "A4-dotdot": ("ran", 0, 1, 1),
    "A4-symlink": ("ran", 0, 1, 1),
    "B1": ("ran", 0, 1, 0),
    "B2-arm": ("value", 2),
    "B2-let": ("value", 2),
    "B3": ("value", 100),
    "B3-print": ("value", 1),
    "B4": ("value", 10),
    "B5": ("value", 6),
    "B5-ref": ("value", 6),
    "B7-chain": ("value", 104104),
    "B7-deep": ("value", 105105),
    "B7-int": ("value", 404),
    "B7-let": ("value", 103103),
    "B7-ref": ("value", 103103),
    "B7-same-written": ("refused", "procedure_lowering_unresolved"),
    "B7-same-ref": ("refused", "procedure_lowering_unresolved"),
    "B7-macro-if": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-let": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-match": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-loop": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-or": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-defun": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "B7-macro-if-pure": ("value", 303),
    "B7-macro-not-pure": ("value", 404),
    "B7-macro-and-pure": ("value", 1010),
    "B7-macro-record-call-pure": ("value", 505),
    "B7-macro-record-map-pure": ("value", 2424),
    "C1": ("value", 7, "libw"),
    "D1": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D2": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D3": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D4-loop": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D4-map-bound": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D4-map-value": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D5": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D5-binder-hidden": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D5-binder-hidden-match": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D5-if-whole": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D5-if-whole-return": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D5-if-match": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D20-map-argument": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D4-subject-match": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D4-subject-loop": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D4-subject-argument": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D20-let-proc-subject": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D6": ("crash", "CheckedFormError", "contracts/closed_program/check.py:_Checker._field_type"),
    "D7": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D7-hoisted": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "loop-body-effect-outside-loop": ("value", 4, "i", "ex"),
    "loop-body-effect-outside-loop-on-exhausted": ("value", 2, "i", "ex"),
    "loop-body-effect-outside-loop-map-body": ("value", 1, "i", "ex"),
    "loop-body-effect-outside-loop-map-body-on-exhausted": ("value", 1, "i", "ex"),
    "loop-head-order-operand": ("value", 2, "A", "Bm", "Bs"),
    "loop-head-order-operand-fn": ("value", 2, "A", "Bm", "Bs"),
    "D8": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D9-fn": ("traceback", "RuntimeError", "workflow_lisp/loop_state.py:_typecheck_loop_state_seed"),
    "D9-map": ("traceback", "RuntimeError", "workflow_lisp/loop_state.py:_typecheck_loop_state_seed"),
    "D9-name": ("traceback", "RuntimeError", "workflow_lisp/loop_state.py:_typecheck_loop_state_seed"),
    "D9-ref": ("traceback", "RuntimeError", "workflow_lisp/loop_state.py:_typecheck_loop_state_seed"),
    "D10": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "D10-R1": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "D11": ("crash", "TypeError", "workflow/evaluated/provider_io.py:ProviderIOContext.bind"),
    "D11-R1": ("crash", "TypeError", "workflow/evaluated/provider_io.py:ProviderIOContext.bind"),
    "D11-R2": ("crash", "TypeError", "workflow/evaluated/provider_io.py:ProviderIOContext.bind"),
    "D11-R5": ("crash", "TypeError", "workflow/evaluated/provider_io.py:ProviderIOContext.bind"),
    "D12-entry": ("crash", "CanonicalNameError", "workflow_lisp/closed/names.py:canonical_type_descriptor.<locals>.build"),
    "D12-literal": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "D12-name": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D13": ("crash", "CheckedFormError", "contracts/closed_program/check.py:_Checker._value"),
    "D14": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_list_to_value"),
    "D18": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D19": ("crash", "SiteAssignmentError", "contracts/closed_program/sites.py:_SiteWalker._value_has_effect"),
    "D20": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "D21": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_replace_halts_with_jump"),
    "D21-continue": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_replace_halts_with_jump"),
    "D22": ("traceback", "AttributeError", "workflow_lisp/typecheck_structural_values.py:typecheck_structural_value_expr"),
    "D23": ("crash", "ValueError", "workflow_lisp/wcc/elaborate.py:_procedure_edges_by_site"),
    "D23-macro": ("crash", "ValueError", "workflow_lisp/wcc/elaborate.py:_procedure_edges_by_site"),
    "D24": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "D25": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "match-arm-binder": ("crash", "CheckedFormError", "contracts/closed_program/check.py:_Checker._require_type"),
    "D20-subject-tag": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    "D20-let-proc-branch": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "request-input-subject": ("crash", "CanonicalNameError", "workflow_lisp/closed/names.py:canonical_type_descriptor.<locals>.build"),
    "D10-input-pure": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "D10-field": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-field-pure": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "D10-literal-let": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "D10-literal-let-pure": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "D10-rebound-loop": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-continue": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-fn": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-let": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-let-in-loop": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-arm": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-macro": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-parameter": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D10-rebound-two-roles": ("crash", "ValueError", "workflow_lisp/closed/names.py:_capture_index_mapping"),
    "D25-plain": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "D26": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "D27": ("crash", "CheckedFormError", "contracts/closed_program/check.py:_Checker._check_effect_node"),
    "D28": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.visit_reference_owner"),
    "D29": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "B7-free-eff": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.register_request"),
    "B7-free-pure": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "B7-free-arg": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._prepare_computed_capture_requests.<locals>.register_request"),
    "E1-and": ("refused", "variant_ref_unproved"),
    "E1-or": ("refused", "variant_ref_unproved"),
    "E2": ("refused", "variant_ref_unproved"),
    "E4": ("refused", "variant_tag_union_mismatch"),
    "E6": ("refused", "name_unknown"),
    "E7": ("refused", "procedure_call_unknown"),
    "E7-local": ("refused", "proc_ref_unknown"),
    "let-proc-generic-capture": ("refused", "procedure_call_unknown"),
    "let-proc-effect-capture": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder.call"),
    "let-proc-provider-capture": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-role-capture": ("refused", "prompt_value_escape"),
    "role-provider-parameter-shadowed": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture": ("crash", "ValueError",
                                            "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "let-proc-alias-capture-rebound": ("value", 100, "x"),
    "let-proc-provider-parameter-capture-forwarded": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-alias-capture-rebound-parameter": ("value", 100, "x"),
    "let-proc-alias-capture-rebound-before-local": ("value", 5, "x"),
    "let-proc-alias-capture-rebound-chain": ("value", 200, "x"),
    "let-proc-alias-capture-rebound-expression": ("value", 100, "x"),
    "let-proc-alias-capture-rebound-field": ("value", 100, "x"),
    "let-proc-alias-capture-rebound-match-arm": ("crash", "CheckedFormError",
                                                 "contracts/closed_program/check.py:_Checker._require_type"),
    "let-proc-alias-capture-rebound-macro-binder": ("value", 100, "x"),
    "let-proc-alias-capture-rebound-group": ("value", 100, "x"),
    "let-proc-alias-capture-rebound-called-twice": ("value", 101, "x", "x"),
    "let-proc-alias-capture-rebound-pure-parameter": ("crash", "ValueError",
                                                      "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "let-proc-provider-parameter-capture-forwarded-let": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-forwarded-twice": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-take": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-unreached": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-chain-let": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-chain-nested": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-second-capture": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-map-body": ("crash", "ValueError", "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "let-proc-provider-parameter-capture-map-body-forwarded": ("crash", "ValueError", "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "let-proc-provider-parameter-capture-extern-let": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-extern-rebound": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-provider-parameter-capture-passed-forwarded": ("refused", "proc_ref_binding_parameter_unsupported"),
    "let-proc-effect-capture-passed": ("value", 3, "e", "e", "w"),
    "let-proc-effect-capture-if-called": ("exit", 2),
    "let-proc-effect-capture-match-called": ("exit", 2),
    "let-proc-effect-capture-cond-called": ("exit", 2),
    "let-proc-effect-capture-and-called": ("exit", 2),
    "let-proc-effect-capture-if-called-bound": ("exit", 2),
    "let-proc-effect-capture-let-called": ("exit", 2),
    # Owed by the review of 2026-12-01, fixed on `main` before it was entered: its signature on `58ead07f`.
    "let-proc-effect-capture-procedure-called": ("crash", "ValueError",
        "workflow_lisp/closed/preparation_check.py:assert_closed_preparation.<locals>.operand"),
    "let-proc-effect-capture-if-called-in-procedure": ("exit", 2),
    # Entered with the effect-capture fix, which moved both from their signature on `main`, ("crash", "TypeError",
    # "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value") for each. Frozen here at the branch's: a frozen
    # crash keeps its class (`_same_defect`), so `main`'s could not be amended to these.
    "let-proc-effect-capture-if-called-twice": ("exit", 2),
    "let-proc-role-result-capture-passed-loop-in-procedure": ("crash", "KeyError", "workflow_lisp/wcc/elaborate.py:_infer_expr_type"),
    # Found by the review of the specialization-key fix (2026-12-01). The two rebound-name rows are fixed by it,
    # entered at their outcome on `main` (`bbc9c6ab`): both references shared one specialization, the second read
    # the first binding. The open row is frozen at the branch's signature; on `main` it was ("crash", "KeyError",
    # "workflow_lisp/compiler.py:_compile_stage3_graph"), a class a frozen crash cannot be amended to.
    "bind-proc-rebound-name-passed": ("value", 4004),
    "bind-proc-rebound-name-passed-models": ("models", "haiku", "hainet"),
    "let-proc-local-result-as-role-model": ("crash", "ValueError", "workflow_lisp/closed/build.py:Builder._abstract_preparation_value"),
    "let-proc-provider-parameter-capture-passed": ("refused", "proc_ref_binding_parameter_unsupported"),
    "let-proc-provider-parameter-capture-uncalled": ("ran", 0, 0, 0),
    "let-proc-extern-role-uncalled": ("refused", "prompt_value_escape"),
    "let-proc-extern-role-uncalled-group": ("refused", "prompt_value_escape"),
    "let-proc-extern-role-uncalled-rebound": ("refused", "prompt_value_escape"),
    "let-proc-extern-role-uncalled-in-procedure": ("refused", "prompt_value_escape"),
    "let-proc-string-capture-in-provider-procedure": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "let-proc-effect-capture-passed-twice": ("value", 6, "e", "e", "w", "e", "w"),
    "let-proc-effect-capture-passed-bound": ("value", 3, "e", "e", "w"),
    "let-proc-effect-capture-passed-map": ("value", 2, "e", "e", "w", "w"),
    "let-proc-effect-capture-passed-map-pure": ("value", 2, "e", "e"),
    "let-proc-effect-capture-passed-loop": ("value", 6, "e", "e", "w", "w"),
    "let-proc-effect-capture-passed-in-map": ("refused", "procedure_lowering_unresolved"),
    "let-proc-effect-capture-passed-in-loop": ("value", 6, "e", "e", "w", "e", "w"),
    "let-proc-effect-capture-passed-procedure-result": ("value", 3, "step", "step", "w"),
    "let-proc-effect-capture-passed-two-captures": ("value", 7, "e", "u", "u", "e", "w"),
    "let-proc-effect-local-called-twice": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "let-proc-provider-result-capture-passed-map": ("ran", 0, 2, 0),
    "let-proc-role-result-capture-passed-map": ("ran", 0, 2, 0),
    "let-proc-provider-result-capture-passed-map-in-procedure": ("crash", "ValueError", "workflow_lisp/closed/effects.py:_translate_provider_result"),
    "let-proc-role-result-capture-passed-map-in-procedure": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "E8": ("refused", "procedure_lowering_unresolved"),
    "E9": ("refused", "procedure_call_unknown"),
    "E9-local": ("refused", "procedure_call_unknown"),
    "E11": ("refused", "workflow_signature_mismatch"),
    "E12": ("builds",),
    "E13": ("digests", 1),
    "E23-input": ("refused", "name_unknown"),
    "E23-local": ("refused", "name_unknown"),
    "E24": ("refused", "path_join_under_type_invalid"),
    "E26": ("refused", "procedure_call_unknown"),
    "E27": ("ran", 2, 0, 0, "resume_preflight_failed"),
    "E28": ("ran", 0, 2, 0),
    "bound-argument-loop-state": ("value", 9),
    "bound-argument-fn-state": ("value", 9),
    "bound-argument-macro-loop-state": ("value", 9),
    "bound-argument-arm-binder": ("crash", "CheckedFormError", "contracts/closed_program/check.py:_Checker._field_type"),
    "proc-ref-parameter-loop-state": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "T9.1-local-if-condition": ("refused", "proc_ref_literal_required"),
    "T9.1-local-map-body": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "T9.1-local-map-body-bound": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "T9.1-bind-proc-operand": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_expr_to_value"),
    "T9.1-bind-proc-map-body": ("refused", "procedure_lowering_unresolved"),
    "T9.1-bind-proc-if-condition": ("refused", "proc_ref_literal_required"),
    "T9.1-bind-proc-passed-computed-map": ("refused", "procedure_lowering_unresolved"),
    "T9.1-local-parameter-capture-if-literal": ("refused", "proc_ref_literal_required"),
    "T9.1-local-parameter-capture-if-input": ("refused", "proc_ref_literal_required"),
    "bind-proc-rebound-field": ("value", 4004),
    "bind-proc-effect-run-twice-through-procedure": ("value", 7, "i", "i"),
    "T9.1-bind-proc-match-subject-pure-twice": ("crash", "KeyError", "workflow_lisp/compiler.py:_compile_stage3_graph"),
    "match-subject-let-bound-match": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_body_to_prefix_and_value"),
    "let-proc-local-calls-bind-proc-over-computed": ("crash", "ValueError",
                                                     "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "T9.5-passed-kept-callee": ("refused", "procedure_lowering_unresolved"),
    "T9.5-local-capture-passed": ("refused", "procedure_lowering_unresolved"),
    "computed-capture-kept-callee": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "computed-capture-local-passed": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "T9.5-passed-kept-callee-workflow-ref": ("refused", "procedure_lowering_unresolved"),
    "T9.5-parameter-field-passed": ("refused", "procedure_lowering_unresolved"),
    # On `main` ("refused", "procedure_lowering_unresolved"), the moved key; entered at the tip's code.
    "T9.5-argument-computed-let-name": ("refused", "name_unknown"),
    "bound-argument-consumer-parameter": ("value", 14, "ape"),
    "bound-argument-consumer-parameter-computed": ("value", 15, "ape"),
    "bound-argument-consumer-parameter-renamed": ("refused", "name_unknown"),
    "bind-proc-macro-computed-names": ("value", 2002),
    "E8-computed-parameter": ("refused", "proc_ref_binding_parameter_unsupported"),
    "same-name-module-kept-callee-reads-own-parameter": ("value", [20], "o"),
    "E8-same-name-module-effect": ("crash", "ValueError", "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "E8-same-name-module-effect-same-module": ("crash", "ValueError",
                                               "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "effect-literal-bound-parameter": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "effect-literal-local-capture": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "procref-parameter-self-apply": ("refused", "proc_ref_binding_parameter_unsupported"),
    "local-shadowing-captured-reference": ("refused", "proc_ref_binding_parameter_unsupported"),
    "local-shadowing-captured-reference-self": ("refused", "proc_ref_binding_parameter_unsupported"),
    "bound-argument-consumer-kept-each": ("refused", "name_unknown"),
    "local-parameter-shadows-procedure-parameter": ("crash", "ValueError",
                                                    "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "local-parameter-shadows-procedure-parameter-workflow": ("crash", "ValueError",
        "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "local-parameter-shadows-procedure-parameter-passed": ("crash", "ValueError",
        "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "bound-argument-consumer-parameter-procedure-renamed": ("refused", "name_unknown"),
    "bound-argument-consumer-parameter-local-renamed": ("refused", "name_unknown"),
    "W.nestarg.pl": ("refused", "name_unknown"),
    "W.nestarg.apek": ("refused", "name_unknown"),
    "W.arg.pl": ("value", 1001),
    "W.arg.apkr": ("value", 22),
    "W.arg.apek": ("value", 20, "apek"),
    "cross-module-local-capture-reference": ("refused", "proc_ref_binding_parameter_unsupported"),
    "cross-module-local-capture-reference-other": ("refused", "proc_ref_binding_parameter_unsupported"),
    "cross-module-local-capture-input-other": ("crash", "ValueError",
                                               "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "cross-module-local-capture-control": ("crash", "ValueError",
                                           "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "kept-callee-let-binds-name-input": ("refused", "name_unknown"),
    "kept-callee-map-binds-name-input": ("refused", "name_unknown"),
    "kept-callee-expanded-parameter": ("refused", "proc_ref_binding_parameter_unsupported"),
    "t4": ("refused", "proc_ref_binding_parameter_unsupported"),
    "t4b": ("refused", "proc_ref_binding_parameter_unsupported"),
    "c-mod-lib-local-input": ("crash", "ValueError", "workflow_lisp/closed/command_templates.py:CommandScopeContext.bind"),
    "W.arg.kmn": ("refused", "name_unknown"),
    "W.arg.ploop": ("refused", "name_unknown"),
    "role-model-procref-call": ("crash", "TypeError", "workflow_lisp/wcc/elaborate.py:_elaborate_atomic_value"),
    "effect-literal-argument-bind-proc": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    "effect-literal-argument-consumer-parameter": ("refused", "proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed": ("refused", "proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed-local": ("refused", "proc_ref_binding_parameter_unsupported"),
    "effect-literal-argument-consumer-computed-procedure": ("refused", "proc_ref_binding_parameter_unsupported"),
    "effect-literal-local-passed-effect-consumer": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    # The tip's crash site at entry, not `main`'s (`Renamer.ref`): the row was entered by the effect-literal fix's
    # review with the outcome of the branch that moved it.
    "bound-literal-procedure-local-capture": ("crash", "ValueError", "workflow_lisp/closed/build.py:Definition.resolved_binding_name"),
    "effect-literal-argument-consumer-match-arm": ("crash", "CheckedFormError",
                                                   "contracts/closed_program/check.py:_Checker._validate_closed_body"),
    "effect-literal-argument-bind-proc-local": ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"),
    # On `main` ("crash", "ValueError", "workflow_lisp/closed/names.py:Renamer.ref"); entered at the tip's code.
    "effect-literal-local-passed-beside-uncalled-argument": ("refused", "proc_ref_binding_parameter_unsupported"),
    "let-proc-arm-binder-field-capture": ("crash", "AttributeError", "workflow_lisp/procedure_typecheck.py:_typecheck_let_proc_expr_impl"),
    "let-proc-literal-binder-passed-beside-consumer-parameter": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-consumer-parameter": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-consumer-parameter-input": CAPTURED_COMMAND,
    "let-proc-literal-binder-imported-beside-library-consumer": CAPTURED_COMMAND,
    # On `main` ("crash", "AttributeError", "workflow_lisp/procedure_typecheck.py:_typecheck_let_proc_expr_impl");
    # entered at the tip's code.
    "let-proc-arm-binder-hides-let": ("refused", "proc_ref_binding_type_invalid"),
    "let-proc-arm-binder-hides-int-passed": ("refused", "record_field_unknown"),
    "let-proc-arm-binder-beside-command": CAPTURED_COMMAND,
    "let-proc-arm-binder-if-condition": CAPTURED_COMMAND,
    "local-if-match-procedure-copied-twice": ("value", 1717),
    "computed-capture-local-passed-effect-consumer": CAPTURED_COMMAND,
    "computed-capture-same-name-helper": CAPTURED_COMMAND,
    "computed-capture-imported-record-via": ("refused", "type_unknown"),
    "computed-capture-macro-written": CAPTURED_COMMAND,
    "let-proc-arm-binder-operand-hidden-at-call": ("value", 190),
    "let-proc-arm-binder-operand-hidden-at-call-passed": ("value", 190, "y"),
    "let-proc-arm-binder-in-match-subject": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-tail": ("value", 90),
    "let-proc-arm-binder-loop-state-hidden-at-call": CAPTURED_COMMAND,
    "let-proc-arm-binder-operand-loop-composition": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-beside-command": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local-generic": CAPTURED_COMMAND,
    "let-proc-arm-binder-two-modules-own-local-generic-callee": CAPTURED_COMMAND,
    "generic-instance-local-other-module": refused("proc_ref_unknown"),
    "generic-instance-local-other-module-passed-effect": refused("proc_ref_unknown"),
    "generic-instance-local-other-module-non-generic": refused("proc_ref_unknown"),
}

# Every row and its wanted outcome, frozen at T0 and never edited: a row is never deleted silently and a
# wanted outcome is never loosened silently. A new row is entered here too.
WANTED_AT_T0: dict[str, tuple | None] = {
    "A2-C": ("refused", "run_ref_placement_invalid"),
    "A2-G": ("refused", "run_ref_placement_invalid"),
    "A2-M": ("refused", "run_ref_placement_invalid"),
    "A2-named": ("refused", "run_ref_placement_invalid"),
    "A2-path": ("builds",),
    "A3-path": ("ran", 1, 0, 0, "duplicate_artifact_name"),
    "A3-string": ("ran", 1, 0, 0, "duplicate_artifact_name"),
    "A3-two-names": ("ran", 0, 1, 0),
    "A4-abs": None,
    "A4-asset-abs": ("ran", 1, 0, 0, "asset_file_read_failed"),
    "A4-asset-dotdot": ("ran", 1, 0, 0, "asset_file_read_failed"),
    "A4-asset-symlink": ("ran", 1, 0, 0, "asset_file_read_failed"),
    "A4-dotdot": None,
    "A4-symlink": None,
    "B1": ("ran", 1, 0, 0, "prompt_output_position_destination_collision"),
    "B1-two-paths": ("ran", 0, 1, 0),
    "B2-arm": None,
    "B2-let": None,
    "B2-no-reference": ("refused", "procedure_call_unknown"),
    "B3": None,
    "B3-print": None,
    "B4": None,
    "B4-no-caller-binding": ("refused", "procedure_call_unknown"),
    "B5": None,
    "B5-ref": None,
    "B6": ("value", True, "strb"),
    "B7-chain": ("value", 204104),
    "B7-deep": ("value", 205105),
    "B7-int": ("value", 1004),
    "B7-let": ("value", 203103),
    "B7-ref": ("value", 203103),
    "B7-same-macro": ("value", 104104),
    "B7-same-written": ("value", 104104),
    "B7-same-ref": ("value", 103103),
    "B7-macro-if": ("value", 110103),
    "B7-macro-let": ("value", 110104),
    "B7-macro-match": ("value", 110104),
    "B7-macro-loop": ("value", 110104),
    "B7-macro-or": ("value", 110103),
    "B7-macro-defun": ("value", 117105),
    "B7-macro-if-pure": ("value", 1003),
    "B7-macro-not-pure": ("value", 1004),
    "B7-macro-and-pure": ("value", 410),
    "B7-macro-record-call-pure": ("value", 1705),
    "B7-macro-record-map-pure": ("value", 3024),
    "B7-written": ("value", 204104),
    "C1": ("refused", "procedure_effect_ceiling_exceeded"),
    "C1-local": ("refused", "procedure_effect_ceiling_exceeded"),
    "D1": ("value", 1005),
    "D2": ("refused", "effect_not_permitted"),
    "D3": ("refused", "effect_not_permitted"),
    "D4-cond": ("value", 0),
    "D4-if": ("value", 0),
    "D4-loop": ("value", 0),
    "D4-map": ("value", 2, "m", "m"),
    "D4-map-bound": ("value", 2, "m", "m"),
    "D4-map-value": ("value", [1, 1], "m", "m"),
    "D5": ("value", 3),
    "D5-arm-binder": ("value", 3),
    "D5-if": ("value", 3),
    "D5-binder-hidden": ("value", 8),
    "D5-binder-hidden-match": ("value", 33),
    "D5-if-whole": ("value", 3),
    "D5-if-whole-return": ("builds",),
    "D5-if-match": ("value", 3),
    "D20-map-argument": ("value", 2),
    "D4-subject-match": ("value", 3),
    "D4-subject-loop": ("value", 0),
    "D4-subject-argument": ("value", 3),
    "D20-let-proc-subject": ("value", 2),
    "D5-other-variant": ("refused", "variant_ref_wrong_variant"),
    "D6": ("value", 4),
    "D7": ("value", 2, "step", "step", "check"),
    "D7-bound": ("value", 2, "step", "step", "check"),
    "D7-hoisted": ("value", 2, "step", "step", "check"),
    "loop-body-effect-outside-loop": ("value", 4, "ex"),
    "loop-body-effect-outside-loop-on-exhausted": ("value", 2, "i"),
    "loop-body-effect-outside-loop-map-body": ("value", 1, "ex"),
    "loop-body-effect-outside-loop-map-body-on-exhausted": ("value", 1, "i"),
    "loop-head-order-operand": ("value", 2, "A", "Bs", "Bm"),
    "loop-head-order-operand-fn": ("value", 2, "A", "Bs", "Bm"),
    "D8": ("value", 1),
    "D9-fn": ("value", 5),
    "D9-map": ("value", 2, "m", "m"),
    "D9-name": ("value", 5),
    "D9-ref": ("value", 5),
    "D9-scalar-state": ("value", 5),
    "D10": ("value", 2),
    "D10-R1": ("value", 2),
    "D11": ("value", 2, "step", "step"),
    "D11-R1": ("value", 3, "add"),
    "D11-R2": ("value", 2, "add", "add"),
    "D11-R3": ("value", 2, "add", "add"),
    "D11-R4": ("value", 2, "add", "add"),
    "D11-R5": ("value", 2, "add", "add"),
    "D12-declared": ("builds",),
    "D12-entry": None,
    "D12-literal": None,
    "D12-name": None,
    "D13": ("refused", "pure_expr_overflow"),
    "D13-folded": ("refused", "pure_expr_overflow"),
    "D14": ("value", 1),
    "D15": ("builds",),
    "D16": ("refused", "proc_ref_literal_required"),
    "D17-effect": ("value", 2, "m", "m"),
    "D17-pure": ("value", 2),
    "D18": ("refused", "prompt_value_escape"),
    "D19": None,
    "D19-done": ("value", 1, "e"),
    "D20": None,
    "D20-bound": ("value", 1, "e1"),
    "D21": None,
    "D21-continue": None,
    "D22": None,
    "D23": ("value", 34),
    "D23-macro": ("value", 705),
    "D24": None,
    "D25": None,
    "match-arm-binder": ("value", 5),
    "D20-subject-tag": ("value", 4),
    "D20-let-proc-branch": ("value", 2),
    "request-input-subject": ("builds",),
    "D10-input-pure": ("value", 2),
    "D10-field": ("value", 3, "add"),
    "D10-field-pure": ("value", 2),
    "D10-literal-let": ("value", 3, "add"),
    "D10-literal-let-pure": ("value", 11),
    "D10-rebound-loop": ("value", 2, "add"),
    "D10-rebound-continue": ("value", 2, "add"),
    "D10-rebound-fn": ("value", 2, "add"),
    "D10-rebound-let": ("value", 2, "add"),
    "D10-rebound-let-in-loop": ("value", 2, "add"),
    "D10-rebound-arm": ("value", 2, "add"),
    "D10-rebound-macro": ("value", 2, "add"),
    "D10-rebound-parameter": ("value", 2, "add"),
    "D10-rebound-two-roles": ("value", 13, "add", "add"),
    "D10-rebound-renamed": ("value", 2, "add"),
    "D10-rebound-unreferenced": ("value", 7),
    "D10-rebound-unread-binding": ("value", 7),
    "D10-rebound-ignored-argument": ("value", 7),
    "D25-plain": None,
    "D26": None,
    "D27": None,
    "D28": None,
    "D29": None,
    "B7-free-eff": ('value', 111105),
    "B7-free-pure": ('value', 1105),
    "B7-free-arg": ('value', 111105),
    "E1-and": None,
    "E1-or": None,
    "E2": None,
    "E2-parallel": ("builds",),
    "E2-pure": ("builds",),
    "E4": None,
    "E5-cond": ("value", 1),
    "E5-if": ("value", 1),
    "E5-match": ("value", 1),
    "E6": ("value", 2),
    "E6-uncalled": ("builds",),
    "E7": ("value", 2, "g", "g"),
    "E7-local": ("value", 2),
    "let-proc-generic-capture": ("value", 6, "g"),
    "let-proc-effect-capture": ("value", 6, "q", "q"),
    "let-proc-provider-capture": ("ran", 0, 0, 0),
    "let-proc-role-capture": ("ran", 0, 1, 0),
    "role-provider-parameter-shadowed": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture": None,
    "let-proc-alias-capture-rebound": ("value", 1, "x"),
    "let-proc-provider-parameter-capture-forwarded": ("refused", "prompt_value_escape"),
    "let-proc-alias-capture-rebound-parameter": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-before-local": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-chain": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-expression": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-field": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-match-arm": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-macro-binder": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-group": ("value", 1, "x"),
    "let-proc-alias-capture-rebound-called-twice": ("value", 2, "x", "x"),
    "let-proc-alias-capture-rebound-pure-parameter": ("value", 1),
    "let-proc-provider-parameter-capture-forwarded-let": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-forwarded-twice": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-take": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-unreached": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-chain-let": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-chain-nested": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-second-capture": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-map-body": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-map-body-forwarded": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-extern-let": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-extern-rebound": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-passed-forwarded": ("refused", "prompt_value_escape"),
    "let-proc-effect-capture-passed": ("value", 3, "e", "w"),
    "let-proc-effect-capture-if-called": ("value", 3, "e", "w"),
    "let-proc-effect-capture-match-called": ("value", 3, "e", "w"),
    "let-proc-effect-capture-cond-called": ("value", 3, "e", "w"),
    "let-proc-effect-capture-and-called": ("value", 3, "e", "w"),
    "let-proc-effect-capture-if-called-bound": ("value", 3, "e", "w"),
    "let-proc-effect-capture-let-called": ("value", 4, "e", "w"),
    "let-proc-effect-capture-procedure-called": ("value", 4, "e", "w"),
    "let-proc-effect-capture-if-called-in-procedure": ("value", 3, "e", "w"),
    "let-proc-effect-capture-if-called-twice": ("value", 6, "e", "w", "w"),
    "let-proc-role-result-capture-passed-loop-in-procedure": ("ran", 0, 1, 0),
    "bind-proc-rebound-name-passed": ("value", 101004),
    "bind-proc-rebound-name-passed-models": ("models", "haiku", "sonnet"),
    "let-proc-local-result-as-role-model": ("ran", 0, 1, 0),
    "role-model-if-let": ("models", "haiku"),
    "role-model-local-input": ("models", "sonnet"),
    "role-model-local-task": ("ran", 0, 1, 0),
    "role-model-plain-procedure": ("models", "haiku"),
    "role-model-local-string": ("models", "haiku"),
    "role-model-two-calls-if-match": ("models", "haiku", "fable"),
    "role-model-two-calls-match-if": ("models", "opus", "sonnet"),
    "role-model-provider-direct": ("models", "haiku"),
    "role-model-let-condition": ("models", "haiku"),
    "let-proc-provider-parameter-capture-passed": ("refused", "prompt_value_escape"),
    "let-proc-provider-parameter-capture-uncalled": ("refused", "prompt_value_escape"),
    "let-proc-extern-role-uncalled": ("ran", 0, 0, 0),
    "let-proc-extern-role-uncalled-group": ("ran", 0, 0, 0),
    "let-proc-extern-role-uncalled-rebound": ("ran", 0, 0, 0),
    "let-proc-extern-role-uncalled-in-procedure": ("ran", 0, 0, 0),
    "let-proc-string-capture-in-provider-procedure": ("ran", 0, 0, 0),
    "let-proc-effect-capture-passed-twice": ("value", 6, "e", "w", "w"),
    "let-proc-effect-capture-passed-bound": ("value", 3, "e", "w"),
    "let-proc-effect-capture-passed-map": ("value", 2, "e", "w", "w"),
    "let-proc-effect-capture-passed-map-pure": ("value", 2, "e"),
    "let-proc-effect-capture-passed-loop": ("value", 6, "e", "w", "w"),
    "let-proc-effect-capture-passed-in-map": ("value", 2, "e", "w", "w"),
    "let-proc-effect-capture-passed-in-loop": ("value", 6, "e", "w", "w"),
    "let-proc-effect-capture-passed-procedure-result": ("value", 3, "step", "w"),
    "let-proc-effect-capture-passed-two-captures": ("value", 7, "e", "u", "w"),
    "let-proc-effect-local-called-twice": ("value", 6, "e", "w", "w"),
    "let-proc-provider-result-capture-passed-map": ("ran", 0, 1, 0),
    "let-proc-role-result-capture-passed-map": ("ran", 0, 1, 0),
    "let-proc-provider-result-capture-passed-map-in-procedure": ("ran", 0, 1, 0),
    "let-proc-role-result-capture-passed-map-in-procedure": ("ran", 0, 1, 0),
    "E8": ("value", 3),
    "E9": ("value", 1),
    "E9-local": ("value", 5),
    "E9-direct": ("builds",),
    "E9-effect-callee": ("builds",),
    "E9-effect-caller": ("builds",),
    "E10": ("value", 6),
    "E11": None,
    "E12": None,
    "E13": None,
    "E15-missing": ("ran", 1, 0, 0, "asset_file_read_failed"),
    "E18-in-place": ("refused", "list_map_binder_invalid"),
    "E18-macro": ("refused", "list_map_binder_invalid"),
    "E18-other-binder": ("value", 2),
    "E19": ("value", 4),
    "E20": ("value", 1),
    "E23-bound": ("value", 2),
    "E23-input": ("value", 2),
    "E23-local": ("value", 2),
    "E24": ("value", {"p": "artifacts/work/x.json"}),
    "E24-imported": ("value", {"p": "artifacts/work/x.json"}),
    "E24-qualified": ("value", {"p": "artifacts/work/x.json"}),
    "E25": ("builds",),
    "E26": None,
    "E27": ("ran", 0, 2, 0),
    "E27-plain-resume": ("ran", 0, 2, 0),
    "E28": ("ran", 2, 1, 0, "invalidate_must_not_repeat_committed"),
    "E28-invalidate-itself": ("ran", 0, 2, 0),
    "bound-argument-loop-state": ("value", 2),
    "bound-argument-loop-state-distinct": ("value", 2),
    "bound-argument-fn-state": ("value", 2),
    "bound-argument-fn-state-distinct": ("value", 2),
    "bound-argument-macro-loop-state": ("value", 1),
    "bound-argument-macro-loop-state-distinct": ("value", 1),
    "bound-argument-arm-binder": ("value", 1),
    "bound-argument-arm-binder-distinct": ("value", 1),
    "proc-ref-parameter-loop-state": ("value", 2),
    "proc-ref-parameter-loop-state-distinct": ("value", 2),
    "T9.1-local-if-condition": ("value", 1, "e"),
    "T9.1-local-map-body": ("value", 2, "e"),
    "T9.1-local-map-body-bound": ("value", 2, "e"),
    "T9.1-bind-proc-operand": ("value", 8, "e"),
    "T9.1-bind-proc-map-body": ("value", 2, "e", "e"),
    "T9.1-bind-proc-outside-operand": ("value", 8, "e"),
    "T9.1-bind-proc-map-bound-first": ("value", 2, "e", "e"),
    "T9.1-bind-proc-if-condition": ("value", 1, "e"),
    "T9.1-bind-proc-passed-computed-map": ("value", [1, 8], "e", "e"),
    "T9.1-bind-proc-passed-map-bound-first": ("value", [1, 8], "e", "e"),
    "T9.1-local-parameter-capture-if-literal": ("value", 0, "e"),
    "T9.1-local-parameter-capture-if-input": ("value", 0, "e"),
    "T9.5-called-computed": ("value", 6),
    "T9.5-called-parameter": ("value", 3),
    "T9.5-called-input": ("value", 6),
    "T9.5-called-twice": ("value", 53),
    "T9.5-caller-binds-v": ("value", 3),
    "T9.5-parameter-field": ("value", 5),
    "E8-computed-literal": ("value", 7),
    "bind-proc-rebound-field": ("value", 101004),
    "bind-proc-rebound-field-computed": ("value", 101004),
    "bind-proc-effect-run-twice-through-procedure": ("value", 7, "i"),
    "bind-proc-effect-run-twice-through-procedure-bound": ("value", 7, "i"),
    "bind-proc-effect-run-twice-through-procedure-plain": ("value", 7, "i"),
    "bind-proc-effect-run-twice-through-procedure-effect-base": ("value", 7, "i", "s"),
    "T9.1-bind-proc-match-subject-pure-twice": ("value", 9),
    "T9.1-bind-proc-match-subject-pure-twice-bound": ("value", 9),
    "match-subject-let-bound-match": ("value", 9),
    "match-subject-let-bound-match-bound": ("value", 9),
    "let-proc-local-calls-bind-proc-over-computed": ("value", 5),
    "let-proc-local-calls-bind-proc-over-computed-bound": ("value", 5),
    "T9.5-passed-kept-callee": ("value", [23, 24]),
    "T9.5-passed-kept-callee-let-name": ("value", [12, 13]),
    "T9.5-passed-kept-callee-workflow-ref": ("value", 23),
    "T9.5-passed-kept-callee-workflow-ref-let-name": ("value", 12),
    "T9.5-parameter-field-passed": ("value", 5),
    "T9.5-parameter-field-passed-let-name": ("value", 5),
    "T9.5-argument-computed-let-name": ("value", 23),
    "bound-argument-consumer-parameter": ("value", 10, "ape"),
    "bound-argument-consumer-parameter-computed": ("value", 11, "ape"),
    "bound-argument-consumer-parameter-renamed": ("value", 10, "ape"),
    "bound-argument-consumer-parameter-let": ("value", 10, "ape"),
    "bind-proc-macro-computed-names": ("value", 11002),
    "bind-proc-macro-computed-names-literal": ("value", 11002),
    "T9.5-local-capture-passed": ("value", 6),
    "T9.5-local-capture-passed-literal": ("value", 6),
    "computed-capture-kept-callee": ("value", [23, 24]),
    "computed-capture-local-passed": ("value", 6),
    "let-proc-alias-capture-rebound-pure-parameter-arm": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-nested": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-twice": ("value", 21),
    "let-proc-alias-capture-rebound-pure-parameter-input": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-caller-binds-m": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-loop": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-let-alias": ("value", 1),
    "let-proc-alias-capture-rebound-pure-parameter-same-name-module": ("value", 101),
    "E8-let": ("value", 3),
    "E8-local": ("value", 3),
    "E8-twice": ("value", 63),
    "E8-caller-binds-k": ("value", 3),
    "E8-consumer-parameter-k": ("value", 12),
    "E8-consumer-parameter-k-rebound": ("value", 13),
    "E8-computed-parameter": ("value", 4),
    "E8-effect-outer": ("value", 3, "o"),
    "E8-effect-outer-input": ("value", 3, "o"),
    "E8-self-apply": ("value", 3),
    "E8-effect-consumer-input": ("value", 3, "ape"),
    "E8-map": ("refused", "proc_ref_binding_parameter_unsupported"),
    "E8-same-name-module": ("value", 12),
    "E8-same-name-module-local": ("value", 12),
    "E8-same-name-module-consumer": ("value", 2008),
    "E8-same-name-module-kept": ("refused", "proc_ref_binding_parameter_unsupported"),
    "same-name-module-kept-callee-reads-own-parameter": ("value", [12], "o"),
    "same-name-module-kept-callee-reads-own-parameter-other": ("value", [12], "o"),
    "E8-same-name-module-effect": ("value", 12, "o"),
    "E8-same-name-module-effect-same-module": ("value", 12, "o"),
    "same-name-module-effect-caller": ("value", 2008, "o"),
    "same-name-module-effect-caller-other": ("value", 2008, "o"),
    "effect-literal-bound-parameter": ("value", 2, "e"),
    "effect-literal-local-capture": ("value", 3, "o"),
    "procref-parameter-bound-call": ("value", 3),
    "procref-parameter-bound-call-input": ("value", 3),
    "procref-parameter-bound-call-twice": ("value", 63),
    "procref-parameter-bound-call-let": ("value", 3),
    "procref-parameter-effect-caller": ("value", 3, "o"),
    "procref-parameter-effect-caller-literal": ("value", 3, "o"),
    "procref-parameter-self-apply": ("value", 6),
    "apply1-self": ("value", 6),
    "apply1-self-bound": ("value", 8),
    "local-shadowing-captured-reference": ("value", 11),
    "local-shadowing-captured-reference-self": ("value", 5),
    "bound-argument-consumer-kept-each": ("value", 2, "o"),
    "local-captured-reference-renamed": ("value", 11),
    "local-sibling-captures-parameter": ("value", 21),
    "local-sibling-captures-parameter-q": ("value", 21),
    "local-parameter-shadows-procedure-parameter": ("value", 11),
    "local-parameter-shadows-procedure-parameter-workflow": ("value", 11),
    "local-parameter-shadows-procedure-parameter-passed": ("value", 11),
    "local-parameter-argument-passed": ("value", 11),
    "local-parameter-argument-passed-workflow": ("value", 11),
    "local-parameter-argument-passed-workflow-q": ("value", 11),
    "local-parameter-bound-let-passed": ("value", 11),
    "local-parameter-reference-passed": ("value", 7),
    "local-parameter-reference-passed-workflow": ("value", 7),
    "local-parameter-argument-reference-passed": ("value", 7),
    "local-parameter-reference-called": ("value", 7),
    "w03": ("value", 11),
    "z02": ("value", 3, "add"),
    "let-proc-capture-parameter-field-passed": ("value", 5),
    "let-proc-capture-parameter-field-rebound": ("value", 5),
    "bound-argument-consumer-parameter-procedure-renamed": ("value", 10, "ape"),
    "bound-argument-consumer-parameter-local-renamed": ("value", 10, "ape"),
    "W.nestarg.pl": ("value", 3),
    "W.nestarg.apek": ("value", 12, "apek"),
    "W.arg.pl": ("value", 3),
    "W.arg.apkr": ("value", 13),
    "W.arg.apek": ("value", 12, "apek"),
    "cross-module-local-capture-reference": ("value", 27),
    "cross-module-local-capture-reference-other": ("value", 27),
    "cross-module-local-capture-input-other": ("value", 27),
    "cross-module-local-capture-control": ("value", 7),
    "same-module-local-capture-reference": ("value", 27),
    "kept-callee-let-binds-name-input": ("value", 3, "kl"),
    "kept-callee-map-binds-name-input": ("value", [3]),
    "kept-callee-expanded-parameter": ("value", [3]),
    "t4": ("value", 19),
    "t4b": ("value", 27),
    "t2": ("value", 19),
    "c-mod-lib-local-input": ("value", 27),
    "W.arg.kmn": ("value", 3, "kmn"),
    "W.arg.ploop": ("value", 3),
    "role-model-procref-call": ("models", "haiku"),
    "role-model-procref-call-bound": ("models", "haiku"),
    "role-model-procref-call-literal": ("models", "haiku"),
    "role-model-procref-call-input": ("models", "haiku"),
    "role-model-defproc-call": ("models", "haiku"),
    "role-model-defproc-call-workflow": ("models", "haiku"),
    "role-model-defproc-call-workflow-input": ("models", "haiku"),
    "role-timeout-defproc-call": ("models", "haiku"),
    "procedure-model-defproc-call": ("models", "haiku"),
    "procedure-task-defproc-call": ("models", "haiku"),
    "procedure-record-argument-defproc-call": ("models", "haiku"),
    "workflow-call-binding-defproc-call": ("models", "haiku"),
    "command-argv-defproc-call": ("value", 1, "abku"),
    "effect-procedure-argument-defproc-call": ("value", 1, "abku"),
    "effect-procedure-argument-defproc-call-bound": ("value", 1, "abku"),
    "effect-procedure-int-argument-defproc-call": ("value", 8, "n"),
    "effect-procedure-argument-let": ("value", 1, "ab"),
    "effect-procedure-and-argument-defproc-call": ("value", 1, "t"),
    "effect-procedure-or-argument-defproc-call": ("value", 1, "t"),
    "effect-procedure-and-argument-defproc-call-input": ("value", 1, "t"),
    "effect-procedure-and-argument-defproc-call-in-let": ("value", 1, "t"),
    "effect-procedure-and-argument-defproc-call-bound": ("value", 1, "t"),
    "effect-procedure-if-condition-defproc-call": ("value", 3, "n"),
    "effect-procedure-record-argument-procref-rename": ("value", 1, "c"),
    "effect-literal-if-condition": ("value", 1, "e"),
    "effect-literal-map-body": ("value", [3, 4], "e"),
    "effect-literal-bool": ("value", 10, "e"),
    "effect-literal-cross-module": ("value", 12, "e"),
    "effect-literal-rebound": ("value", 12, "e"),
    "bound-record-field-effect": ("value", 12, "f"),
    "effect-literal-argument-bind-proc": ("value", 11, "k"),
    "effect-literal-argument-consumer-parameter": ("value", 11, "k"),
    "effect-literal-argument-consumer-computed": ("value", 11, "k"),
    "effect-literal-argument-consumer-computed-local": ("value", 16, "k"),
    "effect-literal-argument-consumer-computed-procedure": ("value", 11, "k"),
    "effect-literal-local-passed-effect-consumer": ("value", 12, "y"),
    "effect-literal-local-passed-effect-consumer-let": ("value", 12, "y"),
    "bound-literal-procedure-local-capture": ("value", 13, "f"),
    "effect-literal-argument-consumer-match-arm": ("value", 12, "k"),
    "effect-literal-local-passed-consumer-parameter": ("value", 13, "y"),
    "effect-literal-local-passed-map-consumer": ("value", [12, 4], "e", "y", "y"),
    "effect-literal-argument-bind-proc-local": ("value", 13, "y"),
    "effect-literal-local-passed-beside-uncalled-argument": ("value", 12, "y"),
    "let-proc-arm-binder-field-capture": ("value", 17),
    "let-proc-arm-binder-nested-field": ("value", 17),
    "let-proc-arm-binder-passed-effect-consumer": ("value", 17, "y"),
    "let-proc-arm-binder-nested-match": ("value", 20),
    "let-proc-arm-binder-in-procedure": ("value", 1317),
    "let-proc-arm-binder-imported-union": ("value", 17),
    "let-proc-arm-field-let-in-procedure": ("value", 17),
    "let-proc-arm-binder-hides-let": ("value", 17),
    "let-proc-arm-binder-hides-int-passed": ("value", 17),
    "let-proc-arm-binder-beside-command": ("value", 17, "e"),
    "let-proc-arm-binder-if-condition": ("value", 1),
    "let-proc-arm-binder-after-command": ("value", 17, "e"),
    "let-proc-arm-binder-beside-command-in-procedure": ("value", 17, "e"),
    "let-proc-arm-binder-loop-operand": ("value", 17, "e"),
    "let-proc-arm-binder-beside-command-hidden-at-call": ("value", 57, "e"),
    "let-proc-arm-binder-passed-beside-command": ("value", 17, "e", "y"),
    "let-proc-arm-binder-operand-hidden-at-call": ("value", 157),
    "let-proc-arm-binder-operand-hidden-at-call-passed": ("value", 157, "y"),
    "let-proc-arm-binder-hidden-at-call-tail": ("value", 57),
    "let-proc-arm-binder-in-match-subject": ("value", 17),
    "let-proc-arm-binder-two-modules": ("value", 57, "e"),
    "let-proc-arm-binder-two-modules-beside-command": ("value", 57, "e"),
    "let-proc-arm-binder-two-modules-if-condition": ("value", 1),
    "let-proc-arm-binder-two-modules-tail": ("value", 57),
    "let-proc-arm-binder-loop-state-hidden-at-call": ("value", 57, "e"),
    "let-proc-arm-binder-operand-loop-composition": ("value", 9, "e", "e"),
    "let-proc-arm-binder-if-condition-passed-other-module": ("value", 1),
    "let-proc-arm-binder-copy-in-own-arm": ("value", 1),
    "let-proc-arm-binder-copy-in-own-arm-beside-command": ("value", 47, "e", "e"),
    "let-proc-arm-binder-macro-two-modules-command-in-lib": ("value", 64, "l"),
    "let-proc-arm-binder-nested-macro-two-modules": ("value", 64, "e", "l"),
    "let-proc-arm-binder-two-modules-own-local": ("value", 105, "l"),
    "let-proc-arm-binder-two-modules-own-local-generic": ("value", 105, "l"),
    "let-proc-arm-binder-two-modules-own-local-generic-callee": ("value", 105, "l"),
    "let-proc-local-name-two-modules-generic": ("value", 67, "ape", "ape"),
    "generic-instance-local-other-module": ("value", 50),
    "generic-instance-local-other-module-passed-effect": ("value", 50, "ape"),
    "generic-instance-local-other-module-non-generic": ("value", 50),
    "local-if-match-procedure-copied-twice": ("value", 1725),
    "binder-origin-local-from-other-module-macro": ("value", 7),
    "binder-origin-same-named-files": ("value", 57, "e", "l"),
    "binder-origin-two-modules-if-condition-masked": ("value", 1, "l"),
    "let-proc-literal-binder-passed-effect-consumer": ("value", 15, "y"),
    "let-proc-literal-binder-passed-shadow": ("value", 110, "y"),
    "let-proc-literal-binder-passed-and-parameter": ("value", 16, "y"),
    "let-proc-literal-binder-passed-consumer-binds-name": ("value", 65, "y"),
    "let-proc-literal-binder-passed-input": ("value", 15, "y"),
    "let-proc-literal-binder-passed-map-consumer": ("value", [15, 7], "y", "y"),
    "let-proc-literal-binder-pure-consumer-rebinds-name": ("value", 54),
    "let-proc-literal-binder-passed-beside-consumer-parameter": ("value", 20, "y", "y"),
    "let-proc-literal-binder-imported": ("value", 15, "y"),
    "let-proc-literal-binder-imported-beside-consumer-parameter": ("value", 19, "c", "y"),
    "let-proc-literal-binder-imported-beside-consumer-parameter-input": ("value", 19, "c", "y"),
    "let-proc-literal-binder-imported-beside-library-consumer": ("value", 19, "c", "y"),
    "computed-capture-effect-consumer": ("value", 11, "ape"),
    "computed-capture-field-effect-consumer": ("value", 11, "ape"),
    "computed-capture-if-effect-consumer": ("value", 11, "ape"),
    "computed-capture-effect-consumer-in-procedure": ("value", 11, "o", "ape"),
    "computed-capture-arm-field-effect-consumer": ("value", 17, "ape"),
    "computed-capture-beside-name": ("value", 61, "ape"),
    "computed-capture-local-called": ("value", 5),
    "computed-capture-local-passed-effect-consumer": ("value", 6, "ape"),
    "computed-capture-local-passed-input": ("value", 5),
    "computed-capture-same-name-helper": ("value", 24, "ape"),
    "computed-capture-copied-consumer": ("value", 12),
    "computed-capture-macro-expanded-again": ("value", 13),
    "computed-capture-macro-in-uncalled-workflow": ("value", 13),
    "computed-capture-imported-record-via": ("value", 11, "ape"),
    "computed-capture-macro-written": ("value", 11, "ape"),
}

# The one way a frozen fact changes: an entry `row id: (new value, reason)` whose reason names the date of the
# row in the plan's ledger that records the change.
#
# `AMENDED`, for signatures and rows:
# - a known row whose signature moved while its defect stayed: the new signature, which `KNOWN` then holds.
#   An amendment may change the function of a crash or a traceback (same exception class; a traceback may
#   become a coded crash of its class) or the code of a refusal, and nothing else: a refusal that became a
#   crash, or a crash of another class, is a different defect and is not amended;
# - a deleted row: `None`.
# An entry whose row is fixed (no longer in `KNOWN`) is removed.
#
# `AMENDED_WANTED`, for wanted outcomes: the new wanted outcome of a row, known, control or pin. Stating an
# outcome where none was stated, or a value where only `builds` was, needs no entry; any other change does.
AMENDED: dict[str, tuple[tuple | None, str]] = {
    "D9-ref": (None, "2026-11-13, coordinator ruling: D9-ref's remaining outcome is E9, entered as E9-local"),
}
AMENDED_WANTED: dict[str, tuple[tuple | None, str]] = {
    "E15-missing": (("ran", 2, 0, 0, "prompt_asset_missing"),
                    "2026-11-29, run-operator-visibility T5 (design E2): `run` refuses a missing asset_file at launch"),
    "let-proc-provider-capture": (refused("prompt_value_escape"),
                                  "2026-11-30, fix of the let-proc rows: the same call outside a local is refused, as "
                                  "frontend specification §7.8 states for a provider bound into a reference over a "
                                  "procedure that is not generic; running it needs a language decision"),
}

# Rows the plan names as needing a control whatever their signature.
PAIRED = frozenset({"A2-C", "A2-G", "A2-M", "A3-path", "A3-string", "A4-abs", "A4-dotdot", "A4-symlink", "B1",
                    "B2-let", "B2-arm", "B4", "C1", "D5", "D9-name", "D9-fn", "D9-map",
                    "D11-R1", "D11-R2", "D11-R5"})

# Known row -> the control rows that exercise the guard it gets past (or, for a crash, the nearest
# spelling that works). A control is never in `KNOWN`.
CONTROLS: dict[str, tuple[str, ...]] = {
    "A2-C": ("A2-named", "A2-path"), "A2-G": ("A2-named", "A2-path"), "A2-M": ("A2-named", "A2-path"),
    "A3-path": ("A3-two-names",), "A3-string": ("A3-two-names",),
    "A4-abs": ("A4-asset-abs",), "A4-dotdot": ("A4-asset-dotdot",), "A4-symlink": ("A4-asset-symlink",),
    "B1": ("B1-two-paths",),
    "B2-let": ("B2-no-reference",), "B2-arm": ("B2-no-reference",),
    "B4": ("B4-no-caller-binding",),
    "let-proc-arm-binder-operand-hidden-at-call": ("let-proc-arm-binder-hidden-at-call-tail",),
    "let-proc-arm-binder-two-modules-tail": ("let-proc-arm-binder-two-modules",),
    "let-proc-arm-binder-operand-hidden-at-call-passed": ("let-proc-arm-binder-hidden-at-call-tail",),
    "C1": ("C1-local",),
    "D4-loop": ("D4-if", "D4-cond"), "D4-map-value": ("D4-map",), "D4-map-bound": ("D4-map",),
    "D7": ("D7-bound",), "D7-hoisted": ("D7-bound",),
    "D5": ("D5-if", "D5-arm-binder", "D5-other-variant"),
    "D9-name": ("D9-scalar-state",), "D9-fn": ("D9-scalar-state",),
    "D9-map": ("D9-scalar-state",),
    "D11-R1": ("D11-R3", "D11-R4"), "D11-R2": ("D11-R3", "D11-R4"), "D11-R5": ("D11-R3", "D11-R4"),
    "D12-entry": ("D12-declared",), "D12-literal": ("D12-declared",), "D12-name": ("D12-declared",),
    "D13": ("D13-folded",),
    "D19": ("D19-done",), "D20": ("D20-bound",),
    "E2": ("E2-parallel", "E2-pure"),
    "E6": ("E6-uncalled",),
    "E9": ("E9-direct", "E9-effect-callee", "E9-effect-caller"),
    "E23-local": ("E23-bound",), "E23-input": ("E23-bound",),
    "E24": ("E24-imported", "E24-qualified"),
    "E27": ("E27-plain-resume",),
    "E28": ("E28-invalidate-itself",),
    "T9.1-bind-proc-map-body": ("T9.1-bind-proc-map-bound-first",),
    "T9.1-bind-proc-if-condition": ("T9.1-bind-proc-outside-operand",),
    "T9.1-bind-proc-passed-computed-map": ("T9.1-bind-proc-passed-map-bound-first",),
    "T9.1-local-parameter-capture-if-literal": ("T9.1-local-if-condition",),
    "T9.1-local-parameter-capture-if-input": ("T9.1-local-if-condition",),
    "bind-proc-rebound-field": ("bind-proc-rebound-field-computed",),
    "bind-proc-effect-run-twice-through-procedure": ("bind-proc-effect-run-twice-through-procedure-bound",),
    "T9.1-bind-proc-match-subject-pure-twice": ("T9.1-bind-proc-match-subject-pure-twice-bound",),
    "match-subject-let-bound-match": ("match-subject-let-bound-match-bound",),
    "let-proc-local-calls-bind-proc-over-computed": ("let-proc-local-calls-bind-proc-over-computed-bound",),
    "T9.5-passed-kept-callee": ("T9.5-passed-kept-callee-let-name",),
    "computed-capture-kept-callee": ("T9.5-passed-kept-callee-let-name",),
    "T9.5-passed-kept-callee-workflow-ref": ("T9.5-passed-kept-callee-workflow-ref-let-name",),
    "T9.5-parameter-field-passed": ("T9.5-parameter-field-passed-let-name",),
    "bound-argument-consumer-parameter": ("bound-argument-consumer-parameter-let",),
    "bound-argument-consumer-parameter-computed": ("bound-argument-consumer-parameter-let",),
    "bound-argument-consumer-parameter-renamed": ("bound-argument-consumer-parameter-let",),
    "bind-proc-macro-computed-names": ("bind-proc-macro-computed-names-literal",),
    "T9.5-local-capture-passed": ("T9.5-local-capture-passed-literal",),
    "computed-capture-local-passed": ("T9.5-local-capture-passed-literal",),
    "E8-computed-parameter": ("E8-caller-binds-k",),
    "same-name-module-kept-callee-reads-own-parameter": ("same-name-module-kept-callee-reads-own-parameter-other",),
    "E8-same-name-module-effect": ("E8-same-name-module-local",),
    "E8-same-name-module-effect-same-module": ("E8-same-name-module-local",),
    "effect-literal-bound-parameter": ("T9.5-called-parameter",),
    "effect-literal-local-capture": ("E8-local",),
    "procref-parameter-self-apply": ("apply1-self", "apply1-self-bound"),
    "local-shadowing-captured-reference": ("local-captured-reference-renamed",),
    "local-shadowing-captured-reference-self": ("apply1-self",),
    "bound-argument-consumer-kept-each": ("E8-effect-outer",),
    "local-parameter-shadows-procedure-parameter": ("w03",),
    "local-parameter-shadows-procedure-parameter-workflow": ("w03",),
    "local-parameter-shadows-procedure-parameter-passed": ("local-captured-reference-renamed",),
    "bound-argument-consumer-parameter-procedure-renamed": ("bound-argument-consumer-parameter-let",),
    "bound-argument-consumer-parameter-local-renamed": ("bound-argument-consumer-parameter-let",),
    "role-model-procref-call": ("role-model-procref-call-bound",),
    **{row_id: (f"{row_id}-distinct",) for row_id in ("bound-argument-loop-state", "bound-argument-fn-state",
        "bound-argument-macro-loop-state", "bound-argument-arm-binder", "proc-ref-parameter-loop-state")},
}


# ---------------------------------------------------------------------------------------------
# Programs: the body of one module `m` at target 2.40, entry `run`.

def E(label: str, result, type_: str) -> str:
    return f'(command-result c :argv ("python" "c.py" "{label}" "{result}") :returns {type_})'


U = "(defunion U (A (n Int)) (B (why String)))"
SHAPE = "(defunion Shape (CIRCLE (r Int)) (SQUARE (side Int)))"
INC = "(defproc increment ((value Int)) -> Int (+ value 1))"
DBL = "(defproc dbl ((value Int)) -> Int (* value 2))"
AP = "(defproc apply1 ((f ProcRef[Int -> Int]) (v Int)) -> Int (f v))"
STEP = f"(defproc step ((n Int)) -> Int {E('step', 1, 'Int')})"
CHK = f"(defproc check ((n Int)) -> Bool {E('check', 'true', 'Bool')})"
ADD = "(defproc add ((n Int) (x Int)) -> Int (+ n x))"
ADDE = f"(defproc add ((n Int) (x Int)) -> Int {E('add', 3, 'Int')})"
APEY = f"(defproc apey ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (f x)))"
UP = '(defproc up ((s String)) -> String (string/concat s "ku"))'
ST = '(defproc st ((s String)) -> Int (command-result c :argv ("python" "c.py" s "1") :returns Int))'
STN = f"(defproc stn ((n Int)) -> Int (+ n {E('n', 1, 'Int')}))"
SB = f"(defproc sb ((b Bool)) -> Int (if b {E('t', 1, 'Int')} {E('f', 0, 'Int')}))"
CFG = "(defrecord Cfg (m String) (k Int))"
SR = '(defproc sr ((c Cfg)) -> Int (command-result c :argv ("python" "c.py" c.m "1") :returns Int))'
LITERAL_BINDER_P = "(defproc p ((v Int)) -> Int (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) (apey (proc-ref g) 10))))"
CN_V = f"(defproc cn ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('c', 0, 'Int')} (+ (f 1) v)))"
EACH = ("(defproc each ((f ProcRef[Int -> Int]) (xs List[Int])) -> Int\n"
        "    (list/length (list/map-effect ((x xs)) :max 2 (f x))))")
U_IS_A_3 = ('u={"variant":"A","n":3}',)

COMMAND = '''import os, sys
from pathlib import Path
with open("log.txt", "a", encoding="utf-8") as log:
    log.write(sys.argv[1] + "\\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(sys.argv[2], encoding="utf-8")
'''


def module(run: str, *definitions: str, name: str = "m", head: str = "(export run)") -> str:
    forms = "\n  ".join((*definitions, f"(defworkflow run {run})"))
    return f'(workflow-lisp (:language "0.1") (:target-dsl "2.41")\n  (defmodule {name}) {head}\n  {forms})\n'


@dataclass(frozen=True)
class Row:
    """One program. `source` is the text of `m.orc`, or files by path with the entry file first."""

    wanted: tuple | None
    source: str | dict[str, str]
    inputs: tuple[str, ...] = ()
    entry: str = "m::run"
    versus: str | None = None  # a second spelling: the outcome is the number of distinct digests


def row(wanted: tuple | None, run: str, *definitions: str, inputs: tuple[str, ...] = ()) -> Row:
    return Row(wanted, module(run, *definitions), inputs)


MM_B4 = "(defmacro mm (x) (let* ((f (proc-ref increment))) (f x)))"
WITH_BUMP = "(defmacro with-bump (k body) (let-proc ((bump ((x Int)) -> Int (+ x k))) body))"
LIB_W = f"(defworkflow lib-w ((n Int)) -> Int {E('libw', 7, 'Int')})"
C1_P = "(defproc p ((n Int)) -> Int :effects ((calls-workflow lib-w)) (call lib-w :n n))"
D3_VIA = ("(defproc via-cont ((f ProcRef[Int -> Int]) (xs List[Int])) -> Int\n"
          "    (loop/recur :max 3 :state 0 :on-exhausted 0\n"
          "      (fn (s) (if (= s 0) (continue (list/length (list/map-effect ((x xs)) :max 2 (f x)))) (done s)))))")
D4_MAP = f"(list/map-effect ((x (list 1 2))) :max (match u ((A a) a.n) ((B b) 1)) {E('m', 1, 'Int')})"
D7_LOOP = ("(loop/recur :max 2 :state tmp :on-exhausted s (fn (s) (if (check s) (done s) "
           "(continue (loop/recur :max 1 :state (+ s tmp) :on-exhausted u (fn (u) (done (step u))))))))")
D7_RUNS = ("step", "step", "check")
# The state starts at 5 and `:on-exhausted` is 0: a fix that exhausts the loop instead of finishing it shows.
# A loop whose body ends in a command, MAX its bound: in the `done` value of a loop in an operand, or as a map body.
INNER_LOOP = (f"(+ 1 (loop/recur ((t 0)) :max 2 :on-exhausted 0 (done (loop/recur ((u t)) :max MAX "
              f":on-exhausted {E('ex', 3, 'Int')} (done {E('i', 1, 'Int')})))))")
MAP_LOOP = (f"(list/length (list/map-effect ((x (list 1))) :max 1 (loop/recur ((u x)) :max MAX "
            f":on-exhausted {E('ex', 3, 'Int')} (done {E('i', 1, 'Int')}))))")
D9_STATE = "(loop/recur ((s (loop-state (i Int 5)))) :max 1 :on-exhausted 0 (done s.i))"
D9_FN = "(loop/recur :max 1 :state (loop-state (i Int 5)) :on-exhausted 0 (fn (s) (done s.i)))"
D9_MAP = f"(list/length (list/map-effect ((x (list 1 2))) :max 2 {E('m', 1, 'Int')}))"


def d9(body: str, call: str = "(h n)") -> str:
    return f"((n Int)) -> Int (let-proc ((h ((v Int)) -> Int {body})) {call})"


D11_VIA = ("(defproc via ((f ProcRef[Int -> Int]) (xs List[Int])) -> Int\n"
           "    (list/length (list/map-effect ((x xs)) :max 2 (f x))))")
ROLE = "(let* ((role (bind-proc (proc-ref add) :n 1))) BODY)"
ROLE_STEP = replace_exact(ROLE, "BODY", "(let-proc ((step ((x Int)) -> Int (role x))) BODY)")
# A local with an effect that captures `m`, called where REBIND is bound again (rows let-proc-alias-capture-rebound-*).
ALIAS_LOCAL = f"(let-proc ((g ((q Int)) -> Int (+ m {E('x', 0, 'Int')}))) (let* ((REBIND 100)) (g 0)))"
# A local with an effect capturing an effect's result, BODY its use (rows let-proc-effect-capture-passed-*).
EFFECT_LOCAL = f"() -> Int (let* ((v {E('e', 1, 'Int')})) (let-proc ((f ((x Int)) -> Int (+ v {E('w', 2, 'Int')}))) BODY))"
IF_CAPTURE = f"(if (> k 0) {E('e', 1, 'Int')} 2)"
IF_EFFECT_LOCAL = replace_exact(EFFECT_LOCAL.replace("() -> Int", "((k Int)) -> Int"), f"(v {E('e', 1, 'Int')})",
                                f"(v {IF_CAPTURE})")
SPIN = ("(defproc spin ((f ProcRef[Int -> Int])) -> Int (loop/recur :max 3 :state 0 :on-exhausted 0 "
        "(fn (s) (if (< s 6) (continue (+ s (f 0))) (done s)))))")
MAP_12 = "(list/length (list/map-effect ((x (list 1 2))) :max 2 CALL))"
SUB = "(defproc sub ((a Int) (b Int)) -> Int (- a b))"
# Finding T9.1: a local capturing an effect's result (BODY its use), and a `bind-proc` of `sub` over an effect.
T91_LOCAL = f"() -> Int (let* ((v {E('e', 1, 'Int')})) (let-proc ((f ((x Int)) -> Int (+ x v))) BODY))"
T91_MAP = "(list/length (list/map-effect ((y (list 1 2))) :max 2 BODY))"
T91_BIND = f"(let* ((h (bind-proc (proc-ref sub) :a {E('e', 9, 'Int')}))) CALL)"
# The fourth review of the T9.1-bind-proc-if-condition fix (2026-12-10): `bindin` binds a `bind-proc` of `sub` over an
# effect and calls it; `plainin` binds the effect with `let*`; `sube` is `sub` with an effect of its own.
BINDIN = f"(defproc bindin ((v Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a {E('i', 9, 'Int')}))) (h v)))"
# A `match` subject whose condition holds a `bind-proc` over a computed pure value, and a pure `match` of 9.
T91_MATCH_SUBJECT = ('(if (> (let* ((h (bind-proc (proc-ref sub) :a (+ 9 0)))) (h 1)) 0) (variant U A :n n) '
                     '(variant U B :why "x"))')
PURE_MATCH_9 = "(match (variant U A :n 9) ((A a) a.n) ((B b) 0))"
PLAININ = f"(defproc plainin ((v Int)) -> Int (let* ((a {E('i', 9, 'Int')})) (- a v)))"
SUBE_S = f"(defproc sube ((a Int) (b Int)) -> Int (+ (- a b) {E('s', 0, 'Int')}))"
# A reference over an effectful computed value passed to `spin` in a map body (the review of 2026-12-01), and a local
# capturing a value that reads `go`'s parameter and an effect, called in an `if` condition.
T91_SPIN_MAP = "() -> List[Int] (list/map-effect ((y (list 1 2))) :max 2 (+ (let* (BINDINGS) (spin h)) y))"
T91_GO = (f"(defproc go ((n Int)) -> Int (let* ((v (+ n {E('e', 1, 'Int')}))) "
          "(let-proc ((h ((x Int)) -> Int (+ x v))) (if (> (h n) 7) 1 0))))")
# Finding T9.5: a `bind-proc` over a computed value (VALUE), called by name in a pure procedure.
T95_P = "(defproc p ((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n VALUE))) (r v)))"
BX = "(defrecord Bx (n Int))"
ARM_V = "(defunion V (C (r Bx)) (E (why String)))"
ARM_TWO_M = ("(defproc p ((k Int)) -> Int (match (variant U A :n k) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) "
             "(L.p (proc-ref g) 40))) ((B b) 0)))")
ARM_TWO_LIB = (f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ {E('e', 0, 'Int')} (match (variant U A :n k) "
               "((A a) (+ a.n (f 10))) ((B b) 0))))")
ARM_INC = "(defproc inc ((x Int)) -> Int (+ x 1))"
ARM_Q = "(defproc q ((x Int)) -> Int (p (proc-ref inc) x))"
ARM_SND = "(defproc snd ((g2 ProcRef[Int -> Int]) (v Int)) -> Int v)"
ARM_MM = ("(defmacro mm (s h v) (match s ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (+ a.n (h (proc-ref g) v)))) "
          "((B b) 0)))")
ARM_OWN_LIB = module("() -> Int 1", U, "(defproc ap1 ((f ProcRef[Int -> Int]) (v Int)) -> Int (f v))",
                     f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ {E('l', 0, 'Int')} (match (variant U A "
                     ":n k) ((A a) (let-proc ((h ((x Int)) -> Int (+ x a.n))) (+ a.n (+ (ap1 (proc-ref h) 1) (f 10))))) "
                     "((B w) 0))))", name="lib", head="(export U p run)")
ARM_P = ("(defproc p ((k Int)) -> Int (match (variant U A :n k) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) "
         "(g 10))) ((B b) 0)))")
# Two `bind-proc`s over a field (FIELD) of `b`, with `b` bound again between them, both passed on.
REBOUND_FIELD = ("() -> Int (let* ((b (record Bx :n 3)) (r1 (bind-proc (proc-ref add) :n FIELD))) "
                 "(let* ((b (record Bx :n 100)) (r2 (bind-proc (proc-ref add) :n FIELD))) "
                 "(+ (apply1 r1 1) (* 1000 (apply1 r2 1)))))")
# A reference over a computed value (VALUE) passed to a call the expansion keeps (`each`), or captured by a local
# passed on: the closed build cannot supply the value there.
T95_KEPT = "(let* ((w (+ v 10)) (r (bind-proc (proc-ref add) :n VALUE))) CALL)"
EACHL = "(defproc eachl ((f ProcRef[Int -> Int]) (xs List[Int])) -> List[Int] (list/map-effect ((x xs)) :max 2 (f x)))"
WQ = "(defproc wq ((f ProcRef[Int -> Int]) (v Int)) -> Int (let* ((w (workflow-ref lib-w))) (f v)))"
APE = f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ (f v) {E('ape', 0, 'Int')}))"
LOCAL_P = "(defproc p FORALL((k Int)) -> Int (let* ((a k)) (let-proc ((r ((x Int)) -> Int (+ x a))) USE)))"
GENERIC_LOCAL_P = LOCAL_P.replace("FORALL(", ":forall (T) ((t T) ")
MKC = "(defmacro mkc (x) (bind-proc (proc-ref add) :n (+ x 0)))"
MKC_RUN = "() -> Int (let* (ARGS (ra (mkc A)) (rb (mkc B))) (+ (apply1 ra 1) (* 1000 (apply1 rb 1))))"
T95_LOCAL = ("(let* ((r (bind-proc (proc-ref add) :n VALUE))) (let-proc ((g ((q Int)) -> Int (r q))) "
             "(apply1 (proc-ref g) v)))")
# A reference over a computed value (VALUE) passed to `ape`, which has an effect.
CC_LET = "(let* ((r (bind-proc (proc-ref add) :n VALUE))) (ape r 7))"
# Part A of the let-proc capture binders design: a parameter of an expanded pure procedure read by a bound value.
PURE_PARAMETER = "(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) BODY))"
E8_LET = "(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) CALL))"
E8_ARGUMENT = "(defproc outer ((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n VALUE) 1))"
APK = "(defproc apk ((f ProcRef[Int -> Int]) (k Int)) -> Int (f k))"
LIB_OUTER = "(defproc outer ((f ProcRef[Int -> Int]) (k Int)) -> Int (f k))"
LIB_MAP = "(defproc outer ((f ProcRef[Int -> Int]) (k Int)) -> List[Int] (list/map-effect ((x (list k))) :max 1 (f x)))"
LIB_C6 = "(defproc outer ((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) 1))"
PROCREF_OUTER = "(defproc outer ((g ProcRef[Int -> Int]) (k Int)) -> Int BODY)"
PROCREF_CALL = "(apply1 (bind-proc (proc-ref add) :n k) (g 0))"
AP_SELF = "(defproc ap ((f ProcRef[Int -> Int]) (v Int)) -> Int (f (apply1 (bind-proc (proc-ref add) :n v) 0)))"
# A local `g` whose parameter is `m` (or `q`), in `f` over `m`, BODY its use of `r`, a reference over `f`'s `m`.
SHADOW = "(defproc f ((m Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n m))) (let-proc ((g ((P Int)) -> Int BODY)) USE)))"
SIBLINGS = "(defproc f ((m Int)) -> Int (let-proc ((g ((P Int)) -> Int (* 2 P)) (h ((x Int)) -> Int (+ x m))) USE))"
LOCAL_ARGUMENT = "(let-proc ((g ((P Int)) -> Int (apply1 (bind-proc (proc-ref add) :n P) 1))) (g 10))"
LOCAL_REFERENCE = "(let-proc ((g ((x Int)) -> Int BODY)) (g 5))"
EFFECT_OUTER = f"(defproc outer ((k Int)) -> Int (+ {E('o', 0, 'Int')} BODY))"
# Consumers that bind `k` themselves (W.*), and a procedure whose `let-proc` local captures its own parameter `k`.
PL = "(defproc pl ((f ProcRef[Int -> Int]) (v Int)) -> Int (let* ((k 1000)) (f v)))"
APKR = "(defproc apkr ((f ProcRef[Int -> Int]) (v Int)) -> Int (let* ((k 11)) (f k)))"
APEK = f"(defproc apek ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ (f k) {E('apek', 0, 'Int')}))"
NESTED_K = "(bind-proc (proc-ref apply1) :f (bind-proc (proc-ref add) :n k))"
LOCAL_OWN = ("(defproc NAME ((f ProcRef[Int -> Int]) (k Int)) -> Int "
             "(let-proc ((g ((x Int)) -> Int (+ x k))) (+ (f k) (apply1 (proc-ref g) 5))))")
LOCAL_LO = "(defproc lo ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (apply1 (proc-ref g) 5)))"
REFERENCE_OUTER = "(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) (CALLEE r 10)))"


def two(wanted: tuple, run: str, m_definitions: tuple[str, ...], lib_definitions: tuple[str, ...],
        inputs: tuple[str, ...] = (), exports: str = "outer") -> Row:
    """Files `m.orc` (importing `lib` as `L`) and `lib.orc`, entry `m::run`: two procedures of one name."""
    return Row(wanted, {"m.orc": module(run, *m_definitions, head="(import lib :as L) (export run)"),
                        "lib.orc": module("() -> Int 1", *lib_definitions, name="lib", head=f"(export {exports} run)")},
               inputs)
D12 = ("(defrecord Box (n Int))", "(defworkflow helper ((b Box)) -> Box b)",
       "(defworkflow invoke ((runner WorkflowRef[Box -> Box])) -> Box (record Box :n 1))")
D17_EFFECT = ("(defproc total ((n Int) (xs List[Int])) -> Int\n"
              f"    (list/length (list/map-effect ((x xs)) :max 2 {E('m', 1, 'Int')})))")
D17_PURE = "(defproc total ((n Int) (xs List[Int])) -> Int (list/length (list/map ((x xs)) (+ x n))))"
D17_RUN = "() -> Int (let* ((r (bind-proc (proc-ref total) :n 1))) (r (list 1 2)))"
D19_VALUE = f"(if (> n 0) (if (> n 0) {E('e', 1, 'Int')} 0) 0)"
D19 = "((n Int)) -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (if (> s 0) (done s) (EXIT VALUE)))"
D20_MK = "(defproc mkshape ((r Int)) -> Shape (variant Shape CIRCLE :r r))"
D20_SUBJECT = f"(mkshape (if (> n 0) {E('e1', 1, 'Int')} {E('e2', 2, 'Int')}))"
D20_ARMS = "((CIRCLE c) c.r) ((SQUARE s) 0)"
B7_BOX = ("(defrecord Box (n Int))", "(defworkflow c1 ((input Box)) -> Box (record Box :n (+ input.n 100)))",
          "(defworkflow c2 ((input Box)) -> Box (record Box :n (+ input.n 200)))",
          "(defproc foo ((runner WorkflowRef[Box -> Box]) (input Box)) -> Box (call runner :input input))")
B7_INC1 = "(defproc inc1 ((hook ProcRef[Box -> Box]) (input Box)) -> Box (hook (record Box :n (+ input.n 1))))"
B7_AP = "(defproc ap ((hook ProcRef[Box -> Box]) (input Box)) -> Box (hook input))"
B7_CH = "(defmacro ch (w v) (inc1 (bind-proc (proc-ref foo) :runner (workflow-ref w)) v))"
B7_RUN = ("((n Int)) -> Int (let* ((input (record Box :n n)) (a (CALL c1 input)) (b (CALL c2 input))) "
          "(+ a.n (* 1000 b.n)))")
B7_WRITTEN = "(inc1 (bind-proc (proc-ref foo) :runner (workflow-ref W)) input)"
B7_HELPER = "(defproc helper ((fixed Int) (y Int)) -> Int (+ fixed y))"
B7_APPLYI = "(defproc applyi ((hook ProcRef[Int -> Int]) (x Int)) -> Int (hook x))"
B7_BF = "(defmacro bf (k x) (applyi (bind-proc (proc-ref helper) :fixed (+ k 0)) x))"
ROLE_OVER = ("(let* (VALUE (role (bind-proc (proc-ref add) :n READ))) "
             "(let-proc ((step ((x Int)) -> Int (role x))) (step 1)))")
ADDN = f"(defproc add ((n Int) (x Int)) -> Int (let* ((z {E('add', 0, 'Int')})) (+ (+ n x) z)))"
REBOUND = "(let* ((role (bind-proc (proc-ref add) :n k))) BODY)"
REBOUND_STEP = "(let-proc ((step ((x Int)) -> Int (role x))) USE)"
REBINDERS = {
    "loop": "(loop/recur ((k 100)) :max 1 :on-exhausted 0 (done LOCAL))",
    "continue": "(loop/recur ((k 0)) :max 2 :on-exhausted 0 (if (> k 0) (done k) (continue LOCAL)))",
    "fn": "(loop/recur :max 1 :state 100 :on-exhausted 0 (fn (k) (done LOCAL)))",
    "let": "(let* ((k 100)) LOCAL)",
    "let-in-loop": "(loop/recur ((s 0)) :max 1 :on-exhausted 0 (let* ((k 100)) (done LOCAL)))",
    "arm": "(match (variant U A :n 100) ((A k) LOCAL) ((B b) 0))",
    "macro": "(bind-as k LOCAL)",
}
BIND_AS = "(defmacro bind-as (nm body) (let* ((nm 100)) body))"
IGNORE = "(defproc ignore ((f ProcRef[Int -> Int]) (v Int)) -> Int v)"


def rebound(wanted: tuple, body: str) -> Row:
    return row(wanted, "((k Int)) -> Int " + replace_exact(REBOUND, "BODY", body), ADDN, U, BIND_AS, IGNORE,
               inputs=("k=1",))
B7_FWK = "(defproc fwk ((k Int) (y Int)) -> Int (let* ((r (call c1 :input (record Box :n (+ y k))))) r.n))"
B7_U = "(defunion U (A (n Int)) (B (n Int)))"
B7_DBL = "(defun dbl ((x Int)) -> Int (* x 2))"
B7_BH = "(defproc bh ((f Bool) (y Int)) -> Int (if f (+ 1 y) (+ 7 y)))"
B7_BOXH = "(defproc boxh ((b Box) (y Int)) -> Int (+ b.n y))"
B7_WRAPH = "(defproc wraph ((w Wrap) (y Int)) -> Int (+ w.box.n (+ (* 10 (list/length w.xs)) y)))"
B7_PURE_TWICE = "((n Int)) -> Int (+ (bm 1 n) (* 100 (bm 7 n)))"
B7_TWICE = "((n Int)) -> Int (+ (bv 1 n) (* 1000 (bv 7 n)))"
B7_FWI = "(defproc fwi ((k Int) (input Box)) -> Box (call c1 :input (record Box :n (+ input.n k))))"
B7_FREE_RUN = "((n Int)) -> Int (let* ((input (record Box :n n)) (a FIRST) (c SECOND)) (+ a.n (* 1000 c.n)))"
LOOP_LOCAL_ADDING = "(let-proc ((h ((v Int)) -> Int (loop/recur ((s v)) :max 1 :on-exhausted s (done (+ s ADDEND))))) (h x))"
D23_LOCAL = "((v Int)) -> Int (loop/recur ((s v)) :max 1 :on-exhausted s (done BODY))"
D23_BOTH = ("(defproc both ((n Int)) -> Int (let-proc ((f " + replace_exact(D23_LOCAL, "BODY", "(+ s 1)") + ")\n"
            "    (g " + replace_exact(D23_LOCAL, "BODY", "(* s 10)") + ")) (+ (f n) (g n))))")
D23_MACRO = ("(defmacro with-loop (x k) (let-proc ((h "
             + replace_exact(replace_exact(D23_LOCAL, "(s v)", "(s k)"), "BODY", "s") + ")) (h x)))")
E2_COMMAND = '(command-result c :argv ("python" "c.py" "m" u.n) :returns Int)'
E4_PICK = ("(defproc pick :forall (T) ((x T))\n"
           "    :where ((T has-union-variant OK (n Int)) (T has-union-variant BAD (why String)))\n"
           "    -> Int (if (= x.variant OK) 1 0))")
E9_H = "(defproc h ((v Int)) -> Int (loop/recur ((s v)) :max 1 :on-exhausted 0 (done s)))"
E9_RUN = "((n Int)) -> Int (apply1 (proc-ref h) n)"
E18_MM = "(defmacro mm (x) (let* ((v (list x x))) (list/length (list/map ((BINDER v)) (+ BINDER 1)))))"
E23_BIND = "(apply1 (bind-proc (proc-ref add) :n NAME) 1)"
E24_VALUE = {"p": "artifacts/work/x.json"}
E24_LIB = ('(workflow-lisp (:language "0.1") (:target-dsl "2.41")\n  (defmodule m/lib) (export P Box mk)\n'
           '  (defpath P :kind relpath :under "artifacts/work" :must-exist false)\n  (defrecord Box (p P))\n'
           '  (defproc mk () -> Box (record Box :p (path/join-under P "x.json"))))\n')


BOUND_LOOP = ("(defproc count-from ((n Int) (k Int)) -> Int (loop/recur ((STATE 0)) :max 2 :on-exhausted STATE"
              " (if (> STATE k) (done STATE) (continue (+ STATE 1)))))")
BOUND_LOOP_RUN = "((k Int)) -> Int (let* ((f (bind-proc (proc-ref count-from) :n 9))) (f k))"
BOUND_FN = ("(defproc count-from ((n Int) (k Int)) -> Int (loop/recur :max 2 :state 0 :on-exhausted STATE"
            " (fn (STATE) (if (> STATE k) (done STATE) (continue (+ STATE 1))))))")
BOUND_MACRO = ("(defmacro with-state (nm body) (loop/recur ((nm 1)) :max 1 :on-exhausted 0 (done body)))",
               "(defproc count-from ((n Int) (k Int)) -> Int (with-state STATE STATE))")
# A loop elsewhere in the body sends the specialization down the route that carries the bound value by name.
BOUND_ARM = ("(defproc count-from ((n Int) (k Int)) -> Int (+ (loop/recur ((z 0)) :max 1 :on-exhausted 0 (done z))"
             " (match (variant U A :n 1) ((A STATE) (let* ((m STATE)) m.n)) ((B b) 0))))")
PROC_REF_LOOP = "(defproc ap ((f ProcRef[Int -> Int]) (v Int)) -> Int (loop/recur ((STATE v)) :max 1 :on-exhausted 0 (done STATE)))"


def c1(*definitions: str, head: str) -> dict[str, str]:
    lib = module("() -> Int 1", LIB_W, name="lib", head="(export lib-w run)")
    return {"m.orc": module("() -> Int (p 1)", *definitions, C1_P, head=head), "lib.orc": lib}


def e24(imports: str, lib: str = E24_LIB) -> Row:
    direct = module("() -> Box (mk)", name="m/direct", head=f"(import m/lib :only ({imports})) (export run)")
    return Row(value(E24_VALUE), {"m/direct.orc": direct, "m/lib.orc": lib}, entry="m/direct::run")


ROWS: dict[str, Row] = {
    # Class B: a silent wrong value or wrong callee. B2 to B5 are the one-target cut's.
    "B2-let": row(None, "() -> Int (let* ((g (proc-ref increment))) (let* ((g 5)) (g 1)))", INC),
    "B2-arm": row(None, "((u U)) -> Int (let* ((g (proc-ref increment))) (match u ((A g) (g 1)) ((B b) 0)))",
                  U, INC, inputs=U_IS_A_3),
    "B2-no-reference": row(refused("procedure_call_unknown"), "() -> Int (let* ((g 5)) (g 1))"),
    "B3": row(None, "() -> Int (let-proc ((f ((x Int)) -> Int (+ x 1))) (f 1))",
              "(defun f ((n Int)) -> Int (* n 100))"),
    "B3-print": row(None, "() -> Int (let-proc ((print ((x Int)) -> Int (+ x 100))) (print 1))"),
    "B4": row(None, "() -> Int (let* ((f (proc-ref dbl))) (+ 0 (mm 5)))", INC, DBL, MM_B4),
    "B4-no-caller-binding": row(refused("procedure_call_unknown"), "() -> Int (+ 0 (mm 5))", INC, DBL, MM_B4),
    "B5": row(None, "((n Int)) -> Int (with-bump 5 (bump n))", WITH_BUMP, inputs=("n=1",)),
    "B5-ref": row(None, "((n Int)) -> Int (with-bump 5 (apply1 (proc-ref bump) n))", AP, WITH_BUMP, inputs=("n=1",)),
    # Not fixed: specification 8.10 states that a `Bool` result accepts the strings.
    "B6": row(value(True, "strb"), "() -> Bool " + E("strb", r'\"TRUE\"', "Bool")),
    # Eleventh batch: a value bound by `bind-proc` is identified by its position and, made of stable kinds only,
    # its content, so two expansions of one template that bind different such values get two specializations.
    "B7-chain": row(value(204104), replace_exact(B7_RUN, "CALL", "ch", count=2), *B7_BOX, B7_INC1, B7_CH,
                    inputs=("n=3",)),
    "B7-ref": row(value(203103), replace_exact(B7_RUN, "CALL", "ba", count=2), *B7_BOX, B7_AP,
                  "(defmacro ba (w v) (ap (bind-proc (proc-ref foo) :runner (workflow-ref w)) v))", inputs=("n=3",)),
    "B7-deep": row(value(205105), replace_exact(B7_RUN, "CALL", "cd", count=2), *B7_BOX, B7_INC1,
                   "(defmacro cd (w v) (inc1 (bind-proc (proc-ref inc1) :hook "
                   "(bind-proc (proc-ref foo) :runner (workflow-ref w))) v))", inputs=("n=3",)),
    "B7-let": row(value(203103), replace_exact(B7_RUN, "CALL", "lb", count=2), *B7_BOX, B7_AP,
                  "(defmacro lb (w v) (let* ((g (bind-proc (proc-ref foo) :runner (workflow-ref w)))) (ap g v)))",
                  inputs=("n=3",)),
    "B7-written": row(value(204104), replace_exact(
        replace_exact(B7_RUN, "(CALL c1 input)", replace_exact(B7_WRITTEN, "W", "c1")),
        "(CALL c2 input)", replace_exact(B7_WRITTEN, "W", "c2")), *B7_BOX, B7_INC1, inputs=("n=3",)),
    "B7-same-macro": row(value(104104), replace_exact(replace_exact(B7_RUN, "c2", "c1"), "CALL", "ch", count=2),
                         *B7_BOX, B7_INC1, B7_CH, inputs=("n=3",)),
    "B7-int": row(value(1004), "((n Int)) -> Int (+ (bf 1 n) (* 100 (bf 7 n)))", B7_HELPER, B7_APPLYI, B7_BF,
                  inputs=("n=3",)),
    "B7-same-written": row(value(104104), replace_exact(
        replace_exact(B7_RUN, "(CALL c1 input)", replace_exact(B7_WRITTEN, "W", "c1")),
        "(CALL c2 input)", replace_exact(B7_WRITTEN, "W", "c1")), *B7_BOX, B7_INC1, inputs=("n=3",)),
    # Bound to `ap` directly, not through `inc1`: the same refusal (bound-value re-review, `Q-wfref-same`).
    "B7-same-ref": row(value(103103), replace_exact(
        replace_exact(B7_RUN, "(CALL c1 input)", "(ap (bind-proc (proc-ref foo) :runner (workflow-ref c1)) input)"),
        "(CALL c2 input)", "(ap (bind-proc (proc-ref foo) :runner (workflow-ref c1)) input)"),
        *B7_BOX, B7_AP, inputs=("n=3",)),
    # A bound value of another kind than the stable ones keeps the position identity alone, so two expansions of
    # one template share one specialization (bound-value re-review: conditional normalization hoists these kinds).
    "B7-macro-if": row(value(110103), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (if (> k 2) k 0)) x))", inputs=("n=3",)),
    "B7-macro-let": row(value(110104), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (let* ((z k)) (+ z 0))) x))", inputs=("n=3",)),
    "B7-macro-match": row(value(110104), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (match (variant U A :n k) ((A a) a.n) ((B b) 0))) x))", inputs=("n=3",)),
    "B7-macro-loop": row(value(110104), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (loop/recur ((s k)) :max 1 :on-exhausted s (done (+ s 0)))) x))", inputs=("n=3",)),
    "B7-macro-or": row(value(110103), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (if (or (> k 2) (> 0 1)) k 0)) x))", inputs=("n=3",)),
    "B7-macro-defun": row(value(117105), B7_TWICE, *B7_BOX, B7_FWK, B7_APPLYI, B7_U, B7_DBL,
                    "(defmacro bv (k x) (applyi (bind-proc (proc-ref fwk) :k (dbl k)) x))", inputs=("n=3",)),
    "B7-macro-if-pure": row(value(1003), "((n Int)) -> Int (+ (bf 1 n) (* 100 (bf 7 n)))", B7_HELPER, B7_APPLYI,
                            "(defmacro bf (k x) (applyi (bind-proc (proc-ref helper) :fixed (if (> k 2) k 0)) x))",
                            inputs=("n=3",)),
    # The same family, pure: a bound `not`, `and`, or a record holding a call or a `list/map` (bound-value
    # re-review, round 2). Two expansions share one specialization and both use the first expansion's value.
    "B7-macro-not-pure": row(value(1004), B7_PURE_TWICE, B7_BH, B7_APPLYI,
               "(defmacro bm (k x) (applyi (bind-proc (proc-ref bh) :f (not (> k 2))) x))", inputs=("n=3",)),
    "B7-macro-and-pure": row(value(410), B7_PURE_TWICE, B7_BH, B7_APPLYI,
               "(defmacro bm (k x) (applyi (bind-proc (proc-ref bh) :f (and (> k 2) (> 9 1))) x))", inputs=("n=3",)),
    "B7-macro-record-call-pure": row(value(1705), B7_PURE_TWICE, "(defrecord Box (n Int))", B7_BOXH, B7_DBL,
               B7_APPLYI, "(defmacro bm (k x) (applyi (bind-proc (proc-ref boxh) :b (record Box :n (dbl k))) x))",
               inputs=("n=3",)),
    "B7-macro-record-map-pure": row(value(3024), B7_PURE_TWICE, "(defrecord Box (n Int))",
               "(defrecord Wrap (box Box) (xs List[Int]))", B7_WRAPH, B7_APPLYI,
               "(defmacro bm (k x) (applyi (bind-proc (proc-ref wraph) :w (record Wrap :box (record Box :n k) "
               ":xs (list/map ((i (list 1 2))) (+ i k)))) x))", inputs=("n=3",)),
    # A bound value that reads a local keeps the position identity alone, so two expansions of a template whose
    # bound value still reads a local after substitution share one specialization: the build stops.
    "B7-free-eff": row(value(111105),
                       replace_exact(replace_exact(B7_FREE_RUN, "FIRST", "(lk 1 input)"), "SECOND", "(lk 7 input)"),
                       *B7_BOX, B7_FWI, B7_AP, "(defmacro lk (k v) (let* ((b k) (hook (bind-proc (proc-ref fwi) "
                       ":k (+ b 1)))) (ap hook v)))", inputs=("n=3",)),
    "B7-free-pure": row(value(1105), "((n Int)) -> Int (+ (lkp 1 n) (* 100 (lkp 7 n)))", B7_HELPER, B7_APPLYI,
                        "(defmacro lkp (k x) (let* ((b k) (hook (bind-proc (proc-ref helper) :fixed (+ b 1)))) "
                        "(applyi hook x)))", inputs=("n=3",)),
    "B7-free-arg": row(value(111105), replace_exact(
        replace_exact(B7_FREE_RUN, "FIRST", "(let* ((b 1)) (bk b input))"), "SECOND", "(let* ((b 7)) (bk b input))"),
                       *B7_BOX, B7_FWI, B7_AP,
                       "(defmacro bk (k v) (let* ((hook (bind-proc (proc-ref fwi) :k (+ k 1)))) (ap hook v)))",
                       inputs=("n=3",)),

    # Class C: the declared effects ceiling over an imported workflow.
    "C1": Row(refused("procedure_effect_ceiling_exceeded"),
              c1(head="(import lib :only (lib-w)) (export run)")),
    "C1-local": Row(refused("procedure_effect_ceiling_exceeded"), module("() -> Int (p 1)", LIB_W, C1_P)),

    # Class D: a crash on source the language admits.
    "D1": row(value(1005), "() -> Int (let* ((c 1000)) (+ c (let* ((c 5)) "
              "(match (variant Shape SQUARE :side 2) ((CIRCLE k) k.r) ((SQUARE s) c)))))", SHAPE),
    "D2": row(refused("effect_not_permitted"),
              "((n Int)) -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (if (> s 0) (done s) "
              f"(continue (+ (if (> n 0) {E('e', 1, 'Int')} 0) 9))))", inputs=("n=1",)),
    "D3": row(refused("effect_not_permitted"), "() -> Int (via-cont (proc-ref step) (list 1 2))", STEP, D3_VIA),
    # `:on-exhausted` is 9 and the loop finishes with 0: a fix that exhausts instead of finishing shows.
    "D4-loop": row(value(0), "((u U)) -> Int (loop/recur ((s 0)) :max (match u ((A a) a.n) ((B b) 1)) "
                   ":on-exhausted 9 (done s))", U, inputs=U_IS_A_3),
    "D4-if": row(value(0), "((n Int)) -> Int (loop/recur ((s 0)) :max (if (> n 0) 1 2) :on-exhausted 9 (done s))",
                 inputs=("n=1",)),
    "D4-cond": row(value(0), "((n Int)) -> Int (loop/recur ((s 0)) :max (cond ((> n 0) 1) (true 2)) "
                   ":on-exhausted 9 (done s))", inputs=("n=1",)),
    # A serial map's `:max (match …)` crashes where the map is a value of its own (the workflow's result, a
    # `let*` binding) and builds where the map is an operand, here of `list/length`: the control.
    "D4-map-value": row(value([1, 1], "m", "m"), f"((u U)) -> List[Int] {D4_MAP}", U, inputs=U_IS_A_3),
    "D4-map-bound": row(value(2, "m", "m"), f"((u U)) -> Int (let* ((ys {D4_MAP})) (list/length ys))",
                        U, inputs=U_IS_A_3),
    "D4-map": row(value(2, "m", "m"), f"((u U)) -> Int (list/length {D4_MAP})", U, inputs=U_IS_A_3),
    "D5": row(value(3), "((u U)) -> Int (match u ((A a) u.n) ((B b) 0))", U, inputs=U_IS_A_3),
    "D5-other-variant": row(refused("variant_ref_wrong_variant"),
                            '((u U)) -> String (match u ((A a) u.why) ((B b) "x"))', U),
    "D5-arm-binder": row(value(3), "((u U)) -> Int (match u ((A u) u.n) ((B b) 0))", U, inputs=U_IS_A_3),
    "D5-if": row(value(3), "((u U)) -> Int (if (= u.variant A) u.n 0)", U, inputs=U_IS_A_3),
    # Found by the review of TD2: a read of the subject where a binding in the arm hides the arm's binder, and a
    # name a discriminant test proves used whole. The E1 placement test of a defect inside a `continue` value uses
    # D5-binder-hidden's shape as its vehicle: a fix of this row needs another one there.
    "D5-binder-hidden": row(value(8), "((u U)) -> Int (match u ((A a) (let* ((a 5)) (+ a u.n))) ((B b) 0))",
                            U, inputs=U_IS_A_3),
    "D5-binder-hidden-match": row(value(33), "((u U) (v U)) -> Int (match u ((A a) (match v ((A a) "
                                  "(+ u.n (* 10 a.n))) ((B b) 0))) ((B b) 0))", U, inputs=(*U_IS_A_3, 'v={"variant":"A","n":3}')),
    "D5-if-whole": row(value(3), "((u U)) -> Int (if (= u.variant A) (f u) 0)", U,
                       "(defproc f ((x U)) -> Int (match x ((A a) a.n) ((B b) 0)))", inputs=U_IS_A_3),
    "D5-if-whole-return": row(BUILDS, "((u U)) -> U (if (= u.variant A) u u)", U),
    # Found by the re-review of TD1, beside the rows above and with their key, but other defects: a `match` on a
    # name a discriminant test proves; a map in a `match` subject's argument, whose result element type the
    # subject carried as written lacks.
    "D5-if-match": row(value(3), "((u U)) -> Int (if (= u.variant A) (match u ((A a) a.n) ((B b) 0)) 0)", U,
                       inputs=U_IS_A_3),
    "D20-map-argument": row(value(2), "((n Int)) -> Int (match (mkshape (list/length (list/map ((x (list 1 2))) x))) "
                            f"{D20_ARMS})", SHAPE, D20_MK, inputs=("n=1",)),
    # Found while widening the differential corpus of TD1: a pure `match` or a loop as a `match` subject, with
    # D12-literal's key. An `if` there builds.
    "D4-subject-match": row(value(3), "((u U)) -> Int (match (match u ((A a) (variant Shape CIRCLE :r a.n)) "
                            f"((B b) (variant Shape SQUARE :side 1))) {D20_ARMS})", U, SHAPE, inputs=U_IS_A_3),
    "D4-subject-loop": row(value(0), "() -> Int (match (loop/recur ((s 0)) :max 2 :on-exhausted (variant Shape SQUARE "
                           f":side 1) (done (variant Shape CIRCLE :r s))) {D20_ARMS})", SHAPE),
    # Found by the second re-review of TD1, crashing on `main` before the branch: a pure `match` in a call argument
    # of a `match` subject (not D4-subject-match, the `match` as the whole subject), and a `let-proc` subject whose
    # body is a call with an `if` argument calling the local.
    "D4-subject-argument": row(value(3), f"((u U)) -> Int (match (mkshape (match u ((A a) a.n) ((B b) 3))) {D20_ARMS})",
                               U, SHAPE, D20_MK, inputs=U_IS_A_3),
    "D20-let-proc-subject": row(value(2), "((n Int)) -> Int (match (let-proc ((f ((k Int)) -> Int (+ k 1))) "
                                f"(mkshape (if (> n 0) (f n) 2))) {D20_ARMS})", SHAPE, D20_MK, inputs=("n=1",)),
    # 4: the inner `u` is `A 1`, the workflow's is `A 3`. A fix of the crash alone returns a wrong value.
    "D6": row(value(4), "((u U)) -> Int (+ (let* ((u (variant U A :n 1))) (if (= u.variant A) u.n 0)) "
              "(if (= u.variant A) u.n 0))", U, inputs=U_IS_A_3),
    "D7": row(value(2, *D7_RUNS), f"() -> Int (let* ((tmp (step 3))) (+ tmp (let* ((tmp (step 1))) {D7_LOOP})))",
              STEP, CHK),
    # The inner `let*` bound first builds; hoisted into the outer binding list, as the plan words it, it crashes.
    "D7-bound": row(value(2, *D7_RUNS),
                    f"() -> Int (let* ((tmp (step 3)) (r (let* ((tmp (step 1))) {D7_LOOP}))) (+ tmp r))", STEP, CHK),
    "D7-hoisted": row(value(2, *D7_RUNS),
                      f"() -> Int (let* ((tmp0 (step 3)) (tmp (step 1))) (+ tmp0 {D7_LOOP}))", STEP, CHK),
    # Found by the review of the effect-capture fix (2026-12-01), fixed by it (WCC normalizes an operand by the
    # closed rules): a loop written as an operand's or a map body's value ran its body's command outside the loop,
    # also at zero rounds and before a spurious `:on-exhausted` (specification 16.3: once per loop round).
    "loop-body-effect-outside-loop": row(value(4, "ex"), "() -> Int " + replace_exact(INNER_LOOP, "MAX", "(- 1 1)")),
    "loop-body-effect-outside-loop-on-exhausted": row(value(2, "i"), "() -> Int " + replace_exact(INNER_LOOP, "MAX", "1")),
    "loop-body-effect-outside-loop-map-body": row(value(1, "ex"), "() -> Int " + replace_exact(MAP_LOOP, "MAX", "(- 1 1)")),
    "loop-body-effect-outside-loop-map-body-on-exhausted": row(value(1, "i"),
        "() -> Int " + replace_exact(MAP_LOOP, "MAX", "1")),
    # Found by the same review, fixed by it: a loop in an operand evaluates the binder form's `:state` before its
    # `:max`, and the `fn` form's operands in their written order (`main`: `:max` first in both).
    "loop-head-order-operand": row(value(2, "A", "Bs", "Bm"), f"() -> Int (+ {E('A', 1, 'Int')} (loop/recur "
        f"((s {E('Bs', 0, 'Int')})) :max {E('Bm', 2, 'Int')} :on-exhausted 0 (done (+ s 1))))"),
    "loop-head-order-operand-fn": row(value(2, "A", "Bs", "Bm"), f"() -> Int (+ {E('A', 1, 'Int')} (loop/recur "
        f":state {E('Bs', 0, 'Int')} :max {E('Bm', 2, 'Int')} :on-exhausted 0 (fn (s) (done (+ s 1)))))"),
    # Task 0b of the staged-authoring plan fixed D8 (its D1) and E7 (its D3); E8 (its D5) is refused by name.
    "D8": row(value(1), "((u U)) -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (if (= (list/length "
              "(list/map ((v (list u u))) (match v ((A a) a.n) ((B b) 0)))) 2) (done 1) (continue (+ s 1))))",
              U, inputs=U_IS_A_3),
    "D9-name": row(value(5), d9(D9_STATE), inputs=("n=1",)),
    "D9-fn": row(value(5), d9(D9_FN), inputs=("n=1",)),
    "D9-map": row(value(2, "m", "m"), d9(D9_MAP), inputs=("n=1",)),
    "D9-scalar-state": row(value(5), d9("(loop/recur ((s 5)) :max 1 :on-exhausted 0 (done s))"), inputs=("n=1",)),
    "D10": row(value(2), "() -> Int (let* ((p (proc-ref increment))) "
               "(let-proc ((f ((x Int)) -> Int (p x))) (f 1)))", INC),
    "D10-R1": row(value(2), "() -> Int " + replace_exact(ROLE_STEP, "BODY", "(step 1)"), ADD),
    "D11": row(value(2, "step", "step"), "() -> Int (let* ((g (proc-ref step))) "
               "(let-proc ((h ((n Int)) -> Int (g n))) (via (proc-ref h) (list 1 2))))", STEP, D11_VIA),
    "D11-R1": row(value(3, "add"), "() -> Int " + replace_exact(ROLE_STEP, "BODY", "(step 1)"), ADDE),
    "D11-R2": row(value(2, "add", "add"),
                  "() -> Int " + replace_exact(ROLE_STEP, "BODY", replace_exact(MAP_12, "CALL", "(step x)")), ADDE),
    "D11-R5": row(value(2, "add", "add"),
                  "() -> Int " + replace_exact(ROLE_STEP, "BODY", "(each (proc-ref step) (list 1 2))"), ADDE, EACH),
    "D11-R3": row(value(2, "add", "add"),
                  "() -> Int " + replace_exact(ROLE, "BODY", replace_exact(MAP_12, "CALL", "(role x)")), ADDE),
    "D11-R4": row(value(2, "add", "add"), "() -> Int " + replace_exact(ROLE, "BODY", "(each role (list 1 2))"),
                  ADDE, EACH),
    "D12-entry": Row(None, module("() -> Int 1", *D12, head="(export run invoke)"), entry="m::invoke"),
    "D12-literal": row(None, "() -> Box (call invoke :runner (workflow-ref helper))", *D12),
    "D12-name": row(None, "() -> Box (call invoke :runner helper)", *D12),
    "D12-declared": row(BUILDS, "() -> Int 1", *D12),
    "D13": row(refused("pure_expr_overflow"), "() -> Int 9223372036854775808"),
    "D13-folded": row(refused("pure_expr_overflow"), "() -> Int (+ 9223372036854775807 1)"),
    # Finding T8.1 of the corpus rule ledger: a list in a `match` subject (the design's D2 of staged authoring).
    "D14": row(value(1), "() -> Int (match (variant V HAS :xs (list 1)) ((HAS h) 1) ((NO n) 0))",
               "(defunion V (HAS (xs List[Int])) (NO (k Int)))"),
    # Regression pins: closed, or not reproduced in the planner's shape.
    "D15": row(BUILDS, "() -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (done (list/length "
               f'(list/map-effect ((r (list "a" "b"))) :max 2 :parallel 2 :workspace r {E("p", 1, "Int")}))))'),
    "D16": row(refused("proc_ref_literal_required"), "((n Int)) -> Int (let* ((g (if (> n 0) "
               "(proc-ref increment) (proc-ref increment)))) (g 1))", INC),
    "D17-effect": row(value(2, "m", "m"), D17_RUN, D17_EFFECT),
    "D17-pure": row(value(2), D17_RUN, D17_PURE),
    "D19": row(refused("effect_not_permitted"),
               replace_exact(replace_exact(D19, "EXIT", "continue"), "VALUE", D19_VALUE), inputs=("n=1",)),
    "D19-done": row(value(1, "e"), replace_exact(replace_exact(D19, "EXIT", "done"), "VALUE", D19_VALUE),
                    inputs=("n=1",)),
    "D20": row(value(1, "e1"), f"((n Int)) -> Int (match {D20_SUBJECT} {D20_ARMS})", SHAPE, D20_MK, inputs=("n=1",)),
    "D20-bound": row(value(1, "e1"), f"((n Int)) -> Int (let* ((shape {D20_SUBJECT})) (match shape {D20_ARMS}))",
                     SHAPE, D20_MK, inputs=("n=1",)),
    # Tenth batch: `done` where the loop body's value is not the control form itself; specification 13.1
    # refuses it.
    "D21": row(refused("loop_recur_contract_invalid"), "() -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (let* ((x (done 1))) x))"),
    # The `continue` spelling, which a mutant of the seed set reached (mutant generator Task T5).
    "D21-continue": row(refused("loop_recur_contract_invalid"), "() -> Int (loop/recur ((s 0)) :max 2 :on-exhausted s (let* ((x (continue (+ s 1)))) (done 1)))"),
    "D22": row(refused("loop_recur_contract_invalid"), "() -> Int (loop/recur ((s 0)) :max 2 :on-exhausted 0 (list (done 1)))"),
    # Eleventh batch: an inlined pure procedure gave every node of its body the site of its call, so two calls in
    # that body to different lifted locals shared one site and one target, chosen in hash-seed order.
    # Found by the call-site review; not collisions: they crash in a single use too.
    "D24": row(value(4), "((n Int)) -> Int (let* ((x n) (r (record R :k 1))) "
               + replace_exact(LOOP_LOCAL_ADDING, "ADDEND", "r.k") + ")", "(defrecord R (k Int))", inputs=("n=3",)),
    "D25": row(value(4), "((n Int)) -> Int (both n 1)", "(defproc both ((x Int) (k Int)) -> Int (let* ((kk (+ k 0))) "
               + replace_exact(LOOP_LOCAL_ADDING, "ADDEND", "kk") + "))", inputs=("n=3",)),
    # Twelfth batch (TD6 fix round 1), each a role called from a local step: over a workflow input with a pure
    # `add` (D10's shape with `:n k`); over a field read; over a `let*` name bound to a literal. The copied role is
    # the spelling `main` crashes on when written by hand inside the local. D10-rebound-*: the role reads `k`, bound
    # again between the role and the local (each binder kind; a parameter of the local; one of two roles). A copy
    # would read the inner binder, so the local keeps its capture parameters and crashes as on `main`; wanted is
    # the value the lexical binding gives, the one the renamed spelling runs to. Controls: renamed; the local never
    # referenced, referenced only by a `let*` nothing reads, or by an argument its callee ignores: `main` builds
    # each (7) with the same digest.
    "D10-input-pure": row(value(2), "((k Int)) -> Int "
                          + replace_exact(replace_exact(ROLE_OVER, "VALUE ", ""), "READ", "k"), ADD, inputs=("k=1",)),
    "D10-field": row(value(3, "add"), "((k Int)) -> Int "
                     + replace_exact(replace_exact(ROLE_OVER, "VALUE", "(r (record R :k k))"), "READ", "r.k"),
                     ADDE, "(defrecord R (k Int))", inputs=("k=1",)),
    "D10-field-pure": row(value(2), "((k Int)) -> Int "
                          + replace_exact(replace_exact(ROLE_OVER, "VALUE", "(r (record R :k k))"), "READ", "r.k"),
                          ADD, "(defrecord R (k Int))", inputs=("k=1",)),
    "D10-literal-let": row(value(3, "add"), "() -> Int "
                           + replace_exact(replace_exact(ROLE_OVER, "VALUE", "(v 10)"), "READ", "v"), ADDE),
    "D10-literal-let-pure": row(value(11), "() -> Int "
                                + replace_exact(replace_exact(ROLE_OVER, "VALUE", "(v 10)"), "READ", "v"), ADD),
    "D10-rebound-loop": rebound(value(2, "add"), replace_exact(
        REBINDERS["loop"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-continue": rebound(value(2, "add"), replace_exact(
        REBINDERS["continue"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-fn": rebound(value(2, "add"), replace_exact(
        REBINDERS["fn"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-let": rebound(value(2, "add"), replace_exact(
        REBINDERS["let"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-let-in-loop": rebound(value(2, "add"), replace_exact(
        REBINDERS["let-in-loop"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-arm": rebound(value(2, "add"), replace_exact(
        REBINDERS["arm"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-macro": rebound(value(2, "add"), replace_exact(
        REBINDERS["macro"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-parameter": rebound(value(2, "add"), "(let-proc ((step ((k Int)) -> Int (role k))) (step 1))"),
    "D10-rebound-two-roles": row(value(13, "add", "add"), "((k Int)) -> Int (let* ((v 10) (r1 (bind-proc (proc-ref add) :n k)) "
                                 "(r2 (bind-proc (proc-ref add) :n v))) (let* ((v 0)) (let-proc ((step ((x Int)) -> Int "
                                 "(+ (r1 x) (r2 x)))) (step 1))))", ADDN, inputs=("k=1",)),
    "D10-rebound-renamed": rebound(value(2, "add"), replace_exact(
        replace_exact(REBINDERS["loop"], "((k 100))", "((q 100))"),
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(step 1)"))),
    "D10-rebound-unreferenced": rebound(value(7), replace_exact(
        REBINDERS["loop"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "7"))),
    "D10-rebound-unread-binding": rebound(value(7), replace_exact(
        REBINDERS["let"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(let* ((f (proc-ref step))) 7)"))),
    "D10-rebound-ignored-argument": rebound(value(7), replace_exact(
        REBINDERS["let"],
        "LOCAL", replace_exact(REBOUND_STEP, "USE", "(ignore (proc-ref step) 7)"))),
    "D25-plain": row(value(4), "((n Int)) -> Int (pan 1 n)",
                     "(defproc pan ((k Int) (x Int)) -> Int (let-proc ((h ((v Int)) -> Int (+ v k))) (h x)))",
                     inputs=("n=3",)),
    # Found by the bound-value review; each crashes on `main` too, in a single use (D28 binds in two scopes). D26 (a
    # field of a record a `bind-proc` binds, read in a callee with an effect) fixed by the effect-literal fix.
    "D26": row(value(104), replace_exact(
               replace_exact(B7_FREE_RUN, "(c SECOND)) (+ a.n (* 1000 c.n))", ") a.n"),
               "FIRST", "(ap (bind-proc (proc-ref fw) :b (record Box :n 1)) input)"), *B7_BOX, B7_AP,
               "(defproc fw ((b Box) (input Box)) -> Box (call c1 :input (record Box :n (+ input.n b.n))))",
               inputs=("n=3",)),
    "D28": row(value(110104), replace_exact(
        replace_exact(B7_FREE_RUN, "FIRST", "(let* ((b 1) (hook (bind-proc (proc-ref fwi) :k b))) (ap hook input))"),
        "SECOND", "(let* ((b 7) (hook (bind-proc (proc-ref fwi) :k b))) (ap hook input))"),
               *B7_BOX, B7_FWI, B7_AP, inputs=("n=3",)),
    "D29": row(value([7]), "() -> List[Int] (list/map ((b (list 1))) (let* ((hook (bind-proc (proc-ref add-leading) "
               ":leading (+ b 1)))) (hook 5)))",
               "(defproc add-leading ((leading Int) (value Int)) -> Int (+ leading value))"),
    "D23": row(value(34), "((n Int)) -> Int (both n)", D23_BOTH, inputs=("n=3",)),
    # Found by Task 0b of the staged-authoring plan: a `match` arm whose value is its own binder, the variant it
    # narrowed to, used as a value of the union; the closed check refuses its type. `(variant V NO :k o.k)` builds.
    "match-arm-binder": row(value(5), "((v V)) -> Int (let* ((w (match v ((HAS h) (variant V NO :k 2)) ((NO o) o)))) "
               "(match w ((HAS h) 0) ((NO o) o.k)))", "(defunion V (HAS (xs List[Int])) (NO (k Int)))",
               inputs=('v={"variant":"NO","k":5}',)),
    # Found by the review of Task 0b: a `match` subject that is an `if` on a variant test reading a field of the
    # tested variant in a branch. Bound with `let*` first, it builds. With a list in the call of a `let-proc` local
    # in that branch it ends in another key, NO_NARROWING's.
    "D20-subject-tag": row(value(4), "((u U)) -> Int (match (if (= u.variant A) (variant V NO :k (+ u.n 1)) "
                           "(variant V NO :k 0)) ((HAS h) 0) ((NO o) o.k))", U,
                           "(defunion V (HAS (xs List[Int])) (NO (k Int)))", inputs=U_IS_A_3),
    # Found by the re-review of Task 0b: in a subject that lowers in its typechecked form (here for the list), an
    # `if` whose condition is an `and` or an `or` and whose branch is a `let-proc` form. Without the list it
    # builds; bound with `let*` first, it builds; on `main` it crashed at `_infer_expr_type` (NO_NARROWING).
    "D20-let-proc-branch": row(value(2), "((n Int)) -> Int (match (if (and (> n 0) (> n -1)) "
                               "(let-proc ((f ((k Int)) -> Shape (mkshape k))) (f 2)) "
                               f"(mkshape (list/length (list 1)))) {D20_ARMS})", SHAPE, D20_MK, inputs=("n=1",)),
    # Found by the review of Task P1 of the staged-authoring plan (2026-11-29): a `request-input` whose question is
    # a prompt application, written as a `match` subject. Bound with `let*` first, or with a literal question, it
    # builds. No value: the run would wait for an answer.
    "request-input-subject": Row(BUILDS, module(
        "((n Int)) -> Int (match (request-input (approve :number n) :returns Approval) "
        "((ANSWERED a) n) ((CANCELLED c) 0) ((EXPIRED e) 0))", "(defenum Approval YES NO)",
        '(defprompt approve (:fills (number :value Int)) -> Approval "Approve {number}?")',
        head="(import std/host :only (HostReply)) (export run)")),
    "D23-macro": row(value(705), "((n Int)) -> Int (both n)", D23_MACRO,
                     "(defproc both ((n Int)) -> Int (+ (with-loop n 5) (* 100 (with-loop n 7))))", inputs=("n=3",)),

    # Class E: a refusal of good source, a misleading code, an accepted form with no effect.
    # No wanted outcome for E1 and E2: the frontend specification 12.2 lists these reads (under a test combined
    # with `and` or `or`; in the body of a serial `list/map-effect`) as refused with `variant_ref_unproved`.
    # Whether they are defects or the rule is a design question for the dropped task TE1, not for this module.
    "E1-and": row(None, "((u U) (r Bool)) -> Int (if (and (= u.variant A) r) u.n 0)", U),
    "E1-or": row(None, "((u U) (r Bool)) -> Int (if (or (!= u.variant A) r) 0 u.n)", U),
    "E2": row(None, "((u U)) -> List[Int] (if (= u.variant A) "
              f"(list/map-effect ((y (list 1 2))) :max 2 {E2_COMMAND}) (list 0))", U),
    "E2-parallel": row(BUILDS, "((u U)) -> List[Int] (if (= u.variant A) "
                       f'(list/map-effect ((y (list "a"))) :max 2 :parallel 1 :workspace y {E2_COMMAND}) (list 0))', U),
    "E2-pure": row(BUILDS, "((u U)) -> List[Int] (if (= u.variant A) (list/map ((y (list 1 2))) (+ y u.n)) (list 0))", U),
    "E4": row(None, "((u U)) -> Int (pick u)", "(defunion U (OK (n Int)) (BAD (why String)))", E4_PICK),
    # Not fixed: reserving the names would refuse source that compiles.
    "E5-if": row(value(1), "((x Int)) -> Int (let* ((if 1)) if)", inputs=("x=0",)),
    "E5-cond": row(value(1), "((x Int)) -> Int (let* ((cond 1)) cond)", inputs=("x=0",)),
    "E5-match": row(value(1), "((x Int)) -> Int (let* ((match 1)) match)", inputs=("x=0",)),
    "E6": row(value(2), "() -> Int (fw (proc-ref increment) 1)", INC,
              "(defproc fw ((p ProcRef[Int -> Int]) (x Int)) -> Int (let* ((g p)) (g x)))"),
    "E6-uncalled": row(BUILDS, "() -> Int 1", INC,
                       "(defproc fw ((p ProcRef[Int -> Int]) (x Int)) -> Int (let* ((g p)) (g x)))"),
    "E7": row(value(2, "g", "g"), "() -> Int (list/length (list/map-effect ((x (list 1 2))) :max 2 (gstep x)))",
              f"(defproc gstep :forall (T) ((v T)) -> T (let* ((x {E('g', 1, 'Int')})) v))"),
    "E7-local": row(value(2), "() -> Int (list/length (list/map-effect ((x (list 1 2))) :max 2 "
                    "(let-proc ((h ((t Int)) -> Int (+ t 1))) (h x))))"),
    # Found by the review of Task 0b of the staged-authoring plan: a local that captures a name bound to a generic
    # call; the capture's call, already renamed to its specialization, is typed again and refused naming that name.
    "let-proc-generic-capture": row(value(6, "g"), "() -> Int (let* ((a (gstep 5))) (let-proc ((h ((x Int)) -> Int "
                                    "(+ a x))) (h 1)))",
                                    f"(defproc gstep :forall (T) ((v T)) -> T (let* ((x {E('g', 1, 'Int')})) v))"),
    # Found by the same review: a local that captures the result of a procedure with an effect and calls one.
    "let-proc-effect-capture": row(value(6, "q", "q"), "() -> Int (let* ((a (plain 5))) (let-proc ((h ((x Int)) -> "
                                   "Int (+ a (plain x)))) (h 1)))",
                                   f"(defproc plain ((x Int)) -> Int (let* ((seen {E('q', 1, 'Int')})) x))"),
    # Found by the fix of the let-proc provider rows (2026-11-30), the same on `main`: a local with an effect captures
    # `m`, bound to the name `a`; `a` is bound again between the local and its call, and the call reads that `a`.
    "let-proc-alias-capture-rebound": row(value(1, "x"), "() -> Int (let* ((a 1) (m a)) (let-proc ((g ((q Int)) -> "
                                          f"Int (+ m {E('x', 0, 'Int')}))) (let* ((a 100)) (g 0))))"),
    # Neighbours of the row above, wrong or crashing on `main` the same way and fixed with it (2026-12-01): a local
    # called directly read the expression its capture was bound to where it was called; it reads the binder. A
    # captured parameter bound again; the alias's source bound again before the local; an alias of an alias; a
    # computed binding; a field read; the rebinding by a `match` arm, by a macro's binder, in a group of locals; a
    # call before the rebinding and one after. The last, a pure local, is in the class of D25-plain and stays open.
    "let-proc-alias-capture-rebound-parameter": row(value(1, "x"), "() -> Int (f 1)",
        "(defproc f ((m Int)) -> Int " + replace_exact(ALIAS_LOCAL, "REBIND", "m") + ")"),
    "let-proc-alias-capture-rebound-before-local": row(value(1, "x"), "() -> Int (let* ((a 1) (m a)) (let* ((a 5)) "
        + replace_exact(ALIAS_LOCAL, "(let* ((REBIND 100)) (g 0))", "(g 0)") + "))"),
    "let-proc-alias-capture-rebound-chain": row(value(1, "x"), "() -> Int (let* ((a 1) (b a) (m b)) "
        + replace_exact(ALIAS_LOCAL, "(REBIND 100)", "(a 100) (b 200)") + ")"),
    "let-proc-alias-capture-rebound-expression": row(value(1, "x"), "() -> Int (let* ((a 1) (m (+ a 0))) "
        + replace_exact(ALIAS_LOCAL, "REBIND", "a") + ")"),
    "let-proc-alias-capture-rebound-field": row(value(1, "x"), "() -> Int (let* ((r (record R :k 1)) (m r.k)) "
        + replace_exact(ALIAS_LOCAL, "(REBIND 100)", "(r (record R :k 100))") + ")",
        "(defrecord R (k Int))"),
    "let-proc-alias-capture-rebound-match-arm": row(value(1, "x"), "() -> Int (let* ((a 1) (m a)) " + replace_exact(
        ALIAS_LOCAL, "(let* ((REBIND 100)) (g 0))", "(match (variant U A :n 100) ((A a) (g 0)) ((B b) 0))") + ")", U),
    "let-proc-alias-capture-rebound-macro-binder": row(value(1, "x"), "() -> Int (let* ((a 1) (m a)) "
        + replace_exact(ALIAS_LOCAL, "(let* ((REBIND 100)) (g 0))", "(bind-as a (g 0))") + ")",
        "(defmacro bind-as (nm body) (let* ((nm 100)) body))"),
    "let-proc-alias-capture-rebound-group": row(value(1, "x"), "() -> Int (let* ((a 1) (m a)) " + replace_exact(
        replace_exact(ALIAS_LOCAL, "(g ((q Int))", "(h ((q Int)) -> Int q) (g ((q Int))"), "REBIND", "a") + ")"),
    "let-proc-alias-capture-rebound-called-twice": row(value(2, "x", "x"), "() -> Int (let* ((a 1) (m a)) " + replace_exact(
        ALIAS_LOCAL, "(let* ((REBIND 100)) (g 0))", "(let* ((u (g 0)) (a 100) (w (g 0))) (+ u w))") + ")"),
    "let-proc-alias-capture-rebound-pure-parameter": row(value(1), "() -> Int (f 1)",
        "(defproc f ((m Int)) -> Int (let-proc ((g ((q Int)) -> Int (+ m q))) (let* ((m 100)) (g 0))))"),
    # Found by the same fix (2026-12-01), the same on `main`: a local with an effect that captures an effect's
    # result, passed with `proc-ref` to a procedure, runs the captured effect again (`e` twice); called by name it
    # runs once (row let-proc-effect-capture).
    "let-proc-effect-capture-passed": row(value(3, "e", "w"), f"() -> Int (let* ((v {E('e', 1, 'Int')})) (let-proc ((f "
        f"((x Int)) -> Int (+ v {E('w', 2, 'Int')}))) (apply1 (proc-ref f) 1)))", AP),
    # Found by its fix (2026-12-01), each re-running the captured effect on `main` but -in-map (refused) and
    # let-proc-effect-local-called-twice (a crash): passed twice, its call bound, passed to a procedure mapping or
    # looping over it, passed inside a map or a loop, capturing a procedure's result or two effects' results.
    "let-proc-effect-capture-passed-twice": row(value(6, "e", "w", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(+ (apply1 (proc-ref f) 1) (apply1 (proc-ref f) 2))"), AP),
    "let-proc-effect-capture-passed-bound": row(value(3, "e", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(let* ((r (apply1 (proc-ref f) 1))) (+ r 0))"), AP),
    "let-proc-effect-capture-passed-map": row(value(2, "e", "w", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(each (proc-ref f) (list 1 2))"), EACH),
    "let-proc-effect-capture-passed-map-pure": row(value(2, "e"), replace_exact(replace_exact(
        EFFECT_LOCAL, "BODY", "(each (proc-ref f) (list 1 2))"), f"(+ v {E('w', 2, 'Int')})", "(+ v x)"), EACH),
    "let-proc-effect-capture-passed-loop": row(value(6, "e", "w", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(spin (proc-ref f))"), SPIN),
    "let-proc-effect-capture-passed-in-map": row(value(2, "e", "w", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(list/length (list/map-effect ((y (list 1 2))) :max 2 (apply1 (proc-ref f) y)))"), AP),
    "let-proc-effect-capture-passed-in-loop": row(value(6, "e", "w", "w"), replace_exact(
        EFFECT_LOCAL, "BODY", "(loop/recur :max 3 :state 0 :on-exhausted 0 (fn (s) (if (< s 6) "
        "(continue (+ s (apply1 (proc-ref f) 0))) (done s))))"), AP),
    "let-proc-effect-capture-passed-procedure-result": row(value(3, "step", "w"), replace_exact(replace_exact(
        EFFECT_LOCAL, "BODY", "(apply1 (proc-ref f) 1)"), E("e", 1, "Int"), "(step 0)"), AP, STEP),
    "let-proc-effect-capture-passed-two-captures": row(value(7, "e", "u", "w"), replace_exact(replace_exact(replace_exact(
        EFFECT_LOCAL, "BODY", "(apply1 (proc-ref f) 1)"), "(+ v ", "(+ v u "),
        f"(v {E('e', 1, 'Int')})", f"(v {E('e', 1, 'Int')}) (u {E('u', 4, 'Int')})"), AP),
    # Found by the differential of that fix, on `main` too: the captured name bound to an `if` with an effect in a
    # branch; called by name the program builds and its run stops (`checked command has no argv transport`).
    # Called twice in an operand it crashed on `main` and now builds to the same stop.
    "let-proc-effect-capture-if-called": row(value(3, "e", "w"), replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), inputs=("k=1",)),
    "let-proc-effect-capture-if-called-twice": row(value(6, "e", "w", "w"), replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(+ (f 1) (f 2))"), inputs=("k=1",)),
    # Fixed with the two rows above (2026-12-01), each the same stop on `main`: the captured value a `match`, a
    # `cond` or an `if` on `and` with the effect in its condition, a `let*` with one reading `k`; the local's call
    # bound by `let*`; in a procedure.
    "let-proc-effect-capture-match-called": row(value(3, "e", "w"), replace_exact(replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), IF_CAPTURE, f"(match (variant U A :n k) ((A a) {E('e', 1, 'Int')}) ((B b) 2))"),
        U, inputs=("k=1",)),
    "let-proc-effect-capture-cond-called": row(value(3, "e", "w"), replace_exact(replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), IF_CAPTURE, f"(cond ((> k 5) 2) (else {E('e', 1, 'Int')}))"), inputs=("k=1",)),
    "let-proc-effect-capture-and-called": row(value(3, "e", "w"), replace_exact(replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), IF_CAPTURE, f"(if (and (> k 0) (> {E('e', 1, 'Int')} 0)) 1 2)"),
        inputs=("k=1",)),
    "let-proc-effect-capture-let-called": row(value(4, "e", "w"), replace_exact(replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), IF_CAPTURE, f"(let* ((z {E('e', 1, 'Int')})) (+ z k))"), inputs=("k=1",)),
    # Owed by the review of 2026-12-01 (a `ValueError` on `58ead07f`, right on `main` since 1d3af1b2): the captured
    # name bound to the result of a procedure with an effect, the local with an effect called by name.
    "let-proc-effect-capture-procedure-called": row(value(4, "e", "w"), replace_exact(replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(f 1)"), IF_CAPTURE, "(pe k)"), f"(defproc pe ((k Int)) -> Int (+ k {E('e', 1, 'Int')}))",
        inputs=("k=1",)),
    "let-proc-effect-capture-if-called-bound": row(value(3, "e", "w"), replace_exact(
        IF_EFFECT_LOCAL, "BODY", "(let* ((r (f 1))) r)"), inputs=("k=1",)),
    "let-proc-effect-capture-if-called-in-procedure": row(value(3, "e", "w"), "((k Int)) -> Int (p k)",
        "(defproc p ((k Int)) -> Int " + replace_exact(IF_EFFECT_LOCAL, "BODY", "(f 1)").removeprefix("((k Int)) -> Int ")
        + ")", inputs=("k=1",)),
    "let-proc-effect-local-called-twice": row(value(6, "e", "w", "w"), replace_exact(EFFECT_LOCAL, "BODY", "(+ (f 1) (f 2))")),
    # Found by the review of the specialization-key fix (2026-12-01): `k` bound again between two `bind-proc`s of
    # one procedure, both passed on; with the key from spelling both named one specialization, and `r2` read 3.
    "bind-proc-rebound-name-passed": row(value(101004), "() -> Int (let* ((k 3) (r1 (bind-proc (proc-ref add) :n k))) "
        "(let* ((k 100) (r2 (bind-proc (proc-ref add) :n k))) (+ (apply1 r1 1) (* 1000 (apply1 r2 1)))))", AP, ADD),
    "E8": row(value(3), "() -> Int (outer 2)", AP, ADD,
              "(defproc outer ((k Int)) -> Int (apply1 (bind-proc (proc-ref add) :n k) 1))"),
    "E9": row(value(1), E9_RUN, AP, E9_H, inputs=("n=1",)),
    "E9-local": row(value(5), d9(D9_STATE, "(apply1 (proc-ref h) n)"), AP, inputs=("n=1",)),
    "E9-direct": row(BUILDS, "((n Int)) -> Int (h n)", AP, E9_H),
    "E9-effect-callee": row(BUILDS, E9_RUN, AP, replace_exact(E9_H, "(done s)", f"(done {E('e', 4, 'Int')})")),
    "E9-effect-caller": row(BUILDS, E9_RUN, E9_H, replace_exact(AP, "(f v)", f"(let* ((w {E('w', 1, 'Int')})) (f v))")),
    # Not fixed: specification 34 states that a free name in a template resolves at the call site.
    "E10": row(value(6), "((y Int)) -> Int (uses-y)", "(defmacro uses-y () (+ y 1))", inputs=("y=5",)),
    # The one-target cut's: E11 to E13.
    "E11": row(None, "() -> Int (call child :n 2)",
               "(defmacro mk (name) (defworkflow name ((n Int)) -> Int (+ n 1)))", "(mk child)"),
    "E12": row(None, "() -> Int 1",
               '(defpath P :kind relpath :under "state" :must-exist true :must-exist-target false)'),
    "E13": Row(None, module("() -> Int (f 1)", '(defun f ((x Int)) -> (result Int :description "fmarker") x)'),
               versus=module("() -> Int (f 1)", "(defun f ((x Int)) -> Int x)")),
    # Not a defect: the binder has the name of a template local, as the program written in place has.
    "E18-macro": row(refused("list_map_binder_invalid"), "() -> Int (mm 1)",
                     replace_exact(E18_MM, "BINDER", "v", count=2)),
    "E18-in-place": row(refused("list_map_binder_invalid"),
                        "() -> Int (let* ((v (list 1 1))) (list/length (list/map ((v v)) (+ v 1))))"),
    "E18-other-binder": row(value(2), "() -> Int (mm 1)", replace_exact(E18_MM, "BINDER", "w", count=2)),
    "E19": row(value(4), "() -> Int (twice 1)",
               "(defmacro twice (a) (let-proc ((h ((x Int)) -> Int (+ x 1))) (+ (h a) (h a))))"),
    "E20": row(value(1), "() -> Int (let* ((flag false)) (mm 1))",
               "(defmacro mm (x) (let* ((flag true)) (cond (flag 1) (true 0))))"),
    "E23-local": row(value(2), "() -> Int (let* ((tmp 1)) " + replace_exact(E23_BIND, "NAME", "tmp") + ")", AP, ADD),
    "E23-input": row(value(2), "((k Int)) -> Int " + replace_exact(E23_BIND, "NAME", "k"), AP, ADD, inputs=("k=1",)),
    "E23-bound": row(value(2), "() -> Int (let* ((tmp 1) (role (bind-proc (proc-ref add) :n tmp))) (apply1 role 1))",
                     AP, ADD),
    "E24": e24("Box mk"),
    "E24-imported": e24("Box mk P"),
    "E24-qualified": e24("Box mk", replace_exact(E24_LIB, "(path/join-under P", "(path/join-under m/lib/P")),
    "E25": row(BUILDS, "() -> Int (if (= (list/length (list/map-effect "
               f'((r (list "a"))) :max 1 :parallel 1 :workspace r {E("p", 1, "Int")})) 1) 1 0)'),
    "E26": row(None, f"() -> Int (apply1 (bind-proc (proc-ref add2) :n {E('e', 1, 'Int')}) 1)", AP,
               "(defproc add2 ((n Int) (x Int)) -> Int (+ n x))"),
    # Finding T9.1 (the hoister treated a value read from its binder as code, and wrapped a `bind-proc` binding
    # in its hoisted effects). A `bind-proc` evaluates its bound value once where it is written (section 7.8): in
    # a map body once per item. The map-body `bind-proc` stayed open: on `main` it crashed (`TypeError` in
    # `_elaborate_expr_to_value`); this change turned the crash into a refusal, because the value bound beside the
    # reference has a fresh name, which moved the specialization key (finding T9.5's cause, fixed by the frozen key
    # below); `KNOWN_AT_T0` holds the refusal, as a row whose kind moved cannot be amended. The same held for
    # the computed value passed to `spin` (built and then failed at run time before the whole value was bound).
    # The `bind-proc` in an `if` condition stays refused: the typechecker's normalization of a condition does not
    # splice (spliced there, the strict pass accepted it and closed elaboration crashed), and its row guards that.
    # A local whose capture reads a procedure parameter and an effect, in a condition, stays refused (with a
    # literal argument the closed build crashes in `Renamer.ref`, the open effectful-literal class); its two rows,
    # literal and input argument, refused on `main` too, guard that narrowing.
    "T9.1-local-if-condition": row(value(1, "e"), replace_exact(T91_LOCAL, "BODY", "(if (> (f 1) 0) 1 0)")),
    "T9.1-local-map-body": row(value(2, "e"), replace_exact(T91_LOCAL, "BODY", replace_exact(
        T91_MAP, "BODY", "(f y)"))),
    "T9.1-local-map-body-bound": row(value(2, "e"), replace_exact(T91_LOCAL, "BODY", replace_exact(
        T91_MAP, "BODY", "(let* ((z (f y))) z)"))),
    "T9.1-bind-proc-operand": row(value(8, "e"), "() -> Int (+ " + replace_exact(T91_BIND, "CALL", "(h 1)") + " 0)",
                                  SUB),
    "T9.1-bind-proc-map-body": row(value(2, "e", "e"), "() -> Int " + replace_exact(
        T91_MAP, "BODY", replace_exact(T91_BIND, "CALL", "(h y)")), SUB),
    "T9.1-bind-proc-if-condition": row(value(1, "e"), "() -> Int (if (> " + replace_exact(T91_BIND, "CALL", "(h 1)")
                                       + " 0) 1 0)", SUB),
    "T9.1-bind-proc-outside-operand": row(value(8, "e"), "() -> Int " + replace_exact(T91_BIND, "CALL", "(+ (h 1) 0)"),
                                          SUB),
    "T9.1-bind-proc-map-bound-first": row(value(2, "e", "e"), "() -> Int " + replace_exact(T91_MAP, "BODY",
        f"(let* ((a {E('e', 9, 'Int')}) (h (bind-proc (proc-ref sub) :a a))) (h y))"), SUB),
    "T9.1-bind-proc-passed-computed-map": row(value([1, 8], "e", "e"), replace_exact(
        T91_SPIN_MAP, "BINDINGS", f"(h (bind-proc (proc-ref sub) :a (+ y {E('e', 1, 'Int')})))"), SUB, SPIN),
    "T9.1-bind-proc-passed-map-bound-first": row(value([1, 8], "e", "e"), replace_exact(
        T91_SPIN_MAP, "BINDINGS", f"(a (+ y {E('e', 1, 'Int')})) (h (bind-proc (proc-ref sub) :a a))"), SUB, SPIN),
    # Finding T9.5: the expansion of a pure procedure re-spans and renames a computed bound value, so the key the
    # call computed (its spelling) named no specialization row (`KeyError` in `_compile_stage3_graph`; passed on,
    # `procedure_lowering_unresolved`). Fixed by the key frozen where the `bind-proc` is typechecked (Part B of the
    # let-proc capture binders design, 2026-12-01), which also fixed the two T9.1 rows above that are open on a
    # computed value. A bound value is evaluated once, where the `bind-proc` is (section 7.8).
    "T9.5-called-computed": row(value(6), "() -> Int (p 1)", ADD, T95_P.replace("VALUE", "(+ 2 3)")),
    "T9.5-called-parameter": row(value(3), "() -> Int (p 1)", ADD, T95_P.replace("VALUE", "(+ v 1)")),
    "T9.5-called-input": row(value(6), "((a Int)) -> Int (p a)", ADD, T95_P.replace("VALUE", "(+ 2 3)"),
                             inputs=("a=1",)),
    "T9.5-called-twice": row(value(53), "() -> Int (+ (p 1) (* 10 (p 2)))", ADD, T95_P.replace("VALUE", "(+ v 1)")),
    "T9.5-caller-binds-v": row(value(3), "() -> Int (let* ((v 100)) (p 1))", ADD, T95_P.replace("VALUE", "(+ v 1)")),
    "T9.5-parameter-field": row(value(5), "() -> Int (p (record Bx :n 4))", ADD, BX,
                                "(defproc p ((b Bx)) -> Int (let* ((r (bind-proc (proc-ref add) :n b.n))) (r 1)))"),
    "E8-computed-literal": row(value(7), "() -> Int (outer 2)", AP, ADD,
                               "(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ 2 3)))) "
                               "(apply1 r k)))"),
    # Found by the review of that design (its finding 5): a field is keyed by its spelling, so the two `bind-proc`s
    # over `b.n` name one specialization and `r2` reads `r1`'s value. The frozen key is that key; open. The computed
    # spelling is keyed by position and runs right.
    "bind-proc-rebound-field": row(value(101004), REBOUND_FIELD.replace("FIELD", "b.n"), AP, ADD, BX),
    "bind-proc-rebound-field-computed": row(value(101004), REBOUND_FIELD.replace("FIELD", "(+ b.n 0)"), AP, ADD, BX),
    # Found by the fourth review of the T9.1-bind-proc-if-condition fix (2026-12-10), open on `main` and silent: a
    # `bind-proc` of a pure procedure over a call of `bindin` runs `bindin`'s effect once at the binding and once more
    # at each call of the reference (the value is right only because the stand-in answers the same each time). The
    # control binds the call's result with `let*` first; the pins, an effect bound with `let*` in the callee and a
    # base with an effect of its own, run it once.
    "bind-proc-effect-run-twice-through-procedure": row(value(7, "i"), "() -> Int (let* ((h (bind-proc (proc-ref sub) "
        ":a (bindin 1)))) (h 1))", SUB, BINDIN),
    "bind-proc-effect-run-twice-through-procedure-bound": row(value(7, "i"), "() -> Int (let* ((a (bindin 1)) "
        "(h (bind-proc (proc-ref sub) :a a))) (h 1))", SUB, BINDIN),
    "bind-proc-effect-run-twice-through-procedure-plain": row(value(7, "i"), "() -> Int (let* ((h (bind-proc "
        "(proc-ref sub) :a (plainin 1)))) (h 1))", SUB, PLAININ),
    "bind-proc-effect-run-twice-through-procedure-effect-base": row(value(7, "i", "s"), "() -> Int (let* ((h "
        "(bind-proc (proc-ref sube) :a (bindin 1)))) (h 1))", SUB, SUBE_S, BINDIN),
    # Open on `main` (its fix parked 2026-12-10): a `match` keeps its subject as written, whose `bind-proc` never gets
    # the key typecheck froze (`BindProcBinding.source_key`); the expansion of the procedure re-spans the computed
    # bound value, so the inlined copy names a specialization typecheck never made (`KeyError`). Called once, or with
    # an `if` as the bound value, the same. The control binds the subject with `let*` first.
    "T9.1-bind-proc-match-subject-pure-twice": row(value(9), "() -> Int (+ (go 4) (go 5))", U, SUB,
        "(defproc go ((n Int)) -> Int (match " + T91_MATCH_SUBJECT + " ((A a) a.n) ((B b) 0)))"),
    "T9.1-bind-proc-match-subject-pure-twice-bound": row(value(9), "() -> Int (+ (go 4) (go 5))", U, SUB,
        "(defproc go ((n Int)) -> Int (let* ((c " + T91_MATCH_SUBJECT + ")) (match c ((A a) a.n) ((B b) 0))))"),
    # Open on `main`, found beside it: a `let*` binding a pure `match` inside a `match` subject, also in a workflow and
    # without any `bind-proc` (an `if` there builds). The control binds the subject with `let*` first.
    "match-subject-let-bound-match": row(value(9), "() -> Int (match (let* ((z " + PURE_MATCH_9 + ")) "
        "(variant U A :n z)) ((A a) a.n) ((B b) 0))", U),
    "match-subject-let-bound-match-bound": row(value(9), "() -> Int (let* ((s (let* ((z " + PURE_MATCH_9 + ")) "
        "(variant U A :n z)))) (match s ((A a) a.n) ((B b) 0)))", U),
    # Open on `main`, found beside it: in a procedure, a `let-proc` local calling a `bind-proc` reference over a computed
    # value (a literal builds, so does the workflow spelling); D10's family. The control binds the value first.
    "let-proc-local-calls-bind-proc-over-computed": row(value(5), "() -> Int (go 4)", SUB,
        "(defproc go ((n Int)) -> Int (let* ((h (bind-proc (proc-ref sub) :a (+ 9 0)))) "
        "(let-proc ((w ((y Int)) -> Int (h y))) (w n))))"),
    "let-proc-local-calls-bind-proc-over-computed-bound": row(value(5), "() -> Int (go 4)", SUB,
        "(defproc go ((n Int)) -> Int (let* ((a (+ 9 0))) (let* ((h (bind-proc (proc-ref sub) :a a))) "
        "(let-proc ((w ((y Int)) -> Int (h y))) (w n)))))"),
    # Found by this fix's differential: a reference over a computed value passed to a call the expansion keeps, or
    # captured by a local passed on, reaches the closed build, which cannot supply the value (`CommandScopeContext.bind`,
    # the same in a workflow on `main`). In a pure procedure the moved key refused it; the expansion keeps that
    # refusal where the frozen key would let it through (`functions._refuse_moved_bound_value`).
    # Each call the expansion keeps is pinned where a source reaches it with a moved key: the clone that cannot be
    # copied (a map body, `eachl`) and a callee holding a workflow-ref literal (`wq`). The other kept returns are not
    # reached so: an effectful callee makes its caller effectful, so the caller is not expanded and no key moves; a
    # recursive or argument-count mismatch is refused or never selected; the generic-template and effectful-static-value
    # returns keep calls of values made where they are bound, not copied (probed 2026-12-01, none found).
    "T9.5-passed-kept-callee": row(value([23, 24]), "() -> List[Int] (p 1)", ADD, EACHL,
        "(defproc p ((v Int)) -> List[Int] " + T95_KEPT.replace("VALUE", "(* w 2)").replace("CALL", "(eachl r (list 1 2))") + ")"),
    "T9.5-passed-kept-callee-let-name": row(value([12, 13]), "() -> List[Int] (p 1)", ADD, EACHL,
        "(defproc p ((v Int)) -> List[Int] " + T95_KEPT.replace("VALUE", "w").replace("CALL", "(eachl r (list 1 2))") + ")"),
    "T9.5-passed-kept-callee-workflow-ref": row(value(23), "() -> Int (p 1)", ADD, LIB_W, WQ,
        "(defproc p ((v Int)) -> Int " + T95_KEPT.replace("VALUE", "(* w 2)").replace("CALL", "(wq r 1)") + ")"),
    "T9.5-passed-kept-callee-workflow-ref-let-name": row(value(12), "() -> Int (p 1)", ADD, LIB_W, WQ,
        "(defproc p ((v Int)) -> Int " + T95_KEPT.replace("VALUE", "w").replace("CALL", "(wq r 1)") + ")"),
    # Found by the review of this fix: a field of a renamed parameter passed on; `_refuse_bound_parameter_passed_on`
    # does not enter a field's base, and the moved key had refused it.
    "T9.5-parameter-field-passed": row(value(5), "() -> Int (p (record Bx :n 4))", ADD, AP, BX,
        "(defproc p ((b Bx)) -> Int (let* ((r (bind-proc (proc-ref add) :n b.n))) (apply1 r 1)))"),
    "T9.5-parameter-field-passed-let-name": row(value(5), "() -> Int (p (record Bx :n 4))", ADD, AP, BX,
        "(defproc p ((b Bx)) -> Int (let* ((w b.n) (r (bind-proc (proc-ref add) :n w))) (apply1 r 1)))"),
    # An argument-position `bind-proc` over a computed value reading a local: the `E23` class (its values are not
    # typed); on `main` the moved key refused it first.
    "T9.5-argument-computed-let-name": row(value(23), "() -> Int (p 1)", ADD, AP,
        "(defproc p ((v Int)) -> Int (let* ((w (+ v 10))) (apply1 (bind-proc (proc-ref add) :n (* w 2)) v)))"),
    "T9.5-local-capture-passed": row(value(6), "() -> Int (p 1)", ADD, AP,
                                     "(defproc p ((v Int)) -> Int " + T95_LOCAL.replace("VALUE", "(+ 2 3)") + ")"),
    "T9.5-local-capture-passed-literal": row(value(6), "() -> Int (p 1)", ADD, AP,
                                             "(defproc p ((v Int)) -> Int " + T95_LOCAL.replace("VALUE", "5") + ")"),
    "computed-capture-kept-callee": row(value([23, 24]), "((v Int)) -> List[Int] " + T95_KEPT.replace(
        "VALUE", "(* w 2)").replace("CALL", "(eachl r (list 1 2))"), ADD, EACHL, inputs=("v=1",)),
    # Found by the review of this fix, open on `main`: an argument-position `bind-proc` passed to `ape` reads `ape`'s
    # own parameter `v` instead of the workflow's (its values are not typed, `E23`); `ape`'s parameter renamed, it
    # is refused `name_unknown`; bound by `let*` first, it is right.
    "bound-argument-consumer-parameter": row(value(10, "ape"), "((v Int)) -> Int (ape (bind-proc (proc-ref add) :n v) 7)",
                                             ADD, APE, inputs=("v=3",)),
    "bound-argument-consumer-parameter-computed": row(value(11, "ape"),
        "((v Int)) -> Int (ape (bind-proc (proc-ref add) :n (+ v 1)) 7)", ADD, APE, inputs=("v=3",)),
    "bound-argument-consumer-parameter-renamed": row(value(10, "ape"),
        "((v Int)) -> Int (ape (bind-proc (proc-ref add) :n v) 7)", ADD, APE.replace("(v Int)", "(z Int)").replace(
            "(f v)", "(f z)"), inputs=("v=3",)),
    "bound-argument-consumer-parameter-let": row(value(10, "ape"),
        "((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n v))) (ape r 7))", ADD, APE, inputs=("v=3",)),
    # Found by the review of this fix, open on `main`: a computed value over a macro's name argument is keyed by the
    # template's position alone (its content reads a name), so two expansions share one specialization and `rb`
    # reads `ra`'s value; over literals the content splits them.
    "bind-proc-macro-computed-names": row(value(11002), MKC_RUN.replace("ARGS", "(a 1) (b 10)").replace(
        "A)", "a)").replace("B)", "b)"), ADD, AP, MKC),
    "bind-proc-macro-computed-names-literal": row(value(11002), MKC_RUN.replace("ARGS ", "").replace(
        "A)", "1)").replace("B)", "10)"), ADD, AP, MKC),
    "computed-capture-local-passed": row(value(6), "((v Int)) -> Int " + T95_LOCAL.replace("VALUE", "(+ 2 3)"), ADD, AP,
                                         inputs=("v=1",)),
    # The fix of 2026-12-08: a reference over a computed value whose bound value reads a binder of its creator that
    # the expanded consumer does not bind keeps its call, and the closed build evaluates the value where it was
    # bound (as for an effect); a workflow local's captured reference reads its own `bind-proc` form. Each crashed
    # on `main` (`CommandScopeContext.bind`) but the pin `computed-capture-beside-name`, which built.
    "computed-capture-effect-consumer": row(value(11, "ape"), "((v Int)) -> Int " + CC_LET.replace("VALUE", "(+ v 1)"),
                                            ADD, APE, inputs=("v=3",)),
    "computed-capture-field-effect-consumer": row(value(11, "ape"), "((v Int)) -> Int (let* ((b (record Bx :n (+ v 1)))) "
                                                  + CC_LET.replace("VALUE", "b.n") + ")", ADD, APE, BX, inputs=("v=3",)),
    "computed-capture-if-effect-consumer": row(value(11, "ape"), "((v Int)) -> Int " + CC_LET.replace(
        "VALUE", "(if (> v 0) (+ v 1) 0)"), ADD, APE, inputs=("v=3",)),
    "computed-capture-effect-consumer-in-procedure": row(value(11, "o", "ape"), "() -> Int (o 3)", ADD, APE,
        f"(defproc o ((v Int)) -> Int (+ {E('o', 0, 'Int')} " + CC_LET.replace("VALUE", "(+ v 1)") + "))"),
    "computed-capture-arm-field-effect-consumer": row(value(17, "ape"), "() -> Int (match (variant U A :n 7) ((A a) "
        + CC_LET.replace("VALUE", "a.n").replace(" 7)", " 10)") + ") ((B b) 99))", U, ADD, APE),
    "computed-capture-beside-name": row(value(61, "ape"), "((v Int)) -> Int (let* ((u (+ v 1)) (r (bind-proc "
        "(proc-ref add2) :a u :b (+ u 1)))) (ape r 7))", APE,
        "(defproc add2 ((a Int) (b Int) (x Int)) -> Int (+ a (+ (* 10 b) x)))", inputs=("v=3",)),
    "computed-capture-local-called": row(value(5), "((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ v 3)))) "
        "(let-proc ((g ((q Int)) -> Int (r q))) (g v)))", ADD, inputs=("v=1",)),
    # The local of computed-capture-local-passed with a bound value that reads an input (fixed), and passed to a
    # procedure with an effect (open: a crash on both trees).
    "computed-capture-local-passed-effect-consumer": row(value(6, "ape"), "((v Int)) -> Int " + T95_LOCAL.replace(
        "VALUE", "(+ 2 3)").replace("apply1", "ape"), ADD, APE, inputs=("v=1",)),
    # Open, a crash on both trees: the consumer `hm` calls the reference, copies in `L.o`, whose parameter has the
    # identity of the creator `o`'s (`BindingIdentity` names no module), and calls it again. After the copy the
    # creator's binder counts as present, so the second call is not kept and keeps `main`'s crash; read as absent,
    # it would be kept (and here run right), but a binder that another module's copy binds is not told apart.
    "computed-capture-same-name-helper": two(value(24, "ape"), "() -> Int (o 3)", (BX, ADD,
        f"(defproc hm ((f ProcRef[Int -> Int]) (z Int)) -> Int (+ (f z) (+ (L.o z) (+ (f 1) {E('ape', 0, 'Int')}))))",
        "(defproc o ((v Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n (+ v 1)))) (hm r 7)))"),
        (BX, ADD, "(defproc o ((v Int)) -> Int (let* ((t (+ v 1)) (b (record Bx :n v)) (u (* v 2))) "
                  "(+ t (- b.n v))))"), exports="Bx add o"),
    # Pins found by the review of the fix (2026-12-08), each right on `main`: the consumer `pv` is copied into its
    # caller (only a body no call copies keeps the call), and the creator is a macro expanded again in a procedure
    # nothing calls.
    "computed-capture-copied-consumer": row(value(12), "((v Int)) -> Int " + CC_LET.replace("VALUE", "(+ v 1)").replace(
        "(ape r 7)", "(pv r 7)"), ADD, "(defproc apply1 ((f ProcRef[Int -> Int]) (z Int)) -> Int (f z))",
        "(defproc pv ((g ProcRef[Int -> Int]) (w Int)) -> Int (apply1 g w))", inputs=("v=4",)),
    "computed-capture-macro-expanded-again": row(value(13), "() -> Int (p1 4)", ADD,
        "(defproc apply1 ((f ProcRef[Int -> Int]) (z Int)) -> Int (f z))",
        "(defmacro use (h k) (let* ((t (+ k 1)) (r (bind-proc (proc-ref add) :n (+ t 1)))) (h r 7)))",
        "(defproc p1 ((v Int)) -> Int (use apply1 v))", "(defproc p2 ((v Int)) -> Int (+ 1 (use apply1 v)))"),
    # The template expanded again in a workflow nothing calls: the expansions share one specialization, so that
    # workflow's bound value names `p1`'s macro binder; a binder a macro introduced never counts as absent.
    "computed-capture-macro-in-uncalled-workflow": row(value(13), "() -> Int (p1 4)", ADD,
        "(defproc apply1 ((f ProcRef[Int -> Int]) (z Int)) -> Int (f z))",
        "(defmacro use (k) (let* ((t (+ k 1)) (r (bind-proc (proc-ref add) :n (+ t 1)))) (apply1 r 7)))",
        "(defproc p1 ((v Int)) -> Int (use v))", "(defworkflow w2 ((v Int)) -> Int (use v))"),
    # Open, refused on both trees: a record of an imported type (`L.Bx`) bound by the entry module, passed through
    # `L.via` (copied) to `L.ape`. The copy into `lib` cannot name `L.Bx`; a kept call there stops in the closed build
    # (`Builder._prepare_reference_capture`), so the value is copied as before.
    "computed-capture-imported-record-via": two(value(11, "ape"), "((v Int)) -> Int (let* ((r (bind-proc "
        "(proc-ref L.addb) :b (record L.Bx :n (+ v 1))))) (L.via r 7))", (BX,), (BX,
        "(defproc addb ((b Bx) (x Int)) -> Int (+ b.n x))", APE.replace("(v Int)", "(z Int)").replace("(f v)", "(f z)"),
        "(defproc via ((g ProcRef[Int -> Int]) (w Int)) -> Int (ape g w))"), inputs=("v=3",), exports="Bx addb ape via"),
    # Open, a crash on both trees: computed-capture-effect-consumer with the `bind-proc` written by a macro. A
    # macro-written `bind-proc` is copied as before, not kept (computed-capture-macro-in-uncalled-workflow).
    "computed-capture-macro-written": row(value(11, "ape"), "((v Int)) -> Int (use v)", ADD, APE,
        "(defmacro use (k) (let* ((r (bind-proc (proc-ref add) :n (+ k 1)))) (ape r 7)))", inputs=("v=3",)),
    "computed-capture-local-passed-input": row(value(5), "((v Int)) -> Int " + T95_LOCAL.replace("VALUE", "(+ v 3)"),
                                               ADD, AP, inputs=("v=1",)),
    # Part A of the let-proc capture binders design (2026-12-01): while a pure procedure's body is expanded, the
    # binder of each parameter (keyed by the base definition that owns it) maps to its fresh name, and a bound
    # value naming that binder where nothing else binds it reads the fresh name. Fixed with
    # let-proc-alias-capture-rebound-pure-parameter, E8 and E23-input above.
    "let-proc-alias-capture-rebound-pure-parameter-arm": row(value(1), "() -> Int (f 1)", U, PURE_PARAMETER.replace(
        "BODY", "(match (variant U A :n 100) ((A m) (g 0)) ((B b) 7))")),
    "let-proc-alias-capture-rebound-pure-parameter-nested": row(value(1), "() -> Int (f2 1)", PURE_PARAMETER.replace(
        "BODY", "(let* ((m 100)) (g 0))"), "(defproc f2 ((m Int)) -> Int (f m))"),
    "let-proc-alias-capture-rebound-pure-parameter-twice": row(value(21), "() -> Int (+ (f 1) (* 10 (f 2)))",
        PURE_PARAMETER.replace("BODY", "(let* ((m 100)) (g 0))")),
    "let-proc-alias-capture-rebound-pure-parameter-input": row(value(1), "((n Int)) -> Int (f n)",
        PURE_PARAMETER.replace("BODY", "(let* ((m 100)) (g 0))"), inputs=("n=1",)),
    "let-proc-alias-capture-rebound-pure-parameter-caller-binds-m": row(value(1), "() -> Int (let* ((m 50)) (f 1))",
        PURE_PARAMETER.replace("BODY", "(let* ((m 100)) (g 0))")),
    "let-proc-alias-capture-rebound-pure-parameter-loop": row(value(1), "() -> Int (f 1)", PURE_PARAMETER.replace(
        "BODY", "(loop/recur ((m 100)) :max 1 :on-exhausted 0 (done (g 0)))")),
    "let-proc-alias-capture-rebound-pure-parameter-let-alias": row(value(1), "() -> Int (f 1)",
        "(defproc f ((m Int)) -> Int (let* ((a m)) (let-proc ((g ((q Int)) -> Int (+ a q))) (let* ((m 100)) (g 0)))))"),
    "let-proc-alias-capture-rebound-pure-parameter-same-name-module": two(value(101), "() -> Int (f 1)",
        (PURE_PARAMETER.replace("BODY", "(L.f (proc-ref g) 10)"),),
        ("(defproc f ((h ProcRef[Int -> Int]) (m Int)) -> Int (let* ((m 100)) (h m)))",), exports="f"),
    "E8-let": row(value(3), "() -> Int (outer 2)", AP, ADD, E8_LET.replace("CALL", "(apply1 r 1)")),
    "E8-local": row(value(3), "() -> Int (outer 2)", AP,
                    "(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (apply1 (proc-ref g) 1)))"),
    "E8-twice": row(value(63), "() -> Int (+ (outer 2) (* 10 (outer 5)))", AP, ADD,
                    E8_LET.replace("CALL", "(apply1 r 1)")),
    "E8-caller-binds-k": row(value(3), "() -> Int (let* ((k 100)) (outer 2))", AP, ADD,
                             E8_ARGUMENT.replace("VALUE", "k")),
    "E8-consumer-parameter-k": row(value(12), "() -> Int (outer 2)", ADD, APK,
                                   "(defproc outer ((k Int)) -> Int (apk (bind-proc (proc-ref add) :n k) 10))"),
    "E8-consumer-parameter-k-rebound": row(value(13), "() -> Int (outer 2)", ADD,
        APK.replace("(f k)", "(let* ((k 11)) (f k))"),
        "(defproc outer ((k Int)) -> Int (apk (bind-proc (proc-ref add) :n k) 10))"),
    # Open: a computed value written in a `bind-proc` argument is not typed there (`E23`, T9.2) and carries no
    # binder, so the map cannot read it; refused as on `main`.
    "E8-computed-parameter": row(value(4), "() -> Int (let* ((k 100)) (outer 2))", AP, ADD,
                                 E8_ARGUMENT.replace("VALUE", "(+ k 1)")),
    "E8-effect-outer": row(value(3, "o"), "() -> Int (outer 2)", AP, ADD,
                           EFFECT_OUTER.replace("BODY", E23_BIND.replace("NAME", "k"))),
    "E8-effect-outer-input": row(value(3, "o"), "((a Int)) -> Int (outer a)", AP, ADD,
                                 EFFECT_OUTER.replace("BODY", E23_BIND.replace("NAME", "k")), inputs=("a=2",)),
    "E8-self-apply": row(value(3), "() -> Int (let* ((v 100)) (outer 2))", AP, ADD,
        "(defproc outer ((v Int)) -> Int (let* ((r (bind-proc (proc-ref apply1) :f (bind-proc (proc-ref add) :n v)))) "
        "(apply1 r 1)))"),
    "E8-effect-consumer-input": row(value(3, "ape"), "((a Int)) -> Int (outer a)", APE, ADD,
                                    E8_LET.replace("CALL", "(ape r 1)"), inputs=("a=2",)),
    # A reference over a parameter passed to a call the expansion keeps: the callee is lowered on its own and would
    # read a visible binder of equal identity (`c13` below); refused as on `main`.
    "E8-map": row(refused("proc_ref_binding_parameter_unsupported"), "() -> Int (outer 2)", EACH, ADD,
                  E8_LET.replace("CALL", "(each r (list 1 2))")),
    "E8-same-name-module": two(value(12), "() -> Int (outer 2)", (ADD, E8_LET.replace("CALL", "(L.outer r 10)")),
                               (LIB_OUTER,)),
    "E8-same-name-module-local": two(value(12), "() -> Int (outer 2)",
        ("(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x k))) (L.outer (proc-ref g) 10)))",),
        (LIB_OUTER,)),
    "E8-same-name-module-consumer": two(value(2008), "() -> Int (outer 2)",
                                        ("(defproc outer ((k Int)) -> Int (+ (* 1000 k) (L.outer 7)))",), (ADD, AP, LIB_C6)),
    "E8-same-name-module-kept": two(refused("proc_ref_binding_parameter_unsupported"), "() -> List[Int] (outer 2)",
        (ADD, E8_LET.replace("-> Int", "-> List[Int]").replace("CALL", "(L.outer r 10)")), (LIB_MAP,)),
    # Open on `main`: a callee the expansion keeps (`lib::outer`, its map body lowered on its own) reads the value
    # passed by `m::outer` through its own parameter `k`, a visible binder of equal identity (the follow-on of the
    # design: owners in the closed build). The `lib::other` spelling is right.
    "same-name-module-kept-callee-reads-own-parameter": two(value([12], "o"), "((a Int)) -> List[Int] (outer a)",
        (ADD, f"(defproc outer ((k Int)) -> List[Int] (let* ((o {E('o', 0, 'Int')}) (r (bind-proc (proc-ref add) :n k))) "
              "(L.outer r 10)))"), (LIB_MAP,), inputs=("a=2",)),
    "same-name-module-kept-callee-reads-own-parameter-other": two(value([12], "o"), "((a Int)) -> List[Int] (outer a)",
        (ADD, f"(defproc outer ((k Int)) -> List[Int] (let* ((o {E('o', 0, 'Int')}) (r (bind-proc (proc-ref add) :n k))) "
              "(L.other r 10)))"), (LIB_MAP.replace("defproc outer", "defproc other"),), inputs=("a=2",),
        exports="other"),
    # A local capturing `k` in an `m::outer` with an effect, called with a literal, passed to the pure `lib::outer` (and
    # to a consumer of the same module); a crash until the effect-literal fix.
    "E8-same-name-module-effect": two(value(12, "o"), "() -> Int (outer 2)", (EFFECT_OUTER.replace(
        "BODY", "(let-proc ((g ((x Int)) -> Int (+ x k))) (L.outer (proc-ref g) 10))"),), (LIB_OUTER,)),
    "E8-same-name-module-effect-same-module": row(value(12, "o"), "() -> Int (outer 2)", APK, EFFECT_OUTER.replace(
        "BODY", "(let-proc ((g ((x Int)) -> Int (+ x k))) (apk (proc-ref g) 10))")),
    "same-name-module-effect-caller": two(value(2008, "o"), "((a Int)) -> Int (outer a)",
        (EFFECT_OUTER.replace("BODY", "(+ (* 1000 k) (L.outer 7))"),), (ADD, AP, LIB_C6), inputs=("a=2",)),
    "same-name-module-effect-caller-other": two(value(2008, "o"), "((a Int)) -> Int (outer a)",
        (EFFECT_OUTER.replace("BODY", "(+ (* 1000 k) (L.other 7))"),),
        (ADD, AP, LIB_C6.replace("defproc outer", "defproc other")), inputs=("a=2",), exports="other"),
    # A procedure with an effect, called with a literal, whose body reads its parameter through a reference called by
    # name or a local's capture: the capture read the erased parameter by name (`closed/names.py:Renamer.ref`) until
    # the effect-literal fix (2026-12-07).
    "effect-literal-bound-parameter": row(value(2, "e"), "() -> Int (p 1)", ADD, "(defproc p ((v Int)) -> Int "
        f"(+ {E('e', 0, 'Int')} (let* ((r (bind-proc (proc-ref add) :n v))) (r 1))))"),
    "effect-literal-local-capture": row(value(3, "o"), "() -> Int (outer 2)", EFFECT_OUTER.replace(
        "BODY", "(let-proc ((g ((x Int)) -> Int (+ x k))) (g 1))")),
    # Found by the differential of the effect-literal fix: its neighbours, fixed with it (an `if` condition, a map
    # body, a `Bool` literal, a callee of another module, the parameter's name bound again after the `bind-proc`,
    # and a record a `bind-proc` binds read by field in a callee with an effect, row D26's class).
    "effect-literal-if-condition": row(value(1, "e"), "() -> Int (p 2)", ADD, "(defproc p ((v Int)) -> Int "
        f"(+ {E('e', 0, 'Int')} (let* ((r (bind-proc (proc-ref add) :n v))) (if (> (r 10) 11) 1 0))))"),
    "effect-literal-map-body": row(value([3, 4], "e"), "() -> List[Int] (p 2)", "(defproc p ((v Int)) -> List[Int] "
        f"(let* ((z {E('e', 0, 'Int')})) (list/map ((q (list/map ((y (list 1 2))) "
        "(let-proc ((g ((x Int)) -> Int (+ x v))) (g y))))) (+ q z))))"),
    "effect-literal-bool": row(value(10, "e"), "() -> Int (p true)", "(defproc p ((v Bool)) -> Int "
        f"(+ {E('e', 0, 'Int')} (let-proc ((g ((x Int)) -> Int (if v x 0))) (g 10))))"),
    "effect-literal-cross-module": Row(value(12, "e"), {
        "m.orc": module("() -> Int (L.p 2)", head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", ADD, "(defproc p ((v Int)) -> Int "
                          f"(+ {E('e', 0, 'Int')} (let* ((r (bind-proc (proc-ref add) :n v))) (r 10))))",
                          name="lib", head="(export p run)")}),
    "effect-literal-rebound": row(value(12, "e"), "() -> Int (p 2)", ADD, "(defproc p ((v Int)) -> Int "
        f"(+ {E('e', 0, 'Int')} (let* ((r (bind-proc (proc-ref add) :n v)) (v 100)) (r 10))))"),
    "bound-record-field-effect": row(value(12, "f"), "() -> Int (w 3)", "(defrecord Box (n Int))",
        f"(defproc fw ((b Box) (x Int)) -> Int (+ {E('f', 0, 'Int')} (+ x b.n)))",
        "(defproc w ((k Int)) -> Int (let* ((h (bind-proc (proc-ref fw) :b (record Box :n 2)))) (h 10)))"),
    # Open: an argument `bind-proc` over the literal parameter keeps its crash (the fix leaves its capture a name
    # read, so a consumer with a parameter of the same name does not read its own binding, row
    # bound-argument-consumer-parameter); with that consumer's own `bind-proc` over its literal parameter, the
    # crash the fix removes would reveal that row's wrong value (15 for 11; `main` crashed), so it is refused.
    "effect-literal-argument-bind-proc": row(value(11, "k"), "() -> Int (o 3)", ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} (+ (f 1) v)))",
        "(defproc o ((v Int)) -> Int (ape (bind-proc (proc-ref add) :n v) 7))"),
    "effect-literal-argument-consumer-parameter": row(value(11, "k"),
        "((v Int)) -> Int (ape (bind-proc (proc-ref add) :n v) 7)", ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} "
        "(let* ((r (bind-proc (proc-ref add) :n v))) (+ (f 1) (r 0)))))", inputs=("v=3",)),
    # Found by the review of the effect-literal fix: the same consumer given an argument `bind-proc` whose bound value
    # is computed from the caller's name (in the workflow, with a `let-proc` local in the consumer and a caller's
    # `let*` name, and in a procedure called with an input), refused like the bare name.
    "effect-literal-argument-consumer-computed": row(value(11, "k"),
        "((v Int)) -> Int (ape (bind-proc (proc-ref add) :n (+ v 0)) 7)", ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} "
        "(let* ((r (bind-proc (proc-ref add) :n v))) (+ (f 1) (r 0)))))", inputs=("v=3",)),
    "effect-literal-argument-consumer-computed-local": row(value(16, "k"),
        "() -> Int (let* ((v 3)) (ape (bind-proc (proc-ref add) :n (+ v 5)) 7))", ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} "
        "(let-proc ((g ((y Int)) -> Int (+ y v))) (+ (f 1) (g 0)))))"),
    "effect-literal-argument-consumer-computed-procedure": row(value(11, "k"), "((a Int)) -> Int (o a)", ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} "
        "(let* ((r (bind-proc (proc-ref add) :n v))) (+ (f 1) (r 0)))))",
        "(defproc o ((v Int)) -> Int (ape (bind-proc (proc-ref add) :n (* v 1)) 7))", inputs=("a=3",)),
    # A local capturing the literal parameter, passed with `proc-ref` to a procedure with an effect (fixed 2026-12-07:
    # a local's reference reads the literal as when bound with `let*` first, the control `-let`).
    "effect-literal-local-passed-effect-consumer": row(value(12, "y"), "() -> Int (p 2)",
        f"(defproc apey ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (f x)))",
        "(defproc p ((v Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x v))) (apey (proc-ref g) 10)))"),
    "effect-literal-local-passed-effect-consumer-let": row(value(12, "y"), "() -> Int (p 2)",
        f"(defproc apey ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (f x)))",
        "(defproc p ((v Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x v))) "
        "(let* ((h (proc-ref g))) (apey h 10))))"),
    # Found by the differential of that fix: the consumer's parameter has the captured name (the local is read by its
    # binder, not by name), and a procedure with an effect passing the local to one that maps it in
    # `list/map-effect`; both crashed on `main`.
    "effect-literal-local-passed-consumer-parameter": row(value(13, "y"), "() -> Int (p 2)",
        f"(defproc apey ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('y', 0, 'Int')} (+ (f 1) v)))",
        "(defproc p ((v Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x v))) (apey (proc-ref g) 10)))"),
    "effect-literal-local-passed-map-consumer": row(value([12, 4], "e", "y", "y"), "() -> List[Int] (p 2)",
        "(defproc mapy ((f ProcRef[Int -> Int]) (x Int)) -> List[Int] (list/map-effect ((y (list x 2))) :max 2 "
        f"(+ {E('y', 0, 'Int')} (f y))))",
        f"(defproc p ((v Int)) -> List[Int] (let* ((z {E('e', 0, 'Int')}) "
        "(l (let-proc ((g ((x Int)) -> Int (+ x v))) (mapy (proc-ref g) 10)))) l))"),
    # Open, found by that differential: the local under an argument `bind-proc` keeps the argument's crash (an
    # authored argument keeps its name read); with an input, or bound with `let*` first, it runs.
    "effect-literal-argument-bind-proc-local": row(value(13, "y"), "() -> Int (p 2)",
        f"(defproc apey ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (f x)))",
        "(defproc p ((v Int)) -> Int (let-proc ((g ((y Int) (x Int)) -> Int (+ x (+ y v)))) "
        "(apey (bind-proc (proc-ref g) :y 1) 10)))"),
    # Open, found by the review of that fix: the procedure is also given an argument `bind-proc` over a name equal to
    # its literal parameter, which it never calls; the guard against reading it as its own parameter
    # (`_refuse_argument_reading`) refuses it all the same (`main`: `Renamer.ref`).
    "effect-literal-local-passed-beside-uncalled-argument": row(value(12, "y"), "((v Int)) -> Int (p (bind-proc (proc-ref add) :n v) 2)", ADD,
        f"(defproc apc ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (f x)))",
        "(defproc p ((h ProcRef[Int -> Int]) (v Int)) -> Int (let-proc ((g ((x Int)) -> Int (+ x v))) "
        "(apc (proc-ref g) 10)))", inputs=("v=5",)),
    # A local capturing a `let*` name bound to a literal, passed to a procedure with an effect, which expands the local
    # in its own body where that binder is not visible: the capture reads the literal (crash on `main`,
    # `CommandScopeContext.bind`; fixed 2026-12-07). The parameter shadowed by such a name, beside a captured
    # parameter, under a consumer binding the name itself, with a workflow input, and mapped in `list/map-effect`.
    "let-proc-literal-binder-passed-effect-consumer": row(value(15, "y"), "() -> Int (p 2)", APEY,
        "(defproc p ((v Int)) -> Int (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) (apey (proc-ref g) 10))))"),
    "let-proc-literal-binder-passed-shadow": row(value(110, "y"), "() -> Int (p 2)", APEY,
        "(defproc p ((v Int)) -> Int (let* ((v 100)) (let-proc ((g ((x Int)) -> Int (+ x v))) (apey (proc-ref g) 10))))"),
    "let-proc-literal-binder-passed-and-parameter": row(value(16, "y"), "() -> Int (p 2)", APEY,
        "(defproc p ((v Int)) -> Int (let* ((u 4)) (let-proc ((g ((x Int)) -> Int (+ x (+ v u)))) "
        "(apey (proc-ref g) 10))))"),
    "let-proc-literal-binder-passed-consumer-binds-name": row(value(65, "y"), "() -> Int (p 2)",
        f"(defproc apey ((f ProcRef[Int -> Int]) (x Int)) -> Int (+ {E('y', 0, 'Int')} (let* ((u 50)) (+ (f x) u))))",
        "(defproc p ((v Int)) -> Int (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) (apey (proc-ref g) 10))))"),
    "let-proc-literal-binder-passed-input": row(value(15, "y"), "((a Int)) -> Int (p a)", APEY,
        "(defproc p ((v Int)) -> Int (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) (apey (proc-ref g) 10))))",
        inputs=("a=2",)),
    "let-proc-literal-binder-passed-map-consumer": row(value([15, 7], "y", "y"), "() -> List[Int] (p 2)",
        "(defproc mapy ((f ProcRef[Int -> Int]) (x Int)) -> List[Int] (list/map-effect ((y (list x 2))) :max 2 "
        f"(+ {E('y', 0, 'Int')} (f y))))",
        "(defproc p ((v Int)) -> List[Int] (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) "
        "(mapy (proc-ref g) 10))))"),
    # Found by the differential of that fix: a pure consumer copied into the workflow that binds the captured name
    # again keeps reading the captured binder (builds on `main` with this digest; the first build read the literal
    # and moved it).
    "let-proc-literal-binder-pure-consumer-rebinds-name": row(value(54), "() -> Int (let* ((v 3)) "
        "(let-proc ((h ((x Int)) -> Int (+ x v))) (ape (proc-ref h) 7)))",
        "(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (let* ((v 50)) (+ (f 1) v)))"),
    # Open, found by that differential: the same procedure also passes the consumer an argument `bind-proc` over its
    # parameter `v`, the consumer's parameter's name, which it would read as its own (`bound-argument-consumer-
    # parameter`, a wrong value: 19, had it built). A program with such an argument keeps the binder read of the
    # literal capture, and `main`'s crash (`CommandScopeContext.bind`).
    "let-proc-literal-binder-passed-beside-consumer-parameter": row(value(20, "y", "y"), "((a Int)) -> Int (p a)", ADD,
        f"(defproc cn ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('y', 0, 'Int')} (+ (f 1) v)))",
        "(defproc p ((v Int)) -> Int (let* ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) "
        "(+ (cn (proc-ref g) 10) (cn (bind-proc (proc-ref add) :n v) 1)))))", inputs=("a=2",)),
    # Open, found by the review of that fix: the local in an imported module (compiled before the module that imports
    # it, so its compile cannot see that module's argument `bind-proc`s) keeps the binder read and `main`'s crash;
    # alone (15), and beside an argument `bind-proc` over `v` given to a consumer with the parameter `v` in the
    # entry module (19; read as the literal it gave the wrong 18), over an input, and with the consumer in the
    # library.
    "let-proc-literal-binder-imported": Row(value(15, "y"), {
        "m.orc": module("() -> Int (L.p 2)", head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", APEY, LITERAL_BINDER_P, name="lib", head="(export p run)")}),
    "let-proc-literal-binder-imported-beside-consumer-parameter": Row(value(19, "c", "y"), {
        "m.orc": module("() -> Int (let* ((v 2)) (+ (cn (bind-proc (proc-ref add) :n v) 1) (L.p 2)))", ADD, CN_V,
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", APEY, LITERAL_BINDER_P, name="lib", head="(export p run)")}),
    "let-proc-literal-binder-imported-beside-consumer-parameter-input": Row(value(19, "c", "y"), {
        "m.orc": module("((v Int)) -> Int (+ (cn (bind-proc (proc-ref add) :n v) 1) (L.p 2))", ADD, CN_V,
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", APEY, LITERAL_BINDER_P, name="lib", head="(export p run)")}, ("v=2",)),
    "let-proc-literal-binder-imported-beside-library-consumer": Row(value(19, "c", "y"), {
        "m.orc": module("() -> Int (let* ((v 2)) (+ (L.cn (bind-proc (proc-ref add) :n v) 1) (L.p 2)))", ADD,
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", CN_V, APEY, LITERAL_BINDER_P, name="lib", head="(export cn p run)")}),
    # Found by that review: a local capturing a field of a `match` arm binder stopped in typecheck (`main`: crash
    # `AttributeError` in `_typecheck_let_proc_expr_impl`, the arm binder's type has no name; fixed 2026-12-08). A
    # nested field, passed to a procedure with an effect, two arm binders of nested `match` forms, in a pure procedure
    # copied twice into the workflow (the copied arm keeps its binder identity), and the union of an imported module.
    "let-proc-arm-binder-field-capture": row(value(17), "() -> Int (match (variant U A :n 7) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) "
                 "(g 10))) ((B b) 0))", U),
    "let-proc-arm-binder-nested-field": row(value(17), "() -> Int (match (variant V C :r (record Bx :n 7)) ((C a) "
        "(let-proc ((g ((x Int)) -> Int (+ x a.r.n))) (g 10))) ((E e) 0))", BX, ARM_V),
    "let-proc-arm-binder-passed-effect-consumer": row(value(17, "y"), "() -> Int (match (variant U A :n 7) ((A a) "
        "(let-proc ((g ((x Int)) -> Int (+ x a.n))) (apey (proc-ref g) 10))) ((B b) 0))", U, APEY),
    "let-proc-arm-binder-nested-match": row(value(20), "() -> Int (match (variant U A :n 7) ((A a) (match (variant V C "
        ":r (record Bx :n 3)) ((C c) (let-proc ((g ((x Int)) -> Int (+ x (+ a.n c.r.n)))) (g 10))) ((E e) 0))) "
        "((B b) 0))", U, BX, ARM_V),
    "let-proc-arm-binder-in-procedure": row(value(1317), "() -> Int (+ (p 7) (* 100 (p 3)))", U, ARM_P),
    "let-proc-arm-binder-imported-union": Row(value(17), {
        "m.orc": module("() -> Int (p 7)", ARM_P.replace("(variant U A", "(variant L.U A"),
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, name="lib", head="(export U run)")}),
    # Builds on `main` (digest pinned): the field bound with `let*` first in such a procedure, which is copied with
    # its arm's binder identity now.
    "let-proc-arm-field-let-in-procedure": row(value(17), "() -> Int (p 7)", U,
        "(defproc p ((k Int)) -> Int (match (variant U A :n k) ((A a) (let* ((an a.n)) (let-proc ((g ((x Int)) -> Int "
        "(+ x an))) (g 10)))) ((B b) 0)))"),
    # Open, found by that fix's differential: an arm binder that hides a `let*` name; the arm does not hide the name
    # from the bound expressions a capture passes (`procedure_typecheck._capture_value_expr`), so the capture passes
    # the hidden name's expression (`main`: the typecheck crash). Called: `proc_ref_binding_type_invalid`. Passed with
    # `(proc-ref g)`: it runs (17) for some hidden unions and records; a hidden `Int` is refused
    # `record_field_unknown` (its review), and other passed spellings crash at other sites. Renaming the arm binder
    # builds.
    "let-proc-arm-binder-hides-let": row(value(17), "() -> Int (let* ((a (variant U A :n 50))) (match (variant U A :n 7) "
        "((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0)))", U),
    "let-proc-arm-binder-hides-int-passed": row(value(17), "() -> Int (let* ((a 50)) (match (variant U A :n 7) ((A a) "
        "(let-proc ((g ((x Int)) -> Int (+ x a.n))) (apply1 (proc-ref g) 10))) ((B b) 0)))", U, AP),
    # Found by that review: such a local beside a command in one expression, or in an `if` condition (`main` of
    # 2026-12-08: `CommandScopeContext.bind`, "command capture has no retained binder"; fixed 2026-12-08). The
    # operand normalization rebuilt the `match` arms without their binder identity, which the capture names; it is
    # kept aside now (`MatchArm.scope_identity`). The command after the `match`, in a procedure with an effect, a
    # loop operand whose body is the `match`, the local called under an inner arm that hides the captured name.
    "let-proc-arm-binder-beside-command": row(value(17, "e"), f"() -> Int (+ {E('e', 0, 'Int')} (match (variant U A :n 7) "
        "((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0)))", U),
    "let-proc-arm-binder-if-condition": row(value(1), "() -> Int (if (> (match (variant U A :n 7) ((A a) (let-proc ((g "
        "((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0)) 0) 1 2)", U),
    "let-proc-arm-binder-after-command": row(value(17, "e"), "() -> Int (+ (match (variant U A :n 7) ((A a) (let-proc "
        f"((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0)) {E('e', 0, 'Int')})", U),
    "let-proc-arm-binder-beside-command-in-procedure": row(value(17, "e"), "() -> Int (p 7)", U,
        f"(defproc p ((k Int)) -> Int (+ {E('e', 0, 'Int')} (match (variant U A :n k) ((A a) (let-proc ((g ((x Int)) "
        "-> Int (+ x a.n))) (g 10))) ((B b) 0))))"),
    "let-proc-arm-binder-loop-operand": row(value(17, "e"), f"() -> Int (+ {E('e', 0, 'Int')} (loop/recur :max 1 :state "
        "(variant U A :n 7) :on-exhausted 0 (fn (s) (match s ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) "
        "(done (g 10)))) ((B b) (done 0))))))", U),
    "let-proc-arm-binder-beside-command-hidden-at-call": row(value(57, "e"), f"() -> Int (+ {E('e', 0, 'Int')} (match "
        "(variant U A :n 7) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (match (variant U A :n 40) ((A a) "
        "(+ a.n (g 10))) ((B b) 0)))) ((B b) 0)))", U),
    # Builds on `main` (digest pinned): the local passed to a procedure with an effect, beside a command. The arm's
    # identity is given back only to a capture that finds no binder without it, so this program keeps its digest.
    "let-proc-arm-binder-passed-beside-command": row(value(17, "e", "y"), f"() -> Int (+ {E('e', 0, 'Int')} (match "
        "(variant U A :n 7) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (apey (proc-ref g) 10))) ((B b) 0)))",
        U, APEY),
    # Open, found by that fix's differential, the same on `main` (value and digest): the `match` an operand (here of
    # `(+ 100 …)`, no command needed), its local's body a loop or the local passed to a procedure with an effect,
    # called under an inner arm that hides the captured name: the local reads the inner binder (190 where 157 is
    # right). The rebuilt arm has no binder identity, so the capture is read by name; giving it one moves digests of
    # programs that build. The `match` not an operand is right (control).
    "let-proc-arm-binder-operand-hidden-at-call": row(value(157), "() -> Int (+ 100 (match (variant U A :n 7) ((A a) "
        "(let-proc ((g ((x Int)) -> Int (loop/recur :max 3 :state x :on-exhausted 0 (fn (t) (if (< t (+ x 1)) "
        "(continue (+ t a.n)) (done t)))))) (match (variant U A :n 40) ((A a) (+ a.n (g 10))) ((B b) 0)))) "
        "((B b) 0)))", U),
    "let-proc-arm-binder-operand-hidden-at-call-passed": row(value(157, "y"), "() -> Int (+ 100 (match (variant U A "
        ":n 7) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (match (variant U A :n 40) ((A a) (+ a.n (apey "
        "(proc-ref g) 10))) ((B b) 0)))) ((B b) 0)))", U, APEY),
    "let-proc-arm-binder-hidden-at-call-tail": row(value(57), "() -> Int (match (variant U A :n 7) ((A a) (let-proc "
        "((g ((x Int)) -> Int (loop/recur :max 3 :state x :on-exhausted 0 (fn (t) (if (< t (+ x 1)) (continue "
        "(+ t a.n)) (done t)))))) (match (variant U A :n 40) ((A a) (+ a.n (g 10))) ((B b) 0)))) ((B b) 0))", U),
    # Open, found by that differential, a crash on `main` and here at `CommandScopeContext.bind`, with or without a
    # command: the `match` holding the local nested in the subject of another `match`; its arm reaches elaboration
    # as parsed, with no binder identity at all.
    "let-proc-arm-binder-in-match-subject": row(value(17), "() -> Int (match (variant U A :n (match (variant U A :n 7) "
        "((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0))) ((A s) s.n) ((B s) 0))", U),
    # Found by the review of that fix (2026-12-08): a procedure of the same name in another module has an arm
    # binder of equal identity (`BindingIdentity.path` names no module); `m`'s local, passed to `lib`'s `p`, must
    # read `m`'s binder, not `lib`'s. Builds on `main` (digests pinned): `lib`'s `match` beside a command, in an `if`
    # condition. `m`'s `match` beside a command: a crash on `main`, and open: an arm in a procedure whose name two
    # modules define keeps `main`'s behaviour until `origin` is compared (Task 2's guard). Open, the same on `main`
    # (rule 3): `lib`'s `match` in tail position reads `lib`'s binder (90 where 57 is right).
    "let-proc-arm-binder-two-modules": Row(value(57, "e"), {
        "m.orc": module("() -> Int (p 7)", U, ARM_TWO_M, head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, ARM_TWO_LIB, name="lib", head="(export U p run)")}),
    "let-proc-arm-binder-two-modules-beside-command": Row(value(57, "e"), {
        "m.orc": module("() -> Int (p 7)", U, ARM_TWO_M.replace(
            "-> Int (match", f"-> Int (+ {E('e', 0, 'Int')} (match") + ")", head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, ARM_TWO_LIB.replace(f"(+ {E('e', 0, 'Int')} (match", "(+ 0 (match"),
                          name="lib", head="(export U p run)")}),
    "let-proc-arm-binder-two-modules-if-condition": Row(value(1), {
        "m.orc": module("() -> Int (p 7)", U, ARM_TWO_M, head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, "(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (if (> (match "
                          "(variant U A :n k) ((A a) (+ a.n (f 10))) ((B b) 0)) 0) 1 2))", name="lib",
                          head="(export U p run)")}),
    "let-proc-arm-binder-two-modules-tail": Row(value(57), {
        "m.orc": module("() -> Int (p 7)", U, ARM_TWO_M, head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, "(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (match (variant U A "
                          ":n k) ((A a) (+ a.n (f 10))) ((B b) 0)))", name="lib", head="(export U p run)")}),
    # Open, found by that review, a crash on `main` and here: the local called under an inner arm hiding `a`, in a
    # `continue` value of a loop written as an operand.
    "let-proc-arm-binder-loop-state-hidden-at-call": row(value(57, "e"), f"() -> Int (+ {E('e', 0, 'Int')} (loop/recur "
        ":max 2 :state 0 :on-exhausted 0 (fn (t) (if (> t 0) (done t) (continue (match (variant U A :n 7) ((A a) "
        "(let-proc ((g ((x Int)) -> Int (+ x a.n))) (match (variant U A :n 40) ((A a) (+ a.n (g 10))) ((B b) 0)))) "
        "((B b) 0)))))))", U),
    # Open, kept deliberately: the local called in a `match` arm that a loop body elaborates as its own composition
    # frame, whose command scope keeps only that arm's roots; the arm-normalization fix clears its scope rows there,
    # so the crash stays (without the clearing this program builds and runs right).
    "let-proc-arm-binder-operand-loop-composition": row(value(9, "e", "e"), f"() -> Int (+ {E('e', 1, 'Int')} (match "
        "(variant U A :n 7) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (loop/recur :max 1 :state 0 "
        f":on-exhausted 0 (fn (t) (let* ((v (match (variant U A :n 1) ((A z) (if (> {E('e', 1, 'Int')} 0) (g z.n) 0)) "
        "((B z) 0)))) (done v)))))) ((B b) 0)))", U),
    # Binding-identity design, Task 2 (2026-12-08): the arm's identity is found and given back by `origin` (module
    # and macro expansions), not by span. A crash on `main`, now right: `m`'s `match` in an `if` condition passing
    # its local to `lib`'s `q`, whose binder has another name; a procedure copied into its own arm (masked by the
    # `if`), and its unmasked spelling beside a command.
    "let-proc-arm-binder-if-condition-passed-other-module": Row(value(1), {
        "m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (if (> (match (variant U A :n k) ((A a) "
                        "(let-proc ((g ((x Int)) -> Int (+ x a.n))) (L.q (proc-ref g) 40))) ((B w) 0)) 0) 1 2))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, "(defproc q ((f ProcRef[Int -> Int]) (k Int)) -> Int (match (variant U A "
                          ":n k) ((A b) (+ b.n (f 10))) ((B w) 0)))", name="lib", head="(export U q run)")}),
    "let-proc-arm-binder-copy-in-own-arm": row(value(1), "() -> Int (p (proc-ref q) 7)", U, ARM_INC,
        "(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (if (> (match (variant U A :n k) ((A a) (let-proc ((g "
        "((x Int)) -> Int (+ x a.n))) (+ a.n (+ (f 10) (g 1))))) ((B b) 0)) 0) 1 2))", ARM_Q),
    "let-proc-arm-binder-copy-in-own-arm-beside-command": row(value(47, "e", "e"), "() -> Int (p (proc-ref q) 7)", U,
        ARM_INC, f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ {E('e', 0, 'Int')} (match (variant U A :n k) "
        "((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (+ a.n (+ (f 10) (g 1))))) ((B b) 0))))", ARM_Q),
    # Builds and is right on `main` (digests pinned): one macro of `lib` holding the `match` and its local, expanded
    # in `m`'s `p` (tail) and in `lib`'s `p` (beside a command); the span check read `lib`'s binder (97). The same
    # macro reached through a wrapper macro of a fourth module in both: a key of call positions joins the two
    # expansions (97).
    "let-proc-arm-binder-macro-two-modules-command-in-lib": Row(value(64, "l"), {
        "m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (L.mm (variant U A :n k) L.p 40))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, ARM_SND, ARM_MM, f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int "
                          f"(+ {E('l', 0, 'Int')} (mm (variant U A :n k) snd (f 10))))", name="lib",
                          head="(export U mm p run)")}),
    "let-proc-arm-binder-nested-macro-two-modules": Row(value(64, "e", "l"), {
        "m.orc": module("() -> Int (p 7)", U, f"(defproc p ((k Int)) -> Int (+ {E('e', 0, 'Int')} (W.mm (variant U A "
                        ":n k) L.p 40)))", head="(import lib :as L) (import mac :as M) (import mac2 :as W) (export run)"),
        "lib.orc": module("() -> Int 1", U, ARM_SND, f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ "
                          f"{E('l', 0, 'Int')} (W.mm (variant U A :n k) snd (f 10))))", name="lib",
                          head="(import mac :as M) (import mac2 :as W) (export U p run)"),
        "mac.orc": module("() -> Int 1", U, ARM_MM, name="mac", head="(export U mm run)"),
        "mac2.orc": module("() -> Int 1", "(defmacro mm (s h v) (mac/mm s h v))", name="mac2",
                           head="(import mac :as M) (export mm run)")}),
    # Open, found by Task 2's differential, a crash on `main` and here (`CommandScopeContext.bind`): `lib`'s `p`, of
    # the same name as `m`'s, has its own local capturing its arm binder `a` beside a command, and calls `m`'s local,
    # which captures `m`'s `a`; the two binders have equal identities of two origins. Without Task 2's guard it gave
    # 138 (the closed build, which compares no `origin`, gave `m`'s read `lib`'s binder); with `lib`'s procedure or
    # binder named otherwise it is right (105); comparing `origin` (Task 3) makes it right.
    "let-proc-arm-binder-two-modules-own-local": Row(value(105, "l"), {
        "m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (match (variant U A :n k) ((A a) (let-proc "
                        "((g ((x Int)) -> Int (+ x a.n))) (+ a.n (L.p (proc-ref g) 40)))) ((B w) 0)))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": ARM_OWN_LIB}),
    # The row above with either `p` generic (`:forall`), found by the review of Task 2's guard: a generic procedure is
    # absent from the elaboration's return types, so the guard reads the resolved procedures too (without them, 138).
    "let-proc-arm-binder-two-modules-own-local-generic": Row(value(105, "l"), {
        "m.orc": module("() -> Int (p 7 0)", U, "(defproc p :forall (T) ((k Int) (t T)) -> Int (match (variant U A :n k) "
                        "((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (+ a.n (L.p (proc-ref g) 40)))) ((B w) 0)))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": ARM_OWN_LIB}),
    "let-proc-arm-binder-two-modules-own-local-generic-callee": Row(value(105, "l"), {
        "m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (match (variant U A :n k) ((A a) (let-proc "
                        "((g ((x Int)) -> Int (+ x a.n))) (+ a.n (L.p (proc-ref g) 40 0)))) ((B w) 0)))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": ARM_OWN_LIB.replace("(defproc p ((f ProcRef[Int -> Int]) (k Int))",
                                       "(defproc p :forall (T) ((f ProcRef[Int -> Int]) (k Int) (t T))")}),
    # Open on `main` 64d38ab99, found by the re-review of binding-identity Task 3 (parked, 2026-12-08): a procedure of
    # `lib` whose `let-proc` local is called by name, or, generic, passed to a procedure lowered on its own, refused
    # where `m` calls it (`proc_ref_unknown`; `lib`'s own `run` calling it gives 50, and a generic local passed to a
    # pure procedure runs). `m` looks the local up by a generated name it registered only for a procedure of its own.
    "generic-instance-local-other-module": two(value(50), '() -> Int (L.p "s" 40)', (),
        (GENERIC_LOCAL_P.replace("USE", "(r 10)"),), exports="p"),
    "generic-instance-local-other-module-passed-effect": two(value(50, "ape"), '() -> Int (L.p "s" 40)', (),
        (GENERIC_LOCAL_P.replace("USE", "(ape (proc-ref r) 10)"), APE), exports="p ape"),
    "generic-instance-local-other-module-non-generic": two(value(50), "() -> Int (L.p 40)", (),
        (LOCAL_P.replace("FORALL(", "(").replace("USE", "(r 10)"),), exports="p"),
    # Its twin control, right on `main` and at `main`'s digest: `m`'s `p` is the same text at the same line and
    # column, so the two locals share one generated name and `m` finds it.
    "let-proc-local-name-two-modules-generic": two(value(67, "ape", "ape"), '() -> Int (+ (p "s" 7) (L.p "s" 40))',
        (GENERIC_LOCAL_P.replace("USE", "(ape (proc-ref r) 10)"), APE),
        (GENERIC_LOCAL_P.replace("USE", "(ape (proc-ref r) 10)"), APE), exports="p ape"),
    # Open, found by that differential, the same on `main` and unchanged by the fix (value and digest): a local whose
    # body reads a `match` in an `if` condition and in a branch, called twice, in a procedure copied twice into the
    # workflow: the first copy gives the second's value (1717 where 1725 is right; one copy, or the `match` in only one
    # place, is right). Its review: also through two callers (3418 where 3426 is right), with the `match` in the
    # condition and the else branch (1717 where 1700 is right), and with the local passed twice to `apply1` in an
    # imported procedure called twice.
    "local-if-match-procedure-copied-twice": row(value(1725), "() -> Int (+ (p 7) (* 100 (p 3)))", U,
        "(defproc p ((k Int)) -> Int (let* ((u (variant U A :n k))) (let-proc ((g ((x Int)) -> Int (if (> (match u "
        "((A w) w.n) ((B w) 0)) 0) (+ x (match u ((A w) w.n) ((B w) 0))) 0))) (+ (g 10) (g 1)))))"),
    # Digest pins of the binding-identity design's Task 1 (2026-12-08), where binders of two modules, or of two
    # modules' expansions, have equal identities: a local made by a macro of another module from the caller's
    # parameter name and body (its `param` binder and `root` twin take one `origin`); same-named procedures in `m.orc`
    # and `x/m.orc`, the library's arm padded so both arms start at one offset; and `m`'s `match` in an `if` condition
    # that reads `lib`'s arm binder on `main`, a wrong read both values hide (it moves when `origin` is compared).
    "binder-origin-local-from-other-module-macro": Row(value(7), {
        "m.orc": module("() -> Int (outer 2)", AP, ADD, "(defproc outer ((k Int)) -> Int (L.mk x (let* ((r (bind-proc "
                        "(proc-ref add) :n x))) (apply1 r k)) 5))", head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", "(defmacro mk (p body v) (let-proc ((g ((p Int)) -> Int body)) (g v)))",
                          name="lib", head="(export mk run)")}),
    "binder-origin-same-named-files": Row(value(57, "e", "l"), {
        "m.orc": module("() -> Int (p 7)", U, f"(defproc p ((k Int)) -> Int (+ {E('e', 0, 'Int')} (match (variant U A "
                        ":n k) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) (X.p (proc-ref g) 40))) ((B b) 0))))",
                        head="(import x/m :as X) (export run)"),
        "x/m.orc": module("() -> Int 1", U, f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (+ {E('l', 0, 'Int')} "
                          f"(match (variant U A :n k) ((A a) (+{' ' * 300}a.n (f 10))) ((B b) 0))))", name="x/m",
                          head="(export U p run)")}),
    "binder-origin-two-modules-if-condition-masked": Row(value(1, "l"), {
        "m.orc": module("() -> Int (+ (p 7) 0)", U, "(defproc p ((k Int)) -> Int (if (> (match (variant U A :n k) ((A a) "
                        "(let-proc ((g ((x Int)) -> Int (+ x a.n))) (L.p (proc-ref g) 40))) ((B w) 0)) 0) 1 2))",
                        head="(import lib :as L) (export run)"),
        "lib.orc": module("() -> Int 1", U, AP, f"(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (if (> "
                          f"{E('l', 1, 'Int')} 0) (match (variant U A :n k) ((A a) (+ a.n (f 10))) ((B w) 0)) 0))",
                          name="lib", head="(export U p run)")}),
    # Open: a procedure with an effect bound by `bind-proc` to a value read from a literal parameter of the
    # procedure that binds it, whose local captures the bound parameter (`main`: `Renamer.ref`; here the binder's
    # crash, `resolved_binding_name`).
    # Open, found by the re-review: the bound value is a `match` whose arm binds the consumer's parameter name
    # (`main`: `Renamer.ref`; here the checker refuses the closed body).
    "effect-literal-argument-consumer-match-arm": row(value(12, "k"),
        "() -> Int (ape (bind-proc (proc-ref add) :n (match (variant U A :n 4) ((A v) v.n) ((B b) 0))) 7)", U, ADD,
        f"(defproc ape ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('k', 0, 'Int')} "
        "(let* ((r (bind-proc (proc-ref add) :n v))) (+ (f 1) (r 0)))))"),
    "bound-literal-procedure-local-capture": row(value(13, "f"), "() -> Int (w 3)",
        f"(defproc fw ((b Int) (x Int)) -> Int (+ {E('f', 0, 'Int')} (let-proc ((g ((y Int)) -> Int (+ y b))) (g x))))",
        "(defproc w ((k Int)) -> Int (let* ((h (bind-proc (proc-ref fw) :b k))) (h 10)))"),
    # A procedure with a `ProcRef` parameter is expanded as its specialization; its bound values come from rows made
    # in the base procedure's typecheck, so a binder is owned by the base definition's name.
    "procref-parameter-bound-call": row(value(3), "() -> Int (outer (proc-ref increment) 2)", AP, ADD, INC,
                                        PROCREF_OUTER.replace("BODY", PROCREF_CALL)),
    "procref-parameter-bound-call-input": row(value(3), "((a Int)) -> Int (outer (proc-ref increment) a)", AP, ADD, INC,
                                              PROCREF_OUTER.replace("BODY", PROCREF_CALL), inputs=("a=2",)),
    "procref-parameter-bound-call-twice": row(value(63),
        "() -> Int (+ (outer (proc-ref increment) 2) (* 10 (outer (proc-ref increment) 5)))", AP, ADD, INC,
        PROCREF_OUTER.replace("BODY", PROCREF_CALL)),
    "procref-parameter-bound-call-let": row(value(3), "() -> Int (outer (proc-ref increment) 2)", AP, ADD, INC,
        PROCREF_OUTER.replace("BODY", "(let* ((r (bind-proc (proc-ref add) :n k))) (apply1 r (g 0)))")),
    "procref-parameter-effect-caller": row(value(3, "o"), "((a Int)) -> Int (outer a)", AP, ADD, INC,
        PROCREF_OUTER.replace("outer", "inner").replace("BODY", PROCREF_CALL),
        EFFECT_OUTER.replace("BODY", "(inner (proc-ref increment) k)"), inputs=("a=2",)),
    "procref-parameter-effect-caller-literal": row(value(3, "o"), "() -> Int (outer 2)", AP, ADD, INC,
        PROCREF_OUTER.replace("outer", "inner").replace("BODY", PROCREF_CALL),
        EFFECT_OUTER.replace("BODY", "(inner (proc-ref increment) k)")),
    # Two specializations of one base nested (self-application) push one key; a read then is refused (ruling (c)).
    "procref-parameter-self-apply": row(value(6), "() -> Int (ap (bind-proc (proc-ref ap) :f (proc-ref increment)) 5)",
                                        AP, ADD, INC, AP_SELF),
    "apply1-self": row(value(6), "() -> Int (apply1 (bind-proc (proc-ref apply1) :f (proc-ref increment)) 5)", AP, INC),
    "apply1-self-bound": row(value(8), "() -> Int (apply1 (bind-proc (proc-ref apply1) :f (bind-proc (proc-ref add) :n 3)) 5)",
                             AP, ADD),
    # A local's parameter spelled like the procedure's. A captured reference passed on has no live entry and is
    # refused (ruling (b)); called by name it crashes on `main` and here (open).
    "local-shadowing-captured-reference": row(value(11), "() -> Int (f 1)", AP, ADD,
        SHADOW.replace("P", "m").replace("BODY", "(r m)").replace("USE", "(apply1 (proc-ref g) 10)")),
    # Found by this change's differential: the same captured reference reached through a self-application of
    # `apply1`, refused on `main` by the same rule (the captured reference's own binder has no live entry).
    "local-shadowing-captured-reference-self": row(value(5), "() -> Int (outer 2)", AP, ADD,
        "(defproc outer ((k Int)) -> Int (let* ((r (bind-proc (proc-ref add) :n k))) (let-proc ((lg ((k Int)) -> Int "
        "(r k))) (apply1 (bind-proc (proc-ref apply1) :f (proc-ref lg)) 3))))"),
    "local-captured-reference-renamed": row(value(11), "() -> Int (f 1)", AP, ADD,
        SHADOW.replace("P", "q").replace("BODY", "(r q)").replace("USE", "(apply1 (proc-ref g) 10)")),
    "local-sibling-captures-parameter": row(value(21), "() -> Int (f 1)", AP,
        SIBLINGS.replace("P", "m").replace("USE", "(apply1 (proc-ref h) (g 10))")),
    "local-sibling-captures-parameter-q": row(value(21), "() -> Int (f 1)", AP,
        SIBLINGS.replace("P", "q").replace("USE", "(apply1 (proc-ref h) (g 10))")),
    "local-parameter-shadows-procedure-parameter": row(value(11), "() -> Int (f 1)", ADD,
        SHADOW.replace("P", "m").replace("BODY", "(r m)").replace("USE", "(g 10)")),
    "local-parameter-shadows-procedure-parameter-workflow": row(value(11), "((m Int)) -> Int (let* ((r (bind-proc "
        "(proc-ref add) :n m))) (let-proc ((g ((m Int)) -> Int (r m))) (g 10)))", ADD, inputs=("m=1",)),
    "local-parameter-shadows-procedure-parameter-passed": row(value(11), "() -> Int (f 1)", AP, ADD,
        SHADOW.replace("P", "m").replace("BODY", "(apply1 r m)").replace("USE", "(g 10)")),
    # A local's parameter read by a bound value passed on: its binder in the creator's typecheck (`param`) is owned
    # by the local's base name and keyed as the `root` binder its specialization makes.
    "local-parameter-argument-passed": row(value(11), "() -> Int (f 1)", AP, ADD,
        "(defproc f ((m Int)) -> Int " + LOCAL_ARGUMENT.replace("P", "m") + ")"),
    "local-parameter-argument-passed-workflow": row(value(11), "((m Int)) -> Int " + LOCAL_ARGUMENT.replace("P", "m"),
                                                    AP, ADD, inputs=("m=1",)),
    "local-parameter-argument-passed-workflow-q": row(value(11), "((m Int)) -> Int " + LOCAL_ARGUMENT.replace("P", "q"),
                                                      AP, ADD, inputs=("m=1",)),
    "local-parameter-bound-let-passed": row(value(11), "((m Int)) -> Int (let-proc ((g ((m Int)) -> Int (let* ((r "
        "(bind-proc (proc-ref add) :n m))) (apply1 r 1)))) (g 10))", AP, ADD, inputs=("m=1",)),
    "local-parameter-reference-passed": row(value(7), "() -> Int (outer 2)", AP, ADD, "(defproc outer ((k Int)) -> Int "
        + LOCAL_REFERENCE.replace("BODY", "(let* ((r (bind-proc (proc-ref add) :n x))) (apply1 r k))") + ")"),
    "local-parameter-reference-passed-workflow": row(value(7), "((k Int)) -> Int " + LOCAL_REFERENCE.replace(
        "BODY", "(let* ((r (bind-proc (proc-ref add) :n x))) (apply1 r k))"), AP, ADD, inputs=("k=2",)),
    "local-parameter-argument-reference-passed": row(value(7), "() -> Int (outer 2)", AP, ADD,
        "(defproc outer ((k Int)) -> Int " + LOCAL_REFERENCE.replace(
            "BODY", "(apply1 (bind-proc (proc-ref add) :n x) k)") + ")"),
    "local-parameter-reference-called": row(value(7), "() -> Int (outer 2)", ADD, "(defproc outer ((k Int)) -> Int "
        + LOCAL_REFERENCE.replace("BODY", "(let* ((r (bind-proc (proc-ref add) :n x))) (r k))") + ")"),
    # Controls: a reference over a parameter captured by a local and called in the expansion (its argument is
    # already a renamed formal, read as today), and an argument `bind-proc` over a workflow input.
    "w03": row(value(11), "() -> Int (f 1)", ADD,
               SHADOW.replace("P", "z").replace("BODY", "(r z)").replace("USE", "(g 10)")),
    "z02": row(value(3, "add"), "((k Int)) -> Int " + E23_BIND.replace("NAME", "k"), AP, ADDE, inputs=("k=2",)),
    # A field of a parameter captured by a local passed on, and called where the parameter is bound again: the map
    # reads the field's base.
    "let-proc-capture-parameter-field-passed": row(value(5), "() -> Int (p (record Bx :n 4))", AP, BX,
        "(defproc p ((b Bx)) -> Int (let-proc ((g ((x Int)) -> Int (+ x b.n))) (apply1 (proc-ref g) 1)))"),
    "let-proc-capture-parameter-field-rebound": row(value(5), "() -> Int (p (record Bx :n 4))", BX,
        "(defproc p ((b Bx)) -> Int (let-proc ((g ((x Int)) -> Int (+ x b.n))) (let* ((b (record Bx :n 100))) (g 1))))"),
    # A `bind-proc` argument over a parameter of a procedure with an effect passed to `ape`, lowered on its own,
    # whose parameter is not that name: refused `name_unknown` as on `main` (the name carries its binder only for
    # the map).
    "bound-argument-consumer-parameter-procedure-renamed": row(value(10, "ape"), "() -> Int (p 3)", ADD,
        APE.replace("(v Int)", "(z Int)").replace("(f v)", "(f z)"),
        "(defproc p ((v Int)) -> Int (ape (bind-proc (proc-ref add) :n v) 7))"),
    # Found by this change's differential: the consumer `each` (its map body a loop, lowered on its own) expands
    # `add` over a name it does not bind; refused `name_unknown` as on `main`.
    "bound-argument-consumer-kept-each": row(value(2, "o"), "() -> Int (let* ((k 50)) (outer 2))", ADD, EACH,
        EFFECT_OUTER.replace("BODY", "(+ 0 (each (bind-proc (proc-ref add) :n k) (list 1 2)))")),
    "bound-argument-consumer-parameter-local-renamed": row(value(10, "ape"), "() -> Int (outer 3)", ADD,
        APE.replace("(v Int)", "(z Int)").replace("(f v)", "(f z)"),
        "(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) -> Int (ape (bind-proc (proc-ref add) :n x) 7))) "
        "(g k)))"),
    # A `bind-proc` nested in an argument `bind-proc` is not stamped with the binder it reads: refused as on `main`,
    # whose typecheck reads `k` by name inside the consumer.
    "W.nestarg.pl": row(value(3), f"((k Int)) -> Int (pl {NESTED_K} 1)", AP, ADD, PL, inputs=("k=2",)),
    "W.nestarg.apek": row(value(12, "apek"), f"((k Int)) -> Int (apek {NESTED_K} 10)", AP, ADD, APEK,
                          inputs=("k=2",)),
    # An argument `bind-proc` over a workflow input passed to a pure consumer that binds the name again: the
    # expansion reads the name by name where a binder of that name is visible (`functions._read_argument_name`),
    # which is the consumer's own binder, by construction; as on `main`.
    "W.arg.pl": row(value(3), "((k Int)) -> Int (pl (bind-proc (proc-ref add) :n k) 1)", ADD, PL, inputs=("k=2",)),
    "W.arg.apkr": row(value(13), "((k Int)) -> Int (apkr (bind-proc (proc-ref add) :n k) 1)", ADD, APKR,
                      inputs=("k=2",)),
    # The same through a consumer lowered on its own (an effect) whose parameter is the name.
    "W.arg.apek": row(value(12, "apek"), "((k Int)) -> Int (apek (bind-proc (proc-ref add) :n k) 10)", ADD, APEK,
                      inputs=("k=2",)),
    # A module's procedure whose `let-proc` local captures its own parameter does not build where another module
    # expands it (the control, no reference at all); a reference over a parameter of the caller's module passed to
    # it stays refused as on `main` (`functions._binders_readable_in`). In one module the same program runs.
    "cross-module-local-capture-reference": two(value(27), "() -> Int (outer 2)",
        (ADD, REFERENCE_OUTER.replace("CALLEE", "L.outer")), (AP, LOCAL_OWN.replace("NAME", "outer"))),
    "cross-module-local-capture-reference-other": two(value(27), "() -> Int (outer 2)",
        (ADD, REFERENCE_OUTER.replace("CALLEE", "L.other")), (AP, LOCAL_OWN.replace("NAME", "other")),
        exports="other"),
    "cross-module-local-capture-input-other": two(value(27), "((k Int)) -> Int (L.other (bind-proc (proc-ref add) "
        ":n k) 10)", (ADD,), (AP, LOCAL_OWN.replace("NAME", "other")), inputs=("k=2",), exports="other"),
    "cross-module-local-capture-control": two(value(7), "() -> Int (L.lo 2)", (), (AP, LOCAL_LO), exports="lo"),
    "same-module-local-capture-reference": row(value(27), "() -> Int (outer 2)", AP, ADD,
        LOCAL_OWN.replace("NAME", "inner"), REFERENCE_OUTER.replace("CALLEE", "inner")),
    # A callee lowered on its own (an effect) that binds the name only in its body, a `let*` or a map binder:
    # `main` read that binder (1001, [2]); the stamped name is refused (`_refuse_argument_name_unknown_in_kept_callee`).
    "kept-callee-let-binds-name-input": row(value(3, "kl"), "((k Int)) -> Int (kl (bind-proc (proc-ref add) :n k) 1)",
        ADD, f"(defproc kl ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('kl', 0, 'Int')} (let* ((k 1000)) (f v))))",
        inputs=("k=2",)),
    "kept-callee-map-binds-name-input": row(value([3]), "((k Int)) -> List[Int] (eachk (bind-proc (proc-ref add) "
        ":n k) (list 1))", ADD, "(defproc eachk ((f ProcRef[Int -> Int]) (xs List[Int])) -> List[Int] "
        "(list/map-effect ((k xs)) :max 1 (f 1)))", inputs=("k=2",)),
    # Over a parameter of a procedure the expansion expands: `main`'s bound-parameter refusal, its code kept.
    "kept-callee-expanded-parameter": row(value([3]), "() -> List[Int] (outer 2)", ADD,
        "(defproc eachl ((f ProcRef[Int -> Int]) (xs List[Int])) -> List[Int] (list/map-effect ((x xs)) :max 1 (f x)))",
        "(defproc outer ((k Int)) -> List[Int] (eachl (bind-proc (proc-ref add) :n k) (list 1)))"),
    # The reference reaches a procedure of the binder's module, which expands one of another module whose local
    # captures its own parameter (t4), or passes the reference on to it (t4b): refused as on `main`. A capturing
    # local in the binder's own module does not refuse it (t2).
    "t4": two(value(19), "() -> Int (outer 2)", (ADD, "(defproc mid ((f ProcRef[Int -> Int]) (v Int)) -> Int "
        "(+ (f v) (L.lo 2)))", REFERENCE_OUTER.replace("CALLEE", "mid")), (AP, LOCAL_LO), exports="lo"),
    "t4b": two(value(27), "() -> Int (outer 2)", (ADD, "(defproc mid ((f ProcRef[Int -> Int]) (v Int)) -> Int "
        "(L.other f v))", REFERENCE_OUTER.replace("CALLEE", "mid")), (AP, LOCAL_OWN.replace("NAME", "other")),
        exports="other"),
    "t2": two(value(19), "() -> Int (outer 2)", (AP, ADD, "(defproc outer ((k Int)) -> Int (let-proc ((g ((x Int)) "
        "-> Int (+ x k))) (+ (apply1 (proc-ref g) 5) (let* ((r (bind-proc (proc-ref add) :n k))) (L.ap r 10)))))"),
        ("(defproc ap ((f ProcRef[Int -> Int]) (v Int)) -> Int (f v))",), exports="ap"),
    # The crash of cross-module-local-capture-input-other; `main` refused it `name_unknown` only because the input
    # is named `a` (with `k`, a literal or a `let*` reference it crashes on `main` too): the one program refused on
    # `main` that crashes on the tip, accepted.
    "c-mod-lib-local-input": two(value(27), "((a Int)) -> Int (L.other (bind-proc (proc-ref add) :n a) 10)", (ADD,),
        (AP, LOCAL_OWN.replace("NAME", "other")), inputs=("a=2",), exports="other"),
    # A kept callee binding the name in a `match` arm (`main`: `pure_expr_operand_type_mismatch`, the arm's record
    # typed as the bound value; refused `name_unknown` here), and a pure one binding it as a loop state (`main` 1001).
    "W.arg.kmn": row(value(3, "kmn"), "((k Int)) -> Int (kmn (bind-proc (proc-ref add) :n k) 1)", ADD, U,
        f"(defproc kmn ((f ProcRef[Int -> Int]) (v Int)) -> Int (+ {E('kmn', 0, 'Int')} "
        "(match (variant U A :n 1000) ((A k) (f v)) ((B b) 0))))", inputs=("k=2",)),
    "W.arg.ploop": row(value(3), "((k Int)) -> Int (ploop (bind-proc (proc-ref add) :n k) 1)", ADD,
        "(defproc ploop ((f ProcRef[Int -> Int]) (v Int)) -> Int (loop/recur ((k 1000)) :max 1 :on-exhausted 0 "
        "(done (f v))))", inputs=("k=2",)),
    "T9.1-local-parameter-capture-if-literal": row(value(0, "e"), "() -> Int (go 1)", T91_GO),
    "T9.1-local-parameter-capture-if-input": row(value(0, "e"), "((a Int)) -> Int (go a)", T91_GO, inputs=("a=1",)),
    # The loop state counts 0, 1 and is exhausted at 2; a bound argument of the same name is 9, which the
    # body and `:on-exhausted` read instead (the body then finishes with 9).
    "bound-argument-loop-state": row(value(2), BOUND_LOOP_RUN, BOUND_LOOP.replace("STATE", "n"), inputs=("k=7",)),
    "bound-argument-loop-state-distinct": row(value(2), BOUND_LOOP_RUN, BOUND_LOOP.replace("STATE", "s"),
                                               inputs=("k=7",)),
    # The rest of that row's class (2026-11-29): the `:state` form's `(fn (n) ...)`, a loop binder a macro writes,
    # a `match` arm binder, and a loop state reusing the name of a `ProcRef` parameter.
    "bound-argument-fn-state": row(value(2), BOUND_LOOP_RUN, BOUND_FN.replace("STATE", "n"), inputs=("k=7",)),
    "bound-argument-fn-state-distinct": row(value(2), BOUND_LOOP_RUN, BOUND_FN.replace("STATE", "s"),
                                             inputs=("k=7",)),
    "bound-argument-macro-loop-state": row(value(1), BOUND_LOOP_RUN,
                                           *(text.replace("STATE", "n") for text in BOUND_MACRO), inputs=("k=7",)),
    "bound-argument-macro-loop-state-distinct": row(value(1), BOUND_LOOP_RUN,
                                                    *(text.replace("STATE", "s") for text in BOUND_MACRO),
                                                    inputs=("k=7",)),
    "bound-argument-arm-binder": row(value(1), BOUND_LOOP_RUN, U, BOUND_ARM.replace("STATE", "n"), inputs=("k=7",)),
    "bound-argument-arm-binder-distinct": row(value(1), BOUND_LOOP_RUN, U, BOUND_ARM.replace("STATE", "s"),
                                               inputs=("k=7",)),
    "proc-ref-parameter-loop-state": row(value(2), "() -> Int (ap (proc-ref increment) 2)", INC,
                                         PROC_REF_LOOP.replace("STATE", "f")),
    "proc-ref-parameter-loop-state-distinct": row(value(2), "() -> Int (ap (proc-ref increment) 2)", INC,
                                                  PROC_REF_LOOP.replace("STATE", "g")),
    # The siblings of row role-model-procref-call (2026-12-10) outside a provider: a pure procedure called inside an
    # operand of a command's `:argv` or of an effectful procedure call crashed the same way on `main`; the control
    # binds the call with `let*` first, and the last row writes the `let*` there itself.
    "command-argv-defproc-call": row(value(1, "abku"),
        '() -> Int (command-result c :argv ("python" "c.py" (string/concat "a" (up "b")) "1") :returns Int)', UP),
    "effect-procedure-argument-defproc-call": row(value(1, "abku"), '() -> Int (st (string/concat "a" (up "b")))',
                                                   UP, ST),
    "effect-procedure-argument-defproc-call-bound": row(value(1, "abku"),
        '() -> Int (let* ((x (up "b"))) (st (string/concat "a" x)))', UP, ST),
    "effect-procedure-int-argument-defproc-call": row(value(8, "n"), "() -> Int (stn (+ 1 (dbl 3)))", DBL, STN),
    "effect-procedure-argument-let": row(value(1, "ab"), '() -> Int (st (string/concat "a" (let* ((y "b")) y)))', ST),
    # The review of that fix (2026-12-10): the call in an `and`, `or` or `if` condition inside the operand crashed
    # the same way on `main` (the condition's bindings come out before the operand's value); the control binds
    # the call with `let*` first. A `let*` that only renames a reference leaves no binding: built on `main`, the
    # operand is not bound first and the program keeps its digest (pinned below).
    "effect-procedure-and-argument-defproc-call": row(value(1, "t"), '() -> Int (sb (and (= (up "a") "aku") true))',
                                                       UP, SB),
    "effect-procedure-or-argument-defproc-call": row(value(1, "t"),
        '() -> Int (sb (or (= (up "a") "x") (= (up "b") "bku")))', UP, SB),
    "effect-procedure-and-argument-defproc-call-input": row(value(1, "t"),
        '((message String)) -> Int (sb (and (= (up message) "haku") true))', UP, SB, inputs=("message=ha",)),
    "effect-procedure-and-argument-defproc-call-in-let": row(value(1, "t"),
        '() -> Int (let* ((r (sb (and (= (up "a") "aku") true)))) r)', UP, SB),
    "effect-procedure-and-argument-defproc-call-bound": row(value(1, "t"),
        '() -> Int (let* ((x (up "a"))) (sb (and (= x "aku") true)))', UP, SB),
    "effect-procedure-if-condition-defproc-call": row(value(3, "n"), "() -> Int (stn (+ 1 (if (> (dbl 2) 3) 1 2)))",
                                                       DBL, STN),
    "effect-procedure-record-argument-procref-rename": row(value(1, "c"),
        '() -> Int (let* ((h (proc-ref up))) (sr (record Cfg :m (let* ((g h)) "c") :k 1)))', UP, CFG, SR),
}


# ---------------------------------------------------------------------------------------------
# A2: the confined controller of the run-reference tests, at 2.40.

A2_ROUTES = '''
  (defproc hide1r ((n Int)) -> Int (call one :seed n :revision "r"))
  (defproc hidepr ((n Int)) -> Int (call onep :seed n :revision "r"))
  (defproc viaparam1 ((f ProcRef[Int -> Int]) (xs List[Int])) -> Int
    (list/length (list/map-effect ((x xs)) :max 2 (f x))))
  (defproc par1 ((f ProcRef[Int -> Int])) -> Int
    (list/length (list/map-effect ((repo (list "a"))) :max 1 :parallel 1 :workspace repo (f 1))))
'''
P12 = refused("run_ref_placement_invalid")
A2_ROWS: dict[str, tuple[tuple, str]] = {
    "A2-C": (P12, "(let* ((xs (viaparam1 (proc-ref hide1r) (list 1 2)))) 1)"),
    "A2-G": (P12, '(let* ((xs (let-proc ((h ((n Int)) -> Int (call one :seed n :revision "r"))) '
                  "(viaparam1 (proc-ref h) (list 1 2))))) 1)"),
    "A2-M": (P12, "(let* ((xs (par1 (proc-ref hide1r)))) 1)"),
    "A2-named": (P12, "(list/length (list/map-effect ((x (list 1 2))) :max 2 (hide1r x)))"),
    "A2-path": (BUILDS, "(list/length (list/map-effect ((x (list 1 2))) :max 2 (hidepr x)))"),
}


# ---------------------------------------------------------------------------------------------
# Provider rows: the fixture of the evaluated provider tests, its source at 2.40, a stand-in `codex`.

OUTSIDE = "TEXT OF A FILE OUTSIDE THE WORKSPACE"
SLOTS = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defpath Report :kind relpath :under "artifacts" :must-exist false)
  (defrecord Result FIELDS)
  (defprompt review (:fills FILLS) -> Result "TEMPLATE")
  (defworkflow run (PARAMETERS) -> Result
    (provider-result providers.review :prompt (review ARGUMENTS))))'''


def slots(fields: str, fills: str, template: str, arguments: str, parameters: str = "(message String) (report Report)"):
    text = SLOTS
    for old, new in (("FIELDS", fields), ("FILLS", fills), ("TEMPLATE", template), ("ARGUMENTS", arguments),
                     ("PARAMETERS", parameters)):
        text = replace_exact(text, old, new)
    return text


@dataclass(frozen=True)
class ProviderRow:
    wanted: tuple | None
    source: str = provider_fixture.SOURCE
    prompt: tuple[str, str] | None = None  # the prompt extern's kind and path; "OUTSIDE" is the outside file
    inputs: tuple[str, ...] = ()
    payload: str = '{"ok":true}'


REPORT = ("--input", "report=artifacts/report.txt")
ONE_SLOT = "(report :path :out Report)"
COMMITTED = ("ran", 0, 1, 0)


def refused_before_launch(code: str) -> tuple:
    return ("ran", 1, 0, 0, code)


SLOT_NAMES_A_FIELD = refused_before_launch("duplicate_artifact_name")
SLOTS_SHARE_A_PATH = refused_before_launch("prompt_output_position_destination_collision")
ASSET_LEAVES_SOURCE_TREE = refused_before_launch("asset_file_read_failed")
# Row let-proc-provider-parameter-capture-forwarded and its neighbours.
PROVIDER_FORWARDED = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T
    (provider-result who :model model :prompt prompt))
  (defproc f2 ((w Provider) (m String)) -> Result
    (let-proc ((g ((t String)) -> Result (let* ((r (bind-proc (proc-ref role) :who w :model "m"))) (r (work :task t)))))
      (g m)))
  (defproc f3 ((w Provider) (m String)) -> Result (f2 w m))
  (defworkflow run ((message String)) -> Result (f3 providers.review message)))'''

ROLE_LOCAL_MAP = '(let* ((xs (list/map-effect ((t (list "a"))) :max 1 (g t)))) (record Result :ok true))'


def role_local(f2_body: str, who: str, *, call: str = '(g "x")', forwarded: bool = False) -> str:
    """`f2`'s body, LOCAL standing for its local `g` (which calls `role` with `who` and `f2`'s `m`), with `run`
    calling `f2` with an extern, or forwarded, through `f3` passing its own `Provider` parameter on."""
    local = f"(let-proc ((g ((t String)) -> Result (role {who} m 60 (work :task t)))) {call})"
    f3 = "  (defproc f3 ((w Provider) (m String)) -> Result (f2 w m))\n" if forwarded else ""
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {{task}}.")
  (defproc role :forall (T) ((who Provider) (model String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :timeout-sec timeout :prompt prompt))
  (defproc f2 ((w Provider) (m String)) -> Result {replace_exact(f2_body, "LOCAL", local)})
{f3}  (defworkflow run ((message String)) -> Result ({"f3" if forwarded else "f2"} providers.review message)))'''


def captured_result_map(result: str, *, in_procedure: bool, use: str = "(each (proc-ref f) (list 1 2))") -> str:
    """A local reading `r.ok`, `r` bound to RESULT (a provider call with provider `w`), passed with `proc-ref` to
    `each`, which calls it in a `list/map-effect`; written in `f2`, `w` its `Provider` parameter, or in `run`, `w`
    the extern. USE replaces the call of `each` (`spin` calls the local in a loop's condition)."""
    body = (f"(let* ((r {result})) (let-proc ((f ((x Int)) -> Bool r.ok)) "
            f"(let* ((n {use})) (record Result :ok (= n 2)))))")
    run = "(f2 providers.review message)" if in_procedure else replace_exact(body, " w ", " providers.review ")
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {{task}}.")
  (defproc role :forall (T) ((who Provider) (model String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :timeout-sec timeout :prompt prompt))
  (defproc each ((f ProcRef[Int -> Bool]) (xs List[Int])) -> Int (list/length (list/map-effect ((x xs)) :max 2 (f x))))
  (defproc spin ((f ProcRef[Int -> Bool])) -> Int
    (loop/recur :max 2 :state 0 :on-exhausted 0 (fn (s) (if (f s) (continue (+ s 1)) (done s)))))
  (defproc f2 ((w Provider) (message String)) -> Result {body})
  (defworkflow run ((message String)) -> Result {run}))'''


ROLE_HEAD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :timeout-sec timeout :prompt prompt))
'''
REBOUND_MODELS = ROLE_HEAD + '''  (defproc cat ((a String) (b String)) -> String (string/concat a b))
  (defproc aps ((f ProcRef[String -> String]) (s String)) -> String (f s))
  (defproc ask ((model String) (task String)) -> Result (role providers.review model 60 (work :task task)))
  (defworkflow run ((message String)) -> Result (let* ((r1 (bind-proc (proc-ref cat) :a message)) (message "son")
    (r2 (bind-proc (proc-ref cat) :a message)) (m1 (aps r1 "ku")) (m2 (aps r2 "net")) (a (ask m1 "one")))
    (ask m2 "two"))))'''
LOCAL_RESULT_MODEL = ROLE_HEAD + '''  (defproc pick ((m String) (s String)) -> String
    (let-proc ((g ((t String)) -> Bool (= t m))) (if (g s) "haiku" "sonnet")))
  (defworkflow run ((message String)) -> Result (let* ((m3 (pick "x" "x"))) (role providers.review m3 60 (work :task "t")))))'''
# The role's model an `if` the build cannot decide, bound by name: no local, no procedure.
ROLE_MODEL_IF_LET = ROLE_HEAD + '''  (defworkflow run ((message String)) -> Result
    (let* ((m3 (let* ((c (= "x" "x"))) (if c "haiku" "sonnet")))) (role providers.review m3 60 (work :task "t")))))'''
# Two role calls whose models are both undecided, so both calls share one preparation: an `if`, and a `match`.
ROLE_MODELS_IF_MATCH = ROLE_HEAD + '''  (defunion Choice (Fast (n Int)) (Slow (why String)))
  (defworkflow run ((message String)) -> Result
    (let* ((m1 (let* ((c (= message "x"))) (if c "haiku" "sonnet")))
           (m2 (match (if (= message "x") (variant Choice Fast :n 1) (variant Choice Slow :why "w"))
                 ((Fast f) "fable") ((Slow w) "opus")))
           (a (role providers.review FIRST 60 (work :task "one"))))
      (role providers.review SECOND 60 (work :task "two")))))'''
# A procedure calling its `ProcRef` parameter inside the model it passes to `role`: "ha" and "i" with "ku" appended.
ROLE_PROCREF_MODEL = ROLE_HEAD + '''  (defproc up ((s String)) -> String (string/concat s "ku"))
  (defproc ask ((f ProcRef[String -> String]) (m String) (t String)) -> Result
    (role providers.review (string/concat m (f t)) 60 (work :task t)))
  (defworkflow run ((message String)) -> Result (ask (proc-ref up) "ha" "i")))'''


def role_call(run: str) -> str:
    """RUN, the body of `run`, beside `up` ("ku" appended), `dbl`, a role caller `askd` calling `up` inside its
    model, a plain effectful procedure `plain`, `ask2` taking a record, and a workflow `sub` taking the model."""
    return ROLE_HEAD + f'''  (defproc up ((s String)) -> String (string/concat s "ku"))
  (defproc dbl ((n Int)) -> Int (+ n n))
  (defproc askd ((m String) (t String)) -> Result (role providers.review (string/concat m (up t)) 60 (work :task t)))
  (defproc plain ((model String) (task String)) -> Result (role providers.review model 60 (work :task task)))
  (defrecord Cfg (m String))
  (defproc ask2 ((c Cfg)) -> Result (role providers.review c.m 60 (work :task "t")))
  (defworkflow sub ((model String)) -> Result (role providers.review model 60 (work :task "t")))
  (defworkflow run ((message String)) -> Result {run}))'''


CAPTURED_PROVIDER_RESULT = '(provider-result w :prompt prompts.base :inputs (message) :model "m" :returns Result)'
CAPTURED_ROLE_CALL = '(role w "m" 60 (work :task message))'

# A role bound outside a local with a provider extern's name; the local never called.
EXTERN_ROLE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :timeout-sec timeout :prompt prompt))
  (defworkflow run ((message String)) -> Result
    (let* ((r (bind-proc (proc-ref role) :who providers.review :model "m" :timeout 60)))
      (let-proc ((g ((t String)) -> Result (r (work :task t)))) (record Result :ok true)))))'''

PROVIDER_ROWS: dict[str, ProviderRow] = {
    # A computed `String` bound to a provider's `:effort` through `bind-proc` (bound-value review): no refusal.
    "D27": ProviderRow(refused("provider_result_policy_operand_not_inline_lowerable"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Box (n Int))
  (defproc ap ((hook ProcRef[Box -> Box]) (input Box)) -> Box (hook input))
  (defproc role ((effort String) (input Box)) -> Box
    (provider-result providers.review :prompt prompts.base :inputs () :effort effort :returns Box))
  (defworkflow run ((n Int)) -> Int
    (let* ((input (record Box :n n)) (a (ap (bind-proc (proc-ref role) :effort (string/concat "lo" "w")) input))) a.n)))''',
                       inputs=("--input", "n=3")),
    "A3-path": ProviderRow(SLOT_NAMES_A_FIELD, slots("(ok Bool) (report Report)", ONE_SLOT, "Report={report}",
                           ":report report"), inputs=REPORT, payload='{"ok":true,"report":"artifacts/report.txt"}'),
    "A3-string": ProviderRow(SLOT_NAMES_A_FIELD, slots("(ok Bool) (report String)", ONE_SLOT, "Report={report}",
                             ":report report"), inputs=REPORT, payload='{"ok":true,"report":"x"}'),
    "A3-two-names": ProviderRow(COMMITTED, slots("(ok Bool) (summary String)", ONE_SLOT, "Report={report}",
                                ":report report"), inputs=REPORT, payload='{"ok":true,"summary":"x"}'),
    "B1": ProviderRow(SLOTS_SHARE_A_PATH, slots("(ok Bool)", "(a :path :out Report) (b :path :out Report)",
                      "A={a} B={b}", ":a report :b report"), inputs=REPORT),
    "B1-two-paths": ProviderRow(COMMITTED, slots("(ok Bool)", "(a :path :out Report) (b :path :out Report)",
                                "A={a} B={b}", ":a report :b other", "(message String) (report Report) (other Report)"),
                                inputs=(*REPORT, "--input", "other=artifacts/other.txt")),
    # No wanted outcome for the `input_file` rows: whether a prompt `input_file` is confined to the workspace is
    # the owner's open decision O6, and no specification gives a code for it. The `asset_file` controls show
    # the guard that exists.
    "A4-abs": ProviderRow(None, prompt=("input_file", "OUTSIDE")),
    "A4-dotdot": ProviderRow(None, prompt=("input_file", "../outside.md")),
    "A4-symlink": ProviderRow(None, prompt=("input_file", "link.md")),
    "A4-asset-abs": ProviderRow(ASSET_LEAVES_SOURCE_TREE, prompt=("asset_file", "OUTSIDE")),
    "A4-asset-dotdot": ProviderRow(ASSET_LEAVES_SOURCE_TREE, prompt=("asset_file", "../outside.md")),
    "A4-asset-symlink": ProviderRow(ASSET_LEAVES_SOURCE_TREE, prompt=("asset_file", "link.md")),
    # E15, fixed by run-operator-visibility design E2: the build still does not read the extern's path, and `run`
    # refuses a missing one at launch (exit 2, no run root, no launch). Its second spelling, an `asset_file`
    # outside the source tree, is the row `A4-asset-dotdot`.
    "E15-missing": ProviderRow(("ran", 2, 0, 0, "prompt_asset_missing"), prompt=("asset_file", "missing.md")),
    # D18: the provider extern bound by `let*` in the entry's body; fixed by Task P1 of the staged-authoring plan.
    "D18": ProviderRow(refused("prompt_value_escape"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (let* ((p providers.review)) (provider-result providers.review :prompt prompts.base :inputs (message) :returns Result))))'''),
    # Found by Task P3 of the staged-authoring plan (2026-11-29): a `let-proc` local that calls a reference with a
    # provider extern bound. Not caused by P3: a plain reference fails so on the base. Fixed 2026-11-30: a local
    # that copies a reference reads a bound extern's name as the extern and no longer captures it as a value
    # (`procedure_typecheck._bind_captured_references`); the call is then refused as the same call outside a local
    # is, a reference over a procedure that is not generic taking a provider as a value (`AMENDED_WANTED`). The role
    # idiom of P3 (row let-proc-role-capture) runs.
    "let-proc-provider-capture": ProviderRow(refused("prompt_value_escape"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defproc take ((w Provider) (k Int)) -> Int k)
  (defworkflow run ((message String)) -> Int
    (let* ((f (bind-proc (proc-ref take) :w providers.review))) (let-proc ((g ((q Int)) -> Int (f q))) (g 1)))))'''),
    "let-proc-role-capture": ProviderRow(COMMITTED, '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T
    (provider-result who :model model :prompt prompt))
  (defworkflow run ((message String)) -> Result
    (let* ((r (bind-proc (proc-ref role) :who providers.review :model "chosen-model")))
      (let-proc ((g ((t String)) -> Result (r (work :task t)))) (g message)))))'''),
    # Found by the review of the staged-authoring documents task (2026-11-29): a role bound from a `Provider`
    # parameter and called where an inner `let*` binds that parameter's name to another value. The operand kept as
    # written is read where the call is made; wanted: the refusal the same shape gives over an extern's name.
    "role-provider-parameter-shadowed": ProviderRow(refused("prompt_value_escape"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T
    (provider-result who :model model :prompt prompt))
  (defproc f2 ((w Provider)) -> Result
    (let* ((r (bind-proc (proc-ref role) :who w :model "m"))) (let* ((w 5)) (r (work :task "x")))))
  (defworkflow run ((message String)) -> Result (f2 providers.review)))'''),
    # Found while fixing the two rows above (2026-11-30), the same on `main`: a local that captures a `Provider`
    # parameter of its procedure and passes it to a `Provider` parameter, here through a role bound in its own body
    # (a direct call of the role with it crashes the same way). Wanted, by the coordinator's ruling (2026-11-30): the
    # refusal of a provider used as a value. Fixed the same day where the closed build lowers the capture and finds
    # no binder for it (`CommandScopeContext.bind`, `prompt_values.refuse_captured_provider`).
    "let-proc-provider-parameter-capture": ProviderRow(refused("prompt_value_escape"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run) (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T
    (provider-result who :model model :prompt prompt))
  (defproc f2 ((w Provider) (m String)) -> Result
    (let-proc ((g ((t String)) -> Result (let* ((r (bind-proc (proc-ref role) :who w :model "m"))) (r (work :task t)))))
      (g m)))
  (defworkflow run ((message String)) -> Result (f2 providers.review message)))'''),
    # Found by the re-check of the let-proc revision (2026-11-30), the same on `main`: the row above with the provider
    # forwarded through one more procedure (`f3` passes its `Provider` parameter to `f2`); a local passing it to `take`
    # through `f3` crashes the same way. The crash is in typecheck's strict pass, not where the row above is refused.
    "let-proc-provider-parameter-capture-forwarded": ProviderRow(refused("prompt_value_escape"), PROVIDER_FORWARDED),
    # Neighbours of the row above, each a `compiler_defect` on `main` the same way, refused with it (2026-12-01):
    # the local capturing a `let*` name bound to the parameter; forwarded through two procedures; a local passing it
    # to a procedure that is not generic. The last row is the procedure of the row above called by no one: `main`
    # crashes, it is refused (section 7.8 is a rule about the program's text). Since the section 7.8 rows' fix
    # (2026-12-01) each is refused where the local's captures are typed, at the local's binding.
    "let-proc-provider-parameter-capture-forwarded-let": ProviderRow(refused("prompt_value_escape"), replace_exact(
        replace_exact(PROVIDER_FORWARDED, "(let-proc ((g ((t String)) -> Result (let* ((r (bind-proc (proc-ref role) :who w",
                      "(let* ((p w)) (let-proc ((g ((t String)) -> Result (let* ((r (bind-proc (proc-ref role) :who p"),
        "(g m)))", "(g m))))")),
    "let-proc-provider-parameter-capture-forwarded-twice": ProviderRow(refused("prompt_value_escape"), replace_exact(
        PROVIDER_FORWARDED, "(defworkflow run ((message String)) -> Result (f3 providers.review message))",
        "(defproc f4 ((w Provider) (m String)) -> Result (f3 w m))\n"
        "  (defworkflow run ((message String)) -> Result (f4 providers.review message))")),
    "let-proc-provider-parameter-capture-take": ProviderRow(refused("prompt_value_escape"), '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defproc take ((w Provider) (k Int)) -> Int k)
  (defproc f2 ((w Provider) (n Int)) -> Int (let-proc ((g ((k Int)) -> Int (take w k))) (g n)))
  (defproc f3 ((w Provider) (n Int)) -> Int (f2 w n))
  (defworkflow run ((message String)) -> Int (f3 providers.review 1)))'''),
    "let-proc-provider-parameter-capture-unreached": ProviderRow(refused("prompt_value_escape"), replace_exact(
        PROVIDER_FORWARDED, "(f3 providers.review message)", "(record Result :ok true)")),
    # Found by the review of that fix (2026-12-01), each the same on `main`. Refused with it: the parameter reaches
    # the local's capture through two `let*` names, in one `let*` or two. Open: a local that captures the parameter
    # and the `String` parameter beside it, called with an extern (not forwarded); the local called in a
    # `list/map-effect` body, forwarded or not; a local in a called procedure capturing a `let*` name bound to an
    # extern, or `w` bound again to one. Wanted, by section 7.8: the refusal of a provider a local receives.
    "let-proc-provider-parameter-capture-chain-let": ProviderRow(refused("prompt_value_escape"),
        role_local("(let* ((p w) (q p)) LOCAL)", "q", forwarded=True)),
    "let-proc-provider-parameter-capture-chain-nested": ProviderRow(refused("prompt_value_escape"),
        role_local("(let* ((p w)) (let* ((q p)) LOCAL))", "q", forwarded=True)),
    "let-proc-provider-parameter-capture-second-capture": ProviderRow(refused("prompt_value_escape"),
        role_local("LOCAL", "w")),
    "let-proc-provider-parameter-capture-map-body": ProviderRow(refused("prompt_value_escape"),
        role_local("LOCAL", "w", call=ROLE_LOCAL_MAP)),
    "let-proc-provider-parameter-capture-map-body-forwarded": ProviderRow(refused("prompt_value_escape"),
        role_local("LOCAL", "w", call=ROLE_LOCAL_MAP, forwarded=True)),
    # A `let*` name bound to a provider extern is a binder: the local captures a provider (coordinator, 2026-12-01).
    "let-proc-provider-parameter-capture-extern-let": ProviderRow(refused("prompt_value_escape"),
        role_local("(let* ((p providers.review)) LOCAL)", "p")),
    "let-proc-provider-parameter-capture-extern-rebound": ProviderRow(refused("prompt_value_escape"),
        role_local("(let* ((w providers.review)) LOCAL)", "w")),
    # Found by the same review: the local passed with `proc-ref` to a procedure, `f2` reached through `f3`. `main`
    # refused it with `proc_ref_binding_parameter_unsupported`; the refusal of the captured provider speaks first.
    "let-proc-provider-parameter-capture-passed-forwarded": ProviderRow(refused("prompt_value_escape"), replace_exact(
        role_local("LOCAL", "w", call="(apply (proc-ref g))", forwarded=True), "  (defproc f2",
        '  (defproc apply ((f ProcRef[String -> Result])) -> Result (f "x"))\n  (defproc f2')),
    # Found by the section 7.8 rows' fix (2026-12-01): the row above with `f2` called with an extern, which kept
    # `main`'s `proc_ref_binding_parameter_unsupported` until the refusal moved to the local's captures; the local
    # never called, which built (a local capturing a provider binder is refused called or not, by the coordinator's
    # ruling of that day). Open, the same on `main`: a local in `f2` capturing only its `String` parameter, called.
    "let-proc-provider-parameter-capture-passed": ProviderRow(refused("prompt_value_escape"), replace_exact(
        role_local("LOCAL", "w", call="(apply (proc-ref g))"), "  (defproc f2",
        '  (defproc apply ((f ProcRef[String -> Result])) -> Result (f "x"))\n  (defproc f2')),
    "let-proc-provider-parameter-capture-uncalled": ProviderRow(refused("prompt_value_escape"),
        role_local("LOCAL", "w", call="(record Result :ok true)")),
    # Found by the section 7.8 rows' fix (2026-12-01), the same on its base: a role bound outside a local with a
    # provider extern's name, the local never called. Called, it ran; section 7.8 allows the shape with no
    # condition on the call (coordinator, 2026-12-01: wanted "builds"; it runs nothing). Fixed the same day: a local
    # never referenced kept the role as a capture parameter, refused as a captured provider.
    "let-proc-extern-role-uncalled": ProviderRow(("ran", 0, 0, 0), EXTERN_ROLE),
    # Fixed with the row above (2026-12-01), each refused the same way on `main`: the local a group member never
    # called, the role's name bound again after the local, and the row above in a procedure.
    "let-proc-extern-role-uncalled-group": ProviderRow(("ran", 0, 0, 0), replace_exact(
        EXTERN_ROLE, "(let-proc ((g ((t String)) -> Result (r (work :task t)))) (record Result :ok true))",
        "(let-proc ((g ((t String)) -> Result (r (work :task t))) (h ((t String)) -> Result (record Result :ok true))) "
        "(h message))")),
    "let-proc-extern-role-uncalled-rebound": ProviderRow(("ran", 0, 0, 0), replace_exact(
        EXTERN_ROLE, "(record Result :ok true))", "(let* ((r 1)) (record Result :ok true)))")),
    "let-proc-extern-role-uncalled-in-procedure": ProviderRow(("ran", 0, 0, 0), replace_exact(replace_exact(
        EXTERN_ROLE, "  (defworkflow run ((message String)) -> Result\n", "  (defproc f2 ((message String)) -> Result\n"),
        "(record Result :ok true)))))",
        "(record Result :ok true))))\n  (defworkflow run ((message String)) -> Result (f2 message)))")),
    "let-proc-string-capture-in-provider-procedure": ProviderRow(("ran", 0, 0, 0),
        replace_exact(role_local("LOCAL", "w"), "(role w m 60 (work :task t))", "(record Result :ok (= t m))")),
    # Found by the fix of row let-proc-effect-capture-passed (2026-12-01): a local reading a provider call's result,
    # passed to a procedure mapping over it. In `run`, `main` launches the provider again (twice in all); in `f2`,
    # with the provider its `Provider` parameter, `main` crashes.
    "let-proc-provider-result-capture-passed-map": ProviderRow(COMMITTED, captured_result_map(
        CAPTURED_PROVIDER_RESULT, in_procedure=False)),
    "let-proc-role-result-capture-passed-map": ProviderRow(COMMITTED, captured_result_map(
        CAPTURED_ROLE_CALL, in_procedure=False)),
    "let-proc-provider-result-capture-passed-map-in-procedure": ProviderRow(COMMITTED, captured_result_map(
        CAPTURED_PROVIDER_RESULT, in_procedure=True)),
    "let-proc-role-result-capture-passed-map-in-procedure": ProviderRow(COMMITTED, captured_result_map(
        CAPTURED_ROLE_CALL, in_procedure=True)),
    # Found by the review of the specialization-key fix (2026-12-01). The model through two references over one
    # pure procedure, `message` bound again between them: `main` launched `hainet` second.
    "bind-proc-rebound-name-passed-models": ProviderRow(("models", "haiku", "sonnet"), REBOUND_MODELS,
                                                        inputs=("--input", "message=hai")),
    # A procedure's result computed with a local, passed to `role` as its model. The local is incidental: every
    # `role-model-*` row but the controls crashed the same way on `main` (Part D of the let-proc capture design,
    # 2026-12-01): the build's call preparation met an `if` it could not decide and had no key for it.
    "let-proc-local-result-as-role-model": ProviderRow(COMMITTED, LOCAL_RESULT_MODEL),
    "role-model-if-let": ProviderRow(("models", "haiku"), ROLE_MODEL_IF_LET),
    "role-model-local-input": ProviderRow(("models", "sonnet"),
        replace_exact(LOCAL_RESULT_MODEL, '(pick "x" "x")', '(pick message "x")')),
    "role-model-local-task": ProviderRow(COMMITTED, replace_exact(
        LOCAL_RESULT_MODEL, '(role providers.review m3 60 (work :task "t"))', '(role providers.review "m" 60 (work :task m3))')),
    "role-model-plain-procedure": ProviderRow(("models", "haiku"), replace_exact(replace_exact(
        LOCAL_RESULT_MODEL, '(role providers.review m3 60 (work :task "t"))', '(ask m3 "t")'), "  (defworkflow run",
        '  (defproc ask ((model String) (task String)) -> Result (role providers.review model 60 (work :task task)))\n'
        "  (defworkflow run")),
    "role-model-local-string": ProviderRow(("models", "haiku"), replace_exact(LOCAL_RESULT_MODEL,
        '(let-proc ((g ((t String)) -> Bool (= t m))) (if (g s) "haiku" "sonnet"))',
        '(let-proc ((g ((t String)) -> String (if (= t m) "haiku" "sonnet"))) (g s))')),
    "role-model-two-calls-if-match": ProviderRow(("models", "haiku", "fable"),
        ROLE_MODELS_IF_MATCH.replace("FIRST", "m1").replace("SECOND", "m2"), inputs=("--input", "message=x")),
    "role-model-two-calls-match-if": ProviderRow(("models", "opus", "sonnet"),
        ROLE_MODELS_IF_MATCH.replace("FIRST", "m2").replace("SECOND", "m1"), inputs=("--input", "message=y")),
    # Controls, right on `main`: the procedure's result passed to `provider-result`, and the `if` bound to the name
    # directly.
    "role-model-provider-direct": ProviderRow(("models", "haiku"), replace_exact(LOCAL_RESULT_MODEL,
        '(role providers.review m3 60 (work :task "t"))',
        '(provider-result providers.review :model m3 :timeout-sec 60 :prompt (work :task "t"))')),
    "role-model-let-condition": ProviderRow(("models", "haiku"), replace_exact(ROLE_MODEL_IF_LET,
        '(let* ((c (= "x" "x"))) (if c "haiku" "sonnet"))', '(if (= "x" "x") "haiku" "sonnet")')),
    # Found by the review of Part D (2026-12-01), open on `main`: a call written inside the model argument of a role
    # call; here a procedure's `ProcRef` parameter (a `defproc` called there, also in a workflow, crashes the same way,
    # and so does a model from an input). The control binds the call's result with `let*` first.
    "role-model-procref-call": ProviderRow(("models", "haiku"), ROLE_PROCREF_MODEL),
    "role-model-procref-call-bound": ProviderRow(("models", "haiku"), replace_exact(ROLE_PROCREF_MODEL,
        "(role providers.review (string/concat m (f t)) 60 (work :task t))",
        "(let* ((x (f t))) (role providers.review (string/concat m x) 60 (work :task t)))")),
    # Fixed 2026-12-10 (the operand is bound before the call, as a `let*` is): the model literal in the procedure,
    # or from an input; a `defproc` called there, in a procedure or a workflow; and the siblings that crashed the same
    # way on `main`, a pure procedure called inside the timeout, an argument of a plain effectful procedure (model or
    # task), a record field passed to one, and a workflow call's binding.
    "role-model-procref-call-literal": ProviderRow(("models", "haiku"), replace_exact(ROLE_PROCREF_MODEL,
        "(string/concat m (f t))", '(string/concat "ha" (f t))')),
    "role-model-procref-call-input": ProviderRow(("models", "haiku"), replace_exact(ROLE_PROCREF_MODEL,
        '(ask (proc-ref up) "ha" "i")', '(ask (proc-ref up) message "i")'), inputs=("--input", "message=ha")),
    "role-model-defproc-call": ProviderRow(("models", "haiku"), role_call('(askd "ha" "i")')),
    "role-model-defproc-call-workflow": ProviderRow(("models", "haiku"),
        role_call('(role providers.review (string/concat "ha" (up "i")) 60 (work :task "t"))')),
    "role-model-defproc-call-workflow-input": ProviderRow(("models", "haiku"),
        role_call('(role providers.review (string/concat message (up "i")) 60 (work :task "t"))'),
        inputs=("--input", "message=ha")),
    "role-timeout-defproc-call": ProviderRow(("models", "haiku"),
        role_call('(role providers.review "haiku" (+ 1 (dbl 30)) (work :task "t"))')),
    "procedure-model-defproc-call": ProviderRow(("models", "haiku"),
        role_call('(plain (string/concat "ha" (up "i")) "t")')),
    "procedure-task-defproc-call": ProviderRow(("models", "haiku"),
        role_call('(plain "haiku" (string/concat "t" (up "i")))')),
    "procedure-record-argument-defproc-call": ProviderRow(("models", "haiku"),
        role_call('(ask2 (record Cfg :m (up "hai")))')),
    "workflow-call-binding-defproc-call": ProviderRow(("models", "haiku"),
        role_call('(call sub :model (string/concat "ha" (up "i")))')),
    # Found by the differential of the let-proc-effect-capture-passed fix, a crash on `main` too (another
    # signature): the same local passed to a procedure that calls it in a loop's condition. Fixed by the hoister
    # leaving the captured history alone.
    "let-proc-role-result-capture-passed-loop-in-procedure": ProviderRow(COMMITTED, captured_result_map(
        CAPTURED_ROLE_CALL, in_procedure=True, use="(spin (proc-ref f))")),
}

# E27 (tenth batch): `resume` of a run whose committed step has other inputs prints two commands "to run this
# step and every later one again": `invalidate`, then `resume … --accept-changes`. Run as printed, the second
# is refused; with a plain `resume` in its place (the control) the run recovers with two launches.
REMEDY_ROWS = {"E27": ("ran", 0, 2, 0), "E27-plain-resume": ("ran", 0, 2, 0)}

# E28 (provider session context plan, Task T7): `invalidate` of a step before a committed `must_not_repeat` command
# `b` cancels `b`'s commit too, and a plain `resume` then runs `b` again. The control invalidates `b` itself, the
# explicit consent, after which `b` runs exactly once more. Outcome: the exit code of a refused `invalidate`, else of
# the `resume`, and how many times `b` ran.
NEVER_ROWS = {"E28": ("ran", 2, 1, 0, "invalidate_must_not_repeat_committed"), "E28-invalidate-itself": ("ran", 0, 2, 0)}
NEVER_SOURCE = module(f'() -> Int (let* ((a {E("a", 1, "Int")}) '
                      '(b (command-result once :argv ("python" "c.py" "b" "2") :returns Int))) (+ a b))')

WANTED = {**{name: entry.wanted for name, entry in ROWS.items()},
          **{name: wanted for name, (wanted, _body) in A2_ROWS.items()},
          **{name: entry.wanted for name, entry in PROVIDER_ROWS.items()}, **REMEDY_ROWS, **NEVER_ROWS}


# ---------------------------------------------------------------------------------------------
# Observation.

def _env(*bin_dirs: Path) -> dict[str, str]:
    path = closed_path(REPO / "experiments" / "thread_m" / "no_provider", *bin_dirs)
    return {**os.environ, "PATH": path, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}


def _install(root: Path, files: dict[str, str]) -> Path:
    """Write the sources, the stand-in command and its boundary under `root`; the entry file's path."""
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    (root / "c.py").write_text(COMMAND, encoding="utf-8")
    (root / "commands.json").write_text(
        json.dumps({"c": {"stable_command": ["python", "c.py"], "closure": ["c.py"]}}), encoding="utf-8")
    return root / next(iter(files))


def _build(root: Path, source: str | dict[str, str], entry: str = "m::run"):
    root.mkdir(exist_ok=True)
    path = _install(root, source if isinstance(source, dict) else {"m.orc": source})
    return build_closed_program_bundle(FrontendBuildRequest(source_path=path, source_roots=(root,),
        entry_workflow=entry, command_boundaries_path=root / "commands.json", workspace_root=root))


def _run(root: Path, entry_file: Path, entry: str, inputs: tuple[str, ...]) -> tuple[tuple, str]:
    """The public `run` of a program that built: its value and command log, and the text to show on a failure."""
    flags = [flag for item in inputs for flag in ("--input", item)]
    done = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "run", str(entry_file.relative_to(root)),
        "--entry-workflow", entry, "--source-root", ".", "--command-boundaries-file", "commands.json", *flags],
        cwd=root, env=_env(), capture_output=True, text=True, check=False)
    log = (root / "log.txt").read_text(encoding="utf-8").split() if (root / "log.txt").exists() else []
    if done.returncode:
        return ("exit", done.returncode, *log), done.stderr
    return value(json.loads(done.stdout.splitlines()[-1]), *log), done.stderr  # the last line: a program may print


def observe(row_id: str, root: Path) -> tuple[tuple, str]:
    entry = ROWS[row_id]
    if entry.versus is not None:
        return ("digests", len({_build(root / name, text).program.digest
                                for name, text in (("a", entry.source), ("b", entry.versus))})), ""
    files = entry.source if isinstance(entry.source, dict) else {"m.orc": entry.source}
    path = _install(root, files)
    outcome = build_outcome(lambda: build_closed_program_bundle(FrontendBuildRequest(
        source_path=path, source_roots=(root,), entry_workflow=entry.entry,
        command_boundaries_path=root / "commands.json", workspace_root=root)))
    stated = {(WANTED[row_id] or ("",))[0], KNOWN.get(row_id, ("",))[0]}
    if outcome == BUILDS and "value" in stated:
        return _run(root, path, entry.entry, entry.inputs)
    return outcome, ""


def observe_provider(row_id: str, tmp_path: Path) -> tuple[tuple, str]:
    entry = PROVIDER_ROWS[row_id]
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text(OUTSIDE + "\n", encoding="utf-8")
    (root / "link.md").symlink_to(outside)
    (root / "artifacts").mkdir()
    for name in ("report.txt", "other.txt"):
        (root / "artifacts" / name).write_text("report\n", encoding="utf-8")
    fixture = provider_fixture._fixture(root, entry.source)
    if entry.prompt is not None:
        kind, path = entry.prompt
        fixture[2].write_text(json.dumps({"prompts.base": {kind: str(outside) if path == "OUTSIDE" else path}}),
                              encoding="utf-8")
    built = build_outcome(lambda: build_closed_program_bundle(fixture[3]))
    if built != BUILDS:
        return built, ""
    done = provider_fixture._cli(root, fixture, extra=entry.inputs, payload=entry.payload)
    requests = provider_fixture._requests(root)
    leaks = sum(OUTSIDE in request["prompt"] for request in requests)
    if "models" in {(WANTED[row_id] or ("",))[0], KNOWN.get(row_id, ("",))[0]} and not done.returncode:
        return ("models", *(request["argv"][request["argv"].index("--model") + 1] for request in requests)), done.stderr
    return _ran(done, len(requests), leaks), done.stderr


def _ran(done: subprocess.CompletedProcess, launches: int, leaks: int) -> tuple:
    """A provider row's outcome; a run that fails adds the diagnostic codes it prints, as `[code] ...` lines or as
    rendered diagnostics (`<path>:<line>:<column>: [code] ...`, a launch refusal)."""
    codes = re.findall(r"^(?:\S+:\d+:\d+: )?\[([a-z_0-9]+)\]", done.stderr, re.MULTILINE) if done.returncode else []
    return ("ran", done.returncode, launches, leaks, *codes)


def observe_printed_remedy(row_id: str, root: Path) -> tuple[tuple, str]:
    """E27: the last two commands a refused `resume` prints (`invalidate`, `resume`), run on a fresh changed-input run as
    printed; the control runs the `resume` without its flag."""
    run_id = prompt_file_fixture._changed_prompt_run(root)
    refused_resume = prompt_file_fixture._orchestrator(root, "resume", run_id)
    invalidate, resume = [words[words.index("-m") + 2:] for words in (
        shlex.split(line) for line in refused_resume.stderr.splitlines()
        if line.startswith("    ") and " -m orchestrator " in line)][-2:]
    if row_id == "E27-plain-resume":
        resume.remove("--accept-changes")
    prompt_file_fixture._orchestrator(root, *invalidate)
    done = prompt_file_fixture._orchestrator(root, *resume)
    return _ran(done, prompt_file_fixture._launches(root), 0), refused_resume.stderr + done.stderr


def _cli(root: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=root, env=_env(),
                          capture_output=True, text=True, check=False)


def observe_invalidated_never(row_id: str, root: Path) -> tuple[tuple, str]:
    """E28: run, `invalidate` the first step (the control: `b` itself), then a plain `resume`."""
    _install(root, {"m.orc": NEVER_SOURCE})
    command = {"stable_command": ["python", "c.py"], "closure": ["c.py"]}
    (root / "commands.json").write_text(json.dumps({"c": command, "once": {**command, "must_not_repeat": True}}),
                                        encoding="utf-8")
    ran = _cli(root, "run", "m.orc", "--entry-workflow", "m::run", "--source-root", ".",
               "--command-boundaries-file", "commands.json")
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    rows = [json.loads(line) for line in (run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()]
    a, b = [row["identity"] for row in rows if row["record"] == "committed"]
    invalidated = _cli(root, "invalidate", run_root.name, b if row_id == "E28-invalidate-itself" else a)
    resumed = _cli(root, "resume", run_root.name)
    done = invalidated if invalidated.returncode else resumed
    runs_of_b = (root / "log.txt").read_text(encoding="utf-8").split().count("b")
    return _ran(done, runs_of_b, 0), ran.stderr + invalidated.stderr + resumed.stderr


ROUTE = ("The route for a changed frozen fact is an amendment with a reason that names the date of the row in the "
         "plan's ledger recording it. AMENDED, `row id: (new signature, reason)`: for a known row whose defect stayed "
         "while its key moved, it may change the function of a crash or traceback of the same exception class (a "
         "traceback may become a coded crash) or the code of a refusal, nothing else; KNOWN then holds the new "
         "signature. AMENDED, `row id: (None, reason)`: for a deleted row. AMENDED_WANTED, `row id: (new wanted "
         "outcome, reason)`: for a wanted outcome that is loosened or changed (stating one where none was stated, or "
         "a value where `builds` was, needs no entry). KNOWN_AT_T0 and WANTED_AT_T0 are not edited, except to add a "
         "new row.")


def settle(row_id: str, observed: tuple, detail: str = "") -> None:
    """The one rule for every row: a known row gives its signature, any other row its wanted outcome."""
    wanted = WANTED[row_id]
    if row_id not in KNOWN:
        assert wanted is not None, f"{row_id} is not in KNOWN and states no wanted outcome: state it"
        assert observed == wanted, f"{row_id}: wanted {wanted}, got {observed}\n{detail}"
        return
    assert observed != wanted, (
        f"{row_id} now gives its wanted outcome {wanted}: the defect is fixed, delete its row from KNOWN, and its "
        "AMENDED entry if it has one")
    assert observed == KNOWN[row_id], (
        f"{row_id} moved from its known signature {KNOWN[row_id]} to {observed}. If the defect is fixed, delete "
        f"its row from KNOWN and state the wanted outcome. If it is a different wrong outcome, stop. {ROUTE}\n{detail}")


# ---------------------------------------------------------------------------------------------
# Tests.

@pytest.mark.parametrize("row_id", sorted(ROWS))
def test_program_row(row_id, tmp_path):
    settle(row_id, *observe(row_id, tmp_path))


# A row whose program builds on `main` and must keep `main`'s program digest, read from a build of `main`.
MAIN_DIGESTS = {
    "let-proc-literal-binder-pure-consumer-rebinds-name":
        "sha256:d4c1671d6dbab49f389263acc53ccd28ac7dc17ff8b17fb1f2812e8d389df6fa",  # main 2ce99fba6
    "let-proc-arm-field-let-in-procedure":
        "sha256:07e9c745ec256d54f04178c54e86338563a2a9c46b6f7842b3f8f96a37efce91",  # main 1dfb002d9
    "binder-origin-local-from-other-module-macro":
        "sha256:7f8beb6f4289260deeec44a672a996003ac18c20d2ddd506c48abdd3a23b340c",  # main c5f857102
    "binder-origin-same-named-files":
        "sha256:c71921b6b4499b71135aedd0938489e6ec41f1fbbc9a40d4b2c19805a798ba1f",  # main c5f857102
    "binder-origin-two-modules-if-condition-masked":
        "sha256:39249aebf8787c1e90a7803beaa52322dbc37fd9ab7c6adb36a30fb151ce113b",  # main c5f857102
    "computed-capture-beside-name":
        "sha256:d811328d035aacc632170a53cfe5608c1c00b9a327304042f7c85dfa13b21593",  # main d19f6f759
    "computed-capture-copied-consumer":
        "sha256:f14fcf027a838ddeaf1aa9fb331475a9f6357e9cfe2a9fd907b3fb9f51c2d987",  # main d19f6f759
    "computed-capture-macro-expanded-again":
        "sha256:642f4d1c4c3918ef842e473a796736501be841100c9f340073a46c0b7e0c1072",  # main d19f6f759
    # The same digest: the uncalled `p2` and `w2` are not in `m::run`'s closed program, so both build `p1` alone.
    "computed-capture-macro-in-uncalled-workflow":
        "sha256:642f4d1c4c3918ef842e473a796736501be841100c9f340073a46c0b7e0c1072",  # main d19f6f759
    "let-proc-arm-binder-passed-beside-command":
        "sha256:10f69a2c740c0ff0e32f339d7927a09cd83ad0cd19e20234bad81f1036c6d29e",  # main f54b82766
    "let-proc-arm-binder-two-modules":
        "sha256:aecac82fe90d1f56e3f310aadac34b52e9c2f62b8049c4ed5d307e722873e4af",  # main f54b82766
    "let-proc-arm-binder-two-modules-if-condition":
        "sha256:46c22310bf2fe91012ce7e52bccda05eaac6a7ab85f10e4a9821b375bf48a88f",  # main f54b82766
    "let-proc-arm-binder-macro-two-modules-command-in-lib":
        "sha256:4e4c323bae0505b520260944ee74cc9d22688c103e90275ef3293268b3a02ea4",  # main 84b9dca89
    "let-proc-arm-binder-nested-macro-two-modules":
        "sha256:bad6f350926fd31d366b2e3019ebca805699de63a5a7bfe5fdfca019125114fd",  # main 84b9dca89
    "let-proc-local-name-two-modules-generic":
        "sha256:4f22dde13e073da7977a90c5c302aad61c77c104a9a5020bf9af3e7635c13e31",  # main 64d38ab99
    # The controls of row role-model-procref-call, bound with `let*` first, and a `let*` that only renames a
    # reference, written inside an effect's operand: each leaves no binding before the operand (main 059ec2bf8).
    "role-model-procref-call-bound":
        "sha256:cf9e34df1ea10191b4650eec4a52656f524b93966bcaabf2da1b848ecd1924e5",
    "effect-procedure-argument-defproc-call-bound":
        "sha256:68da7b6da955088002a33317e85965512e4533075050952a29ac3b96415bcfbd",
    "effect-procedure-record-argument-procref-rename":
        "sha256:d89c2680ecd17be355251a221c6e9ac55a20cd1f0ae33658e8444b754034d35d",
}


@pytest.mark.parametrize("row_id", sorted(MAIN_DIGESTS))
def test_row_keeps_its_main_digest(row_id, tmp_path):
    from tests.workflow_lisp_closed_program_helpers import for_240_pin

    if row_id in PROVIDER_ROWS:
        tmp_path.joinpath("workspace").mkdir()
        request = provider_fixture._fixture(tmp_path / "workspace", PROVIDER_ROWS[row_id].source)[3]
        program = build_closed_program_bundle(request).program
    else:
        program = _build(tmp_path, ROWS[row_id].source).program
    assert for_240_pin(program).digest == MAIN_DIGESTS[row_id]


@pytest.mark.parametrize("row_id", sorted(A2_ROWS))
def test_confined_site_reached_from_a_map_body_row(row_id, tmp_path, monkeypatch):
    controller = replace_exact(run_ref_fixture.CONFINED, "EXTRA", "EXTRA " + A2_ROUTES)
    monkeypatch.setattr(run_ref_fixture, "CONFINED", controller)

    settle(row_id, build_outcome(
        lambda: run_ref_fixture._built(run_ref_fixture._map_program(tmp_path, A2_ROWS[row_id][1]))))


@pytest.mark.parametrize("row_id", sorted(PROVIDER_ROWS))
def test_provider_row(row_id, tmp_path):
    settle(row_id, *observe_provider(row_id, tmp_path))


@pytest.mark.parametrize("row_id", sorted(REMEDY_ROWS))
def test_printed_remedy_row(row_id, tmp_path):
    settle(row_id, *observe_printed_remedy(row_id, tmp_path))


@pytest.mark.parametrize("row_id", sorted(NEVER_ROWS))
def test_invalidated_never_repeat_row(row_id, tmp_path):
    settle(row_id, *observe_invalidated_never(row_id, tmp_path))


def test_known_list_only_shrinks():
    assert set(KNOWN) <= set(KNOWN_AT_T0)


def test_every_known_row_is_a_row():
    assert set(KNOWN) <= set(WANTED)


def test_a_known_signature_differs_from_its_frozen_one_only_by_amendment():
    moved = {row_id: signature for row_id, signature in KNOWN.items() if row_id in KNOWN_AT_T0
             and signature != (AMENDED[row_id][0] if row_id in AMENDED else KNOWN_AT_T0[row_id])}

    assert moved == {}, ROUTE


def _same_defect(frozen: tuple, new: tuple) -> bool:
    """A rename keeps the kind, and a crash its class; a traceback may become a crash of its class (TP1)."""
    if frozen[0] in ("crash", "traceback"):
        return new[0] in (frozen[0], "crash") and new[1] == frozen[1]
    return new[0] == frozen[0]


def _dated(reason: str) -> bool:
    return re.search(r"\b\d{4}-\d{2}-\d{2}\b", reason) is not None


def test_every_amendment_is_of_a_known_or_a_deleted_row_and_gives_a_dated_reason():
    """An amendment of a row that was fixed since is removed: only a known row has a signature to amend. The
    amended signature is the same defect under a moved key, not another failure."""
    wrong = {row_id for row_id, (signature, reason) in AMENDED.items()
             if (signature is None) != (row_id not in WANTED) or (signature is not None and row_id not in KNOWN)
             or (signature is not None and not _same_defect(KNOWN_AT_T0[row_id], signature))
             or not _dated(reason)}

    assert wrong == set(), ROUTE


def test_no_row_is_deleted_or_added_outside_the_frozen_list():
    deleted = {row_id for row_id, (signature, _reason) in AMENDED.items() if signature is None}

    assert set(WANTED) == set(WANTED_AT_T0) - deleted, ROUTE


def _stricter(frozen: tuple | None, new: tuple | None) -> bool:
    """An outcome stated where none was, or a value where only `builds` was."""
    return new is not None and (frozen is None or (frozen == BUILDS and new[0] == "value"))


def test_a_wanted_outcome_is_loosened_or_changed_only_by_amendment():
    changed = {row_id: wanted for row_id, wanted in WANTED.items()
               if row_id in WANTED_AT_T0 and wanted != WANTED_AT_T0[row_id]
               and not _stricter(WANTED_AT_T0[row_id], wanted) and row_id not in AMENDED_WANTED}

    assert changed == {}, ROUTE


def test_every_wanted_amendment_is_the_wanted_outcome_of_a_row_and_gives_a_dated_reason():
    wrong = {row_id for row_id, (wanted, reason) in AMENDED_WANTED.items()
             if row_id not in WANTED or WANTED[row_id] != wanted or not _dated(reason)}

    assert wrong == set(), ROUTE


def test_a_row_that_left_the_known_list_does_not_want_its_defect():
    pinned = {row_id for row_id in set(KNOWN_AT_T0) - set(KNOWN) if WANTED.get(row_id) == KNOWN_AT_T0[row_id]}

    assert pinned == set(), (
        "a row that left KNOWN wants the outcome it was known by. If that outcome was decided to be right, delete "
        f"the row and enter the decision as a pin under a new id. {ROUTE}")


def test_no_row_wants_a_crash():
    assert {row_id for row_id, wanted in WANTED.items() if wanted and wanted[0] in ("crash", "traceback")} == set()


def test_every_paired_or_shadowing_row_has_a_control():
    """A known row that builds, commits or gives a value where a refusal is wanted, and every known row the
    plan names (`PAIRED`), names a live control."""
    shadowing = {row_id for row_id, signature in KNOWN.items()
                 if signature[0] in ("builds", "value", "ran")
                 and WANTED[row_id] is not None and WANTED[row_id][0] in ("refused", "ran")}

    assert {row_id for row_id in shadowing | (PAIRED & set(KNOWN)) if not CONTROLS.get(row_id)} == set()


def test_no_control_is_a_known_row():
    controls = {control for group in CONTROLS.values() for control in group}

    assert (controls - set(WANTED), controls & set(KNOWN)) == (set(), set())


def test_no_id_is_written_twice_in_one_table():
    """A table literal keeps the last of two equal ids without a word, as when two branches add one id."""
    import ast
    from collections import Counter

    tables = (node for node in ast.walk(ast.parse(Path(__file__).read_text(encoding="utf-8")))
              if isinstance(node, ast.Dict))
    counts = (Counter(key.value for key in table.keys if isinstance(key, ast.Constant)) for table in tables)

    assert {key for count in counts for key, times in count.items() if times > 1} == set()


def test_every_key_of_the_pairing_tables_is_a_row():
    """A renamed row cannot lose its pairing silently."""
    assert (PAIRED | set(CONTROLS)) - set(WANTED) == set()
