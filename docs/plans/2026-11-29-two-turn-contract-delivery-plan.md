# Two-Turn Contract Delivery: Plan

**What this page is.** The implementation plan for the
[design](../design/provider_two_turn_contract_delivery.md): `:delivery :two-turn` on
`provider-result` delivers the task in a fresh non-interactive launch and the output contract in a
second launch that resumes the same session, with correction turns as further resumes. It owns the
order of work, the tests, the documents that change, the probe tranche and its ledger. The design
owns the behavior; `specs/` describe the checkout until each task lands. Status: written
2026-11-29; not reviewed, not implemented, nothing spent. Not copy-safe guidance; today a call gets
its contract in the same turn as its task.

## Owner Questions

Each question has the default the work proceeds on unless the owner answers otherwise.

| # | Question | Default |
| --- | --- | --- |
| Q1 | The keyword: a new delivery value, or `:delivery :phased` choosing its transport from the bound template? | `:delivery :two-turn`. The source then says which crash and record contract it relies on; the template stays configuration (design D1) |
| Q2 | After a crash between the turns, rerun the whole call (the task is paid again) or re-send only the contract turn to the run's session? | Rerun, as phased and every provider call do. Re-sending is a later slice for Claude and Codex only (design D5) |
| Q3 | Give `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace` session support? It also lets agent turns use them | Yes; without it the drafting role of `discuss/main.orc` cannot use two turns |
| Q4 | What a correction turn tells the model: the failed check's code (the phased grammar, for example `invalid_bool`) and the contract again, or also the validator's message (which names the field)? | Code and contract, reusing the phased frame; the message is a one-line change later if probes show models need it |
| Q5 | Two turns through a role (`std/ask`, a `bind-proc` over a `Prompt[T]` parameter)? | Not in slice 1: the prompt is written in place, as for phased |
| Q6 | The agy probe uses the Google login | Needs the owner's word; the agy probe does not run without it |

## Approach

A two-turn call is an ordinary `provider` effect whose closed policy carries
`delivery: "two-turn"`. Its attempt runs a short turn loop in `workflow/evaluated/providers.py`:
launch the template's `fresh_command` with the task frame and `T1`, read the session id the
executor already decodes, then launch its `resume_command` with the contract frame and `T2`,
validate with the existing `provider_result`, and resume again with a retry frame while contract
turns remain. Everything else is the ordinary provider path: identity, memo commit, at-least-once
recovery, the attempt directory, the usage readers. A template qualifies through its existing
`session_support`; otherwise the call is refused before `started`. No new module, no change to
phased delivery, Agent Sessions or the interactive adapter. What it makes harder later is in the
design's [section of that name](../design/provider_two_turn_contract_delivery.md#what-this-makes-harder-later).

## What An Author Writes

The owner's `discuss/main.orc` (one file, providers bound in `providers.json`), with the keyword
added to the calls that should get their contract in a second turn. Nothing else changes:

```lisp
(defworkflow run ((out String)) -> Outcome
  (let* (...
         (first (provider-result providers.astra :model "gpt-6.2-astra" :effort "high" :timeout-sec 2400
                  :delivery :two-turn
                  :prompt (draft :paper paper :reading reading :rules rules :out out))))
    (loop/recur :max 4
      ...
      (fn (s)
        (let* ((fable (provider-result providers.fable :model "claude-fable-5-2" :effort "high" :timeout-sec 2400
                        :delivery :two-turn :materialization-attempts 2
                        :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                                          :out out :round s.round :name "fable")))
               (carbon (provider-result providers.carbon :model "gemini-4-carbon" :effort "high" :timeout-sec 2400
                         :delivery :two-turn
                         :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                                           :out out :round s.round :name "carbon"))))
          ...)))))
```

`providers.json` stays `{"providers.astra": "codex_unrestricted_workspace", "providers.fable":
"claude_unrestricted_workspace", "providers.carbon": "agy"}`. Each call runs two processes (three
if the first contract turn fails validation), in one session, under one 2400-second deadline. A
template without session support refuses the call before it starts, naming the template.

## Footprint

About 195 production lines in 12 existing files, about 500 test lines (one new test file and the
shared stand-in), a probe program, about 140 documentation lines.

