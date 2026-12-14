# Pi provider parity implementation plan

> **Implementation record.** All five tasks passed independent review. The
> [verification record](#integration-evidence) separates local SDK checks,
> stand-in results and the remaining baseline failures.

**Goal** — Use the built-in `pi` provider from the same ORC workflows, interactive
terminal, operator chat, report and recovery commands as the other native clients.

**Architecture** — Extend the existing provider registry, session decoder,
native store and terminal reader. Use Pi's JSON output for headless work,
its own TUI for an interactive task and its RPC protocol for messages during
headless work. Keep result validation and the journal in the evaluated executor.

**Tech stack** — Python, the installed Pi 0.84.2 protocol, tmux, pytest and
credential-free stand-ins.

**Contracts** — [Providers](../../specs/providers.md),
[interactive turns](../design/provider_interactive_calls.md),
[dashboard chat](../design/dashboard_chat.md),
[two-turn delivery](../design/provider_two_turn_contract_delivery.md)
and [agent sessions](../design/workflow_lisp_agent_sessions.md).
The [capability matrix](../capability_status_matrix.md) owns availability.

## Global constraints

- Keep the current subscription provider `openai-codex`, explicit model and
  optional validated `--thinking`. Preserve the existing prompt discovery
  opt-outs, including empty base and append overrides. Respect custom templates.
- Require no new workflow syntax. Keep `pi_plain` available for ephemeral
  unmetered text. Use ephemeral calls unless native history must survive.
- Keep one checked session identity across interactive task, contract,
  correction and continuation. Fail visibly on ambiguity or divergence.
- Keep credential and event handling with the existing providers. Never
  expose private reasoning, tool arguments or tool results in activity.
- Stand-ins only in tests. Use `closed_path`, temporary agent/session homes
  and synthetic transcripts. No subscription calls. Use real tmux in the
  terminal test. Collect each changed module, run narrow pytest first, then
  the sampled suite in tmux. Commit each reviewed slice separately.

## Review focus

| Case | Expected behavior | Task |
| --- | --- | --- |
| A retry starts after an assistant error | Wait for settlement and count spent attempts once | 1 |
| A model reports cached tokens or a different resolved name | Report actual usage without charging history again | 1 |
| A session is missing, duplicated or changed externally | Refuse unsafe continuation before sending another turn | 2 |
| An operator holds the TUI open or adds a turn | Continue the same session after release and settlement | 3 |
| An RPC follow-up is accepted while the first turn ends | Keep the connection until the queued work finishes | 4 |

### Task 1 — JSON output, activity and usage

**Files** under `orchestrator/providers/` — `registry.py`, `types.py`,
`session_transport.py`, new `session_transport_pi.py`, `usage.py` and
executor integration as needed. Check `orchestrator/workflow/evaluated/spend_cap.py`,
`tests/test_provider_pi.py` and add `tests/test_provider_pi_transport.py`.

- [x] Capture the source protocol using synthetic fragmented JSONL. Verify
  one session header, visible assistant text, tool notices, terminal errors
  including zero-exit failures, interrupted streams and retry then success.
  Count one terminal `message_end` per assistant message. Ignore deltas
  and `agent_end.messages` repeats for usage. Wait for `agent_settled`.
- [x] Register a distinct Pi JSON metadata mode through the existing
  accumulator factory, identity snapshot and activity/usage dispatch.
  Make `pi` and `pi_metered` structured by default. Preserve the current
  `pi_plain` text behavior. Keep all three ephemeral for ordinary calls.
- [x] Sum input, output, cache reads and writes separately per actual model.
  Show incomplete usage honestly on interrupted or unattributable work.
  Retain existing cap behavior for missing prices and incomplete usage.
- [x] Run both Pi modules and relevant activity, spend and provider-policy
  regressions. Exercise a typed CLI run, report and completed resume
  with no duplicate launch.

### Task 2 — Persistent Pi sessions and context reuse

**Files** under `orchestrator/providers/` — registry, executor, transport,
`native_store.py` and new `native_store_pi.py`. Check session consumers
under `orchestrator/workflow/evaluated/`. Add `tests/test_provider_pi_sessions.py`.

- [x] Install a stand-in writing real-shaped v3 native JSONL under a temporary
  session root. Test two-turn task, typed delivery and correction, consecutive
  Agent turns, interrupted append, completed resume and external advancement.
- [x] Register persistent fresh/resume commands without `--no-session`.
  Resolve full IDs to one verified session file. Resume by exact path.
  Validate session header, active lineage, completed assistant response
  and prompt marker through the existing native-store adapter interface.
- [x] Implement `:fork-session` with Pi's native `--fork` path and check
  source preservation. Use the existing never-repeat rule for explicit
  `:continue-session` appends. Preserve per-launch metering and keep these
  modes out of ordinary ephemeral calls.
- [x] Run the new module plus Pi transport, agent recovery, fork and
  two-turn regression selectors. Verify a missing source launches nothing.

### Task 3 — Interactive task turns

**Files** — `orchestrator/providers/{registry,executor,native_store_pi}.py`,
`orchestrator/workflow/evaluated/interactive_turns.py`, the existing
terminal/dashboard readers, distribution package data if needed and
new `tests/test_provider_pi_interactive.py`.

- [x] Run a native-style TUI stand-in in the existing private tmux transport.
  Verify that `run --chat` opens a two-turn Pi task, accepts typed input,
  waits during a writable hold, closes cleanly, and sends the result
  contract through the same native session headlessly.
- [x] Pin a fresh session UUID. Keep Pi interactive with real terminal input
  and output. Reuse existing attach, hold, deadline, cancellation and
  start-grace logic. Base readiness on session evidence. If the terminal
  needs a Pi lifecycle callback, package it with the adapter and expose
  only session identity, start and settlement to the reader.
- [x] Test fallback before task uptake, visible failure after uptake,
  session switch, timeout, no orphan pane, typed activity and browser
  terminal discovery. Run the Pi and existing interactive turn modules.

### Task 4 — Operator messages and release checks

**Files** — Pi transport, registry and executor, `orchestrator/workflow/evaluated/providers.py`,
`tests/test_provider_pi_messages.py`, `specs/{providers,cli,observability}.md`,
`docs/{index,capability_status_matrix,lisp_workflow_drafting_guide}.md`.

- [x] Exercise the default open-input path with an RPC stand-in. Send
  `orchestrator message` during an active task, verify genuine follow-up
  delivery, final result, a closed mailbox and correct attempt counts.
  Confirm `--no-chat` runs headless JSON and `--chat` retains the TUI.
- [x] Frame the initial RPC prompt and subsequent messages with distinct
  command IDs. Use Pi's queue semantics during an active turn. Match
  acknowledgments and wait for all accepted work to settle before closing
  input. Handle refusal, EOF, cancellation and timeouts without deadlock.
- [x] Cover both plain calls and the headless task leg of two-turn calls.
  Keep contract and agent turns closed. Check dashboard chat and report
  integration, per-launch usage and no duplicate session history.
- [x] Update the feature matrix, CLI and authoring guidance with verified
  modes, boundaries and examples. Check documentation links and diff.
  Run all Pi tests and `pytest -q -n 16 --dist=worksteal --sample 10`.
  Run the full suite at line completion. Record stand-in coverage separately
  from live qualification and obtain an independent final review.

### Task 5 — Pi and structured observation

Integrate after the [observer plan](2026-12-13-orc-structured-concurrency-plan.md)
and the four native Pi tasks meet on the same branch. Use the existing checked
group, progress callback, native store, attempt result and recovery paths.

- [x] In the Pi decoder and session factory, forward completed public assistant
  messages and tool names to the existing progress callback as they arrive.
  Admit only verified source profiles. Keep reasoning, arguments, tool results
  and unverified sessions out of the evidence. Keep observed calls headless.
- [x] For a persistent reviewer, restrict built-in Pi to
  `--tools read,grep,find,ls` with ambient extensions disabled. Use the settled
  last assistant text for the host-owned typed result. Keep earlier progress
  out of it. Preserve marker, validation, recovery and refusal on ambiguity.
  Document and disclose trusted local tool selection and the absence of OS
  filesystem isolation for Pi. Leave normal launches alone.
- [x] Add a CLI stand-in check with an overlapping Pi writer and Pi reviewer,
  a second visit in the same session, earlier prose and a distinct typed final
  value. Check no delivery from an unexpected identity, malformed results,
  interruption at result handoff, and completed resume without duplicate calls.
  Run Pi and observer regressions, the combined sample and full suite. Check
  the guide, matrix, provider and observer docs for the supported combinations.

## Integration evidence

On Linux the installed Pi 0.84.2 SDK with a synthetic model exercised a tool
loop, queued operator replies and a native TUI in tmux. An operator follow-up
changed the returned value. The task and result contract used the same session
file. A separate run overlapped a Pi writer and continuing Pi reviewer. Both
review visits exposed only the four read tools, kept earlier prose out of the
typed answer and reused the reviewer session. Completed resume sent no calls.
The distribution wheel contained the lifecycle extension. There were no live
model calls, token charges or claims about the quality of model judgments.

The combined test run at `99ef0e418` had 29,831 passes, 1,021 skips, two expected
failures and 18 failures. The five failures within this change passed after
`5abf1102e` corrected plan-card admission, ordinary dispatch and compatibility
coverage. A focused run then passed 545 cases. Nine other failures passed with
the same dependencies on system Python 3.12.3, which provides
`signal.pidfd_send_signal` and a system certificate store. The `agy` writable
terminal hold case failed on both branches and passed in isolation.

Three tests still failed in the same way on a clean checkout of `main`
at `6d3b43336` and the integration branch.

- `test_invalidate_state_dir_symlink_cycle_returns_exit_two` returned exit 1.
- `test_the_stage_rehearsed_on_stand_ins_scores_each_arm_by_the_real_hidden_set`
  lacked the rehearsal readout.
- `test_offline_calibration_runs_end_to_end_behind_the_real_shims` did not
  observe a successful visible check in the sandbox.

The complete suite was run once. Follow-up runs targeted the failures and the
affected modules. The last sample (seed 17337) passed 2,973 tests with 104
skips on Python 3.12.11. The same sample on system Python first hit five
environment failures involving nested virtual environments and isolated pandas
imports. The [observer plan](2026-12-13-orc-structured-concurrency-plan.md)
records the compiler comparison. Review the current [Pi contract](../../specs/providers.md#pi-transport-and-sessions)
for supported modes and limits.
