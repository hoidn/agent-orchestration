# Provider Calls Forked From An Existing Session: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_call_fork_session.md): one optional `:fork-session` operand on
`provider-result` that starts the call from a Claude Code or Codex session named by its id,
without modifying that session. It owns the order of work, the tests, the documents that change,
the live-probe gate and its ledger. The design owns the behavior; `specs/` describe the checkout
until each task lands. Status: written 2026-11-29, not reviewed, not selected for execution,
nothing implemented, nothing spent. Not copy-safe guidance.

## Owner Questions

Each has the default the plan proceeds on if it is not answered.

| # | Question | Default |
| --- | --- | --- |
| Q1 | Should a call also be able to *append* to the source session (the run's prompt and reply land in your conversation, and a retry appends again)? This is the only way agy could take part. | No. Fork only; agy and every other non-forking CLI are refused before launch (`provider_session_fork_unsupported`). An opt-in would be a second keyword, `:continue-session`, designed then. |
| Q2 | Do you also want an `agent` started from a session (first turn forks, later turns continue the fork)? | Not in this plan. Slice 2, after this one lands, after the other session's Claude native-store work lands, and after a probe shows the adapter reads sessions you made interactively. |
| Q3 | May the source session come from another directory than the run's workspace? | Yes wherever the CLI allows it. If probe P1 shows Claude cannot resume across directories, the preflight refuses with `provider_session_cwd_mismatch` instead of a failed attempt. |
| Q4 | Should forked sessions be kept in the provider's home (they appear in your `claude --resume` and `codex resume` pickers; one per attempt)? | Yes (the CLIs' default), so a fork can be inspected or resumed by hand. The alternative is Claude `--no-session-persistence` and Codex `--ephemeral`. |
| Q5 | Keyword name. | `:fork-session`, which says what happens and leaves `:continue-session` free for Q1. |

## Approach

The operand follows the path `:model` already takes through the frontend, the closed node's
`policy` and the independent checker; the executor changes only the argv of the call's own
template from a two-row table (Claude: append `--resume ${SESSION_ID} --fork-session`; Codex:
insert `fork ${SESSION_ID}` after `exec`); a preflight beside the spend-cap check refuses bad,
missing or unforkable sources before `started`. No new module, no session request, no change to
the usage reader, the native-store adapters or Agent Sessions. What it makes harder later is in
the design's [section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later).

## Footprint

About 75 production lines in 12 existing files, about 260 test lines in one new test file, about
70 documentation lines.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | `:fork-session` in `provider-result`'s allowed keywords; `fork_session` field on `ProviderResultExpr`, elaborated like `:model` | 12 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | `fork_session` joins the `model`/`effort` String and inline-subset checks; refusal with `:delivery phased` | 8 |
| `orchestrator/workflow_lisp/typecheck_agents.py` | `fork-session` in the agent-turn unsupported list | 1 |
| `orchestrator/workflow_lisp/wcc/elaborate.py`, `wcc/model.py`, `closed/preparation_check.py` | payload key `fork_session` beside `model` | 3 |
| `orchestrator/workflow_lisp/closed/effects.py` | `fork_session` in the policy field list | 1 |
| `orchestrator/contracts/closed_program/check.py` | allow the policy key; inline `String` check like `model` | 2 |
| `orchestrator/providers/registry.py` | `_FORKS` table beside `_TRANSPORTS`, `fork_argv(template)` | 15 |
| `orchestrator/providers/executor.py` | `prepare_invocation(..., fork_session=None)`: apply `fork_argv`, pass the id to `_build_command`'s existing `session_id` substitution; refuse when `fork_argv` is None | 10 |
| `orchestrator/workflow/evaluated/providers.py` | `_prepare_provider_invocation` passes `policy["fork_session"]`; `check_fork_source(template, session_id, cwd)` (id format, fork support, adapter `locate`) | 30 |
| `orchestrator/workflow/evaluated/runtime.py` | call `check_fork_source` after `check_spend_cap`, raising the existing `_PreflightRefusal` | 4 |
| `tests/test_provider_fork_session.py` | new: stand-ins, compile, run, preflight, resume | 260 |

## Tasks

