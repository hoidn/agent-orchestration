# Provider Calls From An Existing Session: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_call_fork_session.md): `:fork-session` on `provider-result` starts a
Claude Code or Codex call from a session named by its id without modifying it, and
`:continue-session` appends an agy call to a conversation, by explicit opt-in. It owns the order of
work, the tests, the documents that change, the probe tranche and its ledger. The design owns the
behavior; `specs/` describe the checkout until each task lands. Status: written 2026-11-29, revised
the same day after an independent review and two owner answers; not selected for execution,
nothing implemented, nothing spent. Not copy-safe guidance.

## Owner Questions

| # | Question | Answer or default |
| --- | --- | --- |
| Q1 | Append to the source session? | **Answered 2026-11-29 (owner, question dialog): "Opt-in append".** Append by explicit opt-in (`:continue-session`), agy only in slice 1. Claude and Codex always fork and never touch the source; the owner chose the option that does not offer append for them, so `:continue-session` on a Claude or Codex template is refused in slice 1 (`provider_session_continue_unsupported`). Without the opt-in, an agy session id is refused before launch (`provider_session_fork_unsupported`). |
| Q2 | Agents started from a session? | **Answered 2026-11-29 (owner, question dialog): "Provider calls first".** Agents from an outside session are slice 2, after the Agent Sessions design is amended and reviewed (design D6). |
| Q3 | Source sessions from another directory than the run's workspace? | Default: allowed wherever the CLI allows it. If probe P1 shows Claude cannot resume across directories, the preflight refuses with `provider_session_cwd_mismatch` instead of a failed attempt. |
| Q4 | Keep forked sessions in the provider's home (they appear in `claude --resume` and `codex resume` pickers, one per attempt)? | Default: yes (the CLIs' default), so a fork can be inspected or resumed by hand. The alternative is Claude `--no-session-persistence` and Codex `--ephemeral`. |
| Q5 | Keyword names. | Default: `:fork-session` and `:continue-session`. |

## Approach

Both operands follow the path `:model` takes through the frontend, the closed node's `policy` and
the independent checker. A fork changes only the argv of the call's own template, from a two-row
table (Claude: append `--resume ${SESSION_ID} --fork-session`; Codex: insert `fork ${SESSION_ID}`
after `exec` and append `-`). An agy append sends a resume request through the template's existing
`resume_command` and is a `repeat: never` node. A preflight beside the spend-cap check refuses bad,
missing or unsupported sources before `started`. No new module; no change to the usage reader, the
native-store adapters or Agent Sessions. What it makes harder later is in the design's
[section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later).

## Footprint

About 160 production lines in 17 existing files, about 400 test lines in one new test file, about
110 documentation lines. The frontend rows were traced from `bb2d2111` (which added `:model` and
`:effort`) and from every place that lists them today.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | both keywords in `provider-result`'s allowed set; two fields on `ProviderResultExpr`, elaborated like `:model`; the exclusivity refusal | 22 |
| `orchestrator/workflow_lisp/macros.py` | both keywords in the hygiene set `{":prompt", ":model", ":effort"}` | 1 |
| `orchestrator/workflow_lisp/expression_traversal.py` | both fields in the `ProviderResultExpr` child list | 4 |
| `orchestrator/workflow_lisp/functions.py` | both fields in `_normalize_expr` | 10 |
| `orchestrator/workflow_lisp/prompt_values.py` | both fields in `_provisional_call`'s operands (a call through a `Provider` or `Prompt[T]` parameter) | 1 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | both join the `model`/`effort` String and inline-subset checks; the phased refusal | 10 |
| `orchestrator/workflow_lisp/typecheck_agents.py` | both in the agent-turn unsupported list | 2 |
| `orchestrator/workflow_lisp/wcc/elaborate.py`, `wcc/model.py`, `closed/preparation_check.py` | payload keys beside `model`, in the payload transform and the allowed payload set | 4 |
| `orchestrator/workflow_lisp/closed/effects.py` | both in the policy field list; `repeat: "never"` when `continue_session` is present | 3 |
| `orchestrator/workflow_lisp/closed/agent_effects.py` | `refuse_parallel_effects` also finds a provider node with `continue_session` (`parallel_session_append_boundary`) | 8 |
| `orchestrator/contracts/closed_program/check.py` | allow both policy keys, inline `String` check like `model`, exclusivity, `repeat: never` on a provider only with `continue_session` | 6 |
| `orchestrator/providers/registry.py` | `_FORKS` table beside `_TRANSPORTS`, `fork_argv(template)`, the Codex fork option allowlist pinned to `codex-cli 0.172.0` | 25 |
| `orchestrator/providers/executor.py` | `prepare_invocation(..., fork_session=None)` applies `fork_argv` and passes the id to `_build_command`'s existing `session_id` substitution; `session_preflight(provider_name, ...)` through the same template lookup as `prepare_invocation`: id form, CLI support, allowlist, adapter `locate`, size and SHA-256 of the source | 45 |
| `orchestrator/workflow/evaluated/providers.py` | `_prepare_provider_invocation` passes `fork_session`, or `ProviderSessionRequest(RESUME, continue_session)`; writes `session_source.json` into the attempt | 15 |
| `orchestrator/workflow/evaluated/runtime.py` | call `session_preflight` after `check_spend_cap`, raising the existing `_PreflightRefusal` | 5 |
| `orchestrator/providers/session_transport_agy.py` or the executor's failure mapping | only if probe P3 pins an unknown-id signature: classify it `provider_session_not_found` | 0 to 8 |

