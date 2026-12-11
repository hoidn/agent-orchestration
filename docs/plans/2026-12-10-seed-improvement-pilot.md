# Seed improvement on development tasks

The seed-selection pilot paid for a planning call on every task. It produced the same eight pass/fail outcomes as direct Sonnet. This development pilot tests two changes in the timing of information and model spend. The existing [selection study](2026-12-10-seed-selection-plan.md) owns its eight registered arms, task split, approvals and confirmation. These prototypes use its workflow interface and existing check boundaries.

## Candidates

- **Fresh fallback.** Run direct Haiku medium. Run the agent-visible wide check on its patch. Keep a passing patch. On an ordinary failed check, reset the candidate to the seeded commit and make one independent direct Sonnet medium attempt with the original task. Keep the second patch, as direct Sonnet would, even if it ultimately fails the scorer. The fallback receives no first patch or diagnostics. This choice makes the policy replayable from paired direct observations and gives up the possibility of building on a useful partial fix.
- **Diagnostic first.** Run the same agent-visible wide check once on the untouched checkout and pass its bounded failure excerpt to one Haiku medium implementer. When the check passes, give Haiku the original task with empty notes. Always request the implementation. The original task, output contract and 2,400-second call limit match direct Haiku. The extra check costs wall time and its text can increase tokens or focus attention too narrowly on the first symptom.

## Evidence and decision

Use only the recorded FT-1 direct calls, check booleans and metered cost for the historical routing calculation. Route using the wide outcome alone, then look up the hidden result of the selected final. Charge both attempts when fallback runs. Report direct Haiku and direct Sonnet on the same tasks and isolate ordinary language changes when interpreting the result. FT-1 supplied the idea and the inputs. A replay can estimate historical routing cost and identify a possible rescue. It supplies no fresh attempt, equality of token costs across deployments or independent seed qualification.

Exercise both prototypes through the public orchestrator using ordinary local fixtures and scripted providers. For diagnostic first, test that the first call actually receives the failure from that checkout and still implements the task after a green check. A stand-in cannot establish what a real Haiku does with the excerpt.

Prioritize diagnostic first for the next independent development comparison against direct Haiku, alongside fresh fallback only where a direct Sonnet reference and budget are available. Use ordinary development tasks disjoint from FT-1 and from the search and confirmation families. Bind tasks and scoring before any attempts, pair fresh calls under the same tools and limits, and report solved tasks, regressions, completions, per-task priced cost and wall time. The pilot’s decision is whether either change merits prospective selection study entry. The existing study’s calibration and confirmation govern any seed-quality claim.

This offline work uses zero provider calls. A live comparison needs its own task list, checked oracle, evidence and spend row under the repository’s usual rules.

## Last repair in the registered programs

A read-through of the existing programs found that a successful last repair is reported as blocked by both placements of `check_repair`, while `test_first` reports success even when its last repair leaves the visible check red. Before any live seed run, make all three check their final repair and return its observed status. Verify green and red finals at the three-call limit through the public CLI. This changes the terminal report and adds at most one deterministic check. The final patch still needs independent scoring.

## Historical routing and diagnostic availability

All eight FT-1 tasks had one recorded attempt per direct model. The wide replay binds the metered readout by SHA-256. Using the first patch’s public check to route, then scoring the chosen final, gives these retrospective figures. Each row includes the cost of a failed first attempt. The five compiler and typing changes form a descriptive subset based on task subject.

| Policy | All eight, passed | Mean priced USD/task | Five language tasks, passed | Mean priced USD/task |
| --- | ---: | ---: | ---: | ---: |
| Direct Haiku | 6/8 | 0.0380 | 4/5 | 0.0362 |
| Direct Sonnet | 7/8 | 0.4169 | 4/5 | 0.4157 |
| Haiku, then fresh Sonnet on red | 7/8 | 0.1861 | 4/5 | 0.1658 |
| Direct Luna | 6/8 | 0.0269 | 4/5 | 0.0316 |
| Luna, then fresh Haiku on red | 6/8 | 0.0391 | 4/5 | 0.0409 |

The Sonnet fallback would have fired twice and recovered one historical failure. On the language subset it would have fired once and recovered none. This makes fresh fallback a candidate for reducing the cost of an all-Sonnet deployment. The direct-Haiku comparison favors testing diagnostic first. On each of the five untouched language checkouts, the bounded visible excerpt named a failing test and contained an exception, assertion difference or validation diagnostic. The five checks took 5.24 to 13.70 seconds, with median 7.05 seconds. A provider has yet to attempt a task with that excerpt supplied as the first input. [Wide replay](../../experiments/seed_select/ft1_wide_replay.json) · [Metered source on this machine](/home/ollie/ft1-work/results/readout.json) · [Joined rows and diagnostic timing](/home/ollie/seed-select-results/development/ft1-fallback/result.json) · [Reproduction script](/home/ollie/seed-select-results/development/ft1-fallback/replay.py)
