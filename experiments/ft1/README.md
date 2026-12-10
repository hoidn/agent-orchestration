# FT-1 stage A kit

The kit of FT-1's stage A: four arms (a three-step Sonnet pipeline and single agents on Sonnet, Haiku and Luna) on
eight check-withheld tasks of seed-set study 2, each run scored by its package's hidden set. The
[plan](../../docs/plans/2026-12-09-ft1-stage-a-plan.md) owns the design, the caps, the rules and the ledger; this page
only routes. **Stage A is approved (2026-12-09, the plan's ledger); the launcher spends only under the ledger's last approval row.** Commands are for
this machine and are not copyable examples.

| File | What it is |
| --- | --- |
| `stage_a.py` | The task rule (`select`), the oracle check (`oracle`), the stage (`run`, through the launcher only) and the readout (`readout`); its docstring lists what it reuses from study 2's kit |
| `run_stage_a.sh` | The one command: refuses without `FT1_SPEND_AUTHORIZED=yes`, starts `stage_a.py run` under `env -i`; a rehearsal mode runs stand-ins only |
| `programs/pipeline.orc`, `programs/direct.orc` | The pipeline (plan, change, visible check, one repair; Sonnet `medium` as literals) and the one-call program the single agents run |
| `oracle.json` | The oracle check's record: the rule's order, the eight tasks, the screen, and per task both sides twice |
| `rehearsal.py` | The whole stage on stand-ins through the launcher, scored by the real hidden sets |

Tests: `tests/experiments/test_ft1_stage_a.py` (the rehearsal path on the smallest task among them).
