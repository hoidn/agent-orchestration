# Harness evolution: the kit

Kit of the [design](../../docs/design/harness_evolution.md); the [plan](../../docs/plans/2026-12-09-harness-evolution-plan.md)
owns what is approved, the caps and the ledger. This page only routes. **Nothing here may spend except through the
two launchers, each of which refuses without its approval row in the plan's ledger.** Every other script calls no
model and no provider: harness programs run against the stand-in CLIs of `standin/` on a closed `PATH`. Commands are
for this machine and are not copyable examples.

Run from the repository root with the repository on `PYTHONPATH` (the pip-installed `orchestrator` is a stale
editable install elsewhere). Records, readouts and downloaded data are never tracked: they go under the work root,
`.tmp/pitch-2026-12-09/harness-evolution/` of the main checkout by default, or `HEVO_WORK`. The stage 0 scripts read
the harness study's simulator and coded public trials from `HEVO_STUDY` (default `tb_study/` beside the work root).

| File | What it is |
| --- | --- |
| `seeds/single.orc`, `plan_check_repair.orc`, `candidates_select.orc` | the three seed harness programs, in the stage style below; `providers.json`, `commands.json` beside them |
| `operators.py` | nine semantic operators and `crossover` over a program's source; closed tables of vendors, models, efforts, time limits |
| `search.py` | the search loop: proposals, free admission, race, paired gate, ledger, caps, stop rules, sealed held-out scoring. Standard library only; knows nothing about what a candidate is |
| `census.py`, `census_tables.py` | every mutant of every operator on every seed: compile, one stand-in run, reuse under the planner; its tables |
| `world.py`, `standin/` | the stand-in world (two task families with different responses to planning and to repair), one trial of a program in it, the stand-in CLI with scripted pass rates, the stand-in task's check and tree commands |
| `standin_loop.py` | the loop over harness programs on stand-in agents, with reuse by program identity and by neutral plans |
| `simfit.py`, `stage0.py`, `stage0_report.py`, `stage0_extra.py`, `power.py`, `stage0_power.py`, `allocation.py`, `stage0_measured.py` | stage 0 on the public Terminal-Bench 4.1 trials: composition policies as candidates, the held-out runs, the tier and family tests, the power arithmetic, what each comparison could resolve (its standard error, the smallest detectable effect, the tasks or trials 2 to 3 points need), and which allocation of trials picks the best of K candidates (equal, successive halving, top-two Thompson sampling, successive elimination) with the confirmation of a promotion |
| `proposer/` | experiment 1, the proposer smoke: `mutator.orc` (one author writes a changed program), `NOTES.md` (what the author is told about the language), a providers file per CLI, `smoke.py` (inputs, the run under its caps and ledger, the read-out), `run_proposer.sh` (the launcher), `standin.py` and `rehearsal.py` (the stand-in author and a whole rehearsal) |
| `pilot.py`, `run_pilot.sh`, `pilot_programs/`, `pilot_oracle.json`, `pilot_rehearsal.py` | experiment 2, the variance and effect pilot: the task rule and oracle check, eight programs, the run under its caps and ledger through the comparison harness's sandboxed units, the read-out, the launcher, a rehearsal on stand-ins |
| `paths.py` | where the kit, the work root and the study's data are |

Tests: `tests/experiments/test_harness_evolution_search.py`, `..._operators.py`, `..._world.py` (76; the last runs the
seeds through `python -m orchestrator run` on the stand-ins, on `closed_path(...)`), `..._proposer.py` and
`..._pilot.py` (the launchers' refusals, caps, ledger and read-out arithmetic, and a rehearsal of each on stand-ins;
about seven minutes each).

## Rerun the zero-spend numbers

