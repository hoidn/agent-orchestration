# Run Visibility For The Operator: Implementation Plan

**Status: Plan, proposed 2026-11-29; revised the same day after an independent review
(accept after fixes: no blocker, six majors) and the coordinator's rulings on it, recorded
in the [ledger](#ledger).** The owner approved the direction on 2026-11-29 ("yes; write up
the design and plan"), in answer to a proposal that carried five recommendations; the
ledger records how each is read. It plans the contracts of the
[design](../design/run_operator_visibility.md). It is a plan, not a contract and not
copy-safe guidance. Behavior is owned by `specs/` and by
[evaluated execution](../design/workflow_lisp_evaluated_execution.md). Probed on `main` at
`d81f36da`. No task except the [live call](#gate-the-live-codex-call) makes a provider
call; every other run uses stand-ins on a closed `PATH`. In execution. On `main`:
Tranche 0 (`eefb5538`, `47260f38`, and D5 to D9), Tranche 1 (`f769e634`), Tranche 2
(`ee57d5c7`), Tranche 5 (`f66adbf8`), Tranche 7 (`08ec0774`) and the fixes of the
whole-suite gate (`43f09610`). Tranche 3 (usage by default) passed its review, its live
Codex call (2026-11-29) and its whole-suite gate, and reaches `main` with the documentation
pass. Tranche 4 (liveness) is on `main` after an independent review (2026-12-09); Tranche 6
is partly done. The ledger's rows of 2026-11-30 and 2026-12-09 have the detail.

**Goal:** an operator can tell, from the console, `report`, the dashboard and `monitor`,
whether a running call is alive, what it is doing, which step and model it is, what it has
used, and what to do after a failure or an interrupt.

**Approach:** fix the nine defects the probes found first; then four tranches that make
existing surfaces show data the runtime already has (live attempt files, described rows,
metering by default, a stall signal), one tranche of launch and message changes and one of
records. No new module and no new view. What this makes harder is listed in the
[design](../design/run_operator_visibility.md#what-this-makes-harder).

**Not in this plan:** a new dashboard page; summaries written by a model; a default call
deadline or `:timeout-sec` on `command-result`; a token cap; `--price-table` on `run`;
price rows for any model; usage of killed attempts and run-reference children; confined
run-reference leaves and phased providers; removal of the unused summary observers and
their flags.

**Roadmap position.** This line is not a phase of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md); the owner selected it
on 2026-11-29 (roadmap owner decision 20). It does not displace the experiment phases.

## Probes That Shaped The Plan

One real run and four read-only design probes on 2026-11-29. The probe scripts and a
stand-in kit are kept, untracked, under `.tmp/operator-visibility-probes-2026-11-29/`.
They are scratch: Tranche 0's first task turns the kit into a test fixture, after which
the directory may be deleted.

| Probe | What it showed | Kept files |
| --- | --- | --- |
| Real run of a four-referee parallel map (three provider CLIs) plus one synthesis call | The surfaces show `running` and a start time and nothing else; the final call failed on an expired login after writing its output, and `resume` would repeat it whole | none (the run is the owner's) |
| Live output and liveness | Late file writes are incidental; a monkeypatch made the files grow on the plain and metered paths with identical final bytes; plain timeout kills the leader only | `live/proto.py`, `live/dash_probe.py` |
| Readable rows | The replay already recovers template, model, effort, launch directory and source line for every row in 2 to 3 ms; a 172-line prototype rendered the labels, the in-flight list and the folded map | `view/proto.py`, `view/probe_reached.py` |
| Usage defaults | Launch-time resolution keeps the program digest and agent pins; flipping the templates does not; 76 test cases fail under the prototype, the ones read being pins of argv, terminal text and `unknown` usage | `usage/prototype_default_metering.diff`, `usage/prototype_served_model.diff`, `usage/new_fail.txt` |
| Operator journey | Six failure and interrupt scenarios through the public command line; the defects of Tranche 0 | `journey/mk.sh`, `journey/orc.sh`, `journey/fg.py`, `journey/shim.py`, `journey/page.py` |

The coordinator spot-checked three code claims, and the reviewer confirmed against the
code the claims listed in the ledger. Not re-run by anyone but the probes: the Ctrl-C exit
codes, the 13 to 21 s timings, the 76 failing tests and the complexity counts. Each task's
first test re-establishes the claim it rests on.

## Tranches

Each tranche is independently mergeable. Within a tranche, every task writes its failing
test first. Line counts are the probes' estimates.

### Tranche 0: Defects

Task K comes first: the stand-in kit (a parallel map over three provider externs, with
stand-in `claude`, `codex` and `agy` scripts that can succeed, fail, block and leave a
descendant) becomes a fixture under `tests/`, built on `closed_path(...)` of
`tests/agent_session_shims.py`. Every later end-to-end check uses it.

| Task | Defect | Change | Where |
| --- | --- | --- | --- |
| D1 | A provider child survives SIGKILL or SIGTERM of the run; `resume` starts a second attempt beside it and the survivor rewrites the output. Inferred in addition: a metered call, which runs in its own session, outlives Ctrl-C and a closed terminal | Design P1, then P2. P1: signal handling for SIGINT, SIGTERM and SIGHUP that ends every running call's process tree. P2: the `resume` refusal, built on the existing `run_process_alive` scan narrowed to the attempt's locator, after the [probe](#open-prerequisite-processes-that-drop-their-environment) | `orchestrator/providers/executor.py`, the evaluated runtime's run loop, `orchestrator/workflow/evaluated/attempt_processes.py`, the resume preflight, `specs/cli.md` |
| D2 | `:timeout-sec` on a plain template kills the leader only and then joins the pipe readers (2 s limit, 13 to 21 s return) | Start the plain call in its own process group and kill the group. Lands in the same change as D1's P1: a call in its own group that the run cannot signal would be worse than today | `orchestrator/providers/executor.py` (`_execute`, timeout branch) |
| D3 | Ctrl-C inside a parallel map exits 1 as `evaluated_publication_failed`; in a serial step it exits 130 under a traceback | Design P3: the parallel coordinator re-raises the interrupt; `main` returns 130 with one `resume` line. Same change as D1's P1 | `orchestrator/workflow/evaluated/parallel.py`, `orchestrator/cli/main.py`, `specs/cli.md` |
| D4 | With `--quiet` an argv-mode provider inherits the orchestrator's stdin and can hang | Design E5 and V1's quiet rule: the quiet path moves to the process-with-readers path | `orchestrator/providers/executor.py` |
| D5 | The dashboard prints `orchestrate report` and `orchestrate resume`; the installed script is `orchestrator` | Correct the name; three dashboard test files carry the wrong one | `orchestrator/dashboard/commands.py` |
| D6 | The `resume` hint works only from the workspace directory, and the refusal `resume_result_root_changed` does not name it | Design E1: print `cd <workspace> && ...`; name the workspace in the refusal | the terminal reporter, the recovery context |
| D7 | A missing or unknown input, or a missing record field, prints only `Workflow input binding failed` | Design E1: build the message from the context the error already carries, as the coercion case does | `orchestrator/workflow/signatures.py` |
| D8 | A fresh `run` with a missing `:workspace` directory prints `resume_preflight_failed` after `evaluated_execution_failed`, with a raw `[Errno 2]` | One code and a message naming the directory | where the map resolves item directories |
| D9 | Spec drift: `specs/observability.md` on `--stream-output`; `specs/cli.md` and the capability matrix on the cap of SDK `run()` and REPL `:run` (the usage probe ran both; the reviewer confirmed the SDK) | Correct the texts | docs only |

D1 is the serious one: it can change a finished run's output.

Order inside the tranche: K; then D1's P1 with D2 and D3 as one change; then D4; then D1's
P2. These all edit `orchestrator/providers/executor.py` or depend on its signal handling,
so they run in sequence. D5 to D9 touch other files and run in parallel with them.

#### Open prerequisite: processes that drop their environment

P2 finds a surviving process by its `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`. Before P2 is built,
a probe with stand-ins answers what the scan sees of a descendant that clears its
environment, and a reading of the three provider CLIs' process trees (from an existing
run's `ps` output, no new provider call) says whether their long-lived descendants keep
the variable. If they do not, D1 lands P1 alone and P2 returns to design.

### Tranche 1: See a running call (design V1, V2, V3)

About 110 lines. After Tranche 0's executor changes.

1. `launch_provider` creates `stdout.txt` and `stderr.txt` exclusively before dispatch and
   passes append handles and a console label on the invocation; one helper composes
   "append the chunk" into the existing chunk callbacks at the reader sites (the stream
   path, the observed path, the controlled path, and the quiet path D4 moved onto them);
   the `finally` appends what the result holds beyond the file, flushes and closes.
2. The console label: the map-item function, built on the existing `_PARALLEL_ITEM`
   pattern of `orchestrator/workflow/evaluated/attempts.py`; prefixed to whole lines at
   the console sites and in the decoded assistant text of metered calls. Tranche 2 reuses
   this function for its row label.
3. The readable stream (V3). First an inventory: per transport (Claude, Codex, `agy`,
   OMP), which events the reader renders as text or tool activity and which are silent.
   Then `activity.txt`: the text and tool-activity callbacks the transport readers already
   have are composed with "append to the attempt's file", for plain provider calls and
   agent turns alike, whether or not the console is quiet. The dashboard's link policy
   (`orchestrator/dashboard/attempt_files.py`) links `activity.txt` and withholds
   `stdout.txt` when it is a transport stream. The readers' tool-activity
   text gains the truncated one-line summary of the call (at most 120 characters, one
   line, sanitized as assistant text is). Agent turns gain a live stream in this tranche;
   plain provider calls gain theirs when Tranche 3 makes them metered.
4. Commands: `StepExecutor.execute_command` moves from `subprocess.run` to a process with
   two pump threads; live stderr is skipped when a redaction token is set.
5. `specs/state.md`, `specs/io.md`, `specs/cli.md` and `specs/observability.md` in the same
   change.

`_execute`, `_run_bound_controlled_invocation` and `execute_command` already exceed the
complexity limit of 12; new logic goes into helpers and does not add branches to them.

### Tranche 2: Readable rows (design R1 to R6)

About 160 production lines in nine files, 120 test lines. Independent of Tranches 0 and 1
except for the map-item function of Tranche 1, task 2; whichever lands first adds it.

1. `load_evaluated_view(..., describe=False)` and the `call` key; `_replay` returns the
   reached prefix; `_view` and `publish_evaluated_view` do not change.
2. `effect_label` and `duration_text` beside the view; `report` and the dashboard scanner
   pass `describe=True`.
3. `report` markdown: inputs as fenced JSON, the "In Flight" section, one table row per
   effect, the identity in the details.
4. Dashboard: label, produced files and elapsed time on a step; the cursor block lists the
   in-flight set; one `<details>` per map; the effect page prints the identity and a ready
   `invalidate` line.
5. Tests that break are presentation pins: the step-line and timeline patterns and the
   `Duration: N ms` assertion of `tests/test_workflow_evaluated_dashboard.py`, the
   `### identity` split of `tests/test_workflow_evaluated_lineage_readers.py`, and six
   cursor-summary assertions. They are rewritten to assert the row's facts, not its layout.

### Tranche 3: Usage by default (design M1 to M3)

About 30 code lines, about 80 documentation lines, edits in 13 test files. After Tranche 0
(a metered call must be reachable by the run's signals before every call becomes one) and
after Tranche 1's task 3, so that no raw stream is linked in the dashboard.

1. `ProviderRegistry.plain_call(name)`, redirecting built-ins only, and its three call
   sites; `<name>_plain` emitted by `metered_templates`.
2. `requested_model` in `usage.json`; served and requested ids in `summed_usage`; the
   `report` text.
3. Retarget the tests listed in `usage/new_fail.txt` (76 cases): plain-argv pins move to
   `_plain`; plain names now assert usage.
4. [Gate: the live Codex call](#gate-the-live-codex-call) before the default changes on
   `main`.
5. `specs/providers.md`, the capability matrix and the monitoring guide in the same change.

### Tranche 4: Liveness (design L1, L2)

About 25 lines. After Tranches 1, 2 and 3: it edits the view, `report` and the dashboard,
which Tranche 2 also changes.

1. One helper beside the view: the newest modification time among the non-empty output
   files of a running attempt; `report_snapshot` adds `last_output_at` to running steps.
2. `_classify_evaluated_run` takes `stale_after_seconds` and returns `STALLED` with the
   step; the notification key includes the attempt; the message says "quiet for N", not
   "hung".
3. `specs/cli.md` (evaluated readers), `specs/observability.md` and the monitoring guide
   in the same change.

### Tranche 5: Launch and messages (design E1 to E4)

Any time after Tranche 0.

1. Result-contract violations include the offending value or path
   (`orchestrator/contracts/output_contract.py`).
2. `compile` and `run --dry-run` check that prompt asset files exist and provider template
   names resolve.
3. One end-of-run line on stderr.
4. `inputs.json` as the default input file when no input flag is given
   (`orchestrator/cli/defaults.py`).
5. The drafting guide's lifecycle recipe shows the short launch.

### Tranche 6: Records

Housekeeping the design does not require; it keeps the document set honest.

1. Close the parked observability documents: the
   [dashboard proposal](../backlog/active/2026-04-13-workflow-dashboard-observability.md)
   (its task-based usability checks are the design's acceptance test), the
   [step-visit summaries draft](../design/observability_step_visit_summaries.md) (retire),
   and the
   [watchdog status model](../backlog/active/2026-05-30-watchdog-recovery-status-model.md)
   (its need is now L1, L2 and P2).
2. Capability matrix rows for each landed contract.
3. The monitoring guide separates the rules of the current runtime from those of retired
   runs.

### Tranche 7: Dashboard presentation (design D1 to D5)

Added 2026-11-29 on the owner's word. After Tranches 1 and 2 (it shows the readable stream and the described rows).

1. One shared page shell and stylesheet, served inline, with a system font stack.
2. The run list as one row per run, with status filters.
3. The run page: summary bar, step cards, the selected-step panel with its four tabs.
4. Self-refresh for a running run by a 5-second page reload; the copy button as the only script, under the existing content-security policy.
5. `specs/cli.md` in the same change. Presentation pins in dashboard tests are rewritten to facts.

"Last output N s ago" on a running row arrives with Tranche 4.

## Order And Dependencies

```text
T0: K → (D1/P1 + D2 + D3) → D4 → D1/P2        D5..D9 in parallel
T1: after T0's executor changes
T2: in parallel with T0 and T1 (shares only the map-item function)
T3: after T0 and T1
T4: after T1, T2 and T3
T5: any time after T0
T7: after T1 and T2
T6: last
```

## Verification

Per task: the narrowest selector first, then
`pytest -q -n 16 --dist=worksteal --sample 10`. Tests added or renamed:
`pytest --collect-only` on their modules. Per tranche, because every tranche changes the
runtime or its readers: one end-to-end run of the Task K fixture through the public
command line (`compile`, `run`, kill, `resume`, `report`, one dashboard page). Before a
merge to `main`: the whole suite. No test asserts literal prompt text, and no test reaches
a real provider CLI.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each tranche:
Opus 5.5 high, by an agent that did not write it. A tranche that turns out to need a new
architectural decision returns to design. Each implementer works in its own worktree on a
branch, commits with pathspecs, uses no `git stash` and creates any pytest basetemp with
`mkdir -m 700`. The coordinator inspects each diff and its verification output before
merging.

## Gate: The Live Codex Call

Tranche 3 changes what every plain provider call launches. The metered Claude template ran
live on 2026-11-12 (Phase 2 plan ledger) and `agy_metered` on 2026-11-24
([agy plan ledger](2026-11-24-google-antigravity-provider-backend-plan.md)). The metered
Codex template has not. Before the default changes on `main`:

- **What:** one short provider call through `codex_unrestricted_workspace` resolved by the
  new default, in a scratch workspace, through the public command line.
- **Model and effort:** `gpt-6-luna`, effort `low`, through the Codex CLI's ChatGPT login
  (`codex login status` must report a ChatGPT login). No API key.
- **Caps:** one call, plus at most one more if the first fails for an infrastructure
  reason; USD 0.50 of priced tokens in all.
- **At a usage limit:** a call the vendor refuses for a usage limit is not counted; the
  gate waits for the reset and tries once more. An attempt cut off mid-call counts.
- **Approval:** the coordinating session, under the budget delegation of 2026-11-12, within
  the owner's "yes" of 2026-11-29 to a smoke of up to three calls.
- **What it reports:** measure-free figures only: whether usage was recorded, which model
  id the stream names, what the console, `stdout.txt` and `activity.txt` hold, and whether
  Codex's failure text still reaches stderr. No quality claim.

The approval, the commit and the call made are written to the ledger before the call.

## User-Input Conditions

- **Owner decision 2 of the design:** whether `<name>_plain` should exist. The plan
  proceeds on "yes" unless told otherwise.
- Price rows for any model: none is added without a vendor's public price page and its
  read date.
- The design's open questions, if a tranche cannot proceed on the assumption the design
  states.

## Terminal Blocker Conditions

- The P2 probe shows that a surviving provider descendant cannot be found by the
  environment scan: P2 returns to design; Tranche 0 lands without it and says so.
- The live Codex call shows that the metered Codex path loses failure text or does not
  record usage: Tranche 3 stops before the default changes and the finding returns to
  design.
- A tranche cannot keep a named invariant (a view byte-identical to `state.json`; the
  program digest of a recorded run; exclusive attempt files): it stops and returns to
  design. No test is disabled to pass it.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Four read-only design probes (Fable, stand-ins only, no provider call) after a real run exposed the gaps. Their reports are summarized in the design; scripts kept under `.tmp/operator-visibility-probes-2026-11-29/`. |
| 2026-11-29 | Owner: "yes; write up the design and plan", in answer to the combined proposal. The proposal carried five recommendations, which the coordinator reads as accepted with it: (1) attempt output files grow while a call runs; (2) metering becomes the default, after a live smoke of up to three calls; (3) `resume` refuses while a prior attempt's process is alive, and does not stop it; (4) Ctrl-C exits 130 with no traceback; (5) an unpriced model shows tokens with unknown cost, and no price is invented. The owner was not asked about each separately. |
| 2026-11-29 | Design and plan written by the coordinating session. No code changed. No provider spend under this plan. |
| 2026-11-29 | Independent review (Opus 5.5 high, read-only): accept after fixes; no blocker, six majors, and minors. It confirmed against the code: the late writes in `launch_provider`; the leader-only kill on timeout; the quiet path's stdin; `current_step` as the latest offset; the replay discarding what it learns; a start row published without replay; no `STALLED` for evaluated runs; `metered_templates` and the two other resolution sites; the agent pin holding the plain command; the dashboard's `orchestrate` name; the bare input-binding message; the three manifest defaults; the attempt-file link policy; Claude and `agy` naming the served model; the D9 drift. It did not check the Ctrl-C exit codes, the timeout timings, the 76 failing tests, the complexity counts or the REPL cap. |
| 2026-11-29 | Coordinator's rulings on the review. Major 1 (a call in its own group must be reachable by the run's signals): accepted; P1 names SIGINT, SIGTERM and SIGHUP, D2 and D3 land with D1's P1, Tranche 3 waits for Tranche 0. Major 2 (P2 should use the existing environment scan): accepted; the new record file is dropped and the open prerequisite is now the cleared-environment case. Major 3 (the smoke): accepted; `agy_metered` ran live on 2026-11-24, so the smoke is one Codex call with stated model, effort, cap and limit handling, and the Gemini question is gone. Major 4 (the quiet path): accepted; V1 covers it through D4. Major 5 (spec impact gaps): accepted; rows added for `specs/io.md`, the evaluated readers, E1, E2 and E5. Major 6 (the 2026-11-11 ruling on raw streams): accepted; V3 added as the recommended answer and made an owner decision that gates metering by default. Minors: counts corrected (nine defects, seven tranches); order corrected for shared files; the kit becomes a test fixture (Task K); `--price-table` on `run` marked future; the three imprecise "true today" lines corrected; `plain_call` redirects built-ins only; false stalls stated; the default input file applies only when no input flag is given; the refusal prints the stop command; removal of the summary observers dropped from the plan; a terminal-blocker section added. Not changed: the status wording "Plan, proposed", which is this repository's practice for plans. |
| 2026-11-29 | Owner, on what a person sees of a running call: "id prefer user to be able to see streams of all agents / providers in a readable form". Design V3 rewritten to it: every provider and agent call, on every CLI, has a readable live stream on the console, in `activity.txt` beside the attempt and in the dashboard; agent turns included; the raw stream stays unlinked. This settles the design's first owner decision as first posed. Left open and asked of the owner: whether a tool notice also carries a truncated one-line summary of the call (the coordinator recommends it); the design keeps today's name-and-status notice until answered. OMP calls, phased providers and confined children are not covered yet. |
| 2026-11-29 | Owner: "tool summary ok". A tool notice in the readable stream carries a one-line summary of the call, truncated to 120 characters; results and full command bodies stay out. This supersedes, for the readable stream, the argument omission of the 2026-11-11 ruling and of the display contract in `specs/observability.md`, which Tranche 1 amends. The design's first owner decision is closed. The limit of 120 characters is the coordinator's choice. |
| 2026-11-29 | Owner, on seeing the dashboard: "the ui is absolute ass. are we doing anything abou that?" The plan as written added no view and did not touch presentation. The coordinator published a mock-up of the run list and the run page as a private design artifact; the owner answered "looks fine". Tranche 7 and design section "Dashboard Presentation" (D1 to D5) added; the mock-up's two source files are kept with the task files. The non-goal "no new dashboard page" is narrowed to "no new route beyond the two restyled pages". |
| 2026-11-29 | Gate "the live Codex call" run by the coordinating session before Tranche 3's default reaches `main` (approved in this plan under the budget delegation of 2026-11-12; `codex-cli 0.172.0`, ChatGPT login, no API key). Two calls through `codex_unrestricted_workspace` resolved by the new default, `gpt-6-luna` at effort `low`. Call 1 completed in 8 s: `usage.json` complete from `turn.completed.usage` (input 7,692, cache read 30,464, output 214), priced USD 0.0012; no stream event names a served model, so the model shown is the requested one; on success `stderr.txt` holds only "Reading prompt from stdin...". Call 2, the second call of the gate's allowance, used an unknown model id on purpose and was refused before any model request (no usage event): the error text arrives only in the JSON stream, as `error.message` and `turn.failed.error.message`, and reaches the console and `activity.txt` as one `Provider error:` line. Spend USD 0.0012 of the USD 0.50 cap. Measure-free figures only; no quality claim. Evidence kept under `.tmp/codex-gate-2026-11-29/`. |
| 2026-11-30 | What is on `main` (fast-forwarded to `86ddef5e` on 2026-11-29): Tranche 0 (T0-A `eefb5538`: Task K, P1 with D2 and D3, D4; T0-B `47260f38`: P2 for `resume` and `invalidate`; D5 to D9 at `2e602c40`, `d6bc908a`, `598d3676`, `d783418a`, `fbb74616`), Tranche 1 (`f769e634`, V1 to V3 and live command files), Tranche 2 (`ee57d5c7`, R1 to R6), Tranche 5 (`f66adbf8`, E1 to E5), Tranche 7 (`08ec0774`, D1 to D5) and the fixes of the whole-suite gate (`43f09610`). P2's open prerequisite closed as a stated limit: a stand-in descendant with a cleared environment is invisible to the scan, and `specs/cli.md` says so; the real CLIs' descendants were not re-checked. Not on `main`: Tranche 3 (branch `opvis/t3`, reviewed; its live Codex gate is recorded on that branch), Tranche 4 (not started), the dashboard Chat tab (its own design, branch `opvis/chat`). Tranche 6: a consistency pass (branch `docs/cqp-run-visibility`) brought the guides, indices, matrix and this design's status to what is on `main`; its items 1 (closing the parked observability documents) and the deferred records named in the task log (the evaluated-execution design's diagnostics table lacks `parallel_workspace_missing`; the edit-and-continue design's example lacks the `cd <workspace> &&` prefix; the transcripts of the tutorial and the lifecycle guide lack the closing `ended` line) are left. |
| 2026-11-30 | Tranche 3 (design M1 to M3) complete on branch `opvis/t3`: `e7ecfdb3` (a built-in `claude*`/`codex*`/`agy` name launches its `<name>_metered` twin through `ProviderRegistry.plain_call`; `<name>_plain` is the unmetered call; `usage.json` records `requested_model`; `report` prints a `model` line), `cca0a68f` (specs and guides), the test retargeting (`dfd56981`, `b55fb07a`, `f14dc337`, `af659cc9`), `bf1b17dd` and `edce261d` (a failure carried only in the transport stream shows one `Provider error:` line on the console and in `activity.txt`), `cdbde738` (the spend cap refuses `<name>_plain`, `gemini`, OMP and workflow-registered templates with one fix hint), `62289be6` and `d5d31721` (two-turn delivery: one merged usage on a built-in name and on `<name>_plain`; its capability check before the spend cap), `f9f70836` and `eda5c79a` (a test-fixture race). Review clean after two fix rounds and a merge review; the live Codex call above passed; whole-suite gate 4 on `9ce53e57` passed (72 failures, all baseline or tmux-launch-sensitive modules that pass when rerun directly, and one load flake outside the branch's code). Merged with the documentation pass (`57f7d691`), which then described usage by default as built; both reach `main` together. Left: Tranche 4 (L1, L2), Tranche 6 item 1, and the minors deferred in the task log (the console's failure block quotes the stderr tail rather than the `Provider error:` line; a Codex `item.completed` of type `error` is not shown). |
| 2026-12-09 | Tranche 4 (design L1, L2) built on branch `opvis/t4`, cut from `main` at `4b3d304a`: `054829e8` (code and tests) and the documentation commit. L1: `last_output` beside the view (`orchestrator/workflow/evaluated/views.py`) gives a running row's `last_output_at`, the newest modification time of its attempt's non-empty regular `stdout.txt`, `stderr.txt` and `result.json` (metadata only), or null; `report_snapshot` adds it to running steps, `report`'s `## In Flight` and the dashboard's step card show `last output <duration> ago` or `no output yet`. L2: `_classify_evaluated_run` takes `stale_after_seconds` and returns `STALLED` for a running view whose running attempt has output older than the threshold, naming the step and attempt quiet longest, with the reason `quiet for <duration>`; `MonitorEvent` gains `step` and `attempt`, and the notification ledger keys `STALLED` by them (existing entries keep their meaning); the email's step line names the stalled step. Tests: `tests/test_workflow_evaluated_liveness.py` (nine, real runs through the public command line with a `codex` stand-in on a closed `PATH`, times set with `os.utime`, the monitor's clock injected); one pin of the dashboard's second line in `tests/test_dashboard_pages.py` loosened to its first part. Narrow modules passed; sampled run (seed 712824): 2,807 passed, 104 skipped. Documents: `specs/cli.md` (evaluated readers, the amended rule on what `report` reads under `effects/`), `specs/observability.md` (monitor classification and deduplication, report markdown), the monitoring guide, the capability matrix row, the design's status and the index rows. Known limit: one scan reports one stall per run (the attempt quiet longest), so while it stays quiet a second stalled attempt of the same run is not reported. No provider call. |
| 2026-12-09 | Tranche 4 after its independent review (verdict: ready after fixes; no defect against L1 or L2; six of eight mutations caught) and merged to `main`. The fixes, on `opvis/t4`: `ac229fd1` (a test for a symlink in place of an output file and one for the email naming the stalled step, the two mutations that had survived; the two-attempts test releases its stand-in on a failure; `report` shows no last-output time for an interrupted run, as the dashboard; the dashboard pin restored to `attempt 1 · last output`) and `cf5d2417` (documents: one scan reports one stall per run, the attempt quiet longest, and a later one once the earlier attempt ends or writes output; a run is checked only while it is running, not suspended or settling; an interactive task turn writes no output file, reads `no output yet` and is never reported stalled; the guide's `report` transcript captured again from a stand-in run). Narrow modules: 224 passed. Sampled runs, seed 969945, under a load average of about 60 to 77: 2,806 passed with 1 failure, then 2,804 with 3 others; the four are timing tests outside the change and each passes alone on the branch and on `main` at `4b3d304a`. Known and not fixed: for about a third of a second after `resume` takes the run lock (longer with compile and preflight time), the view shows the dead attempt as running, so a scan in that window can report a stall of an attempt that is gone; the guard would be the process scan of P2 and was not built, because the window cannot be hit reliably in a test. No provider call was made. |
