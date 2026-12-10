"""Stage 0, part 1: does evolution over composition policies hold up on held-out tasks, against a control?

    python -m experiments.harness_evolution.stage0 [--seeds 20] [--workers 4] [--out $HEVO_WORK/results/stage0_runs.jsonl]      (about 40 minutes)
    python -m experiments.harness_evolution.stage0_report          (tables from that file)

No model is called. Candidates are composition policies over the public Terminal-Bench 4.1 trials (`simfit.py`).
For each split seed the 66 tasks are cut in two halves, stratified by category; each half in turn is the search set
and the other the held-out set, so every task is held out once per seed. On the search half the loop of `search.py`
runs from a single-arm seed, as evolution and as the random-proposal control, under two fitness functions:
  exact    a candidate's fitness on a task is its exact pass probability from the five recorded trials (no trial
           noise; what remains is fitting the search tasks). Budget: candidate evaluations.
  sampled  one drawn trial per unit, as a paid evaluation would see it, with the race and the gate deciding.
           Budget: task-trials.
One run is made at the largest budget; the incumbent after each smaller budget is read from the run's own gate rows.
Each record holds, per budget, the incumbent's exact pass probability on every held-out task and its search-set
score, with the same for the baselines (the seed, the single arm that is best on the search half, the leader).

Settings (which entries are arms, the cost cap per task, the seed):
  open         the study's pool without the leader's product; USD 30; seed Opus 5.5 (Claude Code)
  leader_cost  the same pool; USD 6.02, the leader's cost; seed GPT-6.2 Sol
  with_leader  the pool and the leader's product as an arm; USD 30; seed the leader
Selectors: `measured` (the two model-free selectors and the detector as measured on the trials) or `0.8` (a
selector and detector of stated accuracy 0.8, which does not exist yet).
"""
import argparse
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from experiments.harness_evolution import simfit as sf
from experiments.harness_evolution.paths import results
from experiments.harness_evolution.search import Ledger, Problem, search

SETTINGS = {"open": {"leader": False, "cap": 30.0, "seed": sf.OPUS},
            "leader_cost": {"leader": False, "cap": sf.LEADER_COST, "seed": "ecdbb97b"},
            "with_leader": {"leader": True, "cap": 30.0, "seed": sf.FUSION}}
EXACT = {"budgets": (20, 40, 80, 160), "alphas": (1.0, 0.1), "children": 5}
SAMPLED = {"budgets": (1000, 2000, 4000, 8000), "alphas": (1.0, 0.2, 0.05), "children": 8, "passes": 8}


