"""Stage 0 with the reviewers P1 measured: the predicted Terminal-Bench 4.1 score of the evolved policy, against the
leader's 71.2 and the 75.7 a run needs to be told from it, and the pair accuracy that 75.7 needs.

    python -m experiments.harness_evolution.stage0_measured [--seeds 20] [--workers 4] [--extra NAME=ACC/N ...] > $HEVO_WORK/results/stage0_measured.txt      (also writes results/stage0_measured.json)

No model is called. Stage 0's gated loop (`stage0.one_run`: exact fitness, gate 0.1, 160 candidate evaluations) runs
on each half of each split seed with a selector of stated pair accuracy a (`simfit`'s ("acc", a): a best-of selector
right with probability a, and a failure detector of catch a and false alarm 1 - a), for a on a grid. Two pools:
`open` (no leader product; seed Opus 5.5) gives the evolved policy; `with_leader` (the leader's product an arm and the
seed) gives the leader plus selection. Each task's held-out pass probability is averaged over the seeds, as in
`stage0_report.py`; a score is the mean over the 66 tasks.

A measured reviewer (P1 part A: pair accuracy k of n) enters by propagation: each of 4,000 draws takes the accuracy
from Beta(k + 1, n - k + 1), resamples the 20 search seeds (the 66 tasks fixed, as the board scores them) and reads
the score by linear interpolation on the grid; a second set also resamples the tasks, with the leader paired on
them (a claim about tasks like these). The accuracy 75.7 needs is the grid crossing per resample. A second run (`detector` rows) keeps the
selector at the measured pair accuracy but gives every cascade the reviewer's measured catch and false alarm (P1's
S2 figures of the same reviewer), at the point estimates only.
"""
import argparse
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from experiments.harness_evolution import simfit as sf
from experiments.harness_evolution.paths import results
from experiments.harness_evolution.stage0 import SETTINGS, one_run, split, world_for

LEADER, NEEDED = 71.21, 75.7     # the leader's score; the observed score a run needs to differ from it (the study)
GRID = (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)
# P1 part A (main 4c162f169): pair accuracy, pairs, and the same reviewer's S2 catch and false alarm
MEASURED = {"astra/S2": (0.767, 60, 0.726, 0.600), "opus/S2-pair": (0.609, 64, 0.578, 0.438),
            "opus/S2": (0.586, 64, 0.578, 0.438)}
BUDGET, DRAWS = "160", 4000


def one_cell(args: tuple) -> dict:
    setting, acc, seed, fold, detector = args
    board = sf.load_board(SETTINGS[setting]["leader"])
    halves = split(board, seed)
    world = world_for(setting, acc, halves[fold], board)
    world.setting = setting
    sim = sf.simulator()
    original = sim.DetSymmetric
    if detector:      # this process only, restored below: cascades get the measured detector, selectors keep acc
        sim.DetSymmetric = lambda _a: sim.DetSensSpec(*detector)
    try:
        run = one_run(world, halves[1 - fold], "exact", "evolve", 0.1, f"{setting}|{acc}|{seed}|{fold}|exact|evolve|0.1")
    finally:
        sim.DetSymmetric = original
    found = run["budgets"].get(BUDGET) or run["budgets"][int(BUDGET)]
    return {"setting": setting, "acc": acc, "seed": seed, "detector": detector, "held_tasks": found["held_tasks"],
            "policy": found["policy"]}


def arrays(cells: list) -> dict:
    """{(setting, acc, detector): array (seeds x tasks) of held-out pass probabilities in percent}; each task is held
    out once per seed (by one of the two folds)."""
    found = defaultdict(dict)
    for c in cells:
        found[(c["setting"], c["acc"], tuple(c["detector"] or ()))].setdefault(c["seed"], {}).update(c["held_tasks"])
    out = {}
    for key, seeds in found.items():
        tasks = sorted(next(iter(seeds.values())))
        out[key] = np.array([[100 * seeds[s][t] for t in tasks] for s in sorted(seeds)])
    return out


def leader_tasks(setting: str) -> np.ndarray:
    board = sf.load_board(True)
    world = world_for("with_leader", 0.8, board.tasks, board)
    return np.array([100 * world.exact(("arm", sf.FUSION), t).y for t in sorted(board.tasks)])


def crossing(scores: np.ndarray) -> float:
    """The accuracy at which a score curve over GRID first reaches NEEDED (linear), or inf."""
    for i in range(1, len(GRID)):
        if scores[i] >= NEEDED > scores[i - 1]:
            return GRID[i - 1] + (NEEDED - scores[i - 1]) / (scores[i] - scores[i - 1]) * (GRID[i] - GRID[i - 1])
    return GRID[0] if scores[0] >= NEEDED else float("inf")


def interval(values) -> list:
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def draws(cube: np.ndarray, leader: np.ndarray, k: int, n: int, rng, new_tasks: bool) -> np.ndarray:
    """(score, score - leader) per draw: the accuracy from its Beta posterior, the seeds resampled, and (new_tasks)
    the tasks resampled with the leader paired on them. cube: grid x seeds x tasks."""
    out = []
    for a in np.clip(rng.beta(k + 1, n - k + 1, DRAWS), GRID[0], GRID[-1]):
        seeds = rng.integers(cube.shape[1], size=cube.shape[1])
        tasks = rng.integers(cube.shape[2], size=cube.shape[2]) if new_tasks else np.arange(cube.shape[2])
        curve = cube[:, seeds][:, :, tasks].mean((1, 2))
        score = float(np.interp(a, GRID, curve))
        out.append((score, score - leader[tasks].mean()))
    return np.array(out)