Places that list `model`/`effort` and are deliberately not changed:
- `agent_forms.py`: the `agent` constructor belongs to slice 2.
- `orchestrator/py/emit.py`: the typed Python frontend is out of scope and emits only the keywords it supports.
- `provider_phased_delivery/models.py` and `evaluated/phased_providers.py`: phased delivery refuses both operands at compile time.
- `workflow/prompt_identity.py`: it validates the executor's prepared model, effort and timeout; a session id is not prompt-attempt identity, and the evaluated input digest owns it.
- `providers/types.py` `CALL_POLICY_OPTION_ORDER`: call policy is translated into template parameters, which a session id is not.

## Tasks

Tests first: T1 writes every test and sees each fail for the expected reason; T2 to T4 make them
pass. Stand-in `claude`, `codex` and `agy` on `closed_path(...)` from `tests/agent_session_shims.py`
(imported, not edited). An autouse fixture sets `CLAUDE_CONFIG_DIR` and `CODEX_HOME` to seeded
temporary homes for every test of the file. No test asserts prompt text. The `orchestrator run`
driver follows `tests/test_workflow_evaluated_provider_usage.py`.

### T1. Tests (3.5 h)

`tests/test_provider_fork_session.py`, with its own stand-ins. Each is a Python script that logs
its argv and stdin to a requests file. The Claude and Codex stand-ins write a new session file on
a fork without touching the source. The agy stand-in appends to a conversation file and names it
in its stream. Each writes the result bundle and prints metered transport lines when given the
structured-output flags.

1. A program with each operand, as a literal and as a workflow input, compiles; the closed node's
   `policy` holds it; `:continue-session` makes the node `repeat: never`. A program without them
   builds the same closed program and memo digests as on the base commit.
2. Compile refusals, by code: a non-`String` or effectful operand; both operands on one call; either
   on an agent turn; either with `:delivery phased`; `:continue-session` inside a parallel map
   worker, directly and through a called `defproc`.
3. A wrapper: a user `defproc` with `Provider`, `String` and `Prompt[T]` parameters, bound by
   `bind-proc` into two roles and called twice, passes `:fork-session` through; each call is its
   own provider step with its own identity and its own fork.
4. Executor unit: for every built-in `claude*` and `codex*` template and its `_metered` variant, the
   prepared argv holds the fork fragment at its place, the id as one token and, for Codex, `-` last.
   `agy` and `gemini` refuse `:fork-session`. A workflow Codex template with `-s read-only` refuses
   it, naming the option.
5. Run with `claude_metered`: the stand-in received `--resume <id> --fork-session`; the source file
   is byte-identical; the typed result is committed; `usage.json` is `reported`;
   `session_source.json` holds the source's size and digest and no path.
6. Run with `codex_metered`: the stand-in received `exec fork <id>` and `-` last, and read the
   prompt on stdin.
