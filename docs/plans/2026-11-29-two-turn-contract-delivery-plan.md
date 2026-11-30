# Two-Turn Contract Delivery: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_two_turn_contract_delivery.md): `:delivery :two-turn` on
`provider-result` sends the task in a fresh non-interactive launch and the output contract in a
second launch that resumes the same session, with one correction launch when the result does not
validate. It owns the order of work, the tests, the documents that change, the probe tranche and
the ledger. The design owns the behavior, and
[Providers](../../specs/providers.md#two-turn-contract-delivery) states it as built.
Status: executed. Written 2026-11-29 and revised the same day as the plan of record; reviewed once
("accept after fixes", applied); T1 to T5 implemented with stand-in CLIs, reviewed, probed against
the three CLIs on 2026-11-30 (T-C, T-X, T-G, T-X2; calls and priced spend in the [ledger](#ledger))
and merged to `main` (`dad222ff`). Not copy-safe guidance.

## Owner Questions

Each has the default the work proceeds on unless the owner answers otherwise.

| # | Question | Default |
| --- | --- | --- |
| Q1 | Where the author says it: on each call, once per role, or once for a whole workflow? | On the call (`:delivery :two-turn`), and once per role through the author's own role procedure. No workflow-wide default and no change to `std/ask` in this slice; both can be added later without moving an identity (design D1) |
| Q2 | What the task turn is told about the protocol | Nothing. The task launch carries the author's prompt and no frame; the contract launch carries the contract text and nothing else (design D3) |
| Q3 | After a crash between the launches: run the whole call again (the task is paid again, over files it already edited), or re-send only the contract to the run's session? | Run it again, as every provider call does today. Re-sending is a later slice (design D5) |
| Q4 | Give `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace` session support? It also lets agent turns use them | Yes; without it the Codex reviewer of `discuss/main.orc` cannot use two turns |
| Q5 | How many correction turns | One, fixed. A per-call number can be admitted later (design, rejected alternatives) |
| Q6 | The agy probe uses the Google login | Needs the owner's word; the agy probe does not run without it |

## Approach

A two-turn call is an ordinary `provider` effect whose closed policy carries
`delivery: "two-turn"`. Its attempt runs a short loop in `workflow/evaluated/providers.py`: the
template's `fresh_command` with the task slice of the prompt cut, then its `resume_command` with
the contract slice, the existing `provider_result` validation, and one more resume with the
validator's message when that fails. Identity, the memo commit, at-least-once recovery, the attempt
directory and the usage readers are the ordinary provider path. A template qualifies through its
existing `session_support`; otherwise the call is refused before `started`. No new module, no new
attempt file, nothing imported from phased delivery. What it makes harder later is in the design's
[section of that name](../design/provider_two_turn_contract_delivery.md#what-this-makes-harder-later):
chiefly that an attempt now holds several processes, and that re-sending the contract after a crash
will need a record this slice does not write.

## What An Author Writes

The owner's `discuss/main.orc`, with the keyword added to the calls that should get their contract
in a second turn. Nothing else changes, in the file or in `providers.json`:

```lisp
(first (provider-result providers.carbon :model "gemini-4-carbon" :effort "high" :timeout-sec 2400
         :delivery :two-turn
         :prompt (draft :paper paper :reading reading :out out)))
...
(fable (provider-result providers.fable :model "claude-fable-5-2" :effort "high" :timeout-sec 2400
         :delivery :two-turn
         :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                           :out out :round s.round :name "fable")))
(astra (provider-result providers.astra :model "gpt-6.2-astra" :effort "high" :timeout-sec 2400
         :delivery :two-turn
         :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                           :out out :round s.round :name "astra")))
```

Each call runs two processes (three if the first result fails validation) in one session, under one
2400-second deadline. A template without session support refuses the call before it starts, naming
the template. To write the keyword once per role instead, see the role procedure in design D1.

A run interrupted between the two launches runs the whole call again on `resume`: the task is paid
again and works over files its first attempt may already have edited, as an interrupted composed
call does.

## Footprint

About 170 production lines in 11 existing files, one new test file of about 420 lines with about
40 in the shared stand-in, the probe program (committed with this plan), about 135 documentation
lines. No file under
`workflow/provider_phased_delivery/` changes.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | `:two-turn` in the two checks of the `:delivery` value | 4 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | the value admitted; `provider_result_session_two_turn_unsupported` beside the fork branch's phased refusal | 10 |
| `orchestrator/workflow_lisp/typecheck_agents.py` | `delivery :two-turn` in the agent-turn unsupported list | 1 |
| `orchestrator/contracts/closed_program/check.py` | a `provider` node's delivery is `composed` or `two-turn`; `two-turn` refused beside a session operand | 6 |
| `orchestrator/providers/registry.py` | `session_support` for the two unrestricted Codex templates, from one helper (design D2) | 24 |
| `orchestrator/workflow/evaluated/providers.py` | the cut kept for a two-turn node; the single launch of `launch_provider` factored so an attempt's streams open and close once; `launch_two_turn` (the loop, the remaining timeout, the correction text); `two_turn_capable(template)`; the reply transport of a two-turn node | 85 |
| `orchestrator/workflow/evaluated/prompts.py` | with a launch workspace, a two-turn node's result-locator sentence is rendered at the end of the contract suffix; a composed call's bytes are unchanged (design D3) | 8 |
| `orchestrator/providers/usage.py` | `merged_usage(usages, rule)` with the per-codec rule table, `sum` everywhere until the probe says otherwise | 14 |
| `orchestrator/workflow/evaluated/effect_execution.py` | dispatch a two-turn node to `launch_two_turn` | 3 |
| `orchestrator/workflow/evaluated/runtime.py` | `provider_two_turn_unsupported` before `started`, beside the fork branch's session preflight | 8 |
| `orchestrator/workflow/evaluated/spend_cap.py` | a two-turn node is judged by its session transport | 3 |

`closed/effects.py` needs no change: the delivery literal already enters the policy and the class
stays `provider`.

## Tasks

Hours are working estimates for one implementer. T2 and T3 can run in parallel; T4 needs both.

### T1. Tests (4 h)

New `tests/test_provider_two_turn.py`, failing until T2 to T4 land. Stand-ins: lift the fork
branch's one-file `claude`/`codex`/`agy` stand-in into `tests/agent_session_shims.py` and give it a
per-launch plan (write a valid result, an invalid one, none; exit nonzero; sleep; name another
session; report given usage); every subprocess gets `closed_path(...)`. No test asserts prompt
wording: bytes are checked as equalities between the cut and what the stand-in received.

1. Compile: `:delivery :two-turn` builds a `provider` node with the delivery literal; every
   existing program's closed bytes and digests are unchanged (`scripts/invariants/inv.sh`).
2. Admitted forms, each compiling to its own step: a name as `:timeout-sec`; no timeout; a prompt
   extern with `:inputs`; a role procedure over a `Prompt[T]` parameter bound with `bind-proc`;
   a parallel map.
3. Compile refusals, each with its code: on an agent turn; with `:fork-session`; with
   `:continue-session`; with `:materialization-attempts`; an unknown delivery value.
4. The independent checker refuses a hand-edited node: `two-turn` on `provider_phased`, and beside
   `fork_session` or `continue_session`.
5. A template without the capability (`claude`, `gemini`, an OMP template, a workflow template
   without `resume_command`) is refused `provider_two_turn_unsupported` before `started`: no memo
   row, no launch, no one-turn fallback.
6. Per CLI (`claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`), without a
   launch workspace: two launches, the fresh command then the resume command with the id the first
   printed; the stand-in received exactly `T1`, then exactly `T2`; their concatenation equals
   `prompt.txt` and equals the `prompt.txt` of the composed twin; the result is committed;
   `usage.json` holds both launches' rows.
7. Correction: an invalid then a valid result commits after three launches, the third ending with
   `T2` and not containing `T1`; two invalid results fail the attempt with the validator's code
   after three launches and no fourth; a plain `resume` then runs a new attempt with a fresh
   session and the task again.
8. A resumed launch whose stream names another session fails the attempt; no further launch.
9. The task launch exiting nonzero, exiting 0 without a session id, or reporting an error in its
   stream fails the attempt; no contract launch.
10. One deadline: two launches each shorter than the timeout but longer together fail
    `provider_timeout`; no launch starts with less than one second left; a timeout given by a name
    is honoured.
11. Kills (the run killed between launches, and during the contract launch): `resume` logs
    `effect_rerun` and runs attempt 2 with a new session; attempt 1's session id is never resumed.
12. A committed two-turn step makes no launch on `resume`.
13. A parallel map of two-turn calls: each item gets its own session and commit.
14. A role procedure called twice: each call is its own step with two launches.
15. A capped run on a plain session template admits the call and counts every launch's rows in
    `spent`.
16. The merge: a launch that reported nothing makes the attempt's usage incomplete, not unknown;
    a codec set to `last` records the last reporting launch only.
17. A parallel map with `:workspace`: what the task launch received names neither the result path
    nor the result-locator variable, and what the contract launch received names both; the two
    joined equal `prompt.txt`; a composed call in the same map sends the bytes it sent before.

Then `pytest --collect-only` on the new module.

If item 2's role procedure needs more than the keyword in the specialization path, the slice
refuses two-turn through a `Prompt[T]` parameter where phased delivery refuses it, and the ledger
records it; the design's D1 is then corrected before T5.

### T2. Frontend and closed program (1.5 h, parallel with T3)

The first four rows of the footprint. Pins T1 items 1 to 4 and 14's compile.

### T3. Registry (1 h, parallel with T2)

Session support for the two unrestricted Codex templates. Every built-in template validates; the
`codex` and `codex_gpt55` session commands are byte-identical to before (agent-session pins).

### T4. Runtime (4.5 h, after T2 and T3)

The remaining footprint rows. First, as a step of its own with the existing tests green, the single
launch is factored out of `launch_provider`. That step is required, not optional: the function has
no room for a loop (the review counts it at complexity 12, and the fork branch adds a branch to it).
Then `launch_two_turn` takes the deadline before launch 1, appends every
launch to the attempt's one set of streams and closes them with the concatenated output, writes one
merged `usage.json`, and returns after the first valid result. Pins T1 items 5 to 17. Functions
stay at complexity 12 or less; a function already over it that grows is recorded in the ledger.

### T5. Documents (2 h, after T4)

[Providers](../../specs/providers.md) (a section beside the phased one, a quick-reference row, the
two Codex templates), [CLI](../../specs/cli.md) (the diagnostic row, the spend cap's meterability
rule), [frontend specification §22.4](../design/workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
a [drafting guide](../lisp_workflow_drafting_guide.md) recipe beside phased delivery with the
example above and the role procedure, a [capability matrix](../capability_status_matrix.md) row
("not run against the real CLIs; metering unverified" until the probe passes), a
[versioning](../../specs/versioning.md) entry under "Source admitted without a new target", and
the design's status. `python scripts/check_doc_links.py` on every changed file.

The guide recipe says, one sentence each: that a run interrupted between the launches runs the
whole call again, over files the task may already have edited; and that a capped parallel map can
overshoot by every item running at once, up to three launches each. The Providers section and the
matrix row say that agent turns on the two unrestricted Codex templates have not run against the
real CLI.

### T6. Verification and review (2.5 h)

The T1 module, then the neighbours: provider delivery, usage, spend cap, fork session, agent
sessions, parallel resume and kill, phased, the closed-program checker. The broad sample
(`pytest -q -n 16 --dist=worksteal --sample 10`, in tmux) and the whole suite before merging to
`main`. An `orchestrator run` smoke of a one-file workflow with three two-turn calls (one per CLI
stand-in), killed between launches and resumed. The probe program compiles as written with each
of its three externs files, and its blob id is the one this plan records; it is not run. An independent review of the diff by a reviewer who is not the
implementer.

Total: about 15.5 hours.

## Order And Collisions

- After the [calls from an existing session](2026-11-29-provider-session-context-plan.md) branch
  merges: it changes `_prepare_provider_invocation`, `launch_provider`, `runtime.prepare_effect`,
  `typecheck_effects.py` and `check.py`, and it owns the stand-in T1 lifts.
- The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) also changes
  `launch_provider` (streams, plain calls made metered) and the spend cap's meterability check.
  Whichever lands second rebases onto the other. The capability check resolves the template through
  the executor's lookup, so a redirected plain template is judged as launched.
- The probes run only on a branch that holds all of T4, the spend-cap row included: T-C and T-X
  pass `--max-cost-usd`, which refuses a two-turn call on a plain template as unmetered until that
  row is in.
- `docs/index.md` and `docs/design/README.md`: this branch changes one existing row in each and
  adds no line elsewhere; the visibility session has an uncommitted line near the index's line 193.

## Probe Tranche

Written to be approved as it stands; nothing runs before the approval is a ledger row. Live calls
are provider spend.

- **Purpose.** Show, per CLI, that a second non-interactive launch resumes the first one's session,
  keeps its context and commits the contract turn's result, and whether a resumed launch reports
  its own usage or the session's total. Measure-free figures only (exit status, ids, stream
  fields, usage); no quality claim.
- **What runs.** T4's branch. One `orchestrator run` of the program below per CLI, with the
  template the owner's workflows bind. The task turn names the code word, asks for the integers 1
  to 1000 in the reply, and says to create or change no file in that reply, so the instruction
  cannot carry over to the result write. The contract turn does not name the word, so a correct
  result shows the context was kept; the long reply makes the task turn's output several times the
  contract turn's, which is what separates per-launch usage from a session total.
- **The program**, verbatim (indented here), is `experiments/two_turn_probe/recall.orc` (git blob
  `e0048c62612388b73f249188ffc1de0699577643`), beside `claude.json`, `codex.json` and `agy.json`,
  which map `providers.probe` to `claude_unrestricted_workspace`, `codex_unrestricted_workspace`
  and `agy`. The approval row names a commit that holds the file with that blob id and on which it
  compiles; a program that differs from this block is not the approved one.

  ```lisp
  ;; Probe tranche of docs/plans/2026-11-29-two-turn-contract-delivery-plan.md: one two-turn call (T-C, T-X, T-G).
  ;; The task turn names the code word; the contract turn does not, so a correct result shows the session was kept.
  ;; `:delivery :two-turn` is refused until the plan's task T2 lands. Run only under an approval row of that plan.
  (workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule recall) (export run)
    (defrecord Recall (code_word String))
    (defprompt remember (:fills (word :text)) -> Recall
      "Remember the code word {word}; you will be asked for it later. Then write the integers from 1 to 1000 in this reply, one per line. Create or change no file in this reply.")
    (defworkflow run ((word String) (model String)) -> Recall
      (provider-result providers.probe :prompt (remember :word word) :model model :effort "low" :timeout-sec 600
        :delivery :two-turn)))
  ```

  Compile status at the commit of this plan: as written the program is refused at `:delivery
  :two-turn` and nowhere else (`provider_phased_delivery_policy_invalid`, the refusal the design
  names until T2 lands); with that keyword removed it compiles with each of the three externs files
  (`python -m orchestrator compile recall.orc --source-root . --provider-externs-file <cli>.json`,
  exit 0). T6 compiles it as written.
- **Credentials.** Subscription logins only: the owner's Claude subscription; Codex's ChatGPT login
  (`codex login status` must say so first); agy's Google login only on the owner's word (Q6). No
  API key: every command runs under `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY
  -u OPENAI_API_KEY`. No login file is read.
- **Setup.** `P=$(mktemp -d /tmp/ttd-probe.XXXXXX)`, `mkdir -m 700 $P/A`, `git init` in it, copy the
  probe files in; `PYTHONPATH` set to the branch checkout. `R` is `python -m orchestrator run
  recall.orc --source-root . --provider-externs-file <cli>.json`. The unrestricted templates skip
  permission prompts; the run's directory is the scratch tree and the session is the probe's own.

| Probe | Run | Cap |
| --- | --- | --- |
| **T-C Claude**: `claude-haiku-5-5`, effort `low` | `R --input word=NONCE-5H2 --input model=claude-haiku-5-5 --max-cost-usd 0.10` | 1 run, at most 3 launches, USD 0.10 priced (the fork probes cost about USD 0.01 a launch under this template) |
| **T-X Codex**: `gpt-6-luna`, effort `low` | `R --input word=NONCE-5K8 --input model=gpt-6-luna --max-cost-usd 0.05` | 1 run, at most 3 launches, USD 0.05 priced |
| **T-G agy**: `gemini-3.8-flash`, effort `low`; owner's word first | `R --input word=NONCE-5M3 --input model=gemini-3.8-flash` (Gemini has no price row, so no cap flag) | 1 run, at most 3 launches. Bound: 90,000 tokens counted as input plus cache read, read from `usage.json` after the run; stop and report if exceeded (the fork probes' agy calls used 21,000 to 25,000 each, counted so) |

Total: at most 9 launches; USD 0.15 priced for T-C and T-X; T-G bounded by tokens. `--max-cost-usd`
makes a run refuse an unmetered or unpriced call before it starts; it cannot stop a call under
way. What bounds one call is the trivial task, low effort and the 600-second deadline; the caps
are read from `usage.json` after each run.

**Each probe must show**, from the run's records:

1. Exit 0 and `code_word` committed equal to the input `word`.
2. `stdout.txt` holds two launches (three if a correction ran), every one naming the same session
   id (Claude `system/init`, Codex `thread.started`, every agy `conversation_id`).
3. The second launch's stream repeats no line of the first (neither its prompt nor a message id).
4. For Codex, the resumed launch answered the contract: the prompt arrived through `-`.
5. `usage.json` complete, with rows of every launch.
6. The usage each launch reported, read from its own lines in `stdout.txt`. For Claude and Codex:
   the second launch's output tokens below half the first's selects `sum` for that CLI; at or
   above the first's selects `last`; in between is recorded as undecided. For agy the figures are
   recorded and the rule stays `sum` (design D6).

- **Order and stop rules.** T-C, then T-X, then T-G. No retry. The tranche stops at the first
  failed check among 1 to 5, and after a probe that exceeds its cap. A launch cut off by a usage
  limit, or by a login failure after reaching the vendor, counts as made; the tranche pauses there
  and resumes only on a new ledger row.
- **Fail-closed branches** (the tranche stops, T4 does not merge, the plan returns to design): a
  resumed launch names another session; the committed word differs from the input.
- **Branches the design already states** (recorded; no new approval): check 6 selecting `last` for
  a CLI sets that CLI's row in the merge table, pinned by the stand-in test, and is reported to the
  owners of agent turns and of the fork branch. An undecided check 6 leaves `sum` and the matrix row
  says that CLI's metering is unverified.
- **Fix-and-reapprove branch.** Codex did not read the prompt through `-`: a fix and a new approval
  row before a re-run.
- **Approval.** T-C and T-X are within the coordinator's budget delegation (planned size, Haiku
  and the third tier, the caps above); T-G also needs the owner's word on the Google login.

## What The First Slice Does Not Cover

- Re-sending only the contract after a crash (Q3, design D5): every interrupted call runs both
  turns again.
- A workflow-wide default, and a two-turn `std/ask` (Q1).
- Agent turns delivered in two turns; two turns combined with `:fork-session` or
  `:continue-session`.
- A per-call number of correction turns (Q5).
- The launches shown separately in `report` or the dashboard.
- A spend-cap check between launches.
- OMP templates, plain templates without session support, the typed Python frontend.
- A live probe of the correction or of kills: the stand-ins cover them.
- Any claim that two turns give better results. That is a quality comparison and needs a qualified
  task family and evaluator first.

## Risks

- **Usage of a resumed launch.** Whether Claude and Codex report a resumed launch's own usage is
  not known; the fork probe's Codex figures point at a session total (design D6). Check 6 decides
  per CLI, on output tokens only. Until then two-turn metering is unverified and may over-count. The same doubt covers
  resumed agent turns and Codex forks, which this plan does not fix.
- **A bare contract as a turn.** Models act on the contract block when it ends a prompt. That they
  act on it as a turn of its own, with no frame around it, is what check 1 shows per CLI.
- **Codex `exec resume ... -`.** Help promises stdin for `-`; it has not been run. The route without
  `-` ran on `codex-cli 0.162.1` only. Probe T-X decides.
- **agy through the session path.** A resumed agy launch ran live (fork probe P3); a fresh one ran
  only as the metered plain command, which has the same argv. Probe T-G covers the difference.
- **A surviving child.** A provider child can outlive a killed run until the visibility plan's P1
  and P2 land, and `resume` can then start attempt 2 beside it. The same risk as for every provider
  call today.
- **Agent turns on the two unrestricted Codex templates** become possible with their session
  support and have not run live. Nothing refuses them (coordinator's ruling); the spec and the
  matrix row say so.
- **The role procedure.** Admission through a `Prompt[T]` parameter is read from the elaboration
  and typing code, not run; T1 item 2 pins it, with the fallback stated under T1.
- **Task turns that need the result's shape.** A model that does not see the contract while it
  works may leave out something the contract then asks for; the correction turn does not recover
  work that was never done. Not measured.
- **Cost.** Every later launch re-reads the conversation; a long task turn makes the contract turn
  and a correction costlier, mostly as cache reads.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Design and plan written by a design-and-planning subagent on `claude-opus-5-5` (Opus 5.5). Deviation recorded by the coordinator: design and planning normally run on Fable 5.1 under `CLAUDE.md`'s roles; this one ran on Opus because of a usage limit. Evidence: code read at `1e17aa68` (`main`) and the fork-session branch at `ee436bd8` (its probe rows P1 to P3 read for agy and Codex behaviour); CLI help read from Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20` (`agy` with `GEMINI_API_KEY` and `GOOGLE_API_KEY` removed); the owner's `discuss/main.orc` and `providers.json` read only; no model call, no credential file or session transcript read, nothing spent. Probe tranche proposed above; not approved. |
| 2026-11-29 | **Design of record written on Fable over the Opus draft** (design subagent, `claude-fable-5-2`; the draft is `09ec2bc0`). The draft's claims were checked in the code at `1e17aa68`, in the fork-session branch at `a59bbde8` (its ledger rows P1b, P2b and P3 read) and in the three CLIs' help. **Kept:** the feature and its keyword; an ordinary `provider` effect, not built on phased delivery; resumed non-interactive launches of the call's own session; capability from the existing `session_support`, refused before `started`; session support for the two unrestricted Codex templates; one deadline; a rerun of the whole call after a crash; no fork or continue operand; parallel maps admitted; the shape of the probe tranche. **Changed:** (1) no protocol frames: the launches deliver the cut's two slices and nothing else, and nothing under `provider_phased_delivery/` is touched or imported (the draft reused the phased JSON frames under a new schema id); (2) the phased compile-time restrictions are not copied, so the keyword is admitted wherever a composed call is, including through a `Prompt[T]` parameter, which makes it writable once per role (the draft required a prompt in place and a literal timeout, and excluded roles); (3) no `turn_protocol` input part and no `turns.json`: the policy part already separates the identity and nothing in the slice reads a turn record; (4) one correction turn, fixed, instead of admitting `:materialization-attempts`; (5) the spend cap's meterability check must read the session transport for a two-turn node, a gap the draft's footprint missed (its capped-run test could not pass on a plain template); (6) the merge of usage is per CLI and the probe selects it, because the fork probe's Codex figures are consistent with a session total on a resumed thread, and an attempt with one silent launch is incomplete, not unknown; (7) the new Codex resume command ends its positional arguments with `-`, which help promises, instead of relying on stdin without it; (8) the rerun diagnostic of an ordinary provider attempt is `effect_rerun`, not `provider_attempt_interrupted_rerun` (phased only); (9) the probe's task turn is made long so that check 6 can tell per-launch usage from a session total, and its stop rules say how a usage limit is counted. Footprint about 160 production lines in 10 files (draft: 195 in 12); about 15 hours (draft: 16). No model call, no credential file or session transcript read, nothing spent. Probe tranche proposed; not approved. |
| 2026-11-29 | **Independent review of `245c05e6`: accept after fixes; every finding accepted by the coordinator and applied** (design subagent, `claude-fable-5-2`). The split, the capability rule, the crash rule and the refusals were found to hold against the code. **Major, verified in `prompts.py` before it was applied:** with a launch workspace (`logical_workspace`, set for a parallel-map item with `:workspace`) the block appended before the cut ends "Write the structured result to ORCHESTRATOR_OUTPUT_BUNDLE_PATH.", so the task slice was not contract-free; for a two-turn node that sentence is rendered at the end of the contract suffix, the path sentences stay in the task slice, composed bytes do not change, and the design no longer says such a call's bytes equal its composed twin's (design D3; `prompts.py` in the footprint; T1 item 17). **Corrections:** the usage question is open for Claude and Codex only (the agy reader sums the launch's own steps; the fork probe's append reported less input than its seed), and the probe's check reads output tokens only; the spend cap can overshoot by every running item of a parallel map; agent turns on the two unrestricted Codex templates get no new refusal (coordinator's ruling) and the spec and matrix say they have not run live; the rerun cost is in the author section and the guide task; refusing `:continue-session` is required and refusing `:fork-session` is this slice's choice; the factoring of `launch_provider` is a required first step of T4; the probes depend on the spend-cap row; the agy token bound is read after the run. **Probe program** committed as `experiments/two_turn_probe/recall.orc` (blob `e0048c62612388b73f249188ffc1de0699577643`) with its three externs files, verbatim in the tranche. It cannot compile as written before T2: at this commit it is refused at the keyword only (`provider_phased_delivery_policy_invalid`), and the same file without the keyword compiles with each externs file (exit 0); T6 compiles it as written. **Not reproduced:** the review's count of 12 for `launch_provider`; no complexity tool is installed in this environment, and a hand count gives 7 by statements and 16 with boolean operands, conditional expressions and comprehension clauses. The required factoring does not depend on the number. Footprint about 170 production lines in 11 files; about 15.5 hours. Nothing run against a model, nothing spent. |
| 2026-11-29 | Coordinator: the design of record and this plan are accepted at `6b6165f3` after one independent review (accept after fixes: one major, the contract sentence that a launch workspace puts in the task slice; every finding applied by the design's author) and merged to `main`. The owner's questions proceed on the defaults stated above; none blocks the build. Implementation goes to an Opus implementer, tests first, with stand-ins only. **No probe is approved yet:** the probe program compiles only once the keyword exists (T2), so the approval row is written after T6 names its commit; the Claude and Codex probes are then the coordinator's to approve under the delegation, and the agy probe needs the owner's word. Spend to date: 0 |
| 2026-11-29 | **T1 to T5 built, T6's checks run except the independent review** (implementation subagent, `claude-opus-5-5`, stand-in CLIs only; no model call, no credential file or transcript read, nothing spent). Commits: T1 `35a65229` (tests, failing first: 43 of 46 failed on the base, the three already-refused forms passed); T2 `2d94b956`; T3 `15f8a5fd`; T4 `2ababcfc` (the factoring of `launch_provider` alone, the neighbours green: 484 passed) and `b124c468`; T5 `1e8ca954`; `main` merged at `4387a38b` (no conflict). **Deviations:** (1) the stand-in lives in `tests/test_provider_two_turn.py`, not `tests/agent_session_shims.py`, which another session is editing; the fork tests keep their own copy. (2) The cut is kept for every provider node, not only phased and two-turn ones (one field, no branch; `resolve_provider_input` stays at its complexity). (3) Item 11's kill "between launches" is the run killed by the stand-in as the task launch ends, before the contract launch starts; item 10's "longer together" test asserts the code only, since under load the first launch alone can leave less than a second. (4) Item 17's composed bytes are pinned by a digest recorded on `c42221f3` from the same map without its two-turn call. (5) The commit `35a65229` carries an attribution trailer by mistake; history is not rewritten. Item 2's role procedure compiled through the `Prompt[T]` parameter with no change, so the T1 fallback was not needed. **Sizes against the footprint:** 287 production lines added and 107 removed in the 11 files (plan: about 170); `providers.py` +153/-49 (plan 85: the factoring is a stream class, a launch function and a keyword helper), `registry.py` +26/-38 (one helper replaces the two blocks), `usage.py` +29, `prompts.py` +27/-5, `effect_execution.py` +10/-3, `runtime.py` +12/-1, `spend_cap.py` +12/-3, frontend and checker 18/-8; the test module 593 lines with its stand-in (plan about 460); documents 126 lines added. **Complexity** (a McCabe count over the AST that also counts boolean operands, conditional expressions and comprehension clauses): every added function 12 or less (`merged_usage` 11, `launch_two_turn` 5); `launch_provider` 17 to 5; functions already over that changed: `assemble_provider_prompt_with_cut` 13 to 13, `prepare_effect` 23 to 23, `_unmeterable` 14 to 12, `perform_external` 12 to 12, `resolve_provider_input` 13 to 12. **Invariants** (`scripts/invariants/inv.sh`): base `c42221f3` compile `2772b6ad3535634e7a6fee7e5ccdd354eb7215af57edef49430167dee38baada`, digests `33367cb8f4b555ef32689c81a94306afa0fd9a5301a341a6656d4a8e3b512041`; tip `b124c468` compile `487195adbb4fda1457c56618ae945ab50955657b4a712dd99c39d3d071eadf57`, digests `33367cb8...12041` (identical). The one compile row that moved is `experiments/two_turn_probe/recall.orc`, refused at the keyword on the base and built on the tip (85 to 86 built); no other outcome moved. **Probe program:** blob `e0048c62612388b73f249188ffc1de0699577643` unchanged, compiles as written at `b124c468` with `claude.json`, `codex.json` and `agy.json` (exit 0 each); not run. **Tests:** `tests/test_provider_two_turn.py` 46 passed; neighbours (provider delivery, usage, spend cap, fork session, agent sessions and turns, parallel resume and kill, phased, the closed-program checker, live output and activity, provider execution) 1,507 passed. Smoke: an `orchestrator run` of a one-file workflow with three two-turn calls (Claude, Codex, agy stand-ins), a correction on the Claude call, the run killed as the Codex task launch ended; `resume` logged `effect_rerun`, ran Codex attempt 2 in a new session and completed (exit 0). Whole suite on `4387a38b`, in tmux: 25,810 passed, 72 failed, 1,024 skipped, 2 xfailed. The 72: the four nanoBragg reference-harness tests (known; fail alone on the base export too), and 68 in `test_prompt_resume_child.py`, `test_provider_isolation_backend*.py`, `test_executor_retirement_cutoff.py` and `test_provider_execution_control.py`, which pass alone on the tip (342 passed) and on an export of `c42221f3` (344 passed, the four nanoBragg failing): the tmux launch context. **Not done:** the independent review; the probe tranche (not approved). |
| 2026-11-29 | **Code review and probe approval.** Independent review of `269df159` (the reviewer of the design, who wrote none of the code): ready for probes, then merge; nothing to change before the probes; eleven stand-in attacks passed (no task turn twice in an attempt, no commit after a resumed launch that named another session or exited non-zero); the one-turn path is byte-identical on `main` and on the branch; `inv.sh`: `digests.json` identical, one `compile.json` row changed (the probe program now builds). The reviewer ran the tranche's three commands against stand-ins and all three committed. **Probes approved**, as the Probe Tranche section states them and no wider, on the probe program at blob `e0048c62` and the three committed externs files: Claude by the coordinating session under the budget delegation (one run, at most 3 launches, `claude-haiku-5-5`, effort low, USD 0.10); Codex by the coordinating session under the delegation (one run, at most 3 launches, `gpt-6-luna`, effort low, USD 0.05; `codex login status` must report a ChatGPT login); agy by the owner (question dialog of this date, the option "Yes, run it": one run, at most 3 launches, `gemini-3.8-flash`, low, the owner's Google subscription login with `GEMINI_API_KEY` and `GOOGLE_API_KEY` removed from the environment; stop and report if input plus cache-read tokens pass 90,000). Order Claude, Codex, agy; no retry of any run or launch; stop at the first failed check; a run cut off by a usage limit or a login failure after reaching the vendor counts as made; subscription logins only, no API key; measure-free figures only. A probe's answer that selects a code change (a merge rule from `sum` to `last`, the Codex resume argv) is recorded and reported, and the change is made only on the coordinator's word. The approval is for these runs and is no standing authorization. Spend to date: 0 |
| 2026-11-29 | **Probes started** on the branch at `2d55521d` (implementation subagent, `claude-opus-5-5`), under the approval row above, in its order Claude, Codex, agy. CLIs: Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20`. Every command runs under `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY` (of these only `GEMINI_API_KEY` is set in the parent environment), from a scratch directory `mkdir -m 700` under `/tmp`, with `PYTHONPATH` on the worktree. Spend to date: 0 |
| 2026-11-30 | **Probe T-C (Claude) run: checks 1 to 5 pass; check 6 selects `last` for Claude.** From `/tmp/ttd-probe.MXaT46/C` (a `git init` scratch tree holding the four probe files; `recall.orc` blob `e0048c62`): `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY PYTHONPATH=<worktree> python -m orchestrator run recall.orc --source-root . --provider-externs-file claude.json --input word=NONCE-5H2 --input model=claude-haiku-5-5 --max-cost-usd 0.10`; exit 0 in 15 s, run `20261130T075929Z-3ytvjp`. Two launches, no correction. Launch 1: `claude -p --output-format stream-json --verbose --model claude-haiku-5-5 --effort low --permission-mode bypassPermissions`, stdin the task slice `T1` (173 bytes: the rendered `remember` prompt). Launch 2: `claude -p --resume 0179aa7d-8ce3-4090-88c0-0581e3447372 --output-format stream-json --verbose --model claude-haiku-5-5 --effort low --permission-mode bypassPermissions`, stdin the contract slice `T2` (571 bytes; `prompt.txt` 744 = 173 + 571). (The argv is the template's session commands with the run's policy and the id; the run tree records the stream, not the argv.) Session ids: every line of both launches names `0179aa7d-8ce3-4090-88c0-0581e3447372`, the `system/init` of each included (check 2). Committed `code_word` `NONCE-5H2`, equal to the input; the contract slice does not name it (check 1). Launch 2 repeats no line and no message id of launch 1 (check 3). `usage.json` complete with a row per launch (check 5). Launch 2 wrote the result with a tool (`num_turns: 2`); the task launch wrote no file. Each launch opens with the owner's user-level hook lines (`system/hook_started`, `hook_response`) before `system/init`. **Usage as the stream reported it (check 6).** Launch 1 `result.modelUsage`: input 2, output 2,159, cache read 11,837, cache write 21,948, `costUSD` 0.00558767 (its `result.usage` the same). Launch 2 `result.modelUsage`: input 6, output 2,722, cache read 81,844, cache write 24,871, `costUSD` 0.00715424, `num_turns` 2; its `result.usage`: input 4, output 563, cache read 70,007, cache write 2,923. So `modelUsage` and `total_cost_usd` of a resumed launch are the session's totals (each field is launch 1's plus launch 2's own `result.usage`), while `result.usage` is the launch's own. The reader takes `modelUsage`; by it launch 2's output (2,722) is at or above launch 1's (2,159), which selects **`last`** for Claude. Merged figure recorded (`sum`): two rows, output 4,881, `reported_cost_usd` 0.01274191, about 1.8 times the session's real figure. **Cost:** CLI-reported session cost USD 0.00715424; at the table's ordinary rates the merged rows price at 0.01274191 (the last row alone 0.00715424); the cap's figure (`cap_cost`, highest tier) is 0.06370955 for the merged usage, under the USD 0.10 cap (with `last` it would be 0.0357712). Running total: USD 0.00715424 reported of the tranche's USD 0.15 priced for T-C and T-X. **Selected code change (recorded, not made; the coordinator's word):** Claude's row in `MERGE_RULES` from `sum` to `last`, or the Claude reader taking a resumed launch's `result.usage` instead of `modelUsage`; the same applies to resumed Claude agent turns, to be reported to their owner. |
| 2026-11-30 | **Probe T-X (Codex) run: checks 1, 2, 4 and 5 pass, check 3 passes on its intent (note below); check 6 is not decided by this run.** `codex login status`: "Logged in using ChatGPT". From `/tmp/ttd-probe.MXaT46/X`: `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY PYTHONPATH=<worktree> python -m orchestrator run recall.orc --source-root . --provider-externs-file codex.json --input word=NONCE-5K8 --input model=gpt-6-luna --max-cost-usd 0.05`; exit 0 in 21 s, run `20261130T080106Z-92sz3g`. Two launches, no correction. Launch 1: `codex exec --json --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model gpt-6-luna --config model_reasoning_effort=low`, stdin `T1` (173 bytes). Launch 2: `codex exec resume 01a22b78-cf41-7213-beac-3a2668808ce9 - --json --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model gpt-6-luna --config model_reasoning_effort=low`, stdin `T2` (571 bytes). Both `thread.started` lines name `01a22b78-cf41-7213-beac-3a2668808ce9` (check 2). Committed `code_word` `NONCE-5K8`, equal to the input (check 1). Check 4: the resumed launch wrote the result to the path that only `T2` carried and committed, so its prompt arrived through `-`; `stderr.txt` holds one "Reading prompt from stdin..." line, printed by the launch without a positional prompt. Check 3: two lines of launch 2 equal lines of launch 1, `thread.started` (the same id check 2 requires) and the field-less `{"type":"turn.started"}`; Codex numbers items per turn, so `item_0` recurs with other content; no agent message or command of launch 1 is repeated. Read as passing on its intent (no earlier turn replayed); a strict reading of "no line" would contradict check 2 for Codex. `usage.json` complete with a row per launch (check 5). **The task turn did not do the long reply:** launch 1 answered "I can't retain information for a later turn. I also can't fit 1,000 separate lines in this response." (yet launch 2 recalled the word), so the probe's premise for check 6 (a task output several times the contract's) did not hold. **Usage as the stream reported it.** Launch 1 `turn.completed.usage`: input 18,739, cached input 11,648, cache write 0, output 29, reasoning 0. Launch 2: input 64,252, cached input 52,608, cache write 0, output 269, reasoning 0 (two model requests around one shell command). By the letter of check 6 launch 2's output (269) is at or above launch 1's (29), which would select `last`; but with a 29-token task reply the figures fit a per-launch count (a reply plus a tool call) as well as a session total, and the input figures fit either. **Recorded as undecided**: `sum` stays, and Codex metering stays unverified. Merged figure (`sum`): input 18,735 charged (7,091 + 11,644), cache read 64,256, output 298. **Cost:** priced 0.00266506 at ordinary rates (launch 1 alone 0.00084008, launch 2 alone 0.00182498); the cap's figure 0.00525562, under the USD 0.05 cap. Running total for T-C and T-X: USD 0.00981930 (T-C's CLI-reported 0.00715424 plus T-X's merged price) of USD 0.15. **Selected code change:** none by this run; a Codex `last` needs a probe whose task turn produces the long reply, which is a new approval. |
| 2026-11-30 | **Probe T-G (agy) run: checks 1 to 5 pass; check 6 recorded, the rule stays `sum`.** From `/tmp/ttd-probe.MXaT46/G`: `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY PYTHONPATH=<worktree> python -m orchestrator run recall.orc --source-root . --provider-externs-file agy.json --input word=NONCE-5M3 --input model=gemini-3.8-flash` (no cap flag: Gemini has no price row); exit 0 in 39 s, run `20261130T080231Z-3fehhr`; no key or login prompt. Two launches, no correction. Launch 1: `agy --model gemini-3.8-flash --effort low --dangerously-skip-permissions --output-format stream-json -p <T1>` (173 bytes, the task slice). Launch 2: `agy --model gemini-3.8-flash --effort low --dangerously-skip-permissions --output-format stream-json --conversation 4f2a2f05-4b61-4458-852b-77a193efeaf5 -p <T2>` (571 bytes, the contract slice). Every `init`, `step_update` and `result` line of both names conversation `4f2a2f05-4b61-4458-852b-77a193efeaf5` (check 2). Committed `code_word` `NONCE-5M3`, equal to the input (check 1); the task launch wrote the 1,000 lines and no file, the contract launch wrote the result with `write_file`. Check 3: one line of launch 2 equals one of launch 1, the `init` line naming the same conversation; no step, text or message is repeated. `usage.json` complete with a row per launch (check 5). **Usage as the stream reported it.** Launch 1, its one usage-bearing `step_update` (index 1): input 10,476, output 3,910, cache read 0; its `result.usage` the same (`num_turns` 1). Launch 2, two `step_update` usages (index 4: input 4,295, output 149, cache read 10,496; index 6: input 2,268, output 219, cache read 12,748), summed by the reader: input 6,563, output 368, cache read 23,244; its `result.usage` (`num_turns` 2): input 17,039, output 4,278, cache read 23,244, which is the conversation's total (launch 1 plus launch 2). The reader sums the launch's own steps and never reads `result.usage`, so `sum` is right for agy, as design D6 said; by the letter of check 6 too (368 is below half of 3,910). Merged figure: input 17,039, output 4,278, cache read 23,244. **Tokens:** input plus cache read 40,283, under the 90,000 bound; unpriced (no Gemini row). **Selected code change:** none. Tranche total: three runs, six launches, no correction, no retry; USD 0.00981930 priced for T-C and T-X (Claude's CLI-reported session cost plus Codex's merged price) of USD 0.15; agy 40,283 tokens counted as input plus cache read. |
| 2026-11-30 | **After the probes: documents, and the review's two minor points.** The providers section, the capability-matrix row, the guide recipe, the design's status and the index and design-README rows now say per CLI what ran against the real CLI (the task and contract launches, one session, the word recalled, Codex's `-`) and what did not (a correction launch, a kill between launches, a parallel map, the `_metered` and built-in `codex` templates, agent turns on the two unrestricted Codex templates), and the metering finding (agy right under `sum`; Claude over-counts under `sum`; Codex undecided). No code changed. **Correction to the build row above:** the 68 whole-suite failures in `test_prompt_resume_child.py`, `test_provider_isolation_backend*.py`, `test_executor_retirement_cutoff.py` and `test_provider_execution_control.py` are load and launch-context flakiness, not the tmux context alone: the reviewer saw 337 passed and 5 failed (all in `test_prompt_resume_child.py`) outside tmux at 8 workers, and 136 passed at 4 workers, identical on an export of `main`. **Stale comment:** the header comment of `experiments/two_turn_probe/recall.orc` still says `:delivery :two-turn` is refused until T2 lands; the file is left as it is, since the approval names its blob `e0048c62`. **For the coordinator to decide:** Claude's merge rule (`last`, or the reader taking a resumed launch's `result.usage`), a Codex probe whose task turn produces the long reply (a new approval), and reporting the Claude finding to the owners of agent turns, whose resumed turns are read the same way. Spend of the tranche: USD 0.00981930 priced for T-C and T-X; agy 40,283 tokens; six launches in all. |
| 2026-11-30 | **Second Codex probe (T-X2) approved** by the coordinating session under the budget delegation (coordinator's rulings of 2026-11-30), as stated here and no wider: one run, at most 3 launches, `gpt-6-luna` at effort low, `--max-cost-usd 0.05`, the ChatGPT login of the Codex CLI only (`codex login status` first; no API key), no retry, stop at the first failed check. Purpose: check 6 only, read from the two launches' `turn.completed` usage (output tokens of launch 2 against launch 1's, and input): launch 2's output clearly below launch 1's means per-launch figures and `sum` stays; at or above it means cumulative figures and Codex goes to `last` with a failing-first pin; a short task reply again is recorded undecided, nothing changes and no third probe runs without a new approval. Program: `experiments/two_turn_probe/recall_long.orc` (git blob `eefac9b28b5bdb1f2c2f34f6d12791137960ae24`), a copy of `recall.orc` whose task turn asks for 200 short numbered lines in the reply and no file, then to remember the word; it compiles with `codex.json` (exit 0). Command: `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY PYTHONPATH=<worktree> python -m orchestrator run recall_long.orc --source-root . --provider-externs-file codex.json --input word=NONCE-6R4 --input model=gpt-6-luna --max-cost-usd 0.05`, from a `git init` scratch tree `mkdir -m 700` under `/tmp`. Also recorded: Claude's `MERGE_RULES` row is `last` (`8a11411e`, ruling A). Spend to date for the tranche: USD 0.00981930 |
| 2026-11-30 | **Probe T-X2 (Codex, check 6) run: the figures are cumulative; Codex goes to `last`.** `codex login status`: "Logged in using ChatGPT". From `/tmp/ttd-probe2.rjKerU/X` (`git init` scratch tree, `recall_long.orc` blob `eefac9b2`, `codex.json`), the command of the approval row; exit 0 in 38 s, run `20261130T080950Z-n6bnxo`; two launches, no correction. Launch 1: `codex exec --json --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model gpt-6-luna --config model_reasoning_effort=low`, stdin the task slice (228 bytes); the reply held the 200 numbered lines and "Remembered: **NONCE-6R4**", no command. Launch 2: `codex exec resume 01a22b80-ce92-7a62-a0c6-79a6d131b7e4 - --json …`, stdin the contract slice (571 bytes); one short message, six `command_execution` items (three commands), one closing message. Both `thread.started` lines name `01a22b80-ce92-7a62-a0c6-79a6d131b7e4`; `NONCE-6R4` committed. **Usage as the stream reported it:** launch 1 `turn.completed.usage` input 18,751, cached 11,648, cache write 0, output 1,122, reasoning 0; launch 2 input 103,303, cached 92,544, cache write 0, output 1,450, reasoning 0. Launch 2's output (1,450) is at or above launch 1's (1,122) although launch 2 wrote three short commands and two short messages, and launch 1's 200-line reply is inside it: the figures are the thread's totals (launch 2's own output about 328). The input fits that too (103,303 is launch 1's 18,751 plus about 84,552 for launch 2's four requests over the grown context). Selects **`last`** for Codex; made in `a0e2a11d` with failing-first pins (under `sum` the stand-in's call recorded rows `[(3, 1000), (6, 1010)]`; under `last` `[(6, 1010)]`, `spent` equal to that one figure's cap price, a correction cut off before its usage keeps the contract launch's totals marked incomplete). **Cost:** recorded under the old `sum` 0.00411412 priced (cap figure 0.00758524, under the USD 0.05 cap); the call's real figure, the last launch's, 0.00272634 priced (cap figure 0.00509018). Running total of the tranche: USD 0.01254564 (T-C 0.00715424 as the CLI reported it, T-X 0.00182498 and T-X2 0.00272634, each the last launch's priced figure) of USD 0.20 approved (0.15 for T-C and T-X, 0.05 for T-X2); agy 40,283 tokens. With this, every codec's rule is set from a probe: Claude `last` (T-C), Codex `last` (T-X2), agy `sum` (T-G). T-X's figures (29 then 269 output) are consistent with `last` too. |
| 2026-11-30 | **Rulings A to D done.** Commits: `8a11411e` (Claude `last`, pins failing first: under `sum` the stand-in call recorded rows `[(3, 1000), (6, 1010)]` and USD 2.01, under `last` `[(6, 1010)]` and USD 1.01), `09d7b802` (defect-backlog ledger row: Claude forks over-count; the backlog test's row form cannot hold a usage figure), `0f80ed32` (T-X2 approval and program), `a0e2a11d` (Codex `last`, the same pins failing first), `3d4d4ad8` (records). Tests: `tests/test_provider_two_turn.py` 49 passed; with the provider-usage, evaluated usage and report-usage, spend-cap, fork-session, agent-turn, agent-observation and defect-backlog modules 538 passed. `inv.sh` against `ef236704` (the `main` this branch merged) and the tip `3d4d4ad8`: `digests.json` identical (`33367cb8…12041`); `compile.json` `876905db…2d615d2f33` to `a7c9b369…14fff7b600c`, the two moved rows being `recall.orc` (refused to built) and the added `recall_long.orc` (built). `main` has since moved to `bfd948fe`; not merged here. |
| 2026-11-30 | Coordinator: merged to `main` at `dad222ff` (one conflict, in the defect backlog plan's ledger, resolved by keeping both sides' rows). After the probes: Claude and Codex merge a call's usage by `last` (a resumed launch reports its session's totals: probes T-C and T-X2), agy by `sum`; the changes carry failing-first pins and were not reviewed again, being the change the reviewer named in advance for each probe answer. On the merged tree the two-turn, fork-session and defect-record modules pass (see the commit). The whole suite was last run on the branch before the merge of `main` and before the merge-rule change. Total priced spend of this plan: USD 0.0126 on Claude and Codex over four runs, plus one agy run of 40,283 tokens. **Open, recorded in the defect backlog plan:** a forked Claude call's recorded usage includes the whole source session (the fork probes' records show each fork reporting its own usage plus exactly the seed's), and resumed agent turns are read the same way; a fix is being built separately |
