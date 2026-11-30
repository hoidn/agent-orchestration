# Two-Turn Contract Delivery: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_two_turn_contract_delivery.md): `:delivery :two-turn` on
`provider-result` sends the task in a fresh non-interactive launch and the output contract in a
second launch that resumes the same session, with one correction launch when the result does not
validate. It owns the order of work, the tests, the documents that change, the probe tranche and
the ledger. The design owns the behavior; `specs/` describe the checkout until each task lands.
Status: written 2026-11-29 and revised the same day as the plan of record (ledger); not reviewed,
not implemented, nothing spent. Not copy-safe guidance; today a call gets its contract in the same
turn as its task.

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

## Footprint

About 160 production lines in 10 existing files, one new test file of about 400 lines with about
40 in the shared stand-in, a probe program, about 130 documentation lines. No file under
`workflow/provider_phased_delivery/` changes.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | `:two-turn` in the two checks of the `:delivery` value | 4 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | the value admitted; `provider_result_session_two_turn_unsupported` beside the fork branch's phased refusal | 10 |
| `orchestrator/workflow_lisp/typecheck_agents.py` | `delivery :two-turn` in the agent-turn unsupported list | 1 |
| `orchestrator/contracts/closed_program/check.py` | a `provider` node's delivery is `composed` or `two-turn`; `two-turn` refused beside a session operand | 6 |
| `orchestrator/providers/registry.py` | `session_support` for the two unrestricted Codex templates, from one helper (design D2) | 24 |
| `orchestrator/workflow/evaluated/providers.py` | the cut kept for a two-turn node; the single launch of `launch_provider` factored so an attempt's streams open and close once; `launch_two_turn` (the loop, the remaining timeout, the correction text); `two_turn_capable(template)`; the reply transport of a two-turn node | 85 |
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
6. Per CLI (`claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`): two launches,
   the fresh command then the resume command with the id the first printed; the stand-in received
   exactly `T1`, then exactly `T2`; their concatenation equals `prompt.txt` and equals the
   `prompt.txt` of the composed twin; the result is committed; `usage.json` holds both launches'
   rows.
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

Then `pytest --collect-only` on the new module.

If item 2's role procedure needs more than the keyword in the specialization path, the slice
refuses two-turn through a `Prompt[T]` parameter where phased delivery refuses it, and the ledger
records it; the design's D1 is then corrected before T5.

### T2. Frontend and closed program (1.5 h, parallel with T3)

The first four rows of the footprint. Pins T1 items 1 to 4 and 14's compile.

### T3. Registry (1 h, parallel with T2)

Session support for the two unrestricted Codex templates. Every built-in template validates; the
`codex` and `codex_gpt55` session commands are byte-identical to before (agent-session pins).

### T4. Runtime (4 h, after T2 and T3)

The remaining footprint rows. `launch_two_turn` takes the deadline before launch 1, appends every
launch to the attempt's one set of streams and closes them with the concatenated output, writes one
merged `usage.json`, and returns after the first valid result. Pins T1 items 5 to 16. Functions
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

### T6. Verification and review (2.5 h)

The T1 module, then the neighbours: provider delivery, usage, spend cap, fork session, agent
sessions, parallel resume and kill, phased, the closed-program checker. The broad sample
(`pytest -q -n 16 --dist=worksteal --sample 10`, in tmux) and the whole suite before merging to
`main`. An `orchestrator run` smoke of a one-file workflow with three two-turn calls (one per CLI
stand-in), killed between launches and resumed. The probe program (below) is committed and
compiles; it is not run. An independent review of the diff by a reviewer who is not the
implementer.

Total: about 15 hours.

## Order And Collisions

- After the [calls from an existing session](2026-11-29-provider-session-context-plan.md) branch
  merges: it changes `_prepare_provider_invocation`, `launch_provider`, `runtime.prepare_effect`,
  `typecheck_effects.py` and `check.py`, and it owns the stand-in T1 lifts.
- The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) also changes
  `launch_provider` (streams, plain calls made metered) and the spend cap's meterability check.
  Whichever lands second rebases onto the other. The capability check resolves the template through
  the executor's lookup, so a redirected plain template is judged as launched.
- `docs/index.md` and `docs/design/README.md`: this branch changes one existing row in each and
  adds no line elsewhere; the visibility session has an uncommitted line near the index's line 193.

## Probe Tranche

Written to be approved as it stands; nothing runs before the approval is a ledger row. Live calls
are provider spend.

- **Purpose.** Show, per CLI, that a second non-interactive launch resumes the first one's session,
  keeps its context and commits the contract turn's result, and whether a resumed launch reports
  its own usage or the session's total. Measure-free figures only (exit status, ids, stream
  fields, usage); no quality claim.
- **What runs.** T4's branch. One `orchestrator run` of `experiments/two_turn_probe/recall.orc` per
  CLI, with the template the owner's workflows bind. The program has inputs `word` and `model` and
  one call, `(provider-result providers.probe :model model :effort "low" :timeout-sec 600
  :delivery :two-turn :prompt (remember :word word))`, returning `Recall (word String)`. The task
  turn names the word and asks for the integers 1 to 1000 in the reply, one per line, and for no
  file to be created or changed in that turn. The contract turn does not name the word, so a
  correct result shows the context was kept; the long reply makes the task turn's output several
  times the contract turn's, which is what separates per-launch usage from a session total.
  `claude.json`, `codex.json`, `agy.json` map `providers.probe` to
  `claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`.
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
| **T-G agy**: `gemini-3.8-flash`, effort `low`; owner's word first | `R --input word=NONCE-5M3 --input model=gemini-3.8-flash` (Gemini has no price row, so no cap flag) | 1 run, at most 3 launches, at most 90,000 tokens counted as input plus cache read (the fork probes' agy calls used 21,000 to 25,000 each, counted so) |

Total: at most 9 launches; USD 0.15 priced for T-C and T-X; T-G bounded by tokens. `--max-cost-usd`
makes a run refuse an unmetered or unpriced call before it starts; it cannot stop a call under
way. What bounds one call is the trivial task, low effort and the 600-second deadline; the caps
are read from `usage.json` after each run.

**Each probe must show**, from the run's records:

1. Exit 0 and `word` committed equal to the input.
2. `stdout.txt` holds two launches (three if a correction ran), every one naming the same session
   id (Claude `system/init`, Codex `thread.started`, every agy `conversation_id`).
3. The second launch's stream repeats no line of the first (neither its prompt nor a message id).
4. For Codex, the resumed launch answered the contract: the prompt arrived through `-`.
5. `usage.json` complete, with rows of every launch.
6. The usage each launch reported, read from its own lines in `stdout.txt`: the second launch's
   output tokens below half the first's selects `sum` for that CLI; at or above the first's
   selects `last`; in between is recorded as undecided.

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

- **Usage of a resumed launch.** Whether each CLI reports a resumed launch's own usage is not
  known; the fork probe's Codex figures point at a session total (design D6). Check 6 decides per
  CLI. Until then two-turn metering is unverified and may over-count. The same doubt covers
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
