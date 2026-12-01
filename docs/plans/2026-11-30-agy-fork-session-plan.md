# agy Fork Session: Plan

**What this page is.** The implementation plan for decision D9 of
[Provider Calls From An Existing Session](../design/provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork):
`:fork-session` on the built-in `agy` and `agy_metered` templates forks the conversation through the
TUI's `/fork` in a private tmux server, with no model request, and then runs the call as a resume of
the fork. It owns the order of work, the tests, the documents that change, the gated live check and
its ledger. The design owns the behavior. Status: nothing built. The coordinator's rulings are
written in. The live check is approved and runs only after the build passes review. The probe that
this rests on is recorded in the
[provider-session-context plan's ledger](2026-11-29-provider-session-context-plan.md#ledger)
(P3b). Not copy-safe guidance.

## Coordinator's Rulings

| # | Question | Ruling (2026-11-30) |
| --- | --- | --- |
| C1 | Two-turn with `:fork-session`: the compiler does not know which CLI a provider extern is bound to | The compile-time refusal (and the checker's) narrows to `:continue-session`. A `:fork-session` with `:delivery :two-turn` is decided at preflight by the bound template: allowed for `agy` and `agy_metered` (every launch resumes `F`); refused `provider_session_fork_unsupported` before `started` for Claude and Codex, the message naming two-turn. One refusal moves from compile time to preflight; no Claude or Codex program that compiled before changes behaviour |
| C2 | The live check's caps | [L1](#l1) as written: at most 10 `agy` launches, 6 model turns, 150,000 tokens, `gemini-4-hydrogen` effort `low`, a scratch seed, an idle TUI on the source standing in for a live session. Approved by the coordinator under the budget delegation and the owner's "you decide" (2026-11-30). It runs only after the build passes review, and the ledger row with the caps is written before its first launch. No smaller variant |
| C3 | How the probe typed, and the exit line | Literal keys: `send-keys -l "/fork"`, then a separate Enter a second later, after the TUI showed a one-row completion menu for `/fork`; `/exit` the same way. The exit lines were exactly `Resume with -c (or command below):` and `agy --conversation=<F>`, with exit status 0. The record is `.tmp/agy-fork-probe-2026-11-30/07b-tui-keys-and-exit.txt` (untracked). The design's screen conditions follow it: the header's version string is the pin, and the promotional box is neither required nor refused |
| C4 | The trust dialog | Refuse; no `--settings trustedWorkspaces`. The message tells the operator to open `agy` once in that directory |
| C5 | The store check | File names only |
| C6 | The result path | Rendered absolute for `agy` `:fork-session` calls only, by a rendering name of their own (`file/2-absolute`) recorded in the step's `delivery` input part. `:continue-session` keeps its rendering and its workspace rule, and no other step's digest moves. Authors write absolute paths in the prompt; running from the source's workspace is advice. Feasible per call: the rendering is already chosen per call and recorded (`_provider_delivery_name`, `DELIVERY_SELECTORS`). The choice for a fresh attempt needs the bound template, which `runtime.prepare_effect` holds. Cost: such a step's input digest holds the workspace's absolute location, so a run moved or copied whole sees a committed agy fork step's input as changed |

## Approach

The fork step is one function in one new module, called by the executor before the call's first
launch; the launch is then the template's existing resume of the fork, so stdout parsing, the
session-identity check, usage, two-turn's loop and parallel maps run unchanged. The only rendering
change is the absolute result path of an agy fork. What this makes harder later is in the design's
[section of that name](../design/provider_call_fork_session.md#what-this-makes-harder-later): one
release's screen conditions, tmux, serialization within one process only, and a location-bound
digest for agy fork steps.

## Footprint

About 240 production lines: one new module and nine existing files. About 430 test lines in two
existing test files, and about 130 documentation lines. Traced from the sibling Claude and Codex
fork: `registry.py` (`_FORKS`, `fork_store`, `fork_argv`), `executor.py` (`session_preflight`,
`_ForkSource`, `session_source`), `workflow/evaluated/providers.py` (`launch_provider`,
`launch_two_turn`, `_prepare_provider_invocation`), `runtime._check_session_source`, and, for the
result path, `effect_inputs._provider_delivery_name` and `_resolve_provider_effect_input`.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/providers/agy_fork.py` (new) | The step: the per-source lock (in-process, keyed by id), the store listing, the reservation, the server and pane start through the tmux backend, the screen conditions of design D9's table, the typed keys, the verification of `F`, and the cleanup by the calls `recover_failed` makes; the pane's group registered with `control.live_invocation`; bounds as module constants and keyword arguments | 110 |
| `orchestrator/providers/interactive_terminal.py` | Backend: `capture_screen` (`capture-pane -p -J -t`), `type_literal` (`send-keys -l -t`), the pane's size (160 by 45, as probed) | 25 |
| `orchestrator/providers/registry.py` | `forks_in_tui(template)` (`agy` with a `resume_command`); the pinned `AGY_FORK_VERSION = "1.5.20"`; the TUI argv `agy --model ${model} --effort ${effort} --conversation ${SESSION_ID}`; `fork_store`'s message; the comment on `INTERACTIVE_CONTINUE` | 12 |
| `orchestrator/providers/executor.py` | `session_preflight`: the agy fork branch (template, `tmux` on the `PATH`, agy id form, `<S>.db` located as a `_ForkSource` so `session_source` hashes it unchanged), and the two-turn refusal for an argv fork, naming two-turn; `fork_agy(provider_name, source, *, cwd, overlay)`: the environment built as `_build_process_environment` builds it for a launch (`env_unset` applied), model and effort as `prepare_invocation` prepares them, then the step | 40 |
| `orchestrator/workflow/evaluated/providers.py` | `launch_provider` and `launch_two_turn`: for a template that `forks_in_tui`, the step, then `session_source.json` with `fork_id`, then a RESUME request on `F` (two-turn's launch 1 included); `_prepare_provider_invocation` passes `fork_session` only without a request; `continued` set for a two-turn fork; the `record_usage` docstring; `file/2-absolute` in `DELIVERY_SELECTORS` (the `file/2` text) | 31 |
| `orchestrator/workflow/evaluated/effect_inputs.py` | `_resolve_effect_input` takes the rendering a fresh attempt uses; `_provider_delivery_name` returns it when given, the recorded one on replay as today; `_resolve_provider_effect_input` puts the result file's absolute path on the `- path:` line for `file/2-absolute`, and keeps the workspace-relative path for `check_output_slots` | 10 |
| `orchestrator/workflow/evaluated/runtime.py` | `_check_session_source` passes `is_two_turn(node)` to the preflight; `prepare_effect` selects `file/2-absolute` for a fresh attempt of a `:fork-session` call whose bound template `forks_in_tui` | 8 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | The two-turn refusal on `:continue-session` only | 2 |
| `orchestrator/contracts/closed_program/check.py` | The same in the independent checker | 1 |
| `orchestrator/dashboard/commands.py` | `_APPENDS`: "type `/fork` first to leave it as it was" instead of "agy cannot fork" | 1 |

Deliberately not changed: `native_store.py` (no agy adapter: the step reads file names only), the
usage reader (its agy rule already sums each launch's own steps), the turn-queue adapter's `start`,
`offer` and `offer_close` (design D9, "What is reused and what is new"), phased delivery, the
spend cap, and every other call's rendering.

## Tasks

Tests first: A1 writes every test and sees each fail for the expected reason; A2 to A5 make them
pass. Stand-ins on `closed_path(...)` from `tests/agent_session_shims.py` (imported, not edited),
real `tmux` (it is on `closed_path`'s `/usr/bin`; it is a terminal, not a provider). No test reaches a
real CLI, and no test asserts prompt text.

### A1. Tests (6.5 h)

**The stand-in.** The `agy` stand-in of `tests/test_provider_fork_session.py` gains a TUI mode, used
when its argv has no `-p`. It reads `$HOME/.gemini/antigravity-cli/conversations/<S>.db`, a
JSON-lines file the test seeds: the conversation's workspace, two steps with usage. It draws the
screen of the probe's record (`07b`): the header `Antigravity CLI 1.5.20`, a line
`SOURCE-TRANSCRIPT-MARK` standing for the source's turns, the promotional box, and the empty input
prompt `>`. It reads its terminal in cbreak mode, a character at a time, so it can react to typed
text before Enter.
- After the characters `/fork` it draws the one-row completion menu,
  `> /fork  Create a branch of the current conversation …`.
- On Enter it writes `<F>.db` (a new UUID; the source's lines plus a parent line) and prints
  `⎿  Forked conversation.` and `To go back, use: /resume <S>`.
- On `/exit` and Enter it prints `Resume with -c (or command below):` and `agy --conversation=<F>`,
  then exits 0.

It logs every character it received, its start and end times and its environment to the kit. Modes,
read from the plan file at start:
- `no_promo`: no promotional box (ready all the same);
- `trust`: draws the trust dialog (`> Yes, I trust this folder`, `No, exit`) and waits;
- `version`: another version in the header;
- `menu_other`: after `/fork` its menu selects another row (`> /fork-notes  …`);
- `no_confirm`: on Enter after `/fork` prints nothing and exits 1;
- `no_confirm_wait`: the same, but waits;
- `exit_source`: its exit line names `S`;
- `exit_old`: its exit line names a conversation seeded before the run;
- `no_exit_line`: exits 0 without the lines;
- `bad_exit`: exits 1 after `/exit`;
- `slow_start`: waits for a release before drawing.

Its headless mode (`--conversation X -p ...`) exits 1 when `<X>.db` does not exist. Otherwise it
appends its turn to `<X>.db` and prints a stream naming `X`: an `init` line, steps with their own
usage, and a `result` whose usage is cumulative over the file, the seeded source's included. It
writes the result bundle to the prompt's `- path:` line resolved against the workspace recorded in
`<X>.db`, as P3 and P3b showed the real CLI do. An absolute path therefore lands where it says, and
a relative one lands in the source's workspace. An autouse fixture sets `HOME` to a temporary
directory for every test of the file, beside the existing `CLAUDE_CONFIG_DIR` and `CODEX_HOME`.

**The tests**, each named for the rule it pins:

1. *Preflight*, each with no `started` row, its exit code and its code; after the cause is fixed,
   `resume` completes:
   - an `agy_metered` fork whose `<S>.db` is absent: `provider_session_not_found`, naming the home and
     not the file;
   - a malformed id: `provider_session_id_invalid`;
   - a run whose `PATH` holds no `tmux` (the stand-in's directory and Python's only):
     `provider_session_fork_unsupported`;
   - `gemini` with `:fork-session`: `provider_session_fork_unsupported` (unchanged);
   - `claude_unrestricted_workspace` and `codex_unrestricted_workspace` with `:fork-session` and
     `:delivery :two-turn`: `provider_session_fork_unsupported`, the message naming two-turn, and
     the stand-in is not called.
2. *Compile and checker.* `:fork-session` with `:delivery :two-turn` compiles to one `provider` node
   holding both. `:continue-session` with two-turn is refused at compile time and by the checker on
   a hand-edited closed program.
3. *One fork* (`agy_metered`, one call):
   - the TUI received exactly the characters `/fork`, Enter, `/exit`, Enter;
   - the one headless launch's argv names `--conversation F`, `F` is not `S`, and no headless argv
     names `S`;
   - `<S>.db` is byte-identical;
   - `session_source.json` has exactly `cli`, `session_id`, `home`, `size`, `sha256` and `fork_id`,
     and no path;
   - the result is committed;
   - `usage.json` rows equal the launch's own steps, `complete`, the seeded source's usage excluded;
   - afterwards no process carries the attempt's result locator, and the reservation's socket is
     gone.
   The same holds in `no_promo` mode.
4. *Environment.* The TUI's recorded environment holds the result locator and none of `AGY_ENV_UNSET`,
   which the test sets in the parent environment.
5. *No screen in records.* No file under the run root contains `SOURCE-TRANSCRIPT-MARK`.
6. *Two-turn fork.* Every launch names `--conversation F`: the task, the contract, and a correction
   after an invalid first result. No launch lacks `--conversation`. `usage.json` merges by `sum`.
7. *Parallel map of two.* `F1` differs from `F2`, both new, both committed. The two TUI sessions'
   recorded times do not overlap. `<S>.db` is unchanged.
8. *Never the source.* Each case fails as `provider_preparation_failed` with
   `exit_info.error.reason`. There is no headless launch, `<S>.db` is unchanged and the cleanup ran.
   - `trust` and `version` (`unexpected_screen`): the TUI received nothing; the `trust` message
     names opening `agy` in the directory.
   - `menu_other` (`unexpected_screen`): it received `/fork` and no Enter.
   - `no_confirm` (`fork_not_confirmed`): it received `/fork` and one Enter.
   - `exit_source` (`fork_is_source`), `exit_old` (`fork_not_new`), `no_exit_line` (`no_fork_id`)
     and `bad_exit` (`exit_not_seen`).
9. *Bounds*, in process, calling `agy_fork`'s step function directly with one-second bounds in real
   tmux. `slow_start` never released: `unexpected_screen` after the bound. `no_confirm_wait`:
   `fork_not_confirmed` after the bound. Cleanup proved both times.
10. *Signals.*
    - SIGINT during `slow_start`: exit 130, no process with the locator, the socket gone. `resume`
      forks anew and commits.
    - SIGKILL of the run during `slow_start`: `resume` refused `resume_attempt_process_alive`,
      naming pids. After `kill_processes_under`, `resume` forks anew and commits.
11. *Retry.* The first headless launch exits 1, then `resume`. Attempt 2 forks again (`F2` differs
    from `F1`), attempt 1's `session_source.json` names `F1`, and no launch of attempt 2 names `F1`.
12. *Committed fork reused.* Delete `<S>.db` after the commit: `resume` launches nothing and reports
    no changed input.
13. *Result path (C6).*
    - An agy fork launched from a directory other than the source's recorded workspace commits its
      result.
    - An agy append launched from such a directory still fails `provider_result_missing` (D3
      unchanged).
    - The `delivery` input part of the agy fork's step is the digest of `file/2-absolute`; that of
      a Claude fork, an agy append and a plain agy call is `file/2`.
14. *Existing tests changed by the design:*
    - item 4 of `tests/test_provider_fork_session.py` drops `agy` from the cases that cannot fork;
    - the `fork-session` case of `tests/test_provider_two_turn.py`'s compile refusals becomes a
      compile success, with test 1's preflight refusal.

Run `pytest --collect-only tests/test_provider_fork_session.py tests/test_provider_two_turn.py`.

### A2. Frontend and checker (0.5 h, parallel with A3 and A4)

`typecheck_effects.py` and `closed_program/check.py`. Passes A1 item 2. `scripts/invariants/inv.sh`
on the base and on the tip: no compile outcome or digest of the corpus moves.

### A3. The step and the tmux backend (4 h, parallel with A2 and A4)

`agy_fork.py` and `interactive_terminal.py`. Passes A1 items 8 and 9 and the step's part of 3 to 5.
If the interactive-calls plan's start without a turn queue has landed by then, the step uses it in
place of the backend's start calls.

### A4. Registry and preflight (1.5 h, parallel with A2 and A3)

`registry.py`, `executor.py` (preflight and `fork_agy`), and the preflight half of `runtime.py`.
Passes A1 item 1.

### A5. Launch and the result path (3 h, after A2 to A4)

`workflow/evaluated/providers.py`, `effect_inputs.py`, the rendering choice in `runtime.py`,
`dashboard/commands.py`. Passes A1 items 3 to 7 and 10 to 13. Also the live check's probe program,
`experiments/provider_session_probe/fork_parallel.orc`. It is compiled with `agy` bound, run with
stand-ins to show that its two items launch in the two directories, and not run live.

### A6. Documents (2.5 h, after A5)

In the same change as the code, the list of the design's
[Spec Impact](../design/provider_call_fork_session.md#spec-impact) for D9: Providers (the fork
step, its screen conditions, the absolute result path and the author rule, the launches-with-history
table, the quick reference, the two-turn sentence), State (`file/2-absolute`), CLI
(`provider_preparation_failed`), the two-turn design and frontend specification §22.4, the
capability matrix row (stand-ins only until L1), the drafting guide, the dashboard chat design's
A4, versioning; the design's status line and its README and index rows. Run
`python scripts/check_doc_links.py` on every changed `.md`.

### A7. Verification and review (2 h)

The new and changed tests; then `tests/test_provider_agy.py`, `tests/test_provider_two_turn.py`,
`tests/test_provider_open_input.py`, the prompt-rendering and replay tests (`effect_inputs.py`
changed), the phased and interactive-terminal tests (`interactive_terminal.py` changed), the
run-visibility process tests, and the spend-cap tests. Then
`pytest -q -n 16 --dist=worksteal --sample 10`, and the whole suite before merging to `main`. One
independent review of the diff. End to end: A1 items 3, 6, 7, 10, 11 and 13 run the public
`orchestrator run` and `resume` with stand-ins in real tmux; L1 runs the same against the real CLI.

Total: about 20 hours (A1 6.5, A2 0.5, A3 4, A4 1.5, A5 3, A6 2.5, A7 2), plus L1 (about 1 hour of
the coordinator's time).

## Order And Collisions

A1, then A2, A3 and A4 in parallel (disjoint files), then A5, A6 and A7. L1 runs from the branch after
A7 and its review, and the branch merges after L1 passes. If the coordinator merges before L1, the
capability matrix says "stand-ins only".

- The [interactive provider calls plan](2026-11-30-interactive-provider-calls-plan.md), not built,
  changes `interactive_terminal.py` (a start without a turn queue, `hang_up`) and the executor's
  interactive environment. Different functions; whichever lands second rebases.
- The [agent session fork plan](2026-11-30-agent-session-fork-plan.md), not built, works on the
  Claude and Codex forks of agents. It does not change the provider-call fork table; if it moves
  `session_preflight`, A4 follows it.

## Gated Live Check

### L1

**Approval.** Approved by the coordinator under the budget delegation and the owner's "you decide"
(2026-11-30, ruling C2). It runs only after the build passes review, and a ledger row stating the
caps and the runtime commit is written before its first launch.

**Credentials.** The owner's Google subscription login, no API key. The run's own launches drop the
key variables by the template's `env_unset`. The hand launches run under
`env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u GOOGLE_GENAI_USE_VERTEXAI -u GOOGLE_GENAI_USE_ENTERPRISE -u GOOGLE_APPLICATION_CREDENTIALS -u GOOGLE_CLOUD_PROJECT -u GOOGLE_CLOUD_LOCATION`.

**Rules.**
- Model `gemini-4-hydrogen`, effort `low`.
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
| 1 | By hand in a private tmux server in `B`, pane 160 by 45: `agy --model gemini-4-hydrogen --effort low --conversation S`. Answer `B`'s trust dialog by hand, which trusts `B` for launch 3. Then the keys as the step types them: `/fork`, Enter once the menu row shows, then `/exit` and Enter. Save the screens under `.tmp/` | The TUI opens `S` from a directory other than its workspace. The ready screen, the completion row, the confirmation naming `S` and the exit lines match design D9's conditions. If they differ, stop: the conditions and the stand-in change, and the check needs a new approval. Leaves one scratch fork | 0 |
| 2 | By hand in a second tmux server in `A`: `agy --model gemini-4-hydrogen --effort low --conversation S`, left idle at its prompt. It stands in for a live session; a session mid-turn is not covered | It reaches its prompt | 0 |
| 3 | `python -m orchestrator run fork_parallel.orc` in `A`, with the source id and the two directories as inputs: two fork steps, then at most three headless launches per item. Afterwards launch 2 is ended by `/exit` | See below | at most 6 (4 without a correction) |

Launch 3 must show:
- both items commit the seed's code word: item 2, launched in `B`, through the absolute result path;
- each step's `delivery` part names `file/2-absolute`;
- `F1` differs from `F2`, and both are new `.db` names;
- each `session_source.json` names `S` and its fork;
- each `usage.json` is `complete`, with rows equal to its launches' step sums;
- the two fork steps did not overlap, by the times of their reservations' `client.json` and
  `provider.exit-status`;
- no tmux server of the run is left (`/tmp/orc-peer-*`), and no `agy` process but launch 2's;
- the `.db` digest of `S`, taken after launch 2 started and after launch 3, is recorded. A change is
  reported as a finding and fails nothing: design D9 makes the digest evidence, not a gate.

Caps: at most 10 `agy` launches (launches 1 and 2, two fork steps, at most six headless launches), at
most 6 model turns, at most 150,000 tokens. The run cannot be stopped between its launches. If a
correction launch would take the total past the cap, that is reported, not prevented. Expected:
about 4 model turns of 20,000 to 25,000 tokens each.

## Risks

- A future `agy` release that took `/fork` as text would append it to the source. Only the version
  pin of step 3 guards against it, and it is why that pin is not a warning.
- The owner's source is large: the TUI's start and the fork may exceed the bounds. The step then
  refuses at no model cost, and the constants are raised after a measured fork.
- A source mid-turn in another session is not verified; L1's other TUI is idle.
- A crash inside the step leaves an unnamed fork and, after a SIGKILL, a tmux server that `resume`
  refuses beside.
- A run moved or copied whole changes the input of its committed agy fork steps (`file/2-absolute`).
- Hidden input: an uncommitted step forks the source as it is then (design D4).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan written with the design's D9 by a design subagent on `claude-opus-5-5`, from the coordinator's brief and the evidence of probe P3b (`.tmp/agy-fork-probe-2026-11-30/`, untracked). Code read at `54a1251e`. The scratch conversations `S` (`6072ceee-…`) and `F` (`33608698-…`) were opened read-only (`mode=ro&immutable=1`) to read their schema; no other file under `~/.gemini` was read, and nothing was written there. No `agy`, `claude` or `codex` launch, no spend. Correction to the brief's fact 6: the fork turn's `result.usage` (24,988 tokens) is cumulative over the conversation, the seed's 11,156 included, not the launch's own (its steps sum to 13,832). The existing reader takes the steps, so its rule holds. |
| 2026-11-30 | **Coordinator's rulings C1 to C6** (table above), written into the design and this plan by the same subagent (revision). C1: the two-turn refusal narrows to `:continue-session`, and a Claude or Codex two-turn fork is refused at preflight, naming two-turn. C2: **L1 approved** by the coordinator under the budget delegation and the owner's "you decide": at most 10 `agy` launches, 6 model turns, 150,000 tokens (input, cache read and output), `gemini-4-hydrogen` effort `low`, a scratch seed, an idle TUI on the source. It runs only after the build passes review, with a ledger row stating the caps and the runtime commit before its first launch; no smaller variant. C3: typed keys, the completion row, the exit lines and exit 0, from the coordinator's record `07b-tui-keys-and-exit.txt`; the screen conditions follow it. C4: refuse the trust dialog, the message naming the remedy. C5: file names only. C6: the absolute result path for agy fork calls, found feasible per call by a recorded rendering name (`file/2-absolute`), with the cost that such a step's digest holds the workspace's location; L1's item 2 runs from `B` to verify it. A source mid-turn stays not verified. Spend to date: 0 |
