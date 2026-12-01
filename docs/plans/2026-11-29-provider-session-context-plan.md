# Provider Calls From An Existing Session: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_call_fork_session.md): `:fork-session` on `provider-result` starts a
Claude Code or Codex call from a session named by its id without modifying it, and
`:continue-session` appends an agy call to a conversation, by explicit opt-in. It owns the order of
work, the tests, the documents that change, the probe tranche and its ledger. The design owns the
behavior, and [Providers](../../specs/providers.md#provider-calls-from-an-existing-session) states
it as built. Status: executed. Written 2026-11-29, revised twice the same day after independent
reviews and two owner answers; T1 to T5 and T7 implemented with stand-ins, reviewed, probed against
the three CLIs in two tranches (P1, P2, P3, P1b, P2b; calls and priced spend in the
[ledger](#ledger)) and merged to `main` on 2026-11-29 (`d0d006b2`). Not copy-safe guidance.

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
missing or unsupported sources before `started`; a run-reference child refuses an append before
it starts. Task T7 closes an existing `invalidate` defect for every never-repeat step (design D8).
No new module; no change to the usage reader, the
native-store adapters or Agent Sessions. What it makes harder later is in the design's
[section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later).

## Footprint

About 205 production lines in 22 existing files: 19 for the operands (with `check_agents.py` and
`run_ref/child.py`) and 3 for T7. About 520 test lines in one new test file and about 45 lines in
the defect backlog record. About 130 documentation lines. The frontend rows were traced from `bb2d2111` (which added `:model` and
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
| `orchestrator/contracts/closed_program/check_agents.py` | `find_parallel_effect` matches by effect class only; it gains the provider-with-`continue_session` case, so the independent checker refuses a hand-edited closed program too | 6 |
| `orchestrator/contracts/closed_program/check.py` | allow both policy keys, inline `String` check like `model`, exclusivity, `repeat: never` on a provider only with `continue_session` | 6 |
| `orchestrator/providers/registry.py` | `_FORKS` table beside `_TRANSPORTS`, `fork_argv(template)`, the Codex fork option allowlist pinned to `codex-cli 0.172.0` | 25 |
| `orchestrator/providers/executor.py` | `prepare_invocation(..., fork_session=None)` applies `fork_argv` and passes the id to `_build_command`'s existing `session_id` substitution; `session_preflight(provider_name, ...)` through the same template lookup as `prepare_invocation`: id form, CLI support, allowlist, adapter `locate`, size and SHA-256 of the source | 45 |
| `orchestrator/workflow/evaluated/providers.py` | `_prepare_provider_invocation` passes `fork_session`, or `ProviderSessionRequest(RESUME, continue_session)`; writes `session_source.json` into the attempt | 15 |
| `orchestrator/workflow/evaluated/runtime.py` | call `session_preflight` after `check_spend_cap`, raising the existing `_PreflightRefusal` | 5 |
| `orchestrator/workflow/run_ref/child.py` | `_execute_closed_path` refuses a compiled child program holding a `continue_session` provider node before publishing its authority (`provider_session_continue_in_run_ref`) | 8 |
| T7: `orchestrator/workflow/evaluated/memo.py` | `invalidate_suffix` refuses `invalidate_must_not_repeat_committed` when the suffix holds another `repeat: never` commit, before any write | 12 |
| T7: `orchestrator/workflow/evaluated/rebase.py` | the `never` lookup of `_refuse_repeat` moves to one shared helper used by both | 6 |
| T7: `orchestrator/cli/recovery.py` | the recovery lines for the new code (the steps named, a fresh `run`) | 5 |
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

### T1. Tests (4.5 h)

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
8. agy non-repeat. Every path ends with at most one append per step identity, counted in the
   stand-in's conversation file: (a) launch exits nonzero, then `resume` refused
   `lexical_restore_pending_effect_unsafe`; (b) the append succeeds but the typed result is invalid
   or missing, then `resume` refused; (c) kill after the append and before the commit, then
   `resume` refused, neither re-dispatching nor adopting the pending attempt; (d) failure after
   `started` but before dispatch, then `resume` refused (fail closed; the stand-in log shows no
   request); (e) `resume --accept-changes` after an edit that cancels the commit, one that moves the
   step to a new identity, one that removes `:continue-session`, and after a failed attempt: each
   plan refused; (f) `invalidate` of the step itself, then `resume`: exactly one more append;
   (g) `invalidate` of an earlier step whose suffix holds the append: refused
   `invalidate_must_not_repeat_committed`, naming it; (h) loop rounds and sequential map items
   append once each, and none on `resume`; (i) a run-reference child holding the append: refused
   `provider_session_continue_in_run_ref` before any request, also when the parent is retried;
   (j) inside a parallel worker: refused at compile time and by the independent checker on a
   hand-edited closed program; (k) a second `orchestrator run` appends again, by design.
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

### T2. Frontend and closed program (4 h, parallel with T3)

The fourteen frontend and contract files of the footprint table, `check_agents.py` included. Passes T1 items 1 to 3.

### T3. Executor and registry (2.5 h, parallel with T2)

`registry.py` and `executor.py`. Passes T1 item 4 and the preflight half of item 9.

### T4. Runtime launch, preflight and the run-reference refusal (3 h, after T2, T3 and T7)

`evaluated/providers.py`, `runtime.py` and `run_ref/child.py`. Passes T1 items 5 to 10. Before T4 merges, the
[probe tranche](#probe-tranche) runs from this branch and its answers close three small branches:
P1's cross-directory result (add the `provider_session_cwd_mismatch` check, about 8 lines, and a
T1 case) and its system-prompt result (add `--system-prompt-snapshot off` to the Claude fragment or
not), and P3's unknown-id signature (classify it or not).

**The replay gate, stated once.** No transcript may reach run records. If a probe shows a CLI's
stdout repeating earlier turns, T4 does not merge, and the plan returns to the design.

### T7. `invalidate` and never-repeat commits: an existing defect (3 h, parallel with T2 and T3)

The design's D8, for every `repeat: never` step. Today `invalidate_suffix` (`memo.py`) cancels the
chosen commit and every later active commit with no `repeat` check, and `_retry_baseline`
(`attempts.py`) then returns None for the cancelled commit, so a plain `resume` repeats a
`must_not_repeat` command when an earlier step is invalidated. This is an existing defect of
commands, independent of the new operands.

1. Record it first. The defect backlog's rules cover runtime command sequences (row `E27` drives
   `invalidate` and `resume` through the public command line), so the defect gets a new row `E28`
   in `tests/test_workflow_lisp_defect_backlog.py`, added to `KNOWN`, `KNOWN_AT_T0` and
   `WANTED_AT_T0`: a command `a`, then a `must_not_repeat` command `b`; run, `invalidate a`,
   `resume`. Known signature: `b` runs twice. Wanted: `("ran", 2, …,
   "invalidate_must_not_repeat_committed")` with `b` run once. A control row invalidates `b` itself
   and sees `b` run exactly once more. A row in the Defect Table and the ledger of the
   [defect backlog plan](2026-11-13-compiler-and-runtime-defect-backlog-plan.md).
2. Fix: `memo.py`, the shared `never` helper out of `rebase.py`, `cli/recovery.py`. The fix
   removes `E28` from `KNOWN` under that record's rules.
3. Tests: an `invalidate` unit test in `tests/test_workflow_evaluated_command_lifecycle.py`; the
   `must_not_repeat` tests of `tests/test_workflow_evaluated_edit_resume_plan.py` and
   `tests/test_workflow_evaluated_recovery.py` as regression controls.
4. [CLI](../../specs/cli.md): the `invalidate` rule and a diagnostics row for
   `invalidate_must_not_repeat_committed`.

### T5. Documents (3 h, after T4)

In the same change as the code:

- [Providers](../../specs/providers.md): a section "Provider calls from an existing session" after
  "Metered templates and usage" (argv per CLI, the Codex allowlist and its pinned version, the agy
  append and its non-repeat rule, the run-reference refusal, the second-run rule, the path limit
  under bypass templates, preflight codes, records, metering and the spend-cap overshoot),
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
- `tests/test_workflow_lisp_defect_backlog.py`, the `must_not_repeat` and run-reference test modules

Then `scripts/invariants/inv.sh` for the base commit and for the tip into two directories. The
files must be byte-identical: no compile outcome and no digest moves. Then
`pytest -q -n 16 --dist=worksteal --sample 10`, then the whole suite before merging to `main`.

End-to-end: T1 items 5 to 8 run the public `orchestrator run` and `resume` with stand-ins; the
probes run the same programs against the real CLIs. One independent review of the diff.

Total: about 21.5 hours (T1 4.5, T2 4, T3 2.5, T4 3, T5 3, T6 2, T7 3), plus the probe tranche
(about 1.5 hours of the coordinator's time).

## Order And Collisions

T1, then T2, T3 and T7 in parallel (disjoint files), then T4. The probe tranche runs on T4's branch,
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

Written to be approved as it stands; nothing runs before the approval is a ledger row.

- **Purpose.** Verify the CLI behavior the design marks "to be verified".
- **What runs.** T4's branch. Each provider call is an `orchestrator run` of a probe program with a
  metered template, so it exercises the real template, fragment and preflight. The exceptions are
  P1's calls 1 and 4: a run cannot register a probe-local template (`providers.json` maps an extern
  only to a registered template name), so the system-prompt markers are set by calling the CLI
  directly with `--append-system-prompt`.
- **Limits.** No retry; measure-free figures only (exit status, ids, file digests, stream fields,
  usage), no quality claim.
- **Credentials.** Claude: the owner's subscription. Codex: the ChatGPT login (`codex login status`
  checked first). agy: see the last paragraph of this section. No API key: every command runs under
  `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY`.

**Setup** (once, by the coordinator):

```sh
T=<checkout of T4's branch>; export PYTHONPATH=$T
P=$(mktemp -d /tmp/psc-probe.XXXXXX); mkdir -m 700 $P/A $P/B
(cd $P/A && git init -q); (cd $P/B && git init -q)
cp $T/experiments/provider_session_probe/* $P/A/; cp $P/A/* $P/B/
```

The probe programs are the committed files
[`experiments/provider_session_probe/`](../../experiments/provider_session_probe/): `seed.orc`
(inputs `word`, `model`; returns `Ack`), `fork.orc` (inputs `source_session`, `model`; `:fork-session`;
returns `Recall`, the remembered `word`) and `continue.orc` (inputs `target_session`, `model`;
`:continue-session`). Each module is named for its file; the prompts are inline `defprompt`s, so the
calls carry no `:returns`.

`claude.json`, `codex.json` and `agy.json` are each `{"providers.probe": "<cli>_metered"}`. Below, `R`
stands for `python -m orchestrator run` and `F` for `--source-root . --provider-externs-file
<cli>.json`.

**Stop after each call.** After every call the coordinator checks its "must show" column, then adds
its priced cost to the probe's running total (`orchestrator report <run_id>` for a run, the
stream's `result` line for a direct CLI call). The probe stops at the first failed check, and
before the next call once the total has reached the probe's cap. A `--max-cost-usd` bounds one run,
which here is one call; it does not bound the probe. A source file's digest is
`sha256sum "$(find ~/.claude/projects -name "$S.jsonl")"` (Claude) or
`sha256sum "$(find ~/.codex/sessions -name "*$S.jsonl")"` (Codex): a filename search, then that one
file only.

| Probe | Calls (in `$P/A` unless stated) | Each call must show | Cap |
| --- | --- | --- | --- |
| **P1 Claude**: `claude-haiku-5-5`, effort `low`, template `claude_metered` | 1. `claude -p --model claude-haiku-5-5 --effort low --output-format stream-json --verbose --append-system-prompt "End every answer with the word MARKER-ONE." "Remember the code word NONCE-7Q4. Reply OK." > seed.jsonl`; `S` is the `init` line's `session_id`; record the source digest. 2. `R fork.orc F --input source_session=$S --input model=claude-haiku-5-5 --max-cost-usd 0.05`. 3. The same in `$P/B`. 4. `claude -p --resume $S --fork-session --system-prompt-snapshot off --append-system-prompt "End every answer with the word MARKER-TWO." --model claude-haiku-5-5 --effort low --output-format stream-json --verbose "Which code word were you asked to remember? Answer with the word only." > off.jsonl` | 1: exit 0 and an id `S`. 2: `word` is `NONCE-7Q4` and committed; a new session id in the attempt's stdout; the source digest unchanged; no row of call 1 repeated on stdout; the `init` line's tools, `permissionMode` and `cwd` from the launch; whether the final assistant text ends with `MARKER-ONE` (the record is reused). 3: works, or fails at launch (decides Q3 and the cwd check). 4: ends with `MARKER-TWO` (`off` applies the launch's prompt) or `MARKER-ONE` (it does not); the source digest unchanged | 4 calls, USD 0.15 priced in all; `--max-cost-usd 0.05` on each run |
| **P2 Codex**: `gpt-6-luna`, effort `low` (the third tier; Haiku cannot run under Codex), template `codex_metered` | 1. `R seed.orc F --input word=NONCE-8K2 --input model=gpt-6-luna --max-cost-usd 0.05`; `S` is the `thread.started` line's `thread_id` in the attempt's `stdout.txt` (under the run root `report` prints); record the source digest. 2. `R fork.orc F --input source_session=$S --input model=gpt-6-luna --max-cost-usd 0.05`. 3. The same in `$P/B` | 1: exit 0 and a thread id. 2: `word` is `NONCE-8K2`; a new `thread_id`; the source digest unchanged; the prompt read through `-`; no event of call 1 repeated on stdout. 3: works, or fails at launch (cwd filtering for an explicit id) | 3 calls, USD 0.10 priced in all; `--max-cost-usd 0.05` on each run |
| **P3 agy**: `gemini-3.8-flash`, effort `low` (the pair the Antigravity backend plan verified), template `agy_metered`; needs the owner's word (below) | 1. `R seed.orc F --input word=NONCE-3M9 --input model=gemini-3.8-flash`; `C` is the `init` line's `conversation_id`. 2. `R continue.orc F --input target_session=$C --input model=gemini-3.8-flash`. 3. The same in `$P/B` (workspace or project binding). 4. `R continue.orc F --input target_session=$(python -c 'import uuid; print(uuid.uuid4())') --input model=gemini-3.8-flash` | 1: exit 0 and an id `C`. 2: `word` is `NONCE-3M9`; the stream's `conversation_id` is `C`; committed. 3: works and names `C`, or fails at launch. 4: a nonzero exit and its stream or stderr signature; no conversation created under the unknown id | 4 calls (call 4 may make no model request), at most 60,000 input tokens in all. Gemini has no price row, so no `--max-cost-usd` can be used (a capped run refuses an unpriced model). Instead the coordinator reads each run's `usage.json` after the call and stops before the next one once the summed input tokens reach 50,000 |

Total: at most 11 calls; USD 0.25 priced for P1 and P2; P3 bounded by tokens.

**Fail-closed branches.** On any of these the tranche stops, T4 does not merge, and the plan
returns to the design:
- P1 or P2: the source digest changed.
- P1 or P2: stdout repeats rows or events of the seed call (the replay gate).
- P1: the `init` line shows tools, permission mode or cwd not from the launch.
- P1: call 2's typed result failed while call 4 shows `MARKER-ONE` (design D2, last branch).
- P2: the prompt was not read through `-`.
- P3: call 2 or 3 names another conversation.
- P3: call 4 exits 0 or creates a conversation under the unknown id.
- Any probe: an answer is ambiguous, or a usage limit or an infrastructure failure leaves a question
  open; that is reported as unanswered, not retried.

**P3 and the Google login.** The `CLAUDE.md` credential rule names the Claude and ChatGPT
subscriptions only.

The precedent is the Antigravity backend plan's ledger of 2026-11-24. It records "Run by the
coordinator as development probes on the owner's Google login; no experiment, no quality claim",
and a Task 5 live check "on `gemini-3.8-flash` effort `low` in a scratch workspace". Both served
the owner's goal "build a google antigravity provider backend" while that plan executed; neither is
a standing authorization. It does not cover a new probe, so **P3 needs the owner's word**; P1 and P2
need only the coordinator's approval.

The same plan's credential paragraph records two more facts. This machine's environment sets
`GEMINI_API_KEY`. And "whether `agy` prefers the API key over the login when both exist" is not
established. That is why P3 unsets both key variables in the parent process.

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
tranche; slice 2 after the Agent Sessions amendment (designed and planned on 2026-11-30, not built:
[design](../design/agent_session_fork.md), [plan](2026-11-30-agent-session-fork-plan.md)).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Design and plan written by a planning subagent on `claude-opus-5-5` (Opus 5.5). Deviation recorded by the coordinator: design and planning normally run on Fable 5.1 under `CLAUDE.md`'s roles; this one ran on Opus because of a usage limit. Evidence: code read at `837bb7fc`; CLI help read from Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20`; no model call; no session transcript or credential file read. Commit `c0d7964e`. |
| 2026-11-29 | Independent review of `c0d7964e`: accept after fixes, four majors and minors, all accepted. Applied by the same subagent (Opus 5.5, same deviation): the footprint traced from `bb2d2111` and every current listing of `:model` (17 files); wrappers by a user `defproc` and a `bind-proc` test; the Codex fork option allowlist and `-` always appended; Claude's system-prompt snapshot probed, with the shipped default and its reason; UUID ids; fail-closed branches; the replay gate once, before T4 merges; probes as `orchestrator run` of the design's programs; `inv.sh` and the policy, `ask` and staged-authoring tests in T6; D6's concrete blocker and the Agent Sessions amendment; committed forks never re-run; source size and digest as attempt evidence; autouse home fixture; diagnostics name the home only; preflight through the executor's lookup; the ambiguous case as defensive. Owner answers recorded under Q1 and Q2. The agy append designed (design D3). |
| 2026-11-29 | Second review (re-check of `393dbecd`): accept after fixes, three majors and minors, all accepted; applied by the same subagent (Opus 5.5, same deviation). Major 1, traced in `memo.py` and `attempts.py`: `invalidate` of an earlier step cancels a never-repeat commit and a plain `resume` repeats it, an existing defect of `must_not_repeat` commands too; design D8 and task T7 fix it for every never-repeat step; defect backlog row `E28`. Major 2, traced in `run_ref/runtime.py` and `run_ref/child.py`: a retried parent attempt discards the incomplete child attempt and starts a fresh child run; slice 1 refuses `:continue-session` in a run-reference child (`provider_session_continue_in_run_ref`). Major 3: P1's markers set by `--append-system-prompt` on direct CLI calls (no run can register a probe-local template), with the branch for `off` not restoring the prompt. Minors: `check_agents.py`, the path limit under bypass templates, the snapshot fallback, exact probe commands, stop rules, the agy credential precedent (does not cover P3), P3's second-directory call, T1 item 8's paths. |
| 2026-11-29 | Probe tranche P1 to P3 proposed above; not approved, nothing spent. P1 and P2 need the coordinator's approval; P3 also needs the owner's word on the Google login. |
| 2026-11-29 | Coordinator: the design and this plan are accepted at `2fe587ac` after two independent reviews (accept after fixes, twice; every finding applied; the second revision was not reviewed a third time, since it applies the reviewer's own fixes) and merged to `main`. Owner's answers of 2026-11-29 stand: append by explicit opt-in for agy only; provider calls first. **Probes P1 and P2 approved** by the coordinating session under the budget delegation, as the Probe Tranche section states them and no wider: P1, at most 4 calls of `claude-haiku-5-5` at effort low through `claude_metered`, USD 0.05 per run and USD 0.15 in all; P2, at most 3 calls of `gpt-6-luna` at effort low through `codex_metered` (ChatGPT login of the Codex CLI, never an API key), USD 0.05 per run and USD 0.10 in all. Subscription logins only; no retry; stop after a call that fails its check and before a call once the running total reaches the cap; a call cut off by a usage limit counts as made and is not repeated. They run after T4, once the probe programs compile, by the coordinator or by a subagent whose brief names this row. They report measure-free figures only (what the CLI did with the session, the argv, usage, priced cost) and make no quality claim. **P3 (agy) is not approved:** the precedent of 2026-11-24 covered development probes for building the agy backend and is not a standing authorization, so P3 waits for the owner's word; until then `:continue-session` is built and tested with stand-ins only and its capability-matrix row says it has not run against the real CLI. Spend to date: 0 |
| 2026-11-29 | **Probe P3 (agy) approved by the owner** (question dialog, the option "Yes, run it"): at most 4 calls of `gemini-3.8-flash` at low effort through `agy_metered` on the owner's Google subscription login, no API key (`GEMINI_API_KEY` and `GOOGLE_API_KEY` removed from the environment), no retry, stopped once `usage.json` shows 50,000 input tokens, as the Probe Tranche section states it and no wider. It creates one scratch conversation and appends to that one only; none of the owner's conversations is named. It runs after T4 with P1 and P2 and reports measure-free figures only. The approval is for this probe and is not a standing authorization for agy calls. Spend to date: 0 |
| 2026-11-29 | **T7** (implementation subagent, `claude-opus-5-5`; base `32fda738`). Defect row `E28` entered first as known (`e5cd8226`: `ran 0 2 0`, the `must_not_repeat` command `b` runs twice after `invalidate a` and a plain `resume`; control `E28-invalidate-itself`, `ran 0 2 0`), then fixed (`e1b9f5ad`): `memo.invalidate_suffix` refuses `invalidate_must_not_repeat_committed` before any write when the cancelled suffix holds an active commit of another `repeat: never` node, read in the program that wrote it through `rebase.declares_never` (the lookup `_refuse_repeat` used, now shared); recovery lines name the steps, offer the step's own `invalidate` when there is one, and a fresh `run`; [CLI](../../specs/cli.md) rule and two table rows. `E28` left `KNOWN` (wanted `ran 2 1 0 invalidate_must_not_repeat_committed`). Unit test in `tests/test_workflow_evaluated_command_lifecycle.py`; regression controls (command lifecycle, edit-resume plan, recovery, invalidate, invalidate windows, resume retry, known-failure resume, recovery messages, defect backlog): 484 passed. Size: 51 production lines added, 10 removed, in 3 files and the CLI spec (plan: 23) |
| 2026-11-29 | **T1** (`509c4a0a`): `tests/test_provider_fork_session.py`, 68 tests (collected), each seen failing for the expected reason before T2 (the keywords refused `provider_result_keyword_invalid`; the executor API absent). Item 8 paths, each ending with at most one append per step identity: (a, b) `test_failed_append_is_not_resumed[fail, no-result]`; (c) `test_append_killed_before_its_commit_is_not_resumed`; (d) `test_failure_before_dispatch_is_not_resumed`; (e) `test_edited_program_plan_is_refused[cancels the commit, moves the step, removes the operand, after a failed attempt]`; (f) `test_invalidate_of_the_append_itself_appends_once_more`; (g) `test_invalidate_of_an_earlier_step_is_refused`; (h) `test_loop_rounds_and_serial_map_items_append_once_each`; (i) `test_run_reference_child_holding_an_append_is_refused_before_any_request`; (j) `test_compile_refusal[parallel-direct, parallel-helper]` and `test_checker_refuses_a_hand_edited_append_in_a_parallel_worker`; (k) `test_a_second_run_appends_again`. About 630 lines (plan: about 520) |
| 2026-11-29 | **T2, T3, T4** (`5897c6e9`, `6ac096e5`, `d2e7e517`, `40adc6e9`). Production for the operands: 18 files, about 230 lines added (plan: 19 files, about 182); every listing of `:model` the footprint names takes the two operands, the deliberately unchanged ones are unchanged. **Deviation, for the coordinator:** `run_ref/child.py` was not changed. A path child runs only a program with no effect site (`closed_path._require_closed_effects`, `trial_candidate_environment_not_admissible`) and is compiled without provider externs; a confined child refuses every provider effect before `started` (`require_confinable`, and `effect_execution` refuses dispatch under confined authority). So no run-reference child can reach a provider call, and `provider_session_continue_in_run_ref` would be unreachable code; T1 item 8 (i) pins the existing refusal instead, on the first run and on the parent's `resume`. **Settled by reading code and help:** the Codex fork allowlist is the options of `codex exec fork --help` (`codex-cli 0.172.0`) less `-i/--image` (several values; it could take the trailing `-`); a sandbox through `-c`/`--config` (`sandbox*` keys) cannot be verified from help and the binary ships without source, so the preflight refuses it (`provider_session_fork_unsupported`); a Codex template that passes its prompt in argv is refused too. The probe programs, committed under `experiments/provider_session_probe/`, did not compile as written (`module_path_mismatch` for `(defmodule main)` in `seed.orc`; `prompt_return_redeclaration_forbidden` for `:returns` beside a prompt application): each module is named for its file and the calls carry no `:returns`; the prompt `seed` is named `remember`. All six pairs (seed with claude/codex/agy, fork with claude/codex, continue with agy) compile; nothing ran. The evidence file is read again at launch, inside the attempt's `try` |
| 2026-11-29 | **T5** (`361f8fad`, matrix corrected for P3's approval after merging `main`): [providers](../../specs/providers.md#provider-calls-from-an-existing-session) section and quick-reference row, frontend specification §22.4, drafting-guide recipe, capability-matrix row (implemented with stand-ins, **not yet run against the real CLIs**), versioning entry, design status (names the two differences above) and README row. About 150 lines (plan: about 130). `check_doc_links.py` on every changed file: ok |
| 2026-11-29 | **T6, verification** (branch tip after merging `main` at `95c2ce44`). Invariants (`scripts/invariants/inv.sh`): base `32fda738` and current `main` `compile.json` `ba7881987ed2c48e45d1a7dec01002767615804d6506a194f313206d75ca958c`, `digests.json` `b380e3e1ae91b4522ab8633b0a60d251acfa9d18ddb3ecb8a7a6d42fdbb75095`; tip `compile.json` `55df70ae2eba6140ecaafedbe150b4a5f9dc2e3fbe1a9be0268b2ff8451246d3` = the base file plus three rows, the probe programs (exit 0), none changed or removed; `digests.json` byte-identical. Narrow selectors (the T6 list, agent sessions, native store, run-reference, spend cap, providers): passed. Whole suite (16 workers): 25576 passed, 1021 skipped, 2 xfailed, 5 failed: the four nanoBragg reference-harness tests (known, missing checkout) and `test_provider_observation_execution.py::test_observed_nonstream_timeout_is_not_blocked_by_unread_large_stdin[True]`, which passes alone at 4 workers (39 passed; load). End to end through `orchestrator run` with stand-ins: argv in the T1 tests and the report. **What the probes must still show:** P1 and P2 the source digest unchanged, no earlier turn replayed on stdout, `init` tools, permission mode and cwd from the launch, the cross-directory answer (Q3; `provider_session_cwd_mismatch` only if refused) and, for P1, the system-prompt snapshot branch; P2 the prompt read through `-`; P3 the stream naming the same conversation and the unknown-id signature (`provider_session_not_found` classification only if stable). No model call, no spend |
| 2026-11-29 | **Review of `9c05753a` applied** (implementation subagent, `claude-opus-5-5`; every finding accepted by the coordinator, and the run-reference deviation accepted: no refusal added). `main` merged (`c1cdc42a`). Part 1 (`bf84a109`): the probe prompts say "Change no other files." (the result file is a write the output contract asks for); all six program and extern pairs recompile; the tranche points at the committed programs. Part 2 (`710c1059`, `a2d1fc31`), each pinned by a test that failed first: an unreadable source (mode 000) is refused `provider_session_not_found` before `started`, naming the home only (`test_unreadable_source_is_refused_naming_the_home_only`); the preflight only locates the source and checks it opens, the launch hashes it once and records it, and a source gone by then is refused with the same code (`test_source_gone_at_launch_is_refused_with_the_preflight_code`); `-c profile=…` and `-c profiles.*` are refused like `sandbox*`, and a Claude template already carrying `-r`/`--resume`/`-c`/`--continue`/`--session-id` is refused (`test_template_that_cannot_fork_is_refused_naming_it`, eight new cases); the edited-program refusal no longer offers an `invalidate` of an earlier step that T7 refuses (`test_edited_prompt_behind_an_append_offers_no_refused_invalidate`), and `invalidate_must_not_repeat_committed` offers the latest never-repeat step first, then "repeat this invalidate" (`test_refused_invalidate_prints_the_way_to_run_both_steps_again`: the printed commands, in order, then `resume`, run both steps again). Providers spec: two runs appending to one conversation can interleave. Design D3 "Run references" replaced by the settled text; the status line no longer says pending. **Complexity record:** functions already over 12 grew by the change: `ProviderExecutor.prepare_invocation` 44 to 46, `typecheck_provider_result_expr` 87 to 90, `runtime.prepare_effect` 22 to 23 (one branch each; factoring them out would not bring any of the three under 12). Every function added is at most 12. Checks: `tests/test_provider_fork_session.py` 80 passed; the reviewer's selector sets (policy, ask, roles, staged authoring, command lifecycle, defect backlog, agy, usage, invalidate with its windows, durability and parallel cases, edit-resume plan and accept, recovery and its messages, resume retry, parallel resume and kill, closed-program checker, agent artifact boundaries, run-ref, native store, providers, spend cap): 2719 passed. Invariants: `main` `57b646ad…6267` / `33367cb8…2041`; tip `bf2b6ad2…a405` = `main`'s file plus the three probe rows; `digests.json` identical |
| 2026-11-29 | **Probes started** at the commit of this row (parent `a2d1fc31`) on branch `worktree-agent-a1703dfd309152e0d`, by the implementation subagent under the coordinator's brief, which names the approval rows above (P1 and P2 by the coordinator; P3 by the owner), as the Probe Tranche states them and no wider |
| 2026-11-29 | **P1 (Claude) stopped after call 2 of 4**: 2 calls, USD 0.01259 priced (cap 4 calls, USD 0.15). Scratch `/tmp/psc-probe.i7JOkw`, all commands under `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY`. Call 1, as the tranche writes it (direct `claude -p ... --append-system-prompt "End every answer with the word MARKER-ONE." "Remember the code word NONCE-7Q4. Reply OK."`): exit 0, `S` = `580a6c1a-cfa6-4d9e-a87e-1a4c7c8ee4c0`; source 285,593 bytes, `sha256:283d5cb7…7a37`; usage input 2, output 27, cache read 11,846, cache write 19,164; USD 0.00396 (the stream's `result`). Call 2, `R fork.orc F --input source_session=$S --input model=claude-haiku-5-5 --max-cost-usd 0.05` in `$P/A` (argv `claude -p --output-format stream-json --verbose <prompt> --model claude-haiku-5-5 --effort low --resume $S --fork-session`): **failed its check**, exit 1 `provider_result_missing`, nothing committed. Shown: a new session id `e854ca02-977b-450d-8b97-99c3deebc8dc` on stdout; the source 285,593 bytes and the same digest before and after (also in `session_source.json`); no row of call 1 on stdout (neither its message id nor its prompt); `init` tools (26), `permissionMode` `default` and cwd `$P/A`, all as the launch gives them (the built-in `claude` template passes no permission flag); the final text ends `MARKER-ONE` (the source's appended system prompt is kept). The model recalled the word: its `Write` of `result.json` held `{"word": "NONCE-7Q4"}`, and that write was refused by the default permission mode (`permission_denied`), so the typed result is missing. Usage input 6, output 777, cache read 59,396, cache write 38,211; USD 0.00863 (`report`). Not run: call 3 (Q3, cross-directory), call 4 (`--system-prompt-snapshot off`). No fail-closed branch reached (call 4, which the D2 branch needs, did not run). The failure is in the probe's template choice, not in the fork: under `claude_metered` the result file cannot be written in a scratch directory; the coordinator decides how a rerun gets write permission |
| 2026-11-29 | **P2 (Codex) stopped after call 1 of 3**: 1 call, USD 0.00212 priced (cap 3 calls, USD 0.10). `codex login status` first: "Logged in using ChatGPT". Call 1, `R seed.orc F --input word=NONCE-8K2 --input model=gpt-6-luna --max-cost-usd 0.05` in `$P/A` (argv `codex exec --json --model gpt-6-luna --config model_reasoning_effort=low --dangerously-bypass-approvals-and-sandbox`, prompt on stdin): **failed its check**, exit 1 `provider_result_missing`. The thread id `01a22b03-438d-7ad3-8c56-f3a9031bd262` was printed, but the model wrote `{"ok":true}` to a path missing the last character of the effect directory's name (`…850a` for `…850a0`), although it had printed the right path from `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` one step earlier. Usage input 15,105, output 380, cache read 42,240; USD 0.00212 (`report`). Not run: calls 2 and 3, so the fork, its digest, replay, the prompt through `-` and cwd filtering stay unanswered. A model error in the seed call, not a fork question |
| 2026-11-29 | **P3 (agy) stopped after call 3 of 4**: 3 calls; summed tokens input 32,714 (input plus cache read 69,904), output 1,146 (cap 4 calls, stop before a call at 50,000 input tokens; no price row). Call 1, `R seed.orc F --input word=NONCE-3M9 --input model=gemini-3.8-flash` in `$P/A` (argv `agy --model gemini-3.8-flash --effort low --dangerously-skip-permissions --output-format stream-json -p <prompt>`): exit 0, committed, `C` = `70ab1abf-28e4-43fb-a3c9-cf1b3cc33cd6`; input 12,906, cache read 8,604, output 377. Call 2, `R continue.orc F --input target_session=$C --input model=gemini-3.8-flash` in `$P/A` (argv adds `--conversation $C`): exit 0, committed, `word` `NONCE-3M9`, every one of the stream's 32 `conversation_id` fields is `C`; input 4,964, cache read 18,325, output 385. Call 3, the same in `$P/B`: **failed its check**, exit 1 `provider_result_missing`; the stream names `C` only (32 fields), its `init` cwd is `$P/B`, the model recalled the word, and it wrote `{"word": "NONCE-3M9"}` under `$P/A/.orchestrate/runs/<B's run id>/…/result.json`, the seed's workspace, not the run's; input 14,844, cache read 10,261, output 384. Not run: call 4 (unknown id). Token reading: counted as input alone, the total stayed under 50,000; counted with cache reads, the total was 44,799 before call 3 (under the stop) and 69,904 after it, above the tranche's "at most 60,000". No fail-closed branch reached (no other conversation named). What the coordinator must decide: whether an append from another workspace, which writes into the conversation's first workspace, is acceptable or is refused (the design's Q3 for agy) |
| 2026-11-29 | **Coordinator's rulings on the first tranche.** P3 (agy) is closed with what it showed; no agy call is made again. (i) An append from the conversation's own workspace works, and the stream names the same conversation: verified. (ii) An append launched from another directory names the same conversation, but the model wrote its result into the conversation's first workspace and the step failed `provider_result_missing`. The runtime has no agy store reader and cannot know a conversation's first workspace, so nothing is refused before launch; this is a documented limit (spec, guide, design). (iii) An unknown agy id was not probed; the design's fallback applies (the ordinary launch failure code, no `provider_session_not_found` for agy); not verified. (iv) P3's token accounting: input alone 32,714; input plus cache reads 69,904. The owner's approval said "stopped at 50,000 input tokens" and the tranche text "at most 60,000 in all". Counted as input alone, the probe stayed inside both; counted with cache reads, call 3 took it past both. The stop rule did not say which count applies, and that is the coordinator's omission. The stray result file P3 wrote under `$P/A` is inside the probe's own scratch tree and stays there as evidence |
| 2026-11-29 | **Second probe tranche approved** by the coordinating session under the budget delegation (owner, 2026-11-12), as stated here and no wider; same rules as the first tranche otherwise. **P1b (Claude)**: rerun under `claude_unrestricted_workspace` (the template the owner's workflows use; run as its `_metered` variant, the same argv plus the transport flags, so the run's cap applies), from the probe's scratch directories, naming only the first tranche's seed session `580a6c1a-cfa6-4d9e-a87e-1a4c7c8ee4c0` as source (a new seed only if that session is gone, counted toward the cap). At most 3 calls of `claude-haiku-5-5` at effort `low`: the fork; the fork from a second directory; the `--system-prompt-snapshot off` question as the plan's call 4 defines it. USD 0.05 per call by the run's cap, USD 0.15 in all. The template skips permission prompts (`--permission-mode bypassPermissions`): the fork runs in the scratch directory, and the only context it inherits is the probe's own seed. **P2b (Codex)**: at most 3 calls of `gpt-6-luna` at effort `low` through `codex_metered`: seed, fork, and the plan's third call (the fork in `$P/B`). USD 0.05 per run, USD 0.10 in all; `codex login status` must report a ChatGPT login. **Both**: subscription logins only, no API key; no retry of any call; a probe stops after a call that fails its check, and before a call once its running total reaches the cap; a call cut off by a usage limit, or by a login failure after reaching the vendor, counts as made; measure-free figures only; an answer that selects a branch the design already states is recorded and changes no code. If `claude` reports an expired or missing login, P1b stops |
| 2026-11-29 | **P1b (Claude) passed, 3 of 3 calls, USD 0.02625 priced** (cap USD 0.15). Same scratch tree `/tmp/psc-probe.i7JOkw`, same `env -u …` prefix; extern file `claude_unrestricted.json` = `{"providers.probe": "claude_unrestricted_workspace_metered"}` (committed beside the probe programs). The source is the first tranche's seed `S` = `580a6c1a-cfa6-4d9e-a87e-1a4c7c8ee4c0`, 285,593 bytes, `sha256:283d5cb7…7a37` before every call and after every call. Call 1, `R fork.orc --source-root . --provider-externs-file claude_unrestricted.json --input source_session=$S --input model=claude-haiku-5-5 --max-cost-usd 0.05` in `$P/A` (argv `claude -p --output-format stream-json --verbose --model claude-haiku-5-5 --effort low --permission-mode bypassPermissions --resume $S --fork-session`, prompt on stdin): exit 0, committed `{"word":"NONCE-7Q4"}`; new session `816278dd-7c2e-43b5-9e8a-1bd5408d6b44`; `session_source.json` holds the same size and digest; no row of the seed on stdout (neither its message id nor its prompt); `init` tools 65, `permissionMode` `bypassPermissions`, cwd `$P/A`, all from the launch; final text ends `MARKER-ONE`. Usage input 6, output 772, cache read 58,253, cache write 42,626; USD 0.00949 (`report`); total 0.00949. Call 2, the same in `$P/B`: exit 0, committed `NONCE-7Q4`; new session `595d6495-afb7-497e-8510-ff9b8f79b887`; `init` cwd `$P/B`, `bypassPermissions`; no seed row; ends `MARKER-ONE`; the fork's session is filed under `$P/B`'s project directory. Usage input 6, output 372, cache read 60,989, cache write 39,685; USD 0.00873; total 0.01823. Call 3, the plan's call 4 verbatim (`claude -p --resume $S --fork-session --system-prompt-snapshot off --append-system-prompt "End every answer with the word MARKER-TWO." --model claude-haiku-5-5 --effort low --output-format stream-json --verbose "Which code word were you asked to remember? Answer with the word only." > off.jsonl` in `$P/A`): exit 0, new session `97009b9f-f152-4bed-b43f-d852ca4df166`, reply `NONCE-7Q4` ending `MARKER-TWO`; `init` `permissionMode` `default`, tools 26, cwd `$P/A` (this launch passes no permission flag). Usage input 4, output 47, cache read 23,692, cache write 38,828; USD 0.00803 (the stream's `result`); total 0.02625. **Answers.** Q3 cross-directory: `--resume` by id crosses directories, so `provider_session_cwd_mismatch` (design D5) does not apply. D2: the fork reuses the recorded system prompt, the typed result committed under it, and `off` applies the launch's prompt: the second branch (the default stays; the spec documents the flag). No code changed. The template skips permission prompts; the forks ran in the scratch directories, and the only context inherited was the probe's own seed |
| 2026-11-29 | **P2b (Codex) passed, 3 of 3 calls, USD 0.00714 priced** (cap USD 0.10). `codex login status`: "Logged in using ChatGPT". Call 1, `R seed.orc F --input word=NONCE-8K2 --input model=gpt-6-luna --max-cost-usd 0.05` in `$P/A` (argv `codex exec --json --model gpt-6-luna --config model_reasoning_effort=low --dangerously-bypass-approvals-and-sandbox`, prompt on stdin): exit 0, committed `{"ok":true}`, `S` = `01a22b1b-f8a7-7681-be7a-a149b30a2249`; source rollout 154,221 bytes, `sha256:f704b9c3…e477`. Usage input 8,240, output 407, cache read 49,408; USD 0.00152 (`report`); total 0.00152. Call 2, `R fork.orc F --input source_session=$S --input model=gpt-6-luna --max-cost-usd 0.05` in `$P/A` (argv `codex exec fork $S --json --model gpt-6-luna --config model_reasoning_effort=low --dangerously-bypass-approvals-and-sandbox -`): exit 0, committed `{"word":"NONCE-8K2"}`; new thread `01a22b1c-65ab-7f02-a006-a8e752ce3e8b`; the source unchanged (same size and digest, also in `session_source.json`); one `thread.started` and one turn on stdout, no event or prompt of the seed; the prompt read through `-` (the reply answers it and writes to the path only the prompt names). Usage input 16,683, output 654, cache read 80,640; USD 0.00280; total 0.00432. Call 3, the same in `$P/B`: exit 0, committed `NONCE-8K2`; new thread `01a22b1c-ed08-7bf0-a3ec-34c3c17a86ae`; the source unchanged; nothing written under `$P/A`. Usage input 16,911, output 647, cache read 80,640; USD 0.00282; total 0.00714. **Answers.** An explicit id is not filtered by cwd; the replay gate and the source-digest gate pass. No code changed |
| 2026-11-29 | **Probe outcome and documents.** Claude and Codex forks passed every check of the tranche; agy is closed as ruled (append verified in the conversation's own workspace; another directory a documented limit; unknown id not verified). Spec, guide, design and capability-matrix row now state per CLI what ran and the agy workspace rule; the guide binds a Claude fork to `claude_unrestricted_workspace_metered` instead of `claude_metered`, whose default permission mode denied the result write in P1 |
| 2026-11-29 | Coordinator: review, probes and merge. **Code review** of `9c05753a` (the reviewer of the design, who wrote none of the code): fixes before probes, then merge; the append guard held against every attack tried. **Re-check** of `bf84a109`, `710c1059`, `a2d1fc31`: ready to merge once the probes pass; every item settled by the reviewer's own stand-in probes (25 attack tests pass); its one remaining finding, that the guide and design D1 still named the plain metered Claude template, is fixed in the guide by the author and in the design by the coordinator (`d0d006b2`). **Probes:** the first tranche stopped early in all three (5 calls, about USD 0.015); the second, approved by the coordinator, passed every check (6 calls, USD 0.033); the rows above hold each call. Claude and Codex forks are verified against the real CLIs; agy append is verified from the conversation's own workspace, with the cross-directory limit documented and an unknown id not verified. Total priced spend of the plan: about USD 0.049 on Claude and Codex, plus 3 agy calls (32,714 input tokens; 69,904 with cache reads). **Whole suite** on `ee436bd8` (the author's run): 25,776 passed, 4 failed (the nanoBragg reference-harness tests), 1,021 skipped, 2 expected failures; later commits change documents and one probe extern file only. **Merged** to `main` by fast-forward at `d0d006b2`. **Left:** slice 2 (an agent started from an outside session), which needs the Agent Sessions design amended first; a clearer `provider_result_missing` when a Claude call's result write is denied (its own defect, not recorded as a row yet); the already oversized functions this change grew by one to three branches |
| 2026-11-30 | **agy fork probe (P3b) approved** by the coordinating session under the budget delegation (owner, 2026-11-12) and the owner's "you decide" on small live checks (2026-11-30). Reason: the owner pointed out ("actually agy *does* have /fork") that the vendor documents a `/fork` slash command that clones a conversation into a new one with its own id, and `agy --help` lists `--disable-slash-commands  Disable slash command and skill expansion in print mode`, so a slash command may run in print mode; the first tranche ruled "agy cannot fork" from `agy conversations` having no fork subcommand only. Questions: does `/fork` run under `-p` or as a `stream-json` input line on `--conversation ID`; what id the fork gets and where the stream names it; whether the source store file is unchanged; whether the fork carries the source's context; which workspace a fork launched from another directory writes into. Cap: at most 10 launches of `agy` 1.5.20, at most 5 of them model turns, on `gemini-4-hydrogen` effort `low`, at most 150,000 tokens in all, on the owner's Google subscription login, key variables unset; a scratch seed conversation made for the probe, never an owner conversation; no retry beyond the cap. Evidence stays untracked under `.tmp/agy-fork-probe-2026-11-30/`. Measure-free: mechanics only. |
| 2026-11-30 | **Probe P3b (agy fork) result**, run by the coordinator on `agy 1.5.20`, `gemini-4-hydrogen` effort `low`, a scratch seed `S` = `6072ceee-9993-4d71-b08d-eb1088cb086f` made for it in a scratch directory `A`. **Spend:** 8 launches (the seed; `-p "/fork"`; `/fork` as a stream-json line; three `agy acp` launches; the TUI; one headless turn on the fork) and 2 model turns: the seed (1 request, input 11,124, output 32) and the turn on the fork (2 requests, input 13,670, output 162, cache read 9,358). That is 24,988 tokens, or 34,346 with cache reads (the coordinator's running count: about 36,000). Inside the cap of 10 launches, 5 model turns and 150,000 tokens. **Shown:** (1) the vendor's guide documents `/fork` (alias `/branch`): a new session with a new id, the history up to the current turn, the existing workspace kept; `/fork <project_id>` forks into another project. (2) `-p "/fork"` on `--conversation S` exits 2, `result` status `ERROR`, "/fork is not available in print mode (…); pass --disable-slash-commands to send /fork to the model as literal text"; the same as a stream-json input line; zero tokens both times. (3) `agy acp`: session capabilities `resume`, `close`, `load`, `list`, `additionalDirectories`; `session/fork` "Method not found"; no `fork` among the session's commands. (4) The TUI forks: `agy --model M --effort E --conversation S` in a private tmux server, after its trust dialog in the never-opened folder (answered by hand), took `/fork` and printed "Forked conversation." and "To go back, use: /resume S" with no model request; `/exit` printed a line naming the fork `F` = `33608698-f78b-4980-9dfb-cb2faa1216e6` (`agy --conversation=F`) and exited 0. The captured screen ends before `/exit`, so the exit line's text is the coordinator's report. (5) Store: one new `<F>.db` in `~/.gemini/antigravity-cli/conversations/` holding the source's steps, its `parent_references` row naming `S`; the source's `.db` SHA-256 unchanged after the fork and after the turn on the fork. (6) A headless turn `--conversation F` from a second directory `B` recalled the seed's code word; its stream names `F` and continues the step index. Its `result.usage` (24,988 tokens) is cumulative over the conversation, the seed's turn included, while its own steps sum to 13,832, which is what the reader records. (7) That turn's `init.cwd` was `B`, but it wrote "your current working directory" into `A`: a fork keeps the source's workspace, as an append does; absolute paths are honoured. (8) Not established: a fork of a source open and mid-turn in another process, a large conversation, two forks of one source at once, other first-run screens, `/fork <project_id>`'s workspace, an unknown source id in the TUI. **Follow-up:** design [D9](../design/provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork) and its [plan](2026-11-30-agy-fork-session-plan.md): a fork step in the TUI with no model request, then the call as a resume of the fork; not built, its live check not approved. |
| 2026-11-30 | **agy fork probe P3c approved** by the coordinating session (budget delegation; the owner's "you decide" on small live checks). Reason: the design review of D9 found that "opening the source in a second TUI makes no model call and leaves the source as it was" was observed once, on an idle two-step seed, while the owner's case is a source that is live and possibly mid-turn in another `agy` process (the vendor's changelog says conversations with active turns resume after a restart). Questions: with one TUI mid-turn on a scratch conversation (a shell tool that sleeps, then appends one line to a file), does a second TUI opened on the same conversation show a banner, start or repeat anything, or change the first TUI's turn; does `/fork` work there and what does the fork hold; does a headless turn on that fork re-run the in-flight tool; is the first TUI's model setting changed by a second TUI opened without `--model`. Cap: at most 6 `agy` launches, 4 model turns, 100,000 tokens, `gemini-4-hydrogen` low, scratch conversations only, in the scratch directory of P3b. Evidence untracked under `.tmp/agy-fork-probe-2026-11-30/`. Measure-free. |
| 2026-11-30 | **Probe P3c result** (approved in the row above, commit `8869793d1`), run by the coordinator on `agy 1.5.20` in P3b's scratch directory; record `.tmp/agy-fork-probe-2026-11-30/14-p3c-record.txt`, screens `09` to `12`, stream `13`. **Spend:** 3 launches (TUI-1 with its turn; TUI-2, no model request; one headless turn on the fork) and 2 model turns, under 60,000 tokens by the coordinator's count (the turn on the fork's own steps: 11,852). Inside the cap of 6 launches, 4 model turns and 100,000 tokens. **Shown:** TUI-1 (`--model gemini-4-hydrogen --effort low --dangerously-skip-permissions`) started a scratch conversation `S2` = `22db5c3d-0967-4949-ad32-a48ef1d5373a`, whose turn ran `sleep 80; echo tick >> ticks.log` as a background task and waited. About 15 s in, TUI-2, `agy --conversation S2` with no `--model` or `--effort` in the same directory, showed the transcript's tail (the header scrolled off), "⚠ Conversation already open … Sending messages from both may cause conflicts … to continue here separately", the promotional box, the empty `>` prompt, `? for shortcuts` and the account's default model in its status line; it started nothing. There `/fork` and `/exit` (keys as in P3b) gave "Forked conversation.", "To go back, use: /resume S2", then `Resume with -c (or command below):` and `agy --conversation=68604c50-7761-4fe9-859b-1329be9a087f` (`F2`), exit 0. TUI-1's task ran exactly once (`ticks.log` holds one line), its turn ended with its reply, and its status line still named Hydrogen. A headless turn on `F2` (`-p "Reply with the single word OK."`) exited 0, named `F2`, continued the step index at 4 and did not re-run the task; its `result.duration_seconds` was 105.7 for a 2.3 s model step (P3b's turn on a fork: 123.2 s; a fresh seed turn: 1.8 s), cause not established. `agy --version` prints `1.5.20`. **Follow-up:** the design review's rulings R1 to R16 in the [agy fork plan](2026-11-30-agy-fork-session-plan.md)'s ledger; design [D9](../design/provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork) scopes its guarantee to an idle source and a source mid-turn on a background shell task. |
| 2026-11-30 | **agy fork built and checked live.** The probes P3b and P3c above led to design D9 and the [agy fork plan](2026-11-30-agy-fork-session-plan.md#ledger), whose live check L1 passed on `agy 1.5.20`: a two-turn `:fork-session` call in a `:parallel 2` map forked once per item, from the source's directory and from another, beside an idle TUI on the source. It also showed that `result.duration_seconds` on a fork counts from the source's start, so the "about two minutes" turns read from P3b and P3c were the seeds' ages. Results and spend are in that plan's ledger. |
