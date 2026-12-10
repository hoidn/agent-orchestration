# Plan and apply live checks

The kits of the live checks of [agent plan and apply](../../docs/design/agent_plan_and_apply.md). The
[plan](../../docs/plans/2026-12-09-agent-plan-and-apply-plan.md) owns each check's terms, caps and
results in its ledger; this page only routes. Every kit spends only with `PLAN_APPLY_SPEND_AUTHORIZED=yes`
after its spend row, through `claude_wrapper.sh` and `codex_wrapper.sh` (launch caps, no nested
call, environment names recorded, never values). Commands are for this machine and are not copyable
examples.

| Check | Files | What it asks |
| --- | --- | --- |
| L1 | `run_l1.sh`, `jobs.json`, `plan-bindings.json`, `readout.py` | does a cheap planner write a plan the check accepts |
| L1b | `run_l1b.sh`, `jobs_l1b.json`, `plan-bindings-l1b-{haiku,luna}.json`, `readout_l1b.py` | the same on sixteen frozen jobs, two cheap planners |
| L1c | `run_l1c.sh`, `plan-bindings-l1c-{opus,astra}.json`, `readout_compare.py` | the same jobs with two strong planners, compared structurally |
| L2 | `run_l2.sh`, `plan-bindings-l2.json`, `l2_project/` | one model-written plan planned and applied |
| L3 | `run_l3.py`, `l3_direct/`, `l3_tasks.py`, `l3/` | an Opus-written plan applied, against Opus alone (`l3_direct/direct.orc`), on the check-withheld tasks of `l3/tasks.json` (study 2's screened candidates and the T1 and T2 packages audited by `l3_tasks.py` under study 2's Tasks 6 to 9), scored by the hidden sets |

Tests of the plan layer use stand-ins only (`tests/test_plan_*.py`); no kit is run by the suite.