7. Run with `agy_metered` and `:continue-session`: one append to the conversation, the stream names
   the same id, the result is committed. A stand-in stream naming another conversation fails the
   call.
8. agy non-repeat: (a) the stand-in fails the first launch, and `resume` refuses
   `lexical_restore_pending_effect_unsafe` with no second request; (b) the run is killed after the
   stand-in appended and before the commit, and `resume` refuses the same way, neither
   re-dispatching nor adopting the pending attempt, and the conversation holds one appended turn;
   (c) after commit, `resume` reuses the result; `invalidate` of the step and then `resume` appends
   once more.
9. Preflight refusals leave no `started` row and exit with the code: a short or non-UUID Claude or
   Codex id (`provider_session_id_invalid`); unknown UUID, and a Codex id given to a Claude
   template (`provider_session_not_found`, naming the home, not the file); `agy` with
   `:fork-session` (`provider_session_fork_unsupported`); `claude_metered` with `:continue-session`
   (`provider_session_continue_unsupported`); a seeded duplicate under two Claude project
   directories (`provider_session_ambiguous`, defensive). After seeding the session, `resume`
   completes the run.
10. Fork resume: after commit, delete the source; `resume` reuses the result and the stand-in is not
    called. After a failed first attempt (stand-in exits 1 once), the second attempt forks again:
    two requests, two forks, the source unchanged.

Run `pytest --collect-only tests/test_provider_fork_session.py`.

### T2. Frontend and closed program (3.5 h, parallel with T3)

The thirteen frontend and contract files of the footprint table. Passes T1 items 1 to 3.

### T3. Executor and registry (2.5 h, parallel with T2)

`registry.py` and `executor.py`. Passes T1 item 4 and the preflight half of item 9.

### T4. Runtime launch and preflight (2.5 h, after T2 and T3)

`evaluated/providers.py` and `runtime.py`. Passes T1 items 5 to 10. Before T4 merges, the
[probe tranche](#probe-tranche) runs from this branch and its answers close three small branches:
P1's cross-directory result (add the `provider_session_cwd_mismatch` check, about 8 lines, and a
T1 case) and its system-prompt result (add `--system-prompt-snapshot off` to the Claude fragment or
not), and P3's unknown-id signature (classify it or not).

**The replay gate, stated once.** No transcript may reach run records. If a probe shows a CLI's
stdout repeating earlier turns, T4 does not merge, and the plan returns to the design.

### T5. Documents (2.5 h, after T4)

In the same change as the code:

- [Providers](../../specs/providers.md): a section "Provider calls from an existing session" after
  "Metered templates and usage" (argv per CLI, the Codex allowlist and its pinned version, the agy
  append and its non-repeat rule, preflight codes, records, metering and the spend-cap overshoot),
  and a note in the quick-reference table.
