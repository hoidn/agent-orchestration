# TB reviewers P1 kit

The kit of the Terminal-Bench harness line's paid step P1, Part A: five reviewers (Opus 5.5, GPT-6.2 Astra, Gemini 4
Carbon, Haiku 5.5, GPT-6 Luna) judging public end states of leaderboard trials whose hidden-verifier result is known,
under three designs (S1 closing message, S2 saved files, S2-pair two candidates). The
[plan](../../docs/plans/2026-12-09-tb-reviewers-p1-plan.md) owns the design, the sample rule, the prompts' role, the
counting rules, the caps and the ledger; this page only routes. **Nothing here may spend until the plan's ledger holds
an approval row for the scope.** Commands are for this machine and are not copyable examples.

| File | What it is |
| --- | --- |
| `sample.py` | Eligibility, the seeded draw, the call material of each design and its digest; `freeze` writes `frozen.json` |
| `frozen.json` | The frozen sample: seed, rule, pairs in work order, smoke pairs, the S2-pair coin, ineligible end states with reasons, every material digest |
| `scanner.py` | The leak scanner run at freeze, before each launch and by the gate on each call directory as run |
| `reviews.py` | The launcher (`run`, through `run_reviews.sh` only): approval, ledger, admission, lanes, the `bwrap` mask, statuses; and `gate` (section 9) |
| `streams.py` | Reading a call's stream: the typed verdict, usage-limit, refusal and dialog patterns, reported models |
| `audit.py` | The transcript audit that marks a call `contaminated` |
| `readout.py` | Section 7's read-out from the call records (`--not-a-result` for the smoke) |
| `run_reviews.sh` | The one command: refuses without `TBP1_SPEND_AUTHORIZED=yes`, starts `reviews.py run` under `env -i`; a rehearsal mode runs stand-ins only |
| `prompts/`, `schemas/` | The three prompts and the two verdict schemas |
| `rehearsal.py` | Scope `smoke`, its gate, then `part-a` on stand-ins through the launcher, on the real sample and archives |

Tests: `tests/experiments/test_tb_reviewers.py` (stand-in CLIs and synthetic archives in
`tests/experiments/tb_reviewers_support.py`).