| Command | Writes under the work root's `results/` | Time here, machine under load |
| --- | --- | --- |
| `python -m experiments.harness_evolution.power > $HEVO_WORK/results/power.txt` | the power arithmetic; `power.json` | 2 s |
| `python -m experiments.harness_evolution.stage0 --seeds 20 --workers 4 --settings open,with_leader` | `stage0_runs.jsonl`, one line per (setting, selectors, split seed, half) | 15 to 40 min |
| `python -m experiments.harness_evolution.stage0_report > $HEVO_WORK/results/stage0_report.txt` | the held-out tables | 1 min |
| `python -m experiments.harness_evolution.stage0_extra --seeds 20 > $HEVO_WORK/results/stage0_extra.txt` | tier transfer and family specialisation; `stage0_extra.json` | 5 min |
| `python -m experiments.harness_evolution.stage0_power > $HEVO_WORK/results/stage0_power.txt` | what each stage 0 comparison could resolve (reads `stage0_runs.jsonl`, `stage0_extra.json`, `power.json`) | 30 s |
| `python -m experiments.harness_evolution.allocation > $HEVO_WORK/results/allocation.txt` (and `--tasks 15 > .../allocation_t15.txt`) | allocation of trials among K candidates, held-out tasks; `allocation.json` (`allocation_t15.json`) | 25 to 50 min each |
| `python -m experiments.harness_evolution.stage0_measured [--extra NAME=ACC/N ...] > $HEVO_WORK/results/stage0_measured.txt` | the evolved policy and the leader plus selection at the reviewers P1 measured, against 71.2 and 75.7; the accuracy 75.7 needs; `stage0_measured.json` | 15 min |
| `python -m experiments.harness_evolution.census` | `census.json`, `census.txt` | 10 to 15 min |
| `python -m experiments.harness_evolution.census_tables > $HEVO_WORK/results/census_tables.md` | the design's two census tables | 1 s |
| `python -m experiments.harness_evolution.standin_loop --family check --workers 3` (and `--family plan`) | `standin_<family>_evolve/`: `ledger.jsonl`, `final.orc`, `summary.json`, `runs/` | 10 to 20 min each |
| `python -m experiments.harness_evolution.world plan_check_repair check00 0` | one stand-in trial, printed | 5 s |

Seeds are fixed: a rerun on the same inputs prints the same numbers (`stage0_report` prints the hashes of the
study's files it read).

## Stage style

What the operators rely on. A program outside it is not an error: an operator that does not find its pattern yields
nothing.

1. The entry is `run ((task String) (repo String)) -> Outcome`; its body is one `let*` whose bindings are the stages,
   followed by one tail expression.
2. An agent call is `(provider-result providers.<vendor> :prompt (P :task task :repo repo :notes X) :model "..."
   :effort "..." :timeout-sec N)`, settings as literals.
3. `notes` is the one context slot of every prompt: `""` or `binding.field`.
4. Roles return their own records: `Plan (summary steps)`, `Change (summary detail)`, `Fix (summary cause)`,
   `Review (ok findings)`; checks return `CheckReport (passed failing excerpt)`, the routing signal `Signal (files)`.
5. The stage that makes the change is the binding `draft`, alone or closing a candidate block (`draft-a`, `check-a`,
   `keep-a`, `back-a`, ..., `winner`, `chosen`, `draft`) as `operators.block` writes it.
6. The tail is `(variant Outcome DONE :summary draft.summary)` or the check-and-repair loop of
   `plan_check_repair.orc`.

## What is reused from `experiments/mutants/`, and what is replaced

Reused unchanged: `operators.Mutation`, `operators.apply`, the reader helpers `_head`, `_lists`, `_operand`,
`_range`; `check.compiled`, `check.read_source`, `check.outcome`, `check._committed`, `check.PROVIDER_CLASSES`.
Replaced: `model` and `effort` (per role, two Claude models) by `setting` (per call, with vendors); `rounds` (it
refuses a source that names `gpt-6-luna`) by the same edit under this kit's table; `drop_step` and `graft` by
operators that rewire. `replace_prompt` is kept for a proposing model and is not used here.

## Known limits

- The stand-in world's pass rates are stated numbers. It proves that the loop runs, records and stops correctly, and
  that it finds a family-specific harness where one exists by construction. It says nothing about real agents.
- The simulator recombines recorded trials; its own `LIMITS` apply. Selectors of stated accuracy do not exist yet.
- `standin_loop.py` does not fork (the plan's ruling 2): it reuses by program identity and by neutral plans, and adds
  up what a sound fork would have kept.
