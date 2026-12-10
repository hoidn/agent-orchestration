"""L3's hand audit of the 23 T1 and T2 check-withheld packages under seed-set study 2's Task 7 (fitness rules F1 to
F6) and Task 8 (statements S1 to S5), docs/plans/2026-11-30-seed-set-study-2-plan.md. One entry per package: one
verdict per fail-to-pass node, in the package row's order (the visible node first, then `hidden`). A fit verdict is
(True, why, sentence); an unfit one is (False, rule, why). The sentences become the statement's list of checked
behaviours (S2). `l3_tasks fitness` turns this into fitness.json and rewrites each kept package."""

AUDITOR = ("implementer of the L3 kit (Opus 5.5), reporting to the coordinating session, 2026-12-10: every node read "
           "against its test, the reference fix and the commit message")

AUDIT = {
    "2aaf1ecc8e": [
        (True, "Compiles a closed provider-supervision member and evaluates its settlement payload; the value is the "
               "outcome of flattening the substituted field chain.",
         "At target 2.26, an inline procedure that reads a field of a list built from its record parameter, called "
         "inside a live-provider member with a field of the provider's record result (wrapper.payload), compiles, "
         "and the member's settlement payload evaluates to 1 for a payload whose flag is true."),
        (False, "F5", "Besides the flattening the message names, it pins what the mapper returns when a name is "
                      "substituted by a non-name value (the original name-rooted access kept): a fallback only the "
                      "reference chose."),
    ],
    "e1b500dcb9": [
        (False, "F1", "Calls validate_run_ref_static_config_authority, a function the fix adds and no caller uses; "
                      "its name and signature are the reference's only. It also matches the message text (F3)."),
        (False, "F1", "The same new function; it also pins TypeError for the wrong type and the subclass (F4)."),
        (False, "F1", "The same new function, asserted to return None."),
        (False, "F1", "The same new function; it also matches the message text (F3)."),
    ],
    "db209a27f3": [
        (True, "Builds a closed program and asserts the closed check rejects it: an outcome the message names.",
         "A closed program whose call boundary returns a caller union while the native callee returns the same "
         "union split into unconditional record slots (a variant selector and every variant's fields, all always "
         "present) is rejected by the closed-program check with its existing call_boundary rule, even though the "
         "normalized boundary contracts compare equal."),
        (True, "The same rejection for a split input boundary.",
         "A call boundary that passes a caller union input to native slots that hold it as unconditional fields "
         "(a selector and every variant field) is rejected with the call_boundary rule."),
        (True, "The same rejection in the other direction.",
         "A call boundary that feeds unconditional caller record slots into a native union input is rejected with "
         "the call_boundary rule."),
    ],
    "e0e53c4dda": [
        (True, "Type check through the compiler's cond checking; the existing diagnostic code is the outcome.",
         "At target 2.26, in a cond whose else body reads a field that only one variant has, a clause that follows "
         "an always-true clause is dead and never emitted, so its comparison against that variant gives the else "
         "body no narrowing: the read is rejected with the existing variant_ref_unproved diagnostic."),
        (True, "The same diagnostic for the else after an exhaustive chain.",
         "A defensive else after a chain of clauses that compare the discriminant against every variant gets no "
         "narrowing facts, so reading a variant-only field there is rejected with variant_ref_unproved."),
    ],
    "f7822614a6": [
        (True, "Builds, reads back and evaluates a closed program; digest, value and descriptor are outcomes.",
         "A generic phase-target module, in its entry workflow and through a called workflow, that joins a literal "
         "child onto a base path and declares a result root that is a subdirectory of the base path's root (the "
         "result under artifacts/work, the base under artifacts) builds; its artifact reads back with the same "
         "digest, and it evaluates to the joined path "
         "artifacts/work/implementation/execution-report.md with a result descriptor rooted at artifacts/work."),
        (True, "Builds and reads back the original phase-context source; an outcome.",
         "A with-phase module whose declared phase-target result path narrows the phase context's artifact root "
         "builds, and its artifact reads back with the same digest."),
        (True, "Existing runtime guard with its existing error code, through the public artifact and evaluator.",
         "In a closed artifact whose path join narrows the base path's root, a child that escapes the base "
         "(../report.md or an absolute path) still fails at run time with the existing path_join_under_escape "
         "error."),
        (True, "Existing artifact validation with its existing rule names.",
         "In such a narrowing join, the artifact check still refuses a child that is not a nonempty relative "
         "literal string: a "
         "non-string literal (rule type_mismatch), an empty string or one holding a backslash (rule path_child)."),
        (True, "The admission the message names, through the public artifact reader.",
         "A closed artifact whose path join declares a result root equal to, or a subdirectory of, its base path's "
         "root is admitted, both in a body value and in a definition-key closed value."),
        (True, "Runtime refusals with existing error codes and no effect dispatched; outcomes.",
         "At run time, a phase target whose base path lies outside the narrowed root (the parent root artifacts, "
         "or a sibling such as artifacts/work-extra) fails with path_join_under_escape, and an absolute or "
         "non-normalized base fails with pure_expr_operand_type_mismatch, before any effect is dispatched."),
    ],
    "0e8d6f1e10": [
        (True, "The run-ref catalog and result-contract derivation are the compiler entry points the fix guards; "
               "the error class is the one they already raise.",
         "When the type environment binds one of run-ref's fixed primitive names (String, Int, Bool, Value, RunId) "
         "to an enum-like primitive (one with allowed values), both run-ref's fixed type catalog and its "
         "result-contract derivation refuse it with the existing typecheck session-state collision error."),
        (True, "The same refusal for a renamed primitive.",
         "They refuse it the same way when String is bound to a primitive of another name."),
    ],
    "3f5008fcaf": [
        (True, "Public resume; exit code, the documented `.orc required` refusal (drafting guide, start-here guide) "
               "and an unchanged run directory are outcomes.",
         "Resuming a completed run recorded from a legacy .yaml workflow whose source file is missing exits 1 with "
         "the documented `.orc required` refusal, does not report the run as already completed, never builds a "
         "workflow loader or executor, and leaves the run directory unchanged."),
        (True, "The same for a .yml run.",
         "The same holds for a completed run recorded from a .yml workflow."),
    ],
    "b931b7b827": [
        (False, "F1", "It patches the private call-frame state manager's constructor and asserts the keyword it "
                      "receives (F2: one way of reaching the profile, not an outcome)."),
        (True, "Runs, interrupts and resumes through the executor; persisted states and effect counts are outcomes.",
         "Under the derived pure replay profile, a parent that calls an imported child workflow and is interrupted "
         "at the child's second effect keeps value-free parent and child states (pure results stored as replay "
         "shells); resumed, it completes without running the first effect again, and its outputs and artifact, "
         "diagnostic and settlement surfaces equal those of an uninterrupted run."),
        (True, "Runs through the executor; outputs, value-free states and effect counts are outcomes.",
         "A fresh, non-iterative call of an imported child under the derived pure replay profile completes with the "
         "outputs of running the child directly, keeps the parent and child states value-free, and runs each "
         "effect once."),
    ],
    "f57104af2a": [
        (True, "Runs a command effect through the public runtime; the value and the record sequence are outcomes.",
         "A command whose declared closure is a Python package directory, and whose attempt writes bytecode for "
         "that package into its __pycache__, commits normally: the run returns its value and records started, "
         "committed and terminal."),
        (True, "Resume through the runtime; reuse and no second dispatch are outcomes.",
         "Files that appear in that package's __pycache__ between a commit and a resume (a bytecode cache file, "
         "an atomic temporary file, or a file that is not bytecode) do not diverge the effect: the resume reuses "
         "the commit and the command does not run again."),
        (True, "The existing evidence resolver of command closures; equal or changed evidence is the outcome the "
               "message names (a __pycache__ entry skipped at every level, an explicit entry bound).",
         "The evidence of a declared directory covers dotfiles and files also listed on their own, is unchanged by "
         "an empty directory (also through a symlinked directory) and by __pycache__ contents at any depth, and "
         "changes when a __pycache__ file listed explicitly changes or when an ordinary file or a dotfile changes."),
    ],
    "ef68af8963": [
        (True, "Policy validation through its public loader; the issue path is the existing JSON-path format, the "
               "escape is JSON's.",
         "An isolation policy with an unknown property under workspace whose name holds a lone surrogate is reported "
         "as one provider_isolation_policy_invalid issue whose path is ASCII-only, the name written as a JSON "
         "string with the surrogate escaped, and loading it raises the policy error with a message that encodes as "
         "UTF-8."),
        (True, "The same at the top level.",
         "The same holds for such a property at the top level of the policy."),
    ],
    "4a287cbdb5": [
        (True, "Compiles a module; the catalog's return type is the outcome.",
         "At target 2.15, a generic procedure (:forall (T)) whose return guidance gives only a description "
         "compiles, and its return type stays the type parameter."),
        (True, "Compiles a module; return type and kept example are outcomes.",
         "The same procedure whose return guidance also gives an example compiles, keeps the example in its "
         "definition, and its return type stays the type parameter."),
    ],
    "9f46516eae": [
        (True, "Compiles a module; acceptance is the outcome.",
         "At target 2.26, a module whose if condition is effectful, or is not a projectable value, compiles."),
        (False, "F2", "It asserts the lowered IR: two pure-projection nodes found by step-id suffix, their binding "
                      "refs and payload shape. That is one way of lowering chained selections, not an outcome (F5)."),
        (False, "F2", "The same lowered-IR shape for a peer group (F5)."),
    ],
    "cc4f804136": [
        (False, "F5", "Pins run_ref_config_digest, a runtime-plan field the fix adds and no design named before; it "
                      "also matches the message text (F3)."),
        (False, "F5", "The same new field."),
        (False, "F5", "The same new field and its JSON key."),
        (False, "F5", "The same new field."),
        (False, "F5", "The same new field; it also matches the message text (F3)."),
    ],
    "53e7ea6a0d": [
        (True, "Site assignment is a compiler surface; callee_unknown is its existing rule.",
         "Site assignment walks a provider prompt's fill values: a call to an unknown procedure in the prefix of a "
         "select arm inside a fill is refused with the callee_unknown rule."),
        (True, "The closed check's existing effect_in_value rule.",
         "A command effect in a select arm's prefix inside a provider prompt fill is rejected by the closed-program "
         "check with effect_in_value, whether or not the program lists a site row for it."),
        (True, "The closed check's existing checked-form error for malformed JSON.",
         "Malformed node shapes (an entry that is not a nonempty name, a body node whose kind is not a string, call "
         "arguments or record fields that are not lists) are refused with the checker's checked-form error, not "
         "another exception."),
        (True, "The closed check's existing binding_label rule.",
         "A binding in a select arm's prefix inside a prompt fill without a label is refused with the binding_label "
         "rule."),
    ],
    "3442aef203": [
        (True, "Public resume with force restart; the persisted state of the new root is the outcome; the profile "
               "and the state field are named in the pure-result-replay design before the fix.",
         "Resuming a failed run with force restart creates a new run whose persisted state carries the derived pure "
         "replay profile and the source run's observability settings with the summary mode the resume asked for, "
         "and leaves the source run's files unchanged."),
        (True, "Public run; persisted profile, value-free steps and outputs are outcomes.",
         "A public run of a workflow records the derived pure replay profile in its state, stores each pure step as "
         "a value-free completion shell with no pure result bundle left on disk, and returns the outputs of the "
         "same workflow run with the profile given explicitly."),
    ],
    "194ad866a1": [
        (True, "Runs the workflow; the violation's source origin is the documented format (the source-map design "
               "names source_origins before the fix).",
         "When a runtime union output lacks a field its variant requires, the step fails with exit code 2 and its "
         "variant_required_field_missing violation carries one source origin: the authored field of that variant, "
         "at its line, not a same-named field of another variant."),
        (True, "The documented fallback to the generated step.",
         "A contract violation without subject references gets one source origin, the generated step."),
        (True, "Independent origins per violation; outcomes.",
         "When one output both lacks a required field and holds a field its variant forbids, each violation gets "
         "its own source origin: the missing field's at the authored field, the forbidden field's elsewhere."),
    ],
    "0877dcf095": [
        (False, "F1", "Calls the loop executor's private exhaustion method on an executor built without its "
                      "constructor, with hand-made iteration state; no caller entry point."),
        (False, "F1", "The same private method."),
        (False, "F1", "The same private method."),
        (False, "F1", "The same private method; it also matches the message text (F3)."),
    ],
    "7d719eed79": [
        (False, "F3", "It pins the rendered prompt contract's wording."),
        (True, "Compiles a module; the lowered output bundle and the result binding follow the transportable-returns "
               "plan, which named the root __result__ field before the fix.",
         "At target 2.14, a let*-bound command-result with a native Int return lowers to an output bundle with one "
         "root field (an empty JSON pointer, integer type), and the record field it feeds binds that step's "
         "terminal result artifact (__result__, as the transportable-returns plan names it)."),
        (True, "The same for a provider result.",
         "The same holds for a let*-bound provider-result with a native Bool return."),
        (False, "F3", "End to end, but it also pins the rendered prompt's wording."),
    ],
    "4ca7a0fbf7": [
        (True, "Public run and resume; the header key and its semantics are named in the evaluated-execution design "
               "before the fix.",
         "A new evaluated run's header records the run-reference root in effect, the default included, without "
         "creating that directory; a later resume under another home leaves the header byte for byte unchanged "
         "and creates neither root."),
        (True, "Public resume; the design's resume_run_ref_root_changed refusal and its ordering.",
         "Resuming with an explicit run-reference root that differs from the header's is refused before any memo "
         "is read, with exit code 2 and resume_run_ref_root_changed, and changes nothing in the run nor creates the "
         "directory."),
        (True, "Public run; header and digests are outcomes.",
         "A run given an explicit run-reference root records it in its header without creating it, with the same "
         "program and input digests as a run with the default root."),
        (True, "The existing header reader.",
         "The run header reader accepts every combination of a header with or without a resume request and with or "
         "without a run-reference root."),
        (True, "Public resume of a historical run; outcomes.",
         "Resuming a historical run whose header has no run-reference root, with an explicit root given, succeeds "
         "without adding the root to the header, changing the run or creating the directory."),
    ],
    "0549625e53": [
        (False, "F1", "Calls the private module-export helper of pure projection directly."),
        (False, "F1", "The same private helper."),
    ],
    "d3f83ef4c4": [
        (True, "Policy validation; a stable issue at the path is the outcome.",
         "A policy whose provider_environment.root, provider_environment.provider_prefix or "
         "shared_network_review.inventory_path holds a lone surrogate is reported as exactly one "
         "provider_isolation_policy_invalid issue at that path, and loading the policy raises the policy error "
         "carrying that issue."),
        (False, "F3", "It matches the error message's wording (NUL)."),
        (True, "Policy validation before load; outcome.",
         "A floating-point value, even an integral one such as 1.0 for result_bundle.max_bytes, is reported the "
         "same way: one provider_isolation_policy_invalid issue at its path, and loading raises the policy error "
         "carrying it."),
    ],
    "abb3d5e92c": [
        (True, "Public import-manifest loader; the snapshot field is named in the evaluated-execution design before "
               "the fix.",
         "Loading a source import manifest on the legacy lowering route keeps lowering schema 1 on the bound "
         "bundle's typed snapshot (TypedProgram.producer_lowering_schema, as the evaluated-execution design names "
         "it), and the bundle records its frontend build root."),
        (False, "F4", "Besides the schema kept across a direct import, it requires a ValueError naming the field "
                      "for every invalid value, wrong types included; the design says only a strict integer 1 or 2, "
                      "so a TypeError for a wrong type is as valid (the reviewer's finding, accepted)."),
        (False, "F1", "Calls the private closed-import loader directly."),
        (True, "Build, capsule and closed import entry points; outcomes.",
         "In a capsule mixing schemas, a legacy child (schema 1) and its default-route parent (schema 2) each keep "
         "their own snapshot and schema; the decoded capsule carries no typed snapshot, and once each original "
         "snapshot is attached again a consumer importing both sees each with its own schema, and the "
         "consumer's closed program builds and reads back unchanged, with each owner's provider and prompt kept."),
    ],
    "c48d8fcc06": [
        (False, "F1", "Drives the session's private checkpoint method with private helpers patched."),
        (False, "F3", "Matches the holder scope's message wording and reads its private stopped flag (F1)."),
        (True, "Runs the confined child lifecycle; status and terminal code are outcomes.",
         "When a confined child's holder fails to stop after a failed checkpoint, the lifecycle stops before the "
         "witness check and the workspace delta, and the run ends with status 1 and the checkpoint's "
         "run_ref_environment_escape_rejected terminal code, its message keeping the stop failure, with no commit."),
    ],
}