- [Frontend specification §22.4](../design/workflow_lisp_frontend_specification.md#224-call-local-provider-policy):
  both keywords in the grammar and the allowed-key list, with the exclusivity and phased rules.
- [Drafting guide](../lisp_workflow_drafting_guide.md#8-structured-provider-results): one recipe
  with the D1 example. It says that a `std/ask` role cannot fork and gives the `ask-in-session`
  wrapper `defproc`, the agy append with its non-repeat rule, the experiment rule and the cap
  advice.
- [Capability matrix](../capability_status_matrix.md): a row "Provider calls from an existing
  session". It reads `Implemented` for Claude fork, Codex fork and agy append with stand-ins, and
  carries the live behavior per the probes, pinned to Claude Code `2.1.332`, `codex-cli 0.172.0`
  and `agy 1.5.20` (or the versions probed).
- [Versioning](../../specs/versioning.md): an entry under "Source admitted without a new target".
- The design's status line and its [design README](../design/README.md) row.

Run `python scripts/check_doc_links.py` on every changed `.md`.

### T6. Verification and review (2 h)

Narrow selectors first:
- the new test file
- `tests/test_workflow_lisp_provider_call_policy.py`
- `tests/test_workflow_lisp_std_ask.py`, `tests/test_workflow_lisp_ask_roles_example.py`
- `tests/test_workflow_lisp_staged_authoring.py`, `tests/test_workflow_lisp_staged_authoring_differential.py`
- `tests/test_workflow_evaluated_provider_usage.py`, `tests/test_provider_agy.py`
- the agent-session tests

Then `scripts/invariants/inv.sh` for the base commit and for the tip into two directories. The
files must be byte-identical: no compile outcome and no digest moves. Then
`pytest -q -n 16 --dist=worksteal --sample 10`, then the whole suite before merging to `main`.

End-to-end: T1 items 5 to 8 run the public `orchestrator run` and `resume` with stand-ins; the
probes run the same programs against the real CLIs. One independent review of the diff.

Total: about 16.5 hours, plus the probe tranche (about 1 hour of the coordinator's time).

## Order And Collisions

T1, then T2 and T3 in parallel (disjoint files), then T4. The probe tranche runs on T4's branch,
then T4 merges, then T5 and T6.

Another session has uncommitted work in the main checkout on the Claude native store: SDK
task-notification turns (background `Bash` and `Monitor` tasks) and transcript-only resume
clean-up notices join one logical turn. It touches `orchestrator/providers/native_store.py`,
`native_store_claude.py`, `specs/providers.md` (the native completion paragraph),
`docs/design/workflow_lisp_agent_sessions.md`,
`docs/design/workflow_lisp_provider_context_values.md`, and the agent-session tests and shims.

- This plan edits none of those files except `specs/providers.md`, in a different section (after
  "Metered templates and usage", against the native completion paragraph near the top). T5 lands
  after that work is committed, or merges with `--ff-only --autostash` when the hunks do not
  overlap.
- The preflight calls `native_store_adapter(...).locate`, which that work does not change.
- That work is a prerequisite of slice 2 (design D6).

The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) (not
implemented) also edits `executor.py` (process groups, `_execute`) and `registry.py`
(`plain_call`, `_plain` templates). Those are different functions; whichever lands second rebases.
The preflight resolves the template through the executor's own lookup, so it follows `plain_call`
if that lands first.

## Probe Tranche

For the coordinator to approve as it stands; nothing runs before the approval is a row of the
ledger.
- **Purpose:** verify the CLI behavior the design marks "to be verified", through the
  implementation on T4's branch: each call is an `orchestrator run` of a probe program with a
  metered template, so it exercises the real template, fragment and preflight.
- **Credentials:** subscription logins only, no API key:
  - Claude: the owner's subscription.
  - Codex: the ChatGPT login; `codex login status` is checked first.
  - agy: the owner's Google login, with `GEMINI_API_KEY` and `GOOGLE_API_KEY` removed from the
    environment.
- **Figures and retries:** no retry; measure-free figures only (exit status, ids, file digests,
  stream fields, usage), no quality claim.
- **Files:** each probe works in scratch directories, makes its own source session, and hashes and
  reads only that session's file.

Programs:
- **`seed.orc`:** one `provider-result` whose prompt carries a nonce and returns `{ok}`.
- **`fork.orc`:** the design's D1 example with `:fork-session`, returning `{nonce, marker}`.
- **`continue.orc`:** the same shape with `:continue-session`.

The source session's id is read from the seed attempt's metered stdout.

| Probe | Model | Calls | Each call must show | Cap |
| --- | --- | --- | --- | --- |
| P1 Claude | `claude-haiku-5-5`, effort `low`, template `claude_metered` | 1. `orchestrator run seed.orc` in scratch directory A, whose `CLAUDE.md` asks to end answers with marker M1. 2. Change A's `CLAUDE.md` to marker M2; `orchestrator run fork.orc --input source_session=S` in A. 3. The same run from scratch directory B. 4. Only if call 2 shows M1: the CLI directly in A, `claude -p --resume S --fork-session --system-prompt-snapshot off --output-format stream-json --verbose --model claude-haiku-5-5` | 1: exit 0 and a session id S. 2: nonce recalled; a new session id; S's file SHA-256 unchanged; no earlier-turn rows on stdout; the `init` line's tools, permission mode and cwd are those of the launch; M1 or M2 says whether the record is reused. 3: works or fails (Q3, the cwd check). 4: M2 means `off` restores the run's prompt | 4 calls, USD 0.15 priced |
| P2 Codex | `gpt-6-luna`, effort `low` (the third tier; Haiku cannot run under Codex), template `codex_metered` | 1. `orchestrator run seed.orc` in A. 2. `orchestrator run fork.orc --input source_session=S` in A. 3. The same from B | 1: a thread id S. 2: nonce recalled; a new `thread_id`; S's rollout SHA-256 unchanged; the prompt read through `-`; no earlier-turn events on stdout. 3: works or fails (cwd filtering for an explicit id) | 3 calls, USD 0.10 priced |
| P3 agy | `gemini-3.8-flash`, effort `low` (the pair the Antigravity backend plan verified), template `agy_metered` | 1. `orchestrator run seed.orc` in A. 2. `orchestrator run continue.orc --input target_session=C` in A. 3. `orchestrator run continue.orc` with a fresh random UUID | 1: a conversation id C. 2: nonce recalled; the stream's `conversation_id` is C; exit 0; the result committed. 3: the exit status and stream or stderr signature of an unknown id, with no conversation created under it | 3 calls (call 3 may make no model request), at most 60,000 input tokens in all. Gemini has no price row, so cost is unknown and no `--max-cost-usd` applies |

Total: at most 10 calls; USD 0.25 priced for P1 and P2; P3 bounded by tokens.

**Fail-closed branches.** Stop the tranche, do not merge T4, and return to the design if any of
these holds:
- **P1 or P2:** a source file's digest changed; stdout replays earlier turns; or (P1) the `init`
  line shows tools, permission mode or cwd not from the launch.
- **P1 or P2:** the marker or the nonce is ambiguous.
- **P2:** the prompt is not read through `-`.
- **P3:** call 2's stream names another conversation.
- **P3:** call 3 creates a conversation under the unknown id, or exits 0.
- **Any probe:** a usage limit or an infrastructure failure leaves a question unanswered; that is
  reported as unanswered, not retried.

## Risks

- A fork of a long owner session is expensive: every call pays for the whole context, and a
  parallel map of forks pays per item. The cap is checked before each call, so one call can
  overshoot it (design D7 says what the author can do).
- A session near its context limit plus the run's prompt can trigger the CLI's compaction or fail;
  that is an ordinary provider failure.
- The inherited instructions of the owner's session (on Claude possibly its recorded system prompt)
  can pull against the run's prompt; validation catches a malformed result, not a biased one.
- An agy append that crashed before its commit blocks the step in that run: the operator checks the
  conversation and starts a new run. That is by design, and it costs a run.
- Hidden input: an uncommitted step uses the source as it is at that moment.
- Forking a session that is open in an interactive window at the same moment is not probed.

## User-Input Conditions

Q3 to Q5 if the owner wants other than the defaults; the coordinator's approval of the probe
tranche; slice 2 after the Agent Sessions amendment.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Design and plan written by a planning subagent on `claude-opus-5-5` (Opus 5.5). Deviation recorded by the coordinator: design and planning normally run on Fable 5.1 under `CLAUDE.md`'s roles; this one ran on Opus because of a usage limit. Evidence: code read at `837bb7fc`; CLI help read from Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20`; no model call; no session transcript or credential file read. Commit `c0d7964e`. |
| 2026-11-29 | Independent review of `c0d7964e`: accept after fixes, four majors and minors, all accepted. Applied by the same subagent (Opus 5.5, same deviation): the footprint traced from `bb2d2111` and every current listing of `:model` (17 files); wrappers by a user `defproc` and a `bind-proc` test; the Codex fork option allowlist and `-` always appended; Claude's system-prompt snapshot probed, with the shipped default and its reason; UUID ids; fail-closed branches; the replay gate once, before T4 merges; probes as `orchestrator run` of the design's programs; `inv.sh` and the policy, `ask` and staged-authoring tests in T6; D6's concrete blocker and the Agent Sessions amendment; committed forks never re-run; source size and digest as attempt evidence; autouse home fixture; diagnostics name the home only; preflight through the executor's lookup; the ambiguous case as defensive. Owner answers recorded under Q1 and Q2. The agy append designed (design D3). |
| 2026-11-29 | Probe tranche P1 to P3 proposed above; not approved, nothing spent. |
