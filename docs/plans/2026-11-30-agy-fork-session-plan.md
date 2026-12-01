# agy Fork Session: Plan

**What this page is.** The implementation plan for decision D9 of
[Provider Calls From An Existing Session](../design/provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork):
`:fork-session` on the built-in `agy` and `agy_metered` templates forks the conversation through the
TUI's `/fork` in a private tmux server, with no model request, and then runs the call as a resume of
the fork. It owns the order of work, the tests, the documents that change, the gated live check and
its ledger. The design owns the behavior. Status: written, not reviewed, nothing built, the live
check not approved. The probe that this rests on is recorded in the
[provider-session-context plan's ledger](2026-11-29-provider-session-context-plan.md#ledger)
(P3b). Not copy-safe guidance.

## Questions For The Coordinator

Ranked by what they block.

| # | Question | Default in this plan |
| --- | --- | --- |
| C1 | Admitting a two-turn agy fork needs `provider_result_session_two_turn_unsupported` to cover `:continue-session` only, because the compiler does not know which CLI a provider extern is bound to. A Claude or Codex fork with two-turn is then refused before `started` (`provider_session_fork_unsupported`), no longer at compile time. Is that move accepted? It blocks A2. | Accepted: the refusal still comes before any launch or memo row |
| C2 | The live check's caps. The brief's 4 `agy` launches and 3 model turns cannot hold a two-turn `:parallel 2` fork: two fork steps plus four headless launches are six launches and four model turns. | [L1](#l1-full) as written (at most 10 launches, 6 model turns, 150,000 tokens); [L1-min](#l1-min-within-the-briefs-caps) fits the brief's caps and leaves two-turn on a fork to stand-ins |
| C3 | How `/fork` was entered in P3b (typed keys or a paste), and the exact text of the exit line, which the captured screen (`07-tui-fork.txt`) does not hold. | Typed keys (`send-keys -l`) and `agy --conversation=<uuid>`; L1's step 1 captures both before the run |
| C4 | The trust dialog: refuse (design) or pass `--settings '{"trustedWorkspaces": [cwd]}'` (session-only by its help, not verified on `1.5.20`). | Refuse, with the remedy printed |
| C5 | The store is checked by file name only; `parent_references` is not read. Accept, or require the lineage read (read-only, one table, pinned to `1.5.20`)? | File names only |
| C6 | A result path rendered absolute for agy calls with history would lift the workspace rule for the result file, for appends too, and would move the prompt digest of existing `:continue-session` steps. Later, or now? | Later (design, Out Of Scope) |

## Approach

The fork step is one function in one new module, called by the executor before the call's first
launch; the launch is then the template's existing resume of the fork, so stdout parsing, the
session-identity check, usage, two-turn's loop and parallel maps run unchanged. What this makes
harder later is in the design's
[section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later): one
release's screen markers, tmux, and serialization within one process only.

## Footprint

About 220 production lines: one new module and eight existing files. About 390 test lines in two
existing test files, and about 120 documentation lines. Traced from the sibling Claude and Codex
fork: `registry.py` (`_FORKS`, `fork_store`, `fork_argv`), `executor.py` (`session_preflight`,
`_ForkSource`, `session_source`), `workflow/evaluated/providers.py` (`launch_provider`,
`launch_two_turn`, `_prepare_provider_invocation`), and `runtime._check_session_source`.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/providers/agy_fork.py` (new) | The step: the per-source lock (in-process, keyed by id), the store listing, the reservation, the server and pane start through the tmux backend, the screen gates, the typed keys, the verification of `F`, and the cleanup by the calls `recover_failed` makes; the pane's group registered with `control.live_invocation`; bounds as module constants and keyword arguments | 110 |
| `orchestrator/providers/interactive_terminal.py` | Backend: `capture_screen` (`capture-pane -p -J -t`), `type_literal` (`send-keys -l -t`) | 20 |
| `orchestrator/providers/registry.py` | `forks_in_tui(template)` (`agy` with a `resume_command`); the pinned `AGY_FORK_VERSION = "1.5.20"`; the TUI argv `agy --model ${model} --effort ${effort} --conversation ${SESSION_ID}`; `fork_store`'s message; the comment on `INTERACTIVE_CONTINUE` | 12 |
| `orchestrator/providers/executor.py` | `session_preflight`: the agy fork branch (template, `tmux` on the `PATH`, agy id form, `<S>.db` located as a `_ForkSource` so `session_source` hashes it unchanged), and the two-turn refusal for an argv fork; `fork_agy(provider_name, source, *, cwd, overlay)`: the environment built as `_build_process_environment` builds it for a launch (`env_unset` applied), model and effort as `prepare_invocation` prepares them, then the step | 40 |
| `orchestrator/workflow/evaluated/providers.py` | `launch_provider` and `launch_two_turn`: for a template that `forks_in_tui`, the step, then `session_source.json` with `fork_id`, then a RESUME request on `F` (two-turn's launch 1 included); `_prepare_provider_invocation` passes `fork_session` only without a request; `continued` set for a two-turn fork; the `record_usage` docstring | 30 |
| `orchestrator/workflow/evaluated/runtime.py` | `_check_session_source` passes `is_two_turn(node)` to the preflight | 3 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | The two-turn refusal on `:continue-session` only | 2 |
| `orchestrator/contracts/closed_program/check.py` | The same in the independent checker | 1 |
| `orchestrator/dashboard/commands.py` | `_APPENDS`: "type `/fork` first to leave it as it was" instead of "agy cannot fork" | 1 |

Deliberately not changed: `native_store.py` (no agy adapter: the step reads file names only), the
usage reader (its agy rule already sums each launch's own steps), the turn-queue adapter's `start`,
`offer` and `offer_close` (design D9, "What is reused and what is new"), phased delivery, the
spend cap.

## Tasks

Tests first: A1 writes every test and sees each fail for the expected reason; A2 to A5 make them
pass. Stand-ins on `closed_path(...)` from `tests/agent_session_shims.py` (imported, not edited),
real `tmux` (it is on `closed_path`'s `/usr/bin`; it is a terminal, not a provider). No test reaches a
real CLI, and no test asserts prompt text.

### A1. Tests (6 h)

**The stand-in.** The `agy` stand-in of `tests/test_provider_fork_session.py` gains a TUI mode, used
when its argv has no `-p`. It reads `$HOME/.gemini/antigravity-cli/conversations/<S>.db` (a JSON-lines
file the test seeds: two steps, with usage). It draws a screen: the header `Antigravity CLI 1.5.20`, a
line `SOURCE-TRANSCRIPT-MARK` standing for the source's history, the input prompt and footer. Then it
reads lines from its terminal. On `/fork` it writes `<F>.db` (a new UUID; the source's lines plus a
parent line) and prints `Forked conversation.` and `To go back, use: /resume <S>`. On `/exit` it
prints `Resume with -c (or command below): agy --conversation=<F>` and exits 0. It logs every line
it received, its start and end times and its environment to the kit. Modes, read from the plan file
at start:
- `trust`: draws the trust dialog and waits;
- `version`: another version in the header;
- `no_confirm`: reads `/fork`, prints nothing, exits 1;
- `no_confirm_wait`: reads `/fork`, prints nothing, waits;
- `exit_source`: its exit line names `S`;
- `exit_old`: its exit line names a conversation seeded before the run;
- `no_exit_line`: exits 0 without the line;
- `bad_exit`: exits 1 after `/exit`;
- `slow_start`: waits for a release before drawing.

Its headless mode (`--conversation X -p ...`) exits 1 when `<X>.db` does not exist. Otherwise it
appends its turn to `<X>.db` and prints a stream naming `X`: an `init` line, steps with their own
usage, and a `result` whose usage is cumulative over the file, the seeded source's included. An
autouse fixture sets `HOME` to a temporary directory for every test of the file, beside the existing
`CLAUDE_CONFIG_DIR` and `CODEX_HOME`.

**The tests**, each named for the rule it pins:

1. *Preflight*, each with no `started` row, its exit code and its code; after the cause is fixed,
   `resume` completes:
   - an `agy_metered` fork whose `<S>.db` is absent: `provider_session_not_found`, naming the home and
     not the file;
   - a malformed id: `provider_session_id_invalid`;
   - a run whose `PATH` holds no `tmux` (the stand-in's directory and Python's only):
     `provider_session_fork_unsupported`;
   - `gemini` with `:fork-session`: `provider_session_fork_unsupported` (unchanged);
   - `claude_unrestricted_workspace` with `:fork-session` and `:delivery :two-turn`:
     `provider_session_fork_unsupported`, and the Claude stand-in is not called.
2. *Compile and checker.* `:fork-session` with `:delivery :two-turn` compiles to one `provider` node
   holding both. `:continue-session` with two-turn is refused at compile time and by the checker on
   a hand-edited closed program.
3. *One fork* (`agy_metered`, one call):
   - the TUI received exactly `/fork`, then `/exit`;
   - the one headless launch's argv names `--conversation F`, `F` is not `S`, and no headless argv
     names `S`;
   - `<S>.db` is byte-identical;
   - `session_source.json` has exactly `cli`, `session_id`, `home`, `size`, `sha256` and `fork_id`,
     and no path;
   - the result is committed;
   - `usage.json` rows equal the launch's own steps, `complete`, the seeded source's usage excluded;
   - afterwards no process carries the attempt's result locator, and the reservation's socket is
     gone.
4. *Environment.* The TUI's recorded environment holds the result locator and none of `AGY_ENV_UNSET`,
   which the test sets in the parent environment.
5. *No screen in records.* No file under the run root contains `SOURCE-TRANSCRIPT-MARK`.
6. *Two-turn fork.* Every launch names `--conversation F`: the task, the contract, and a correction
   after an invalid first result. No launch lacks `--conversation`. `usage.json` merges by `sum`.
7. *Parallel map of two.* `F1` differs from `F2`, both new, both committed. The two TUI sessions'
   recorded times do not overlap. `<S>.db` is unchanged.
8. *Never the source.* Each case fails as `provider_preparation_failed` with
   `exit_info.error.reason`. There is no headless launch, `<S>.db` is unchanged and the cleanup ran.
   - `trust` and `version` (`unexpected_screen`): the TUI received nothing.
   - `no_confirm` (`fork_not_confirmed`): it received `/fork` only.
   - `exit_source` (`fork_is_source`), `exit_old` (`fork_not_new`), `no_exit_line` (`no_fork_id`)
     and `bad_exit` (`exit_not_seen`).
9. *Bounds*, in process, calling `agy_fork`'s step function directly with one-second bounds in real
   tmux. `slow_start` never released: `unexpected_screen` after the bound. A mode `no_confirm_wait`
   (reads `/fork`, prints nothing, waits): `fork_not_confirmed` after the bound. Cleanup proved both
   times.
10. *Signals.*
    - SIGINT during `slow_start`: exit 130, no process with the locator, the socket gone. `resume`
      forks anew and commits.
    - SIGKILL of the run during `slow_start`: `resume` refused `resume_attempt_process_alive`,
      naming pids. After `kill_processes_under`, `resume` forks anew and commits.
11. *Retry.* The first headless launch exits 1, then `resume`. Attempt 2 forks again (`F2` differs
    from `F1`), attempt 1's `session_source.json` names `F1`, and no launch of attempt 2 names `F1`.
12. *Committed fork reused.* Delete `<S>.db` after the commit: `resume` launches nothing.
13. *Existing tests changed by the design:*
    - item 4 of `tests/test_provider_fork_session.py` drops `agy` from the cases that cannot fork;
    - the `fork-session` case of `tests/test_provider_two_turn.py`'s compile refusals becomes a
      compile success, with test 1's preflight refusal for Claude.

Run `pytest --collect-only tests/test_provider_fork_session.py tests/test_provider_two_turn.py`.

### A2. Frontend and checker (0.5 h, after C1, parallel with A3 and A4)

`typecheck_effects.py` and `closed_program/check.py`. Passes A1 item 2. `scripts/invariants/inv.sh`
on the base and on the tip: no compile outcome or digest of the corpus moves.

### A3. The step and the tmux backend (4 h, parallel with A2 and A4)

`agy_fork.py` and `interactive_terminal.py`. Passes A1 items 8 and 9 and the step's part of 3 to 5.
If the interactive-calls plan's start without a turn queue has landed by then, the step uses it in
place of the backend's start calls.

### A4. Registry and preflight (1.5 h, parallel with A2 and A3)

`registry.py`, `executor.py` (preflight and `fork_agy`), `runtime.py`. Passes A1 item 1.

### A5. Launch (2.5 h, after A2 to A4)

`workflow/evaluated/providers.py`, `dashboard/commands.py`. Passes A1 items 3 to 7 and 10 to 12.
Also the live check's probe program, `experiments/provider_session_probe/fork_parallel.orc`,
compiled with `agy` bound and not run.

### A6. Documents (2.5 h, after A5)

In the same change as the code, the list of the design's
[Spec Impact](../design/provider_call_fork_session.md#spec-impact) for D9: Providers (the fork
step, the launches-with-history table, the quick reference, the two-turn sentence), CLI
(`provider_preparation_failed`), the two-turn design and frontend specification §22.4, the
capability matrix row (stand-ins only until L1), the drafting guide, the dashboard chat design's
A4, versioning; the design's status line and its README and index rows. Run
`python scripts/check_doc_links.py` on every changed `.md`.

### A7. Verification and review (2 h)

The new and changed tests; then `tests/test_provider_agy.py`, `tests/test_provider_two_turn.py`,
`tests/test_provider_open_input.py`, the phased and interactive-terminal tests
(`interactive_terminal.py` changed), the run-visibility process tests, and the spend-cap tests. Then
`pytest -q -n 16 --dist=worksteal --sample 10`, and the whole suite before merging to `main`. One
independent review of the diff. End to end: A1 items 3, 6, 7, 10 and 11 run the public
`orchestrator run` and `resume` with stand-ins in real tmux; L1 runs the same against the real CLI.

Total: about 19 hours (A1 6, A2 0.5, A3 4, A4 1.5, A5 2.5, A6 2.5, A7 2), plus L1 (about 1 hour of the
coordinator's time).

## Order And Collisions

A1, then A2, A3 and A4 in parallel (disjoint files), then A5, A6 and A7. L1 runs from the branch after
A7, and the branch merges after L1 passes. If the coordinator merges before L1, the capability
matrix says "stand-ins only".

- The [interactive provider calls plan](2026-11-30-interactive-provider-calls-plan.md), not built,
  changes `interactive_terminal.py` (a start without a turn queue, `hang_up`) and the executor's
  interactive environment. Different functions; whichever lands second rebases.
- The [agent session fork plan](2026-11-30-agent-session-fork-plan.md), not built, works on the
  Claude and Codex forks of agents. It does not change the provider-call fork table; if it moves
  `session_preflight`, A4 follows it.

## Gated Live Check

Nothing runs before the coordinator's approval is a ledger row. Credentials: the owner's Google
subscription login, no API key. The run's own launches drop the key variables by the template's
`env_unset`, and the hand launches below run under
`env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u GOOGLE_GENAI_USE_VERTEXAI -u GOOGLE_GENAI_USE_ENTERPRISE -u GOOGLE_APPLICATION_CREDENTIALS -u GOOGLE_CLOUD_PROJECT -u GOOGLE_CLOUD_LOCATION`.
Model `gemini-4-hydrogen`, effort `low`. No retry. Stop at the first failed check. A refusal by the
step is an answer: it is recorded, and the check stops. Measure-free figures only, no quality claim.
Evidence stays untracked under `.tmp/`. The source is P3b's scratch seed
`6072ceee-9993-4d71-b08d-eb1088cb086f`, run from its workspace `A`. If `A` is gone, a new seed is
made in a new scratch directory and counted: one launch, one model turn. Never an owner
conversation.

Tokens are counted as input plus cache read plus output, every field, which settles P3's ambiguity.
The probe program is a committed file beside the earlier probes
(`experiments/provider_session_probe/fork_parallel.orc`, written in A5). Its input is the source id,
and it takes no other input. It runs a `list/map-effect :parallel` over two items, each a
`provider-result` with `:fork-session`, `:delivery :two-turn` and `:model "gemini-4-hydrogen"`,
returning the remembered code word. It is bound to `agy`.

### L1 (full)

| # | Launch | Must show | Model turns |
| --- | --- | --- | --- |
| 1 | By hand in a private tmux server in `A`: `agy --model gemini-4-hydrogen --effort low --conversation S`, type `/fork` and Enter as keys, then `/exit` and Enter. Save the three screens (ready, confirmed, exited) under `.tmp/` | The ready markers, the confirmation naming `S` and the exit line, as the build's constants expect. If they differ, stop: the constants and the stand-in change, and the check needs a new approval | 0 |
| 2 | By hand in a second tmux server in `A`: `agy --model gemini-4-hydrogen --effort low --conversation S`, left idle at its prompt (the owner's live session) | It reaches its prompt | 0 |
| 3 | `python -m orchestrator run fork_parallel.orc --input source_session=S` in `A`: two fork steps, then at most three headless launches per item. Afterwards launch 2 is ended by `/exit` | Both items commit the seed's code word. `F1` differs from `F2`, and both are new `.db` names. Each `session_source.json` names `S` and its fork. Each `usage.json` is `complete`, with rows equal to its launches' step sums. The two fork steps did not overlap (the times of their reservations' `client.json` and `provider.exit-status`). No tmux server of the run is left (`/tmp/orc-peer-*`), and no `agy` process but launch 2's. The `.db` digest of `S`, taken after launch 2 started and after launch 3, is recorded; a change is reported as a finding and fails nothing (design D9: evidence, not a gate) | at most 6 (4 without a correction) |

Caps: at most 10 `agy` launches (launches 1 and 2, two fork steps, at most six headless launches), at
most 6 model turns, at most 150,000 tokens. The run cannot be stopped between its launches. If a
correction launch would take the total past the cap, that is reported, not prevented. Expected:
about 4 model turns of 20,000 to 25,000 tokens each.

### L1-min (within the brief's caps)

Launch 3 only, with `:delivery :two-turn` removed: two fork steps and two headless launches, 4
launches and 2 model turns, at most 60,000 tokens. Two-turn on a fork, the source open in another
TUI and the exact screens are then left to stand-ins and unverified.

## Risks

- A future `agy` release that took `/fork` as text would append it to the source. Only the version
  pin of step 3 guards against it, and it is why that pin is not a warning.
- The owner's source is large: the TUI's start and the fork may exceed the bounds. The step then
  refuses at no model cost, and the constants are raised after a measured fork.
- A crash inside the step leaves an unnamed fork and, after a SIGKILL, a tmux server that `resume`
  refuses beside.
- Hidden input: an uncommitted step forks the source as it is then (design D4).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan written with the design's D9 by a design subagent on `claude-opus-5-5`, from the coordinator's brief and the evidence of probe P3b (`.tmp/agy-fork-probe-2026-11-30/`, untracked). Code read at `54a1251e`. The scratch conversations `S` (`6072ceee-…`) and `F` (`33608698-…`) were opened read-only (`mode=ro&immutable=1`) to read their schema; no other file under `~/.gemini` was read, and nothing was written there. No `agy`, `claude` or `codex` launch, no spend. Correction to the brief's fact 6: the fork turn's `result.usage` (24,988 tokens) is cumulative over the conversation, the seed's 11,156 included, not the launch's own (its steps sum to 13,832). The existing reader takes the steps, so its rule holds. Questions C1 to C6 are open. |