Tests first: T1 writes every test and sees each fail for the expected reason; T2 to T4 make them
pass. Every test uses stand-in CLIs on `closed_path(...)` from `tests/agent_session_shims.py`
(imported, not edited) with `CLAUDE_CONFIG_DIR` and `CODEX_HOME` set to seeded temporary homes;
none asserts prompt text. The `orchestrator run` driver follows
`tests/test_workflow_evaluated_provider_usage.py` (`--provider-externs-file providers.json`).

### T1. Tests (2.5 h)

`tests/test_provider_fork_session.py`, with its own small stand-in `claude` and `codex` (a Python
script that logs its argv and stdin to a requests file, writes a new session file for a fork
without touching the source, writes the result bundle, and prints metered transport lines when
given the structured-output flags):

1. A program with `:fork-session` as a literal and as a workflow input compiles; its closed node's
   `policy` has `fork_session`. A program without it builds the same closed program and memo
   digests as on the base commit (the pattern of `test_memo_rows_and_program_digests_are_unchanged`).
2. Compile refusals, by diagnostic code: a non-`String` operand, an effectful operand, on an agent
   turn (`agent_turn_option_unsupported`), with `:delivery phased`.
3. Executor unit: for every built-in `claude*` and `codex*` template and its `_metered` variant,
   the prepared argv contains the fork fragment at its place and the id as one token; `agy` and
   `gemini` refuse.
4. Run with `claude_metered`: the stand-in received `--resume <id> --fork-session`; the source
   session file is byte-identical afterwards; the typed result is committed; `usage.json` is
   `reported`.
5. Run with `codex_metered`: the stand-in received `exec fork <id>` and the prompt on stdin.
6. Preflight refusals leave no `started` row and exit with the code: unknown id
   (`provider_session_not_found`), a Codex id given to a Claude template (`provider_session_not_found`),
   `agy` (`provider_session_fork_unsupported`), `--model` as id (`provider_session_id_invalid`),
   two matching files (`provider_session_ambiguous`). After seeding the session, `resume`
   completes the run.
7. `resume` after commit: delete the source session, `resume` reuses the result and the stand-in
   is not called again.
8. `resume` after a failed attempt (the stand-in exits 1 once): the second attempt forks again;
   two requests, two forked session files, the source unchanged.

Run `pytest --collect-only tests/test_provider_fork_session.py`.

### T2. Frontend and closed program (2 h, parallel with T3)

The six frontend/contract files of the footprint table. Passes T1 items 1 and 2.

### T3. Executor and registry (1.5 h, parallel with T2)

`registry.py` and `executor.py`. Passes T1 item 3. The Codex fragment ends without `-` unless
probe P2 shows `exec fork` does not read stdin without it; then the fragment gains a trailing `-`
(one token).

### T4. Runtime launch and preflight (2 h, after T2 and T3)

`evaluated/providers.py` and `runtime.py`. Passes T1 items 4 to 8. If probe P1 shows Claude
`--resume` is bound to the launch directory, add the `provider_session_cwd_mismatch` check (the
located file's project directory against the launch directory's, about 8 lines) and a T1 case for
it.

### T5. Documents (2 h, after T4)

In the same change as the code:

- [Providers](../../specs/providers.md): a section "Forked provider calls" after
  "Metered templates and usage" (argv per CLI, preflight codes, records, metering), and a note in
  the quick-reference table.