| File | Change | Lines |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | `:two-turn` as a `:delivery` value; `:materialization-attempts` pairs with it | 6 |
| `orchestrator/workflow_lisp/typecheck_effects.py` | the phased checks (fragment in place, contract suffix, timeout literal, attempts) apply to both values, messages name the value; `provider_result_session_two_turn_unsupported` beside the fork branch's phased refusal | 12 |
| `orchestrator/workflow_lisp/typecheck_agents.py` | `delivery :two-turn` in the agent-turn unsupported list | 1 |
| `orchestrator/workflow_lisp/closed/effects.py` | attempts admitted with `two-turn`; the class stays `provider` | 4 |
| `orchestrator/contracts/closed_program/check.py` | `provider` delivery is `composed` or `two-turn`; `two-turn` requires the attempts literal and a positive timeout literal | 10 |
| `orchestrator/providers/registry.py` | `session_support` for the two unrestricted Codex templates, from one helper shared with `codex_provider`; `resumes_sessions(template)` (design D2) | 28 |
| `orchestrator/workflow/evaluated/providers.py` | the cut and a `turn_protocol` input part for `two-turn`; `launch_provider` split so the attempt's streams open and close once; `launch_two_turn` (the turn loop, per-turn remaining timeout, `turns.json`, merged `usage.json`) | 95 |
| `orchestrator/workflow/provider_phased_delivery/frames.py` | the two materialization renderers take `submit_command=None`: no submit command, no submit keys, schema `provider_resumed_turn_frame.v1` | 18 |
| `orchestrator/workflow/evaluated/phased_providers.py` | `_validation_diagnostic` made importable | 2 |
| `orchestrator/providers/usage.py` | `merged_usage(usages)` | 12 |
| `orchestrator/workflow/evaluated/effect_execution.py` | dispatch a `two-turn` provider node to `launch_two_turn` | 3 |
| `orchestrator/workflow/evaluated/runtime.py` | `provider_two_turn_unsupported` before `started`, beside the fork branch's session preflight | 8 |

## Tasks

Hours are working estimates for one implementer. T2 and T3 can run in parallel; T4 needs both.

### T1. Tests (4 h)

New `tests/test_provider_two_turn.py`, failing until T2 to T4 land. Stand-ins: lift the fork
branch's one-file `claude`/`codex`/`agy` stand-in into `tests/agent_session_shims.py` and give it a
per-call plan (write a valid result, an invalid one, none; exit nonzero; sleep; name another
session); every subprocess gets `closed_path(...)`. No test asserts prompt wording: bytes are
checked as equalities between the cut, the frames and what the stand-in received.

1. Compile: `:delivery :two-turn` builds a `provider` node with `delivery` and attempts (default
   2); every existing program's closed bytes and digests are unchanged (`scripts/invariants/inv.sh`).
2. Compile refusals, each with its code: no or nonliteral `:timeout-sec`; a prompt that is not a
   fragment application in place; attempts out of `1..3`; attempts with composed delivery; on an
   agent turn; with `:fork-session` or `:continue-session`.
3. The independent checker refuses a hand-edited node: `two-turn` without timeout or attempts,
   attempts on a composed node, `two-turn` on `provider_phased`.
4. A template without the capability (`claude`, `gemini`, an OMP template, a workflow template
   without `resume_command`) is refused `provider_two_turn_unsupported` before `started`: no memo
   row, no launch, no one-turn fallback.
5. Per CLI (`claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`): two launches,
   the fresh command then the resume command with the same session id; the stand-in received
   `F_task || T1`, then `F_contract || T2`; `prompt.txt` equals `T1 || T2`, which equals what the
   composed call would send; the result is committed; `usage.json` holds both turns' rows;
   `turns.json` has two entries with their projections.
6. Corrections: an invalid then a valid contract turn commits after three launches, the third
   carrying the retry frame and `T2` only; exhausting the attempts fails with the validator's code,
   and a plain `resume` runs a new attempt with a fresh session and the task again.
7. A contract turn whose stream names another session fails the attempt; no further launch.
8. Turn 1 exiting nonzero, or exiting 0 without a session id, fails the attempt; no contract turn.
9. One deadline: two turns each shorter than `:timeout-sec` but longer together fail
   `provider_timeout`; a turn is not launched with less than one second left.
