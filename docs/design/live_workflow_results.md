# Plain text results for provider and agent calls

**Current contract · L5 · case 6.** This is the language and migration
decision for [untyped calls](../superpowers/specs/2026-12-26-live-workflows-design.md#untyped-calls-return-text).
The examples use the sole source target, 2.41, in local package 0.5.0.
The `reviewer` in the table is an ordinary Codex Agent outside managed work.
See the [drafting guide](../lisp_workflow_drafting_guide.md)
and [checked delivery contract](provider_result_delivery.md). The [roadmap](../plans/2026-12-26-live-workflows-roadmap.md)
and [results plan](../plans/2026-12-26-live-results-plan.md) own selection and delivery.

## The declaration chooses the transport

An agent can give a brief in its own words. A caller asking for an exact
decision still needs validation. Both a verbatim reply and a checked JSON
string have type `String`. Inferring delivery from the type would silently
change one of them.

| Ordinary call or prompt declaration | Workflow result | Delivery |
| --- | --- | --- |
| `(reviewer "Draft a brief.")` or `(providers.codex "Draft a brief.")` | `String` | Final assistant text |
| `(defprompt brief (:fills) "Draft a brief.")` | `String` | Final assistant text |
| `(defprompt brief (:fills) -> String "Draft a brief.")` | `String` | Checked string |
| Explicit `-> Value`, `-> Decision` or another admitted result | Declared type | Existing checked contract |
| Extern prompt with `:returns String`, `:returns Value` or another admitted result | Declared type | Existing checked contract |

A callable literal uses text. A named application uses its own declaration
in either spelling, including `provider-result :prompt`.
Preserve the [grammar](workflow_lisp_frontend_specification.md#22-provider-result).
An extern in the long form still requires `:inputs` and `:returns`. An
applied named prompt owns its declaration. Adding `:returns` there remains
`prompt_return_redeclaration_forbidden`. An enclosing function's expected
type cannot manufacture a declaration. No new top type is needed.

Reject a text call with `:out` at the slot with `provider_text_output_slot_unsupported`.
Phased, two-turn and materialization options on such a call refuse with
`provider_text_delivery_unsupported`. A `provider-bundle-path` projection
from text fails with `provider_bundle_path_source_invalid` even through
aliases and specialized prompt parameters. Require a proven bundle-producing
origin in the independent checker. Preserve the rules for host input
and commands. A reply containing
`true` is a string. The [lead](live_workflow_interaction.md) must still give
a checked answer or pass. The predicate inside
[`when-ready`](live_workflow_timing.md#only-the-guarded-body-is-delayed) requires a
checked Boolean. Those features, the [navigator](live_workflow_sessions.md)
and the [editor](live_workflow_editing.md) can use explicit checked prompts
independently of this change.

## Keep the choice through compilation

In [prompts.py](../../orchestrator/workflow_lisp/prompts.py),
`PromptDef.return_contract_declared` already distinguishes an omitted arrow
from `-> Value`. At 2.40 omission synthesized checked `Value` and a callable
literal synthesized checked `String`. At 2.41 `literal_prompt_application`
marks the literal implicit before normalization. Omitted arrows resolve to
`String` with the same false declaration flag. A host question with that
prompt still requires an explicit answer type.

Carry the actual declaration through source and typed imports,
[prompt specialization](../../orchestrator/workflow_lisp/prompt_values.py),
forwarded `Prompt[T]` parameters and roles bound over `std/ask`. A generic
body can defer the choice until specialization. Preserve existing restrictions
on where a prompt parameter can travel. Retain `result_mode` through WCC
and the closed provider or agent-turn node. The independent checker accepts
`text` only with the exact `String` descriptor and no output contract, and
`checked` only with a matching contract. Reject missing, contradictory or
unknown modes on new ordinary nodes. Show the resolved choice in dry-run.

[Python](../../orchestrator/py/declarations.py) keeps mandatory `returns=`
on its prompt constructors and decorator. Explicit `returns=str` stays
checked. The template function's annotation describes the template.
Preserve omission on imported Lisp prompts through generated calls.

## Which bytes become a result

Render fills, documents and authorized context normally. Text delivery
adds no output instruction, bundle path environment variable, result file,
parsing turn or repair. Retain orphan detection in
[attempt_processes.py](../../orchestrator/workflow/evaluated/attempt_processes.py)
using an attempt locator independent of any output destination.

Require the adapter to identify one successful terminal response to the
dispatched turn. Preserve its decoded assistant text exactly, including
Unicode, CRLF, spaces, fences, quotes and JSON-looking content. For example,
the five characters `"yes"` survive with both quotes. A checked JSON string
with the same encoding yields the three characters `yes`. An explicitly
present empty string succeeds. Missing, truncated, malformed, ambiguous or
wrong-turn completion evidence fails without publication. Never substitute progress
before a tool call, reasoning, tool results, terminal rendering or a later
session reply. Render untrusted control characters safely in views without
changing the stored value. Keep existing timeout, usage and spend controls.

[Transport admission](../../specs/providers.md#ordinary-text-delivery) checks
built-in Codex exec JSONL metadata. Plain calls use the metered exec stream
directly. An observed source can use that same stream. Open input, forks,
separate observation transports, workflow overrides and managed work lack
this route. A text turn cannot share an allocation with managed work.
Unsupported combinations refuse before dispatch with `provider_final_text_unsupported`
naming the adapter, mode and missing capability. The [headless command route](../../specs/providers.md#native-provider-commands)
already publishes a coordinator-owned `String` for a direct `Provider` call.
Reuse its transport helpers where they apply. Ordinary calls and agent turns
still require their own evidence. A quoted slash line remains ordinary data.
Reject a transport that would execute it as a command.

## Identity and recovery

Include the mode in the program digest and position-independent effect
declaration, including the agent's provider view. Bind `input_parts.delivery`
to the digest of `text/1` for text. Hash the delivered prompt and retain
normal operands, dependency digests and policy. Keep the site and activation
address stable. Recompute using the recorded rendering on replay. A mode
change prevents reuse even when prompt and value coincide. Reject divergent
inputs with `effect_input_diverged` and show the affected calls in edit
previews.

The writer commits the inline string and its canonical JSON string digest
in the [memo](../../specs/state.md). Keep `result_path` as the reserved
attempt locator only. On fresh return, reuse and replay, leave
`committed_result_path` absent on the value. Ignore a stray file. Uncommitted ordinary calls
retain their existing retry restrictions.

**Agent correlation.** Ordinary checked turns use a result path embedded in
the prompt. For fresh and resumed text turns, the [Codex bridge](../../orchestrator/providers/bundled/live_codex.py)
uses app-server RPC with `danger-full-access` on the ordinary route. It
verifies thread policy and the writer persists the native locator before
releasing the prompt. The bridge matches the keyed user item and terminal
turn before emitting the normalized JSONL final reply and completion.
The installed read-only probes used modified settings.

[Completion](../../orchestrator/workflow/evaluated/agent_turns.py)
and [recovery](../../orchestrator/workflow/evaluated/agent_turn_recovery.py)
use a unique request key in `agent_turn_receipt.v2` intent before dispatch.
Require out-of-band native evidence binding that key to the exact successor
of the recorded predecessor, session generation, turn and completion position.
A process locator or matching prompt is insufficient. Compare live and native
completion before commit. The periodic skill checker uses its own keyed proof.

Extend the versioned receipt to retain the prepared text and digest with
the existing attempt and input binding. After a crash, quiesce and reconcile
against the same native evidence. Recover an unprepared result only from
that proven completion, even if the captured stream is incomplete. A
contradictory live turn ID or reply blocks recovery with `agent_turn_unresolved`.
Commit a valid prepared attempt once. Preserve
[agent recovery](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
including first-turn bootstrap limits and refusal on uncertain continuation.
Settle and replay a commit from its inline proof without consulting a live
session or appending again.

## One public cut

Migrate callers by declaration origin. Preserve implicit JSON
by writing `-> Value` and checked literals by using explicit zero-fill
`-> String` prompts with escaped braces. Review each intentional transition
to text. A header-only rewrite can silently change successful programs.

Follow [targets and identity](../../specs/versioning.md#targets-and-identity).
The local cut replaces 2.40 with 2.41 across maintained source, stdlib,
generated examples, fixtures, Python defaults, imports, children, REPL and LSP.
Retain frozen evidence. The recovery map in
[targets.py](../../orchestrator/contracts/closed_program/targets.py) assigns
`v0.2.1` to 2.35–2.39 and the local `archive/last-2.40-b014f8486` (package
0.4.1) to 2.40. Report, dashboard and monitor can read those histories.
Old source and mixed graphs refuse with migration guidance.
Resume (including accepted edits), invalidation, input settlement and REPL
attach must refuse retired runs with `run_target_retired` before lock,
compilation or write. Live controls and publication APIs also respect the
[inspection boundary](../../specs/cli.md#executable-support-boundary).
Never retarget a saved run.

## Evidence to advance

The [installed checks](../plans/2026-12-26-live-provider-compatibility.md#ordinary-terminal-extraction)
cover one modified ephemeral read-only Codex 0.180.0 extraction and
[keyed read-only turns](../plans/2026-12-26-live-provider-compatibility.md#keyed-codex-session-after-correcting-resume).
They establish neither unrestricted dispatch nor installed crash recovery.
The [results plan](../plans/2026-12-26-live-results-plan.md) owns verification
and the [release runbook](../release_runbook.md#verify-one-release-candidate)
controls publication. Local admission confers no public release.

Through the public CLI and closed-path stand-ins, run both string modes
and explicit `Value` through the [same wrapper](../../tests/test_workflow_evaluated_prompt_values.py).
Vary the assistant reply independently of the checked bundle. Verify exact
downstream values, missing-bundle failure, empty versus absent text, malformed
nodes, unsupported adapters with zero launches and unchanged checked batch,
observer and chat behavior. Interrupt alternating checked and text agent
turns before preparation, commit and settlement. Count native appends on
resume and reject mismatched receipts. Require a reviewed compiler
differential and [frozen-run checks](../../tests/test_release_recovery.py)
on copies. Require one demonstrated installed provider route and one
demonstrated agent route, with explicit exclusions for other modes,
before making text the public default. Withhold the cut for unexplained
behavior changes, cross-mode reuse or mutation of retired evidence.