def needed_accuracy(cube: np.ndarray, rng, new_tasks: bool) -> dict:
    found = []
    for _ in range(DRAWS):
        seeds = rng.integers(cube.shape[1], size=cube.shape[1])
        tasks = rng.integers(cube.shape[2], size=cube.shape[2]) if new_tasks else np.arange(cube.shape[2])
        found.append(crossing(cube[:, seeds][:, :, tasks].mean((1, 2))))
    found = np.array(found)
    return {"low": float(np.percentile(found, 2.5, method="lower")), "high": float(np.percentile(found, 97.5, method="higher")),
            "not_reached": float(np.isinf(found).mean())}


def summarize(cells: list, measured: dict) -> dict:
    table, rng, out = arrays(cells), np.random.default_rng(20261210), {}
    leader = leader_tasks("with_leader")
    for setting in ("open", "with_leader"):
        cube = np.stack([table[(setting, a, ())] for a in GRID])
        curve = cube.mean((1, 2))
        out[setting] = {"grid": {str(a): float(v) for a, v in zip(GRID, curve)}, "leader": float(leader.mean()),
                        "needed_point": crossing(curve), "needed_board": needed_accuracy(cube, rng, False),
                        "needed_new": needed_accuracy(cube, rng, True), "reviewers": {}}
        for name, (acc, n, catch, fa) in measured.items():
            board, new = (draws(cube, leader, round(acc * n), n, rng, flag) for flag in (False, True))
            row = {"accuracy": acc, "n": n, "point": float(np.interp(acc, GRID, curve)),
                   "board": interval(board[:, 0]), "p_needed": float((board[:, 0] >= NEEDED).mean()),
                   "diff_board": interval(board[:, 1]), "diff_new": interval(new[:, 1])}
            if (key := (setting, acc, (catch, fa))) in table:
                row["detector_point"] = float(table[key].mean())
            out[setting]["reviewers"][name] = row
    return out


def reading(row: dict) -> str:
    low, high = row["board"]
    if low >= NEEDED:
        return "reaches 75.7"
    if high < NEEDED:
        return "below 75.7"
    return "inconclusive: the interval includes 75.7"


def fmt_needed(point, low, high, not_reached) -> str:
    show = lambda x: "above 0.95" if np.isinf(x) else f"{x:.3f}"
    return f"{show(point)} ({show(low)} to {show(high)}; not reached by 0.95 in {not_reached:.0%} of resamples)"


def report(found: dict) -> list[str]:
    lines = ["# Stage 0 with P1's measured reviewers (gated evolution, 160 evaluations, held-out over 66 tasks)", "",
             f"Leader {LEADER} (its exact score here {found['open']['leader']:.2f}); a run must observe {NEEDED} to be "
             "told from it. 'On the board': the 66 tasks fixed, as the board scores them; the interval carries the "
             "accuracy's Beta posterior and the 20 search seeds resampled. 'On new tasks': the tasks resampled as "
             "well, the leader paired on the same tasks. The measured-detector column is a point estimate.", ""]
    names = {"open": "Evolved policy (open pool, no leader product)", "with_leader": "Leader plus selection (the leader an arm)"}
    for setting, row in found.items():
        lines += [f"## {names[setting]}", "",
                  "| reviewer | pair accuracy (n) | predicted score | on the board, 95% | P(score >= 75.7) | reading | "
                  "minus 71.2: board | minus 71.2: new tasks | with its measured detector |", "| --- " * 9 + "|"]
        for name, r in row["reviewers"].items():
            det = f"{r['detector_point']:.1f}" if "detector_point" in r else "-"
            (lo, hi), (dlo, dhi), (nlo, nhi) = r["board"], r["diff_board"], r["diff_new"]
            lines.append(f"| {name} | {r['accuracy']} ({r['n']}) | {r['point']:.1f} | {lo:.1f} to {hi:.1f} | "
                         f"{r['p_needed']:.2f} | {reading(r)} | {r['point'] - LEADER:+.1f} ({dlo:+.1f} to {dhi:+.1f}) | "
                         f"{nlo:+.1f} to {nhi:+.1f} | {det} |")
        b, nw = row["needed_board"], row["needed_new"]
        lines += ["", "Score by stated accuracy: " + ", ".join(f"{a}: {v:.1f}" for a, v in row["grid"].items()), "",
                  f"Pair accuracy needed for {NEEDED}: on the board {fmt_needed(row['needed_point'], b['low'], b['high'], b['not_reached'])}; "
                  f"on new tasks {fmt_needed(row['needed_point'], nw['low'], nw['high'], nw['not_reached'])}.", ""]
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--extra", nargs="*", default=(),
                        help="more measured reviewers, NAME=ACC/N[/CATCH/FALSE_ALARM] (an ensemble, say)")
    args = parser.parse_args()
    measured = dict(MEASURED)
    for item in args.extra:
        name, spec = item.split("=")
        parts = [float(x) for x in spec.split("/")]
        measured[name] = (parts[0], int(parts[1]), *(parts[2:4] if len(parts) == 4 else (None, None)))
    jobs = [(s, a, seed, fold, None) for seed in range(args.seeds) for s in ("open", "with_leader")
            for a in GRID for fold in (0, 1)]
    jobs += [(s, acc, seed, fold, (catch, fa)) for seed in range(args.seeds) for s in ("open", "with_leader")
             for acc, _, catch, fa in measured.values() if catch is not None for fold in (0, 1)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        cells = list(pool.map(one_cell, jobs, chunksize=4))
    found = summarize(cells, measured)
    (results() / "stage0_measured.json").write_text(json.dumps({"seeds": args.seeds, "grid": GRID,
                                                                "measured": measured, "summary": found}, indent=1))
    print("\n".join(report(found)))


if __name__ == "__main__":
    sys.exit(main())