10. Kills (the run killed between turns, and during the contract turn): `resume` emits
    `provider_attempt_interrupted_rerun` and runs attempt 2 with a new session; attempt 1's session
    id is never resumed.
11. A committed two-turn step makes no launch on `resume`.
12. A parallel map of two-turn calls: each item gets its own session and commit.
13. A capped run counts both turns' priced rows in `spent`.

Then `pytest --collect-only` on the new module.

### T2. Frontend and closed program (2 h, parallel with T3)

The first five rows of the footprint. Pins T1 items 1 to 3.

### T3. Registry (1 h, parallel with T2)

Session support for the two unrestricted Codex templates and `resumes_sessions`. Every built-in
template's `validate()` passes; `agy` and `claude_unrestricted_workspace` pass the predicate
unchanged.

### T4. Runtime (4 h, after T2 and T3)

The remaining footprint rows. `launch_two_turn` takes the deadline before turn 1, writes
`turns.json` before and after each launch, appends every turn to the attempt's one set of streams
and closes them with the concatenated stdout, writes one merged `usage.json`, and returns the
result path after the first valid contract turn. Pins T1 items 4 to 13. Functions stay at
complexity 12 or less; a function already over it that grows is recorded in the ledger.

### T5. Documents (2.5 h, after T4)

[Providers](../../specs/providers.md) (a section beside the phased one and a quick-reference row),
[frontend specification §22.4](../design/workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
a [drafting guide](../lisp_workflow_drafting_guide.md) recipe beside phased delivery with the
example above, a [capability matrix](../capability_status_matrix.md) row ("not run against the
real CLIs" until the probe passes), a [versioning](../../specs/versioning.md) entry under "Source
admitted without a new target", and the design's status. `python scripts/check_doc_links.py` on
every changed file.

### T6. Verification and review (2.5 h)

The T1 module, then the neighbours: phased, provider delivery, usage, spend cap, fork session,
agent sessions, parallel resume and kill, the closed-program checker. The broad sample
(`pytest -q -n 16 --dist=worksteal --sample 10`, in tmux) and the whole suite before merging to
`main`. An `orchestrator run` smoke of a one-file workflow with three two-turn calls (one per CLI
stand-in), killed between turns and resumed. The probe programs (below) compile. An independent
review of the diff by a reviewer who is not the implementer.

Total: about 16 hours.

## Order And Collisions

- After the [calls from an existing session](2026-11-29-provider-session-context-plan.md) branch
  merges: it changes `prepare_invocation`, `_prepare_provider_invocation`, `runtime.prepare_effect`,
  `typecheck_effects.py` and `check.py`, and it owns the stand-in T1 lifts.
- The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) also changes
  `launch_provider` (streams, plain calls made metered). Whichever lands second rebases T4's split
  onto the other; the capability check resolves the template through the executor's lookup, so a
  redirected plain template is judged as launched.

## Probe Tranche

Written to be approved as it stands; nothing runs before the approval is a ledger row. Live calls
are provider spend.

- **Purpose.** Show, per CLI, that a second non-interactive launch resumes the first one's session,
  keeps its context and commits the contract turn's result, and that both turns are metered.
  Measure-free figures only (exit status, ids, file digests, stream fields, usage); no quality claim.
- **What runs.** T4's branch. One `orchestrator run` of `experiments/two_turn_probe/recall.orc` per
  CLI, with the template the owner's workflows bind. The program (committed in T6, compiled, not
  run) has inputs `word` and `model` and one call
  `(provider-result providers.probe :model model :effort "low" :timeout-sec 600 :delivery :two-turn
  :prompt (remember :word word))`, returning `Recall (word String)`. The task turn names the word;
  the contract turn does not, so a correct result shows the context was kept. The prompt ends
  "Change no other files." (the fork probes' lesson). `claude.json`, `codex.json`, `agy.json` map
  `providers.probe` to `claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`.
- **Credentials.** Subscription logins only: the owner's Claude subscription; Codex's ChatGPT login
  (`codex login status` checked first); agy's Google login only on the owner's word (Q6). No API
  key: every command runs under `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u
  OPENAI_API_KEY`.
- **Setup.** `P=$(mktemp -d /tmp/ttd-probe.XXXXXX)`, `mkdir -m 700 $P/A`, `git init` in it, copy the
  probe files in; `PYTHONPATH` set to the branch checkout. `R` is `python -m orchestrator run
  recall.orc --source-root . --provider-externs-file <cli>.json`.

| Probe | Run | Must show | Cap |
| --- | --- | --- | --- |
| **T-C Claude**: `claude-haiku-5-5`, effort `low` | `R --input word=NONCE-5H2 --input model=claude-haiku-5-5 --max-cost-usd 0.10` | Exit 0; `word` committed as `NONCE-5H2`; `turns.json` with 2 entries (3 if a correction ran) and one session id; the second launch's stream names that id; `usage.json` complete with rows of every turn | 1 run, at most 3 launches, USD 0.10 priced |
| **T-X Codex**: `gpt-6-luna`, effort `low` | `R --input word=NONCE-5K8 --input model=gpt-6-luna --max-cost-usd 0.05` | The same, with one `thread_id`; the resume launch read its prompt from stdin without `-` | 1 run, at most 3 launches, USD 0.05 priced |
| **T-G agy**: `gemini-3.8-flash`, effort `low`; owner's word first | `R --input word=NONCE-5M3 --input model=gemini-3.8-flash` (Gemini has no price row, so no `--max-cost-usd`) | The same, every `conversation_id` of both launches equal | 1 run, at most 3 launches, at most 90,000 input plus cache-read tokens (read from `usage.json` afterwards; the fork probes' agy calls used 20,000 to 25,000 each) |