def split(board, seed: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Two halves of the tasks, stratified by category, the same for one seed."""
    rng, halves = random.Random(f"split|{seed}"), ([], [])
    by_category = {}
    for task in board.tasks:
        by_category.setdefault(board.category[task], []).append(task)
    flip = 0
    for category in sorted(by_category):
        tasks = by_category[category]
        rng.shuffle(tasks)
        for task in tasks:
            halves[flip].append(task)
            flip = 1 - flip
    return tuple(sorted(halves[0])), tuple(sorted(halves[1]))


def world_for(setting: str, selectors, search_tasks, board=None) -> sf.World:
    spec = SETTINGS[setting]
    board = board or sf.load_board(spec["leader"])
    extra = (sf.FUSION,) if spec["leader"] else ()
    return sf.World(board, tuple(search_tasks), selectors=selectors, pool=sf.POOL + extra, scored=sf.SCORED + extra,
                    cost_cap=spec["cap"])


def _incumbents(rows: list[dict], seed_key: str, budgets, scale: int) -> dict[int, str]:
    """The incumbent's key once `budget * scale` units were spent, per budget, from the run's gate rows."""
    found = {}
    for budget in budgets:
        current = seed_key
        for row in rows:
            if row["row"] == "gate" and row["spent"] <= budget * scale and row["promoted"]:
                current = row["finalist"]
        found[budget] = current
    return found


def _gates(rows: list[dict], world: sf.World, genomes: dict, held) -> list[dict]:
    """Per gate decision: the two candidates' exact scores on the search and held-out halves, and what was decided."""
    out = []
    for row in rows:
        if row["row"] == "gate":
            a, b = genomes[row["incumbent"]], genomes[row["finalist"]]
            out.append({"promoted": row["promoted"], "units": row["units"],
                        "search": [world.truth(a, world.search_tasks)[0], world.truth(b, world.search_tasks)[0]],
                        "held": [world.truth(a, held)[0], world.truth(b, held)[0]]})
    return out


def one_run(world: sf.World, held, fitness: str, mode: str, alpha: float, run_seed: str) -> dict:
    spec = EXACT if fitness == "exact" else SAMPLED
    seed = ("arm", SETTINGS[world.setting]["seed"])
    genomes = {sf.key(seed): seed}

    def admit(genome):
        code = world.admit(genome)
        if code is None:
            genomes[sf.key(genome)] = genome
        return code

    tasks = world.search_tasks
    if fitness == "exact":
        units, scale, race = list(tasks), len(tasks), {"n0": len(tasks), "n_max": len(tasks)}
    else:
        units = [(task, j) for j in range(spec["passes"]) for task in tasks]
        scale, race = 1, {"n0": len(tasks), "eta": 2, "n_max": len(units)}
    problem = Problem(seed=seed, key=sf.key, mutate=world.mutate, sample=world.sample, admit=admit,
                      evaluate=world.exact if fitness == "exact" else world.sampled, units=units)
    ledger = Ledger(max_units=max(spec["budgets"]) * scale)
    result = search(problem, ledger, random.Random(run_seed), mode=mode, generations=10 ** 6,
                    children=spec["children"], alpha=alpha, **race)
    refused = {}
    for row in ledger.rows:
        if row["row"] == "refused":
            refused[row["code"]] = refused.get(row["code"], 0) + 1
    at = _incumbents(ledger.rows, sf.key(seed), spec["budgets"], scale)
    return {"fitness": fitness, "mode": mode, "alpha": alpha, "stopped": result["stopped"], "refused": refused,
            "proposed_admitted": len(genomes) - 1,
            "gates": _gates(ledger.rows, world, genomes, held),
            "budgets": {budget: {"policy": sf.describe(genomes[k], world.board),
                                 "search": world.truth(genomes[k], tasks),
                                 "held": world.truth(genomes[k], held),
                                 "held_tasks": {t: world.exact(genomes[k], t).y for t in held}}
                        for budget, k in at.items()}}


def one_cell(args: tuple) -> dict:
    """Every run of one (setting, selectors, split seed, fold), with the fold's baselines."""
    setting, selectors, seed, fold = args
    board = sf.load_board(SETTINGS[setting]["leader"])
    halves = split(board, seed)
    search_tasks, held = halves[fold], halves[1 - fold]
    world = world_for(setting, selectors, search_tasks, board)
    world.setting = setting
    arms = {row: world.truth(("arm", row), search_tasks) for row in world.pool}
    best_arm = max((row for row in arms if arms[row][1] <= world.cost_cap), key=lambda row: arms[row][0])
    baselines = {name: {"search": world.truth(("arm", row), search_tasks), "held": world.truth(("arm", row), held),
                        "held_tasks": {t: world.exact(("arm", row), t).y for t in held}, "row": row}
                 for name, row in (("seed", SETTINGS[setting]["seed"]), ("best_arm", best_arm), ("leader", sf.FUSION))}
    runs = [one_run(world, held, fitness, mode, alpha, f"{setting}|{selectors}|{seed}|{fold}|{fitness}|{mode}|{alpha}")
            for fitness, spec in (("exact", EXACT), ("sampled", SAMPLED))
            for mode in ("evolve", "random") for alpha in spec["alphas"]]
    return {"setting": setting, "selectors": selectors, "seed": seed, "fold": fold, "baselines": baselines, "runs": runs}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--settings", default="open,leader_cost,with_leader")
    parser.add_argument("--out", type=Path, default=results() / "stage0_runs.jsonl")
    args = parser.parse_args()
    # Seed by seed, so a run that is stopped early leaves whole seeds for every setting.
    cells = [(setting, selectors, seed, fold) for seed in range(args.seeds) for setting in args.settings.split(",")
             for selectors in ("measured", 0.8) for fold in (0, 1)]
    args.out.write_text(json.dumps({"header": {"exact": EXACT, "sampled": SAMPLED, "seeds": args.seeds}}) + "\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool, args.out.open("a") as out:
        for i, record in enumerate(pool.map(one_cell, cells), 1):      # one line per cell, as it finishes
            out.write(json.dumps(record) + "\n")
            out.flush()
            print(f"{i}/{len(cells)} {record['setting']} {record['selectors']} seed {record['seed']} fold {record['fold']}",
                  flush=True)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
