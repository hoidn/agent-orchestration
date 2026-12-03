# agy Fork Session: Plan

**What this page is.** The implementation plan for decision D9 of
[Provider Calls From An Existing Session](../design/provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork):
`:fork-session` on the built-in `agy` and `agy_metered` templates forks the conversation through the
TUI's `/fork` in a private tmux server, with no model request, and then runs the call as a resume of
the fork. It owns the order of work, the tests, the documents that change, the gated live check and
its ledger. The design owns the behavior. Status: built and on `main`, reviewed twice (A7, then
rulings V1 to V7); L1 passed on `agy 1.5.20`, and L2 passed on `agy 1.5.23` with the session-only
trust (2026-12-03; the step's own screens on 1.5.23 not captured) (ledger). Not verified: a source with an active
`/goal`; a source whose owning process crashed mid-turn; a queued-message file; a large source (such
as the owner's 50 MB conversation), whose fork time against the step's bounds is not measured; a source
mid-turn through the built step (P3c's mid-turn check was by hand); a correction launch on a fork. The coordinator's rulings, on its
questions (C1 to C6) and on the design review (R1 to R16), are written in. The live check is
approved and runs only after the build passes review. The probes this rests on are recorded in the
[provider-session-context plan's ledger](2026-11-29-provider-session-context-plan.md#ledger)
(P3b, P3c). Not copy-safe guidance.

## Coordinator's Rulings

On the plan's questions (2026-11-30):

| # | Question | Ruling |
| --- | --- | --- |
| C1 | Two-turn with `:fork-session`: the compiler does not know which CLI a provider extern is bound to | The compile-time refusal (and the checker's) narrows to `:continue-session`. A `:fork-session` with `:delivery :two-turn` is decided at preflight by the bound template: allowed for `agy` and `agy_metered` (every launch resumes `F`); refused `provider_session_fork_unsupported` before `started` for Claude and Codex, the message naming two-turn. One refusal moves from compile time to preflight; no Claude or Codex program that compiled before changes behaviour |
| C2 | The live check's caps | [L1](#l1): at most 10 `agy` launches, 6 model turns, `gemini-4-hydrogen` effort `low`, a scratch seed, an idle TUI on the source standing in for a live session; tokens as R14 sets them. Approved by the coordinator under the budget delegation and the owner's "you decide" (2026-11-30). It runs only after the build passes review, and the ledger row with the caps is written before its first launch. No smaller variant |
| C3 | How the probe typed, and the exit line | Literal keys: `send-keys -l "/fork"`, then a separate Enter a second later, after the TUI showed a one-row completion menu for `/fork`; `/exit` the same way. The exit lines were exactly `Resume with -c (or command below):` and `agy --conversation=<F>`, with exit status 0 (`.tmp/agy-fork-probe-2026-11-30/07b-tui-keys-and-exit.txt`, untracked) |
| C4 | The trust dialog | Refuse; no `--settings trustedWorkspaces`. The message tells the operator to open `agy` once in that directory |
| C5 | The store check | File names only |
| C6 | The result path | Rendered absolute for `agy` `:fork-session` calls only, by a rendering name of their own (`file/2-absolute`) recorded in the step's `delivery` input part. `:continue-session` keeps its rendering and its workspace rule, and no other step's digest moves. Authors write absolute paths in the prompt; running from the source's workspace is advice. Feasible per call: the rendering is already chosen per call and recorded (`_provider_delivery_name`, `DELIVERY_SELECTORS`). The choice for a fresh attempt needs the bound template, which `runtime.prepare_effect` holds. Cost: such a step's input digest holds the workspace's absolute location, so a run moved or copied whole sees a committed agy fork step's input as changed |

On the design review, after probe P3c (2026-11-30); the design states each:

| # | Ruling |
| --- | --- |
| R1 | Ready means, within the last rows of the visible pane, an empty `>` input line and the `? for shortcuts` status line; no header. The "Conversation already open" notice and the promotional box may be present or absent |
| R2 | The guarantee is scoped. It is verified for an idle source and for a source mid-turn on a background shell task in another TUI, and not established for an active `/goal`, a crashed owner or a queued-message file. There is no gate on the source's files changing. The sizes and mtimes of its `.db` and `-wal`, before and after, are recorded as evidence. The residual risk goes into the spec's limits |
| R3 | The TUI's argv is exactly `agy --conversation S` |
| R4 | The vendor's completion row and its hint line are both required; otherwise `unexpected_screen`, and Enter is never pressed |
| R5 | The confirmation counts only below this step's `> /fork` line; the exit pair is the last one on the screen, read after the exit |
| R6 | The control is bound to the pane's process-group leader before it is registered; never registered unbound |
| R7 | No per-source lock |
| R8 | The cleanup's real signals are described: SIGTERM, SIGKILL, then the server |
| R9 | No version pin. `agy --version` is recorded. A screen refusal names the version seen and `1.5.20` and says to run the live check again. The trust dialog has its own reason, `trust_dialog`, refused on sight |
| R10 | Forks are kept. The spec and the guide give `agy conversations clean <id>…`. The `agy -c` and artifact-folder side effects are documented |
| R11 | The consequence of C1 for `compile`, `--dry-run` and the language server is stated, with the preflight's order; the capability matrix's two-turn row and `agent_session_fork.md` join the Spec Impact |
| R12 | The step's bounds are beyond `:timeout-sec`, and the step runs before `launch_two_turn` fixes its deadline. The two-minute turn on a fork is a stated limit |
| R13 | The executor's environment builder is called, not rebuilt. All screen reading stays in the new module. The step is a sequence of awaited predicates, so no function passes complexity 12 |
| R14 | L1's leftover check uses the existing scan for the run's result locator. The token cap is 200,000, with a stop at the first correction launch. The ledger records the hand launch's `trustedWorkspaces` entry. L1 keeps an idle TUI on the source |
| R15 | The "no tmux" test has its own `PATH` |
| R16 | D3 notes the changelog's unknown-id message (not verified by a run) |

## Approach

The fork step is one function in one new module, called by the executor before the call's first
launch; the launch is then the template's existing resume of the fork, so stdout parsing, the
session-identity check, usage, two-turn's loop and parallel maps run unchanged. The only rendering
change is the absolute result path of an agy fork. What this makes harder later is in the design's
[section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later):
- the screens of the release last verified;
- tmux;
- a fork per attempt left in the owner's store;
- a location-bound digest for agy fork steps.

## Footprint

About 225 production lines: one new module and eight existing files. About 480 test lines in two
existing test files, and about 170 documentation lines. Traced from the sibling Claude and Codex
fork: `registry.py` (`_FORKS`, `fork_store`, `fork_argv`), `executor.py` (`session_preflight`,
`_ForkSource`, `session_source`), `workflow/evaluated/providers.py` (`launch_provider`,
`launch_two_turn`, `_prepare_provider_invocation`), `runtime._check_session_source`, and, for the
result path, `effect_inputs._provider_delivery_name` and `_resolve_provider_effect_input`.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/providers/agy_fork.py` (new) | The step, as a sequence of awaited predicates given to one wait helper with their bounds (no function above complexity 12):<br>- `agy --version`, the store listing and the source's `.db` and `-wal` stats;<br>- the reservation, then the server and pane start through the tmux backend;<br>- `capture-pane -p -J`, `send-keys -l` and the pane's size, run on the reservation's socket from this module, which holds all screen reading;<br>- the screen conditions of design D9 (ready, `trust_dialog`, the vendor's completion row and hint, the confirmation below this step's `/fork`, the last exit pair after the exit);<br>- the verification of `F`;<br>- the control bound to the pane's leader, then registered with `control.live_invocation`;<br>- the cleanup by the calls `recover_failed` makes. The bounds are module constants and keyword arguments; the verified version is a constant | 130 |
| `orchestrator/providers/registry.py` | `forks_in_tui(template)` (`agy` with a `resume_command`); the TUI argv `agy --conversation ${SESSION_ID}`; `AGY_FORK_VERIFIED = "1.5.20"`; `fork_store`'s message; the comment on `INTERACTIVE_CONTINUE` | 10 |
| `orchestrator/providers/executor.py` | `session_preflight`: the agy fork branch (template, `tmux` on the `PATH`, agy id form, `<S>.db` located and opened as a `_ForkSource`), and the two-turn refusal for an argv fork, naming two-turn. `fork_agy(provider_name, source, *, cwd, overlay)`: the environment from the existing `_build_process_environment`, unchanged (`env_unset` applied), then the step | 30 |
| `orchestrator/workflow/evaluated/providers.py` | `launch_provider` and `launch_two_turn`: for a template that `forks_in_tui`, the step (in `launch_two_turn`, before its deadline is fixed), then `session_source.json`, then a RESUME request on `F` (two-turn's launch 1 included). `_prepare_provider_invocation` passes `fork_session` only without a request; `continued` is set for a two-turn fork; the `record_usage` docstring; `file/2-absolute` in `DELIVERY_SELECTORS` (the `file/2` text) | 31 |
| `orchestrator/workflow/evaluated/effect_inputs.py` | `_resolve_effect_input` takes the rendering a fresh attempt uses; `_provider_delivery_name` returns it when given, and the recorded one on replay as today; `_resolve_provider_effect_input` puts the result file's absolute path on the `- path:` line for `file/2-absolute`, and keeps the workspace-relative path for `check_output_slots` | 10 |
| `orchestrator/workflow/evaluated/runtime.py` | `_check_session_source` passes `is_two_turn(node)` to the preflight (after `_check_two_turn` and the spend cap, as today); `prepare_effect` selects `file/2-absolute` for a fresh attempt of a `:fork-session` call whose bound template `forks_in_tui` | 8 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | The two-turn refusal on `:continue-session` only | 2 |
| `orchestrator/contracts/closed_program/check.py` | The same in the independent checker | 1 |
| `orchestrator/dashboard/commands.py` | `_APPENDS`: "type `/fork` first to leave it as it was" instead of "agy cannot fork" | 1 |

Deliberately not changed:
- `interactive_terminal.py`: the backend still never reads pane text;
- `native_store.py`: there is no agy adapter, since the step reads file names only;
- the usage reader: its agy rule already sums each launch's own steps;
- the turn-queue adapter's `start`, `offer` and `offer_close` (design D9, "What is reused and what is
  new");
- phased delivery, the spend cap, and every other call's rendering.

## Tasks

Tests first: A1 writes every test and sees each fail for the expected reason; A2 to A5 make them
pass. Stand-ins on `closed_path(...)` from `tests/agent_session_shims.py` (imported, not edited),
real `tmux` (it is on `closed_path`'s `/usr/bin`; it is a terminal, not a provider). No test reaches a
real CLI, and no test asserts prompt text.

### A1. Tests (7 h)

**The stand-in.** The `agy` stand-in of `tests/test_provider_fork_session.py` gains two modes.

`agy --version` prints `1.5.20` by default.

**TUI mode**, used when its argv has no `-p`. It logs its argv and reads
`$HOME/.gemini/antigravity-cli/conversations/<S>.db`, a JSON-lines file the test seeds: the
conversation's workspace, two steps with usage. It draws the screen of the probes' records (`07b`,
`09` to `11`):
- a line `SOURCE-TRANSCRIPT-MARK` standing for the source's turns;
- the promotional box;
- the empty input line `>`;
- the status line `? for shortcuts`.

It reads its terminal in cbreak mode, a character at a time, so it can react to typed text before
Enter:
- After the characters `/fork` it draws the completion row,
  `> /fork  Create a branch of the current conversation …`, and the hint
  `↑/↓ Navigate · enter Select · tab Complete`.
- On Enter it writes `<F>.db` (a new UUID; the source's lines plus a parent line) and prints, below
  a `> /fork` line, `⎿  Forked conversation.` and `To go back, use: /resume <S>`.
- On `/exit` and Enter it prints `Resume with -c (or command below):` and `agy --conversation=<F>`,
  then exits 0.

It logs every character it received, its start and end times and its environment to the kit. Modes,
read from the plan file at start:
- `long_transcript`: more than 200 transcript lines before the prompt, so its first lines scroll off;
- `open_notice`: the "⚠ Conversation already open" notice above the prompt;
- `no_promo`: no promotional box;
- `trust`: draws the trust dialog ("Do you trust the contents of this project?",
  `> Yes, I trust this folder`, `No, exit`) and waits;
- `user_fork`: after `/fork` its row describes a user command named `fork` with another description;
- `no_hint`: the vendor's row without the hint line;
- `stale_confirm`: the transcript already holds `Forked conversation.` and `To go back, use: /resume
  <S>`; on Enter it prints nothing new;
- `stale_exit`: the transcript already holds an earlier `Resume with -c …` pair naming another id;
  its own exit prints the real pair;
- `stale_exit_only`: as `stale_exit`, but its own exit prints no pair;
- `no_confirm`: on Enter after `/fork` prints nothing and exits 1;
- `no_confirm_wait`: the same, but waits;
- `exit_source`: its exit pair names `S`;
- `exit_old`: its exit pair names a conversation seeded before the run;
- `no_exit_line`: exits 0 without the pair;
- `bad_exit`: exits 1 after `/exit`;
- `slow_start`: waits for a release before drawing;
- `new_version`: `--version` prints `1.6.0`, and the screens are unchanged;
- `new_version_screen`: `--version` prints `1.6.0`, and there is no `? for shortcuts` line.

**Headless mode** (`--conversation X -p ...`). It exits 1 when `<X>.db` does not exist. Otherwise
it appends its turn to `<X>.db` and prints a stream naming `X`: an `init` line, steps with their own
usage, and a `result` whose usage is cumulative over the file, the seeded source's included. It
writes the result bundle to the prompt's `- path:` line resolved against the workspace recorded in
`<X>.db`, as P3 and P3b showed the real CLI do. An absolute path therefore lands where it says, and
a relative one lands in the source's workspace.

An autouse fixture sets `HOME` to a temporary directory for every test of the file, beside the
existing `CLAUDE_CONFIG_DIR` and `CODEX_HOME`.

**The tests**, each named for the rule it pins:

1. *Preflight*, each with no `started` row, its exit code and its code; after the cause is fixed,
   `resume` completes:
   - an `agy_metered` fork whose `<S>.db` is absent: `provider_session_not_found`, naming the home and
     not the file;
   - a malformed id: `provider_session_id_invalid`;
   - a run whose `PATH` holds no `tmux`: `provider_session_fork_unsupported`. The test builds its
     own `PATH` from the stand-in's directory and Python's, never `closed_path`, which always holds
     `/usr/bin`;
   - `gemini` with `:fork-session`: `provider_session_fork_unsupported` (unchanged);
   - `claude_unrestricted_workspace` and `codex_unrestricted_workspace` with `:fork-session` and
     `:delivery :two-turn`: `provider_session_fork_unsupported`, the message naming two-turn, and
     the stand-in is not called;
   - plain `claude` with both: `provider_two_turn_unsupported`, the preflight's first check.
2. *Compile and checker.* `:fork-session` with `:delivery :two-turn` compiles to one `provider` node
   holding both. `:continue-session` with two-turn is refused at compile time and by the checker on
   a hand-edited closed program.
3. *One fork* (`agy_metered`, one call), in the default mode and again in `long_transcript`,
   `open_notice` and `no_promo`:
   - the TUI's argv is exactly `agy --conversation S`;
   - it received exactly the characters `/fork`, Enter, `/exit`, Enter;
   - the one headless launch's argv names `--conversation F`, `F` is not `S`, and no headless argv
     names `S`;
   - `<S>.db` is byte-identical;
   - `session_source.json` has exactly `cli`, `session_id`, `home`, `agy_version` (`1.5.20`),
     `source_before`, `source_after` and `fork_id`, and no path;
   - the result is committed;
   - `usage.json` rows equal the launch's own steps, `complete`, the seeded source's usage excluded;
   - afterwards the existing scan finds no process carrying the attempt's result locator, and the
     reservation's socket is gone.
4. *Environment.* The TUI's recorded environment holds the result locator and none of `AGY_ENV_UNSET`,
   which the test sets in the parent environment.
5. *No screen in records.* No file under the run root contains `SOURCE-TRANSCRIPT-MARK`.
6. *Two-turn fork.* Every launch names `--conversation F`: the task, the contract, and a correction
   after an invalid first result. No launch lacks `--conversation`. `usage.json` merges by `sum`.
7. *Parallel map of two.* `F1` differs from `F2`, both new, both committed, and `<S>.db` is
   unchanged.
8. *Never the source.* Each case fails as `provider_preparation_failed` with
   `exit_info.error.reason`. There is no headless launch, `<S>.db` is unchanged and the cleanup ran.
   - `trust` (`trust_dialog`): refused on sight, well within the ready bound; the TUI received
     nothing; the message names opening `agy` in the directory.
   - `user_fork` and `no_hint` (`unexpected_screen`): the TUI received `/fork` and no Enter.
   - `no_confirm` and `stale_confirm` (`fork_not_confirmed`): the TUI received `/fork` and one Enter.
   - `exit_source` (`fork_is_source`), `exit_old` (`fork_not_new`), `no_exit_line` and
     `stale_exit_only` (`no_fork_id`), and `bad_exit` (`exit_not_seen`).
   - `stale_exit` succeeds, and its fork is the real pair's `F`, not the stale id.
9. *Version.*
   - `new_version`: the fork succeeds, and `session_source.json` records `1.6.0`.
   - `new_version_screen`: refused `unexpected_screen`, the message naming `1.6.0`, `1.5.20` and the
     live check.
10. *Bounds*, in process, calling `agy_fork`'s step function directly with one-second bounds in real
    tmux. `slow_start` never released: `unexpected_screen` after the bound. `no_confirm_wait`:
    `fork_not_confirmed` after the bound. Cleanup proved both times.
11. *Signals.*
    - SIGINT during `slow_start`, on the main thread: exit 130, no process with the locator, the
      socket gone. `resume` forks anew and commits.
    - SIGINT while one item of a parallel map of two is in `slow_start` (a worker thread): the same.
    - Three SIGINTs during `slow_start`: the TUI's group is killed and the run exits at once.
      `resume` is refused `resume_attempt_process_alive`, naming the tmux server's pids. After
      `kill_processes_under`, `resume` forks anew and commits.
    - SIGKILL of the run during `slow_start`: the same refusal, then the same recovery.
12. *Retry.* The first headless launch exits 1, then `resume`. Attempt 2 forks again (`F2` differs
    from `F1`), attempt 1's `session_source.json` names `F1`, and no launch of attempt 2 names `F1`.
13. *Committed fork reused.* Delete `<S>.db` after the commit: `resume` launches nothing and reports
    no changed input.
14. *Result path (C6).*
    - An agy fork launched from a directory other than the source's recorded workspace commits its
      result.
    - An agy append launched from such a directory still fails `provider_result_missing` (D3
      unchanged).
    - The `delivery` input part of the agy fork's step is the digest of `file/2-absolute`; that of
      a Claude fork, an agy append and a plain agy call is `file/2`.
15. *Existing tests changed by the design:*
    - item 4 of `tests/test_provider_fork_session.py` drops `agy` from the cases that cannot fork;
    - the `fork-session` case of `tests/test_provider_two_turn.py`'s compile refusals becomes a
      compile success, with test 1's preflight refusal.

Run `pytest --collect-only tests/test_provider_fork_session.py tests/test_provider_two_turn.py`.

### A2. Frontend and checker (0.5 h, parallel with A3 and A4)

`typecheck_effects.py` and `closed_program/check.py`. Passes A1 item 2. `scripts/invariants/inv.sh`
on the base and on the tip: no compile outcome or digest of the corpus moves.

### A3. The step (4 h, parallel with A2 and A4)

`agy_fork.py`. Passes A1 items 8 to 11 and the step's part of 3 to 5. If the interactive-calls
plan's start without a turn queue has landed by then, the step uses it in place of the backend's
start calls. Check each function's complexity before review.

### A4. Registry and preflight (1.5 h, parallel with A2 and A3)

`registry.py`, `executor.py` (preflight and `fork_agy`), and the preflight half of `runtime.py`.
Passes A1 item 1.

### A5. Launch and the result path (3 h, after A2 to A4)

`workflow/evaluated/providers.py`, `effect_inputs.py`, the rendering choice in `runtime.py`, and
`dashboard/commands.py`. Passes A1 items 3 to 7 and 12 to 14. In `launch_two_turn` the step runs
before the deadline is taken.

Also the live check's probe program, `experiments/provider_session_probe/fork_parallel.orc`. It is
compiled with `agy` bound, run with stand-ins to show that its two items launch in the two
directories, and not run live.

### A6. Documents (3 h, after A5)

In the same change as the code, the list of the design's
[Spec Impact](../design/provider_call_fork_session.md#spec-impact) for D9:
- Providers: the fork step, its screen conditions and version handling, the absolute result path and
  the author rule, the preflight's order, and the limits (opening the source, timing, kept forks and
  their removal, `agy -c`, the artifact folder). Also the launches-with-history table, the quick
  reference and the two-turn sentence.
- State (`file/2-absolute`) and CLI (`provider_preparation_failed` and its reasons).
- The two-turn design and frontend specification §22.4.
- The capability matrix's rows for this design and for two-turn (stand-ins only until L1).
- `agent_session_fork.md`, the drafting guide (with the removal command), the dashboard chat
  design's A4, and versioning.
- The design's status line and its README and index rows.

Run `python scripts/check_doc_links.py` on every changed `.md`.

### A7. Verification and review (2 h)

Narrow selectors first:
- the new and changed tests;
- `tests/test_provider_agy.py`, `tests/test_provider_two_turn.py` and
  `tests/test_provider_open_input.py`;
- the prompt-rendering and replay tests (`effect_inputs.py` changed);
- the run-visibility process tests;
- the spend-cap tests.

Then `pytest -q -n 16 --dist=worksteal --sample 10`, and the whole suite before merging to `main`.
One independent review of the diff. End to end: A1 items 3, 6, 7, 11, 12 and 14 run the public
`orchestrator run` and `resume` with stand-ins in real tmux; L1 runs the same against the real CLI.

Total: about 21 hours (A1 7, A2 0.5, A3 4, A4 1.5, A5 3, A6 3, A7 2), plus L1 (about 1 hour of the
coordinator's time).

## Order And Collisions

A1, then A2, A3 and A4 in parallel (disjoint files), then A5, A6 and A7. L1 runs from the branch after
A7 and its review, and the branch merges after L1 passes. If the coordinator merges before L1, the
capability matrix says "stand-ins only".

- The [interactive provider calls plan](2026-11-30-interactive-provider-calls-plan.md), not built,
  changes `interactive_terminal.py` (a start without a turn queue, `hang_up`) and the executor's
  interactive environment. This plan changes neither.
- The [agent session fork plan](2026-11-30-agent-session-fork-plan.md), not built, works on the
  Claude and Codex forks of agents. It does not change the provider-call fork table; if it moves
  `session_preflight`, A4 follows it.

## Gated Live Check

### L1

**Approval.** Approved by the coordinator under the budget delegation and the owner's "you decide"
(2026-11-30, rulings C2 and R14). It runs only after the build passes review, and a ledger row
stating the caps and the runtime commit is written before its first launch.

**Credentials.** The owner's Google subscription login, no API key. The run's own launches drop the
key variables by the template's `env_unset`. The hand launches run under
`env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u GOOGLE_GENAI_USE_VERTEXAI -u GOOGLE_GENAI_USE_ENTERPRISE -u GOOGLE_APPLICATION_CREDENTIALS -u GOOGLE_CLOUD_PROJECT -u GOOGLE_CLOUD_LOCATION`.

**Rules.**
- Model `gemini-4-hydrogen`, effort `low`, for the run's launches.
- No retry. Stop at the first failed check. A refusal by the step is an answer: it is recorded, and
  the check stops.
- Measure-free figures only, no quality claim. Evidence stays untracked under `.tmp/`.

**The source.** P3b's scratch seed `6072ceee-9993-4d71-b08d-eb1088cb086f`, whose workspace is the
scratch directory `A`, with a second scratch directory `B` that `agy`'s TUI has never opened. If `A`
is gone, a new seed is made in a new scratch directory and counted: one launch, one model turn.
Never an owner conversation.

**Counting.** Tokens are input plus cache read plus output, every field, which settles P3's
ambiguity.

**The program.** `experiments/provider_session_probe/fork_parallel.orc` (A5) takes the source id and
the two directories. It runs a `list/map-effect :parallel` over two items. Each item is a
`provider-result` with `:fork-session`, `:delivery :two-turn` and `:model "gemini-4-hydrogen"`,
returning the remembered code word, with the map's `:workspace` giving item 1 the directory `A`
and item 2 the directory `B`. It is bound to `agy`.

| # | Launch | Must show | Model turns |
| --- | --- | --- | --- |
| 1 | By hand in a private tmux server in `B`, in a pane about 10 rows high: `agy --conversation S`. Answer `B`'s trust dialog by hand, which adds `B` to the owner's `trustedWorkspaces` (the ledger row records it) and so trusts `B` for launch 3. Then the keys as the step types them: `/fork`, Enter once the vendor's row and hint show, then `/exit` and, before its Enter, a capture of the screen (the probes did not capture whether the vendor shows a completion row for `/exit`; the step accepts none, or one selected row `> /exit …` directly below the input line), then Enter. Save the screens under `.tmp/` | The TUI opens `S` from a directory other than its workspace. With the header scrolled off, the ready screen, the completion row and hint, the confirmation naming `S` and the exit pair match design D9's conditions. If they differ, stop: the conditions and the stand-in change, and the check needs a new approval. Leaves one scratch fork | 0 |
| 2 | By hand in a second tmux server in `A`: `agy --conversation S`, left idle at its prompt. It stands in for a live session; the mid-turn case is P3c's, run by hand, and L1 does not repeat it | It reaches its prompt | 0 |
| 3 | `python -m orchestrator run fork_parallel.orc` in `A`, with the source id and the two directories as inputs: two fork steps, then two headless launches per item. If a correction launch starts, the coordinator interrupts the run and the check stops there. Afterwards launch 2 is ended by `/exit` | See below | at most 5 (4, plus one correction cut off) |

Launch 3 must show:
- both items commit the seed's code word: item 2, launched in `B`, through the absolute result path;
- each step's `delivery` part names `file/2-absolute`;
- `F1` differs from `F2`, and both are new `.db` names;
- each `session_source.json` names `S`, `agy_version` and its fork;
- each `usage.json` is `complete`, with rows equal to its launches' step sums;
- the existing scan of processes carrying the run's result locator
  (`orchestrator/workflow/evaluated/attempt_processes.py`) finds none, and no `agy` process but
  launch 2's is left;
- `session_source.json`'s sizes and mtimes of the source, before and after, are recorded as a
  finding. They fail nothing: design D9 makes them evidence, not a gate.

Caps: at most 10 `agy` launches (launches 1 and 2, two fork steps, four headless launches, and at
most one correction launch that is interrupted), at most 6 model turns, at most 200,000 tokens.
Expected: about 4 model turns of 20,000 to 25,000 tokens each, and about two minutes of wall time
per headless turn (P3b, P3c).

## Risks

- A future `agy` release that took `/fork` as text would not offer the vendor's completion row, so
  the step would not press Enter. That row is the guard, and why it is required exactly.
- The owner's source is large: the TUI's start and the fork may exceed the bounds. The step then
  refuses at no model cost, and the constants are raised after a measured fork.
- Opening the source in a second TUI is verified for an idle source and for a source mid-turn on a
  background shell task. It is not verified for an active `/goal`, a crashed owner or a
  queued-message file.
- A crash inside the step leaves an unnamed fork and, after a SIGKILL, a tmux server that `resume`
  refuses beside.
- Every attempt adds a fork the size of the source to the owner's store, and the owner's `agy -c` in
  the source's workspace then resumes the fork.
- A run moved or copied whole changes the input of its committed agy fork steps (`file/2-absolute`).
- Hidden input: an uncommitted step forks the source as it is then (design D4).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan written with the design's D9 by a design subagent on `claude-opus-5-5`, from the coordinator's brief and the evidence of probe P3b (`.tmp/agy-fork-probe-2026-11-30/`, untracked). Code read at `54a1251e`. The scratch conversations `S` (`6072ceee-…`) and `F` (`33608698-…`) were opened read-only (`mode=ro&immutable=1`) to read their schema; no other file under `~/.gemini` was read, and nothing was written there. No `agy`, `claude` or `codex` launch, no spend. Correction to the brief's fact 6: the fork turn's `result.usage` (24,988 tokens) is cumulative over the conversation, the seed's 11,156 included, not the launch's own (its steps sum to 13,832). The existing reader takes the steps, so its rule holds. |
| 2026-11-30 | **Coordinator's rulings C1 to C6** (table above), written into the design and this plan by the same subagent (revision). C1: the two-turn refusal narrows to `:continue-session`, and a Claude or Codex two-turn fork is refused at preflight, naming two-turn. C2: **L1 approved** by the coordinator under the budget delegation and the owner's "you decide": at most 10 `agy` launches, 6 model turns, 150,000 tokens (input, cache read and output), `gemini-4-hydrogen` effort `low`, a scratch seed, an idle TUI on the source. It runs only after the build passes review, with a ledger row stating the caps and the runtime commit before its first launch; no smaller variant. C3: typed keys, the completion row, the exit lines and exit 0, from the coordinator's record `07b-tui-keys-and-exit.txt`; the screen conditions follow it. C4: refuse the trust dialog, the message naming the remedy. C5: file names only. C6: the absolute result path for agy fork calls, found feasible per call by a recorded rendering name (`file/2-absolute`), with the cost that such a step's digest holds the workspace's location; L1's item 2 runs from `B` to verify it. A source mid-turn stays not verified. Spend to date: 0 |
| 2026-11-30 | **Rulings R1 to R16** on the independent design review, after probe P3c (its result row is in the provider-session-context plan's ledger), written into the design and this plan by the same subagent (revision). Changes: ready by the last rows (an empty `>` line and `? for shortcuts`), with no header; the TUI argv `agy --conversation S`; the vendor's completion row and hint required; stale confirmations and exit pairs never taken; the control bound before registration; no per-source lock; no version pin, with `agy --version` recorded and named in a screen refusal; `trust_dialog` on sight; the source's `.db` and `-wal` sizes and mtimes recorded before and after, as evidence only, with no digest; forks kept, removal by `agy conversations clean`, and the `agy -c` and artifact-folder side effects; the consequence of C1 for `compile`, `--dry-run` and the language server, with the preflight's order; the step's bounds beyond `:timeout-sec` and the two-minute turn on a fork; screen reading only in the new module, so `interactive_terminal.py` is unchanged; L1's token cap raised to 200,000 with a stop at the first correction launch, its leftover check by the existing locator scan, and its hand launch in a pane about 10 rows high, recorded as adding `B` to the owner's `trustedWorkspaces`; the "no tmux" test on its own `PATH`; D3 notes the changelog's unknown-id message. Footprint: about 225 production lines in one new and eight existing files. Spend to date: 0 |
| 2026-11-30 | **Real `agy` TUI reached by three ad-hoc debug scripts during A3** (implementation subagent on `claude-opus-5-5`; reported to the coordinator). Outside pytest, three Python scripts that drove the fork step's `_Tui` in-process gave the step a closed `PATH` but ran in a shell whose own `PATH` holds `~/.local/bin`. tmux starts a pane from a detached client with that client's `PATH`, not the server's environment, so the pane's `agy` was the real CLI. Each time it showed its sign-in screen under a temporary `HOME` (not signed in, no conversation), nothing was typed, and the step's cleanup ended it within seconds. No model request was possible; no file under the owner's `~/.gemini` was touched. Inside pytest the same path would have reached the suite's blocking stub, not the CLI. Fix: the pane runs `env PATH=<the launch's PATH> agy --conversation S`, so the TUI's argv is exactly the template's and `agy` is looked up on the launch's own `PATH`; the in-process tests pin the TUI's `PATH`. Spend: 0 |
| 2026-11-30 | **A1 to A6 built** on `agy/fork` from `b800c29d4` by the same implementation subagent: A1 tests `47ab13d22`, A2 frontend and checker `3d21efae5`, A4 registry and preflight `37fa8d3b7`, A3 the step `e6877c777`, A5 launch, result path, dashboard text and the live check's program `96aa95480`, A6 documents `5a9bf2f7d`, and the step's control kept registered through its cleanup `e2571ffe9`. A4 was committed before A3 because the step imports the registry's constants; the preflight half of `runtime.py` went with A5, which it shares a file with. Tests: the stand-in TUI is a fake of `agy 1.5.20` in real tmux over JSON-lines `<id>.db` files in the test's own `HOME`. Applied differently from the letter of D9, each recorded in the design's status line: the stale-text rules are counts (a confirmation counts only while no `> /fork` line has gone since the menu showed the step's input line; an exit pair only when the exit added one), tmux's dead-pane notice is ignored, the namespace is removed after a proven cleanup, and the control stays registered through the cleanup. Tests run in process with short bounds rather than through `run`: `stale_confirm` (120 s bound) and `new_version_screen` (60 s bound). The three-SIGINT test cannot pin the refusal deterministically (when the cleanup ends before the third signal lands, no server is left); the SIGKILL test pins `resume_attempt_process_alive`. `scripts/invariants/inv.sh` on `b800c29d4` and `96aa95480`: digests identical, no compile outcome moved, one new compiling program (`fork_parallel.orc`). Mutation checks: Enter on a wrong completion row, `/exit` without a confirmation, a stale confirmation, a stale exit line and a fork equal to the source each fail a test. Spend: 0 |
| 2026-11-30 | **Revision on A7's code review** (rulings V1 to V7) by the same implementation subagent on `claude-opus-5-5`, each test-first in its own commit: V1 `2dc9dfd11` (the `/fork` row counts only directly below the input line with no other selected row; the trust dialog refuses in every predicate; stand-in modes `quoted_menu`, `late_trust`); V2 `7d2cf07db` (the Enter after `/exit` waits for a settled screen with no selected row, or a row `> /exit …` directly below the input line; L1 captures that screen; modes `exit_user_cmd`, `exit_dialog`, `exit_menu`); V3 `df406945e` (the confirmation and the exit pair read by position; the remaining case stated in the spec and design; `stale_confirm` now expects `fork_is_source` after `/fork` and `/exit`; modes `old_fork_scrolls`, `redraw_reveals`); V4 `1c6ac30db` (a tmux error or timeout inside the step refuses `tmux_failed` after the cleanup); V5 `c73248841` (SIGINT during the confirmation wait leaves nothing); V6 `92cfac73c` (the cleanup runs registered, once more if a signal cut it short); V7 `762a1c7dd` (refusals after the Enter on `/fork` can leave unnamed forks). One reading stricter than V3's text: the confirmation also needs the first `>`-led row after it to be the emptied input line `>`, so an older block followed by a later turn (the reviewer's redraw case) never counts. Mutation checks, each caught: menu anywhere on the screen (`quoted_menu`), confirmation without the input-line clause and the old anywhere-below rule (`redraw_reveals`), the exit pair taken anywhere (`stale_exit`), any `/exit` screen accepted (`exit_user_cmd`, `exit_dialog`), the cleanup disabled (V5's test). Merge of `main` `a0692aa74`: `19c30d62e`; a two-turn agy fork under `--chat` runs its fork step, then its task launch headless with its input closed and the line `headless [interactive_unsupported_template]` (new test). Evidence on the merge: the fork-session, two-turn, interactive-turn, chat-launch, open-input, dashboard Chat tab, LSP and compile modules 1467 passed; `inv.sh` on `a0692aa74` against `19c30d62e`: `digests.json` identical, `compile.json` differing only by the new `fork_parallel.orc`; C901 at 12: no new finding (the 15 in the touched modules are `main`'s); the sampled suite (seed 338409) 2690 passed, 104 skipped. No `agy`, `claude` or `codex` launch, no spend. |
| 2026-11-30 | **L1 starts** (coordinator; approval as in rulings C2 and R14). Runtime commit `70719e5ec` (`agy/fork` with `main` at `a0692aa74` merged; second review's rulings V1 to V7 applied). Caps: at most 10 `agy` launches, 6 model turns, 200,000 tokens (input, cache read and output), `gemini-4-hydrogen` effort `low`; no retry; stop at the first failed check or at a correction launch. Source: P3b's scratch seed `6072ceee-9993-4d71-b08d-eb1088cb086f`, workspace `/tmp/claude-1000/af/A`; second directory `/tmp/claude-1000/af/B`. Launch 1 answers `B`'s trust dialog by hand, which adds `B` to the owner's `trustedWorkspaces` (`A` was added by P3b). Owner's Google subscription login, key variables unset. Evidence untracked under `.tmp/agy-fork-l1-2026-11-30/`. |
| 2026-11-30 | **L1 first run refused safely at the menu; fix** (implementation subagent on `claude-opus-5-5`, from the coordinator's report; no `agy` launch by the subagent). The coordinator's first run of `fork_parallel.orc` at `70719e5ec` failed both items `provider_preparation_failed` after 6 s, `unexpected_screen: no completion row and hint for the vendor's /fork`: only `/fork` typed, no fork, no model call, nothing left, usage `not_dispatched`. Cause, from the real captures of L1's hand-driven launch (`.tmp/agy-fork-l1-2026-11-30/`): the real TUI draws a rule row (only `─`) directly below the input line, above the completion row; the step dropped blank rows but kept rules, so the row below the input line was the rule. The stand-in drew no such rule. Fix: the step's rows (`agy_fork._rows`) drop rule-only rows as blank ones; no predicate loosened. The stand-in now draws the real layout (rules framing the input line, the menu below the lower rule, a blank row before the hint, `esc to cancel` while a menu is open, `> /exit  Exit the CLI`, a blank row before the exit pair, padded rows). New fixtures `tests/fixtures/agy_fork_screens/`: `ready.txt` (`01b-ready.txt`), `menu.txt` (`01c-menu.txt`), `confirmed-10-rows.txt` (`01d-confirmed.txt`, expected to keep waiting), `exit-typed.txt` (`01e-exit-typed.txt`), `exited.txt` (`01f-exited.txt`), all byte for byte; `confirmed-45-rows.txt` is P3b's `07-tui-fork.txt` from its first transcript turn on, its header (logo, account line, path, rule) removed. `test_real_agy_screens_meet_their_predicates` feeds each through its predicate. Mutation: keeping rule rows fails the menu and `/exit` fixtures and the default fork tests; the menu matched anywhere still fails `quoted_menu`. The spec's agy fork limits now say the step needs its 45-row pane. |
| 2026-11-30 | **L1 second run starts** (coordinator). Runtime commit `1c530f6d6` (the rule-row fix). The first run is not retried as a check that failed on its merits: it was a refusal before any fork, and the plan's caps are totals. Spent so far: 4 `agy` launches (the hand-driven fork, the idle TUI still open on the seed, two fork steps that refused), 0 model turns, 0 tokens. Remaining inside the caps: 6 launches, 6 model turns, 200,000 tokens. Same seed, directories and rules. |
| 2026-11-30 | **L1 passed** (coordinator; runtime `1dc152218`, i.e. `1c530f6d6` plus a ledger row; evidence `.tmp/agy-fork-l1-2026-11-30/`, untracked, with a copy of the run directory in `run-copy/`). Launch 1, by hand in directory B, pane 160 by 10: the trust dialog answered by hand (B is now in the owner's `trustedWorkspaces`), ready, `/fork`, the vendor's row and hint, Enter, the confirmation, `/exit` (the vendor shows a completion row `> /exit  Exit the CLI` with the same hint, captured as `01e`), Enter, an exit pair naming a new fork, exit 0; no model turn. Launch 2: an idle TUI on the seed in A, at its prompt throughout, closed with `/exit` at the end. First run of `fork_parallel.orc`: both items refused at the menu (the rule-row mismatch, row above); only `/fork` typed, no fork, no model call. Second run `20261201T063618Z-aia2z4`, in A with items in A and B, `agy.json` (`agy_metered`): exit 0 in 31 s, value `[{"word":"HERON-7Q"},{"word":"HERON-7Q"}]`. Per item one fork step, then a task and a contract launch, no correction. Forks `225762d6-f83e-4948-93c9-160eb7c36b0e` (A) and `caa6e5bf-8083-46f6-8862-4dcd2629d041` (B): distinct, both new store files; every stream named only its own fork; `init.cwd` A and B; the item in B committed through the absolute path (the check was its prompt's `- path:` line, the absolute `result.json` under A's run directory; the memo records the `delivery` part by digest, so the name `file/2-absolute` does not appear as text). Each `session_source.json`: `cli` agy, `agy_version` 1.5.20, the source id, `fork_id`, `source_before` equal to `source_after` (db 524,288 bytes, same mtime, `wal` null) with the idle TUI holding the source open. Each `usage.json`: `complete: true`, from `step_update.usage`, two rows equal to the launches' step sums (A: input 13,881 / cache read 9,382 / output 374, then 4,949 / 20,051 / 425; B: 13,779 / 9,374 / 278, then 4,942 / 19,847 / 412). Afterwards no process carried the run's locator, no `agy` process but launch 2's, no tmux server of the step. The model also wrote a file `word` into each item's own directory, where P3b's turn wrote into the seed's directory: where a fork's model places relative paths is not stable, so the advice stays "absolute paths". **Correction:** `result.duration_seconds` on a fork counts from the source conversation's start (8,758.6 to 8,778.3 s on a seed about 2.4 hours old, for a whole run of 31 s), so P3b's 123.2 s and P3c's 105.7 s were the seeds' ages; R12's "two-minute turn on a fork" limit, the advice to allow for it in `:timeout-sec`, and this plan's L1 expectation of two minutes per turn are withdrawn; the spec, guide and design now say what the field measures (no code or report reads it). **Spend:** 10 `agy` launches (2 by hand, 4 fork steps of which 2 refused, 4 headless), 4 model turns, about 97,700 tokens (48,632 + 49,062, input, cache read and output), inside the caps 10 / 6 / 200,000. All seven scratch conversations of P3b, P3c and L1 were then deleted with `agy conversations clean <ids>` (7, 4.2 MB). Documents updated by the implementation subagent on `claude-opus-5-5` (no `agy` launch). |
| 2026-12-03 | **L2 approved before its first launch: the fork step on `agy` 1.5.23 with the session-only trust.** Why: `agy` updated itself to 1.5.23; a start with no prompt now shows a notice ("Auto is now the default agent mode … esc to dismiss", seen by hand in the interactive plan's stage D), the fork step starts its TUI with no prompt and reads its screens, and since `6a919c880` that TUI is passed `--settings '{"trustedWorkspaces": ["<launch directory>"]}'`, which has not run against the real CLI in the step. Approved by the owner, 2026-12-03, asked whether to run one live fork call: "proceed cost is no object". The coordinator still sets caps. Reading before approval: `agy usage`, Gemini models, weekly 89% remaining (reset 2026-12-10), five-hour 92%; `useG1Credits` true, not expected to be drawn on; `agy --version` 1.5.23. Terms: `gemini-4-hydrogen` at `low`, the owner's subscription login, no API key; a clean checkout of `main` at this row's commit; a new scratch seed in a new scratch directory `A` (never an owner conversation) and a second new directory `B` that `agy` has never trusted and that nobody trusts by hand. Steps: a seed call (`seed.orc`, one launch, one model turn); by hand, no model turn and no key typed, `agy --conversation S --settings …` in `B` in a private tmux server, captured for some seconds to see the start screens of 1.5.23, ended by ending that server; then `fork_parallel.orc` once (two fork steps with no model request, two headless launches per item). Must show, as L1 did: both items commit the seed's word, the forks new and distinct, each `session_source.json` naming the source, its fork and `agy_version`, complete usage, no process left; and new here: each step's TUI argv with the trust value naming its own launch directory, no trust dialog in `B`, `settings.json` byte-identical with its mtime, and what the step's screens showed (the notice or not). A refusal by the step is an answer: it is recorded with its screens and the check stops, with no retry. Caps: 10 `agy` launches, 8 model turns, 300,000 tokens; a correction launch is interrupted and ends the check. A usage-limit refusal stops it and counts as its launch. The check agent spends under this row only, answers no dialog, opens nothing under `~/.gemini` with SQLite, and cleans only its own conversations by id after a dry run. Evidence, untracked: `.tmp/agy-fork-l2-2026-12-03/`. |
| 2026-12-03 | **L2 passed: the fork step works on `agy` 1.5.23 with the session-only trust.** On a clean checkout at `ab05ccf7e`, `gemini-4-hydrogen` at `low`: 8 `agy` launches of 10 (the seed, the hand TUI, two fork-step TUIs, four headless), 5 model turns of 8, 100,390 tokens of 300,000; no correction launch, no usage-limit refusal, no retry; `agy usage`, Gemini models, weekly 89% and five-hour 92% before and after. **Seed** `58d02db1-…` in a new directory `A`. **By hand in `B`** (never trusted; `agy --conversation S --settings …`, nothing typed): no trust dialog; ready at 0.4 s; the 1.5.23 notice ("Auto is now the default agent mode … esc to dismiss") at 1.85 s on three rows directly above the input line's upper rule, each starting with `┃`; the step's ready check, fed the saved captures, still matches with the notice on screen; the header names the CLI's default model, not the seed's; ending the server left nothing, and the source's size and mtime were unchanged. **The fork run** (`fork_parallel.orc`, exit 0 in 16 s): both items committed the seed's word; forks `ad3177eb-…` (in `A`) and `ce383d9e-…` (in `B`) new and distinct; each step's TUI argv `agy --conversation S --settings {"trustedWorkspaces": ["<that item's launch directory, real path>"]}`; each `session_source.json` names the source, its fork and `agy_version` 1.5.23, with the source unchanged before and after; each `usage.json` complete and equal to its transcript rows; item 2 committed from `B` through the absolute result path; each step took at most about 1.4 s; `settings.json` byte-identical with its mtime, neither directory among its entries; nothing left at exit or 30 s later. Unlike L1, `B` was trusted by nobody by hand. **Not seen, inferred:** the check's watch read each step's anchor pane, not the TUI's, so there are no captures of the step's own screens on 1.5.23; that no dialog and no notice disturbed the steps follows from their success (the step refuses a dialog on sight) and from their ending before the 1.85 s at which the notice showed by hand. Not established: a slow start that puts the notice on screen during `/fork` (by hand its rows sit above the input line, where the step's row conditions do not look), a source mid-turn, a workspace with `.agents/hooks.json`. The check's three conversations were cleaned by id after a dry run. Evidence, untracked: `.tmp/agy-fork-l2-2026-12-03/RESULT.md`; `hand/cap-03..05.txt` are ready screens without and with the notice, usable as fixtures. |