- [Frontend specification §22.4](../design/workflow_lisp_frontend_specification.md#224-call-local-provider-policy):
  the keyword in the grammar and the allowed-key list.
- [Drafting guide](../lisp_workflow_drafting_guide.md#8-structured-provider-results): one recipe
  with the D1 example and the experiment rule.
- [Capability matrix](../capability_status_matrix.md): a row "Provider calls forked from a
  session", `Implemented` for Claude and Codex with stand-ins, live behavior per the probes, agy
  refused.
- [Versioning](../../specs/versioning.md): an entry under "Source admitted without a new target".
- The design's status line and its [design README](../design/README.md) row.

Run `python scripts/check_doc_links.py` on every changed `.md`.

### T6. Verification and review (1.5 h)

Narrow selectors (T1's file, `tests/test_workflow_evaluated_provider_usage.py`,
`tests/test_provider_agy.py`, the agent-session tests), then
`pytest -q -n 16 --dist=worksteal --sample 10`, then the whole suite before merging to `main`.
End-to-end: T1 items 4 and 5 are the stand-in end-to-end checks through the public `orchestrator
run` and `resume`; no live provider is needed for them. One independent review of the diff.

Total: about 11.5 hours, plus the probes if approved.

## Order And Collisions

T1, then T2 and T3 in parallel (disjoint files), then T4, then T5 and T6. The probes can run
any time after approval; their answers decide two small branches (T3's trailing `-`, T4's cwd
check), so run them before T4 ends.

Another session has uncommitted work in the main checkout on the Claude native store: SDK
task-notification turns (background `Bash` and `Monitor` tasks) and transcript-only resume
clean-up notices join one logical turn, in `orchestrator/providers/native_store.py`,
`native_store_claude.py`, `specs/providers.md` (the native completion paragraph),
`docs/design/workflow_lisp_agent_sessions.md`, `docs/design/workflow_lisp_provider_context_values.md`
and the agent-session tests and shims. It changes completion recognition for agent turns only.

- This plan edits none of those files except `specs/providers.md`, in a different section
  (after line 1147, against the native completion paragraph near line 100). T5 lands after that
  work is committed, or merges with `--ff-only --autostash` when the hunks do not overlap.
- The preflight calls `native_store_adapter(...).locate`, which that work does not change.
- That work enables slice 2 (Q2): owner-made Claude sessions often contain background-task
  notifications, which the adapter must read before an agent can continue a fork.

The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) (not
implemented) also edits `executor.py` (process groups, `_execute`) and `registry.py`
(`plain_call`, `_plain` templates). Different functions; whichever lands second rebases. If its
Tranche 3 makes built-in `claude` metered, forks of `claude` become metered with it; the argv
table is unaffected.

## Gate: Live Probes

Provider spend. Each needs the coordinator's approval, recorded in the ledger before the first
call, under the budget delegation of `AGENTS.md`; subscription logins only (Claude subscription;
Codex ChatGPT login, `codex login status` checked first); no API key. Each probe works in a
scratch directory, makes its own source session, and hashes and reads only that session's file.
Measure-free: it reports CLI behavior, not quality. No retry.

| Probe | Calls | Model | Cap | Answers |
| --- | --- | --- | --- | --- |
| P1 Claude | 3: one fresh `claude -p` carrying a nonce; one `-p --resume ID --fork-session --output-format stream-json --verbose` from the same directory asking for the nonce; the same fork from a second directory | `claude-haiku-5-5`, effort `low` | 3 calls, USD 0.10 priced | source file byte-identical; new session id; context inherited; stdout has no replay of earlier turns; cross-directory behavior (Q3); usage fields for the inherited context (cache read or write) |
| P2 Codex | 3: one fresh `codex exec --json`; one `codex exec fork ID --json` with the prompt on stdin and no `-`; the same fork from a second directory | `gpt-6-luna`, effort `low` (the third tier; Haiku cannot run under Codex) | 3 calls, USD 0.10 priced | source rollout unchanged; stdin read without `-`; new `thread_id`; cwd filtering for an explicit id; usage fields |
| P3 agy | none unless Q1 selects append | — | — | — |

Total: 6 calls, USD 0.20 priced. Not covered by any probe and left as a risk: forking a session
that is open in an interactive window at the same moment.

## Risks

- A fork of a long owner session is expensive: every forked call pays for the whole context
  (cache read if warm, cache write if cold), and a parallel map of forks pays it per item. The
  spend cap is checked before each call, so one call can overshoot it.
- A session near its context limit plus the run's prompt can trigger the CLI's own compaction or
  fail; the call then fails as an ordinary provider failure.
- The inherited system prompt and instructions of the owner's session (CLAUDE.md, style rules) can
  fight the run's prompt and spoil the typed result; validation catches a malformed result, not a
  biased one.
- If a CLI's stdout replays earlier turns, run records would hold transcript text: the probes
  check this, and the plan stops at T5 until it is ruled out or handled.
- Hidden input: an uncommitted step forks the source as it is at that moment; replay cannot show
  what the context was.

## User-Input Conditions

The owner questions above; approval of the probes by the coordinator; slice 2 (Q2).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Design and plan written by a planning subagent on `claude-opus-5-5` (Opus 5.5). Deviation recorded by the coordinator: design and planning normally run on Fable 5.1 under `CLAUDE.md`'s roles; this one ran on Opus because of a usage limit. Evidence: code read at `837bb7fc`; CLI help read from Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20`; no model call; no session transcript or credential file read. Nothing implemented, nothing spent, no probe approved. |