Total: at most 9 launches; USD 0.15 priced for T-C and T-X; T-G bounded by tokens.

- **Order and stop rules.** T-C, then T-X, then T-G. No retry. The tranche stops at the first
  failed check; a probe over its cap stops the tranche after it.
- **Fail-closed branches** (the tranche stops, T4 does not merge, the plan returns to the design):
  a contract launch names another session; the committed word differs from the input (the context
  did not carry over).
- **Fix-and-reapprove branches** (the tranche stops; a fix and a new approval row before a re-run):
  Codex's resume did not read stdin (fix: `-` after the session id in the resume command, as the
  fork branch appends it); a turn's usage is `unknown` (a metering defect, fixed before merge).
- **Approval.** T-C and T-X are within the coordinator's budget delegation (planned size, Haiku
  and the third tier, caps above); T-G also needs the owner's word on the Google login.

## What The First Slice Does Not Cover

- Re-sending only the contract turn after a crash (Q2, design D5); every interrupted call reruns
  both turns.
- Agent turns delivered in two turns; roles and prompts passed as `Prompt[T]` (Q5).
- Two turns combined with `:fork-session` or `:continue-session`.
- The turns in `report` or the dashboard (they read the attempt's one stream; `turns.json` is only
  evidence).
- A spend-cap check between turns: a capped run can overshoot by the later turns.
- OMP templates, plain `claude*` templates without session support, the typed Python frontend.
- A live probe of corrections or kills: the stand-ins cover them.

## Risks

- Codex `exec resume` reading stdin without `-` is relied on from the PQ-1a smoke on
  `codex-cli 0.162.1`; `0.172.0` help promises stdin only for `-`. Probe T-X decides it.
- A provider child can outlive a killed run (visibility plan D1), and until that plan's P2 lands,
  `resume` can start attempt 2 beside a surviving turn of attempt 1, which may rewrite output
  positions. Same risk as for every provider call today.
- Each contract turn re-reads the whole conversation; long task turns make corrections costly
  (mostly cache reads).
- The phased code `provider_phased_delivery_policy_invalid` reports two-turn errors too (design,
  harder later).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Design and plan written by a design-and-planning subagent on `claude-opus-5-5` (Opus 5.5). Deviation recorded by the coordinator: design and planning normally run on Fable 5.1 under `CLAUDE.md`'s roles; this one ran on Opus because of a usage limit. Evidence: code read at `1e17aa68` (`main`) and the fork-session branch at `ee436bd8` (its probe rows P1 to P3 read for agy and Codex behaviour); CLI help read from Claude Code `2.1.332`, `codex-cli 0.172.0`, `agy 1.5.20` (`agy` with `GEMINI_API_KEY` and `GOOGLE_API_KEY` removed); the owner's `discuss/main.orc` and `providers.json` read only; no model call, no credential file or session transcript read, nothing spent. Probe tranche proposed above; not approved. |
