"""Stage 0, part 3: which allocation of trials picks the best of K candidates, on the public trials, held-out tasks.

    python -m experiments.harness_evolution.allocation [--seeds 20] [--reps 20] [--workers 4] [--tasks 15] [--screen] > $HEVO_WORK/results/allocation[_t15][_screen].txt      (also writes the .json; 25 minutes, the screen about an hour)

No model is called. For each split seed and half (`stage0.split`), K admitted candidates are drawn in the simulator
world of `simfit.py` (the `open` pool; selectors `measured` or a stated accuracy 0.8): `children`, K distinct one-edit
children of the seed (one generation of stage 1's search, K = 6), or `distinct`, K independent random policies (the
benchmark pilot's few hand-chosen arms, K = 3 and 4). A rule spends N trials on the search half; a trial runs one
candidate on one task drawn uniformly from the search half (tasks are sampled as well as arms) and is a Bernoulli
draw of that candidate's exact pass probability on that task. The rule then names one candidate. The truly best
candidate is the one with the highest exact pass rate on the held-out half. Rules:

  equal     round robin: every candidate on the same drawn task, N / K tasks each (paired)
  halving   successive halving, the kit's race (`search._race`): ceil(log2 K) rounds, each with an equal share of N
            spread over the survivors on the same drawn tasks; the better half goes on
  ttts      top-two Thompson sampling (Russo 2016), paired: Beta(1, 1) priors on each candidate's pass rate; each step
            draws a task, a leader from the posterior and a challenger (the posterior's best among redraws that do not
            name the leader), and runs both on that task; names the highest posterior mean
  elim      successive elimination (Even-Dar et al. 2006) at delta 0.1: every survivor on the same drawn task each
            round; a candidate whose upper Hoeffding bound falls under the best lower bound is dropped; names the best
            survivor's mean

Reported per (world, candidates, K, rule, N), over splits and repetitions: P(the truly best is named); P(the named
one is more than 2 points worse on held-out tasks); the named one's in-race estimate minus its held-out pass rate
(optimism) and minus its search-half pass rate (the part due to selection alone); and the ceiling a rule with
unlimited trials reaches, P(best on the search half is best on the held-out half). Then the confirmation of a
promotion on fresh trials: a fixed-sample paired test sized beforehand against a betting confidence sequence
(Waudby-Smith and Ramdas 2023, predictable plug-in), both at one-sided 0.1, on the truly best child against the seed.
"""
import argparse
import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from statistics import NormalDist, fmean

import numpy as np

from experiments.harness_evolution import simfit as sf
from experiments.harness_evolution.paths import results
from experiments.harness_evolution.stage0 import SETTINGS, split, world_for

GRID = (48, 96, 192, 384, 768, 1536, 3072, 6144)     # total trials; divisible by 3, 4 and 6
SCHEMES = (("children", 6), ("distinct", 3), ("distinct", 4))
SCREEN = {"grid": (200, 400, 800, 1600, 3200, 6400, 12800),        # --screen: a screen of 20 to 50 candidates
          "schemes": (("children", 20), ("children", 50), ("distinct", 20), ("distinct", 50))}
RULES = ("equal", "halving", "ttts", "elim")
WORSE = 2.0          # points: "more than 2 points worse"
ALPHA, POWER, TARGET = 0.1, 0.8, 0.10      # the gate's level; the confirmation's power; its effect, as a rate
DELTA = 0.1          # successive elimination's confidence


def candidates(world: sf.World, scheme: str, k: int, rng: random.Random) -> list:
    seed = ("arm", SETTINGS["open"]["seed"])
    found, seen = [], {sf.key(seed)}
    for _ in range(400 * k):
        if len(found) == k:
            break
        g = world.mutate(seed, rng) if scheme == "children" else world.sample(rng)
        if world.admit(g) is None and sf.key(g) not in seen:
            seen.add(sf.key(g))
            found.append(g)
    return found


# --- the rules: each takes P (candidates x search tasks, pass probabilities), a budget and a numpy generator and
# returns (named index, its in-race estimate). Anytime rules return one answer per budget of the grid.

def _draw(P, arms, task, g):
    return (g.random(len(arms)) < P[arms, task]).astype(float)


def equal(P, budgets, g):
    k, n_tasks = P.shape
    s, n, out, spent = np.zeros(k), 0, {}, 0
    for budget in budgets:
        while spent + k <= budget:
            s += _draw(P, np.arange(k), g.integers(n_tasks), g)
            n, spent = n + 1, spent + k
        means = s / n
        out[budget] = (int(np.argmax(means)), float(means.max()))
    return out


def halving(P, budget, g):
    k, n_tasks = P.shape
    alive, rounds = np.arange(k), math.ceil(math.log2(k))
    s, n = np.zeros(k), np.zeros(k)
    for _ in range(rounds):
        units = max(1, budget // rounds // len(alive))
        for _ in range(units):
            s[alive] += _draw(P, alive, g.integers(n_tasks), g)
            n[alive] += 1
        means = s[alive] / n[alive]
        alive = alive[np.argsort(-means, kind="stable")[:max(1, len(alive) // 2)]]
    best = int(alive[0])
    return best, float(s[best] / n[best])


def _challenger(a, b, leader, g, tries=50):
    for _ in range(tries):
        theta = g.beta(a, b)
        if (j := int(np.argmax(theta))) != leader:
            return j
    theta[leader] = -1.0
    return int(np.argmax(theta))


def ttts(P, budgets, g):
    k, n_tasks = P.shape
    a, b, out, spent = np.ones(k), np.ones(k), {}, 0
    for budget in budgets:
        while spent + 2 <= budget:
            leader = int(np.argmax(g.beta(a, b)))
            pair = np.array([leader, _challenger(a, b, leader, g)])
            y = _draw(P, pair, g.integers(n_tasks), g)
            a[pair] += y
            b[pair] += 1 - y
            spent += 2
        mean = a / (a + b)
        out[budget] = (int(np.argmax(mean)), float(mean.max()))
    return out


def elim(P, budgets, g):
    k, n_tasks = P.shape
    alive, s, n, out, spent = np.arange(k), np.zeros(k), 0, {}, 0
    for budget in budgets:
        while len(alive) > 1 and spent + len(alive) <= budget:
            s[alive] += _draw(P, alive, g.integers(n_tasks), g)
            n, spent = n + 1, spent + len(alive)
            half = math.sqrt(math.log(4 * k * n * n / DELTA) / (2 * n))
            means = s[alive] / n
            alive = alive[means + half >= means.max() - half]
        means = s[alive] / max(n, 1)
        best = int(alive[int(np.argmax(means))])
        out[budget] = (best, float(s[best] / max(n, 1)))
    return out


def run_rules(P, g) -> dict:
    found = {"equal": equal(P, GRID, g), "ttts": ttts(P, GRID, g), "elim": elim(P, GRID, g)}
    found["halving"] = {budget: halving(P, budget, g) for budget in GRID}
    return found


# --- confirmation on fresh trials -----------------------------------------------------------------------------------

def fixed_n(sd: float, effect: float = TARGET) -> int:
    z = NormalDist().inv_cdf(1 - ALPHA) + NormalDist().inv_cdf(POWER)
    return math.ceil((z * sd / effect) ** 2)


def fixed_test(d: np.ndarray) -> bool:
    """One-sided paired z-test at ALPHA on the differences d (the gate's question at a frozen size)."""
    sd = d.std(ddof=1) or 1.0
    return d.mean() / (sd / math.sqrt(len(d))) > NormalDist().inv_cdf(1 - ALPHA)


def betting_stop(d: np.ndarray) -> int | None:
    """First n at which the predictable plug-in betting wealth for H0: E[d] <= 0 (d in [-1, 1]) reaches 1/ALPHA,
    or None. Valid at any stopping time (Ville's inequality)."""
    wealth, total, sq, threshold = 1.0, 0.0, 0.25, 1 / ALPHA
    for t, x in enumerate(d, 1):
        var = (sq + 0.25) / (t + 1)
        lam = min(0.5, math.sqrt(2 * math.log(1 / ALPHA) / (var * t * math.log(t + 1))))
        wealth *= 1 + lam * x
        if wealth >= threshold:
            return t
        total += x
        sq += (x - total / t) ** 2
    return None


def confirmation(p_new: np.ndarray, p_old: np.ndarray, g, reps: int) -> dict:
    """The truly better candidate against the seed on fresh paired trials over the tasks `p_*` (rates per task)."""
    effect = float((p_new - p_old).mean())
    def diffs(n):
        tasks = g.integers(len(p_new), size=n)
        return (g.random(n) < p_new[tasks]).astype(float) - (g.random(n) < p_old[tasks])
    sd = float(diffs(4000).std())
    n = fixed_n(sd)
    stops = [betting_stop(diffs(3 * n)) for _ in range(reps)]
    return {"effect": effect, "sd": sd, "n_fixed": n,
            "fixed_power": fmean(fixed_test(diffs(n)) for _ in range(reps)),
            "cs_power_at_n": fmean(s is not None and s <= n for s in stops),
            "cs_power_at_3n": fmean(s is not None for s in stops),
            "cs_median_stop": float(np.median([s if s is not None else 3 * n for s in stops]))}


# --- one split -------------------------------------------------------------------------------------------------------

def one_cell(args: tuple) -> dict:
    selectors, seed, fold, reps, n_tasks = args
    board = sf.load_board(False)
    halves = split(board, seed)
    search_tasks, held = halves[fold], halves[1 - fold]
    world = world_for("open", selectors, search_tasks, board)
    if n_tasks:      # the race sees only these search tasks (the benchmark pilot's 15, say); admission is unchanged
        search_tasks = tuple(random.Random(f"subset|{seed}|{fold}").sample(search_tasks, n_tasks))
    rng, g = random.Random(f"alloc|{selectors}|{seed}|{fold}"), np.random.default_rng([seed, fold, int(selectors != "measured")])
    out = []
    for scheme, k in SCHEMES:
        arms = candidates(world, scheme, k, rng)
        if len(arms) < k:
            continue
        P = np.array([[world.outcome(a, t)[0] for t in search_tasks] for a in arms])
        H = np.array([[world.outcome(a, t)[0] for t in held] for a in arms])
        truth_s, truth_h = 100 * P.mean(1), 100 * H.mean(1)
        picks = [run_rules(P, g) for _ in range(reps)]
        row = {"scheme": scheme, "k": k, "truth_s": truth_s.tolist(), "truth_h": truth_h.tolist(),
               "ceiling": bool(truth_h[np.argmax(truth_s)] == truth_h.max()),
               "picks": {rule: {b: [p[rule][b] for p in picks] for b in GRID} for rule in RULES}}
        if scheme == "children":
            seed_p = np.array([world.outcome(("arm", SETTINGS["open"]["seed"]), t)[0] for t in search_tasks])
            best = int(np.argmax(truth_s))
            if truth_s[best] - 100 * seed_p.mean() >= WORSE:
                row["confirm"] = confirmation(P[best], seed_p, g, reps)
            row["null"] = confirmation(seed_p, seed_p, g, reps)
        out.append(row)
    return {"selectors": selectors, "seed": seed, "fold": fold, "schemes": out}


# --- the summary -----------------------------------------------------------------------------------------------------

def summarize(cells: list) -> dict:
    table = {}
    for cell in cells:
        for row in cell["schemes"]:
            th, ts = np.array(row["truth_h"]), np.array(row["truth_s"])
            key = (str(cell["selectors"]), row["scheme"], row["k"])
            entry = table.setdefault(key, {"ceiling": [], "spread": [], "rules": {}})
            entry["ceiling"].append(row["ceiling"])
            entry["spread"].append(float(th.max() - np.sort(th)[-2]))
            for rule, by_budget in row["picks"].items():
                for budget, picks in by_budget.items():
                    acc = entry["rules"].setdefault(rule, {}).setdefault(int(budget), [])
                    acc += [(th[i] == th.max(), th.max() - th[i] > WORSE, 100 * est - th[i], 100 * est - ts[i],
                             ts[i] == ts.max(), ts.max() - ts[i] > WORSE) for i, est in picks]
    found = {}
    for key, entry in table.items():
        rules = {rule: {b: dict(zip(("correct", "worse2", "optimism_held", "optimism_search", "correct_s", "worse2_s"),
                                    (float(np.mean([v[j] for v in vals])) for j in range(6))))
                        for b, vals in sorted(by.items())} for rule, by in entry["rules"].items()}
        found["|".join(map(str, key))] = {"cells": len(entry["ceiling"]), "ceiling": float(np.mean(entry["ceiling"])),
                                          "gap_best_second": float(np.median(entry["spread"])), "rules": rules}
    return found


def needed(by_budget: dict, test) -> int | None:
    return next((b for b, v in sorted(by_budget.items()) if test(v)), None)


def confirm_summary(cells: list) -> dict:
    out = {}
    for selectors in sorted({str(c["selectors"]) for c in cells}):
        rows = [r for c in cells if str(c["selectors"]) == selectors for r in c["schemes"] if r["scheme"] == "children"]
        conf, null = [r["confirm"] for r in rows if "confirm" in r], [r["null"] for r in rows]
        if conf:
            out[selectors] = {"pairs": len(conf), **{k: float(np.mean([c[k] for c in conf])) for k in conf[0]},
                              "null_fixed_rate": float(np.mean([c["fixed_power"] for c in null])),
                              "null_cs_rate_at_3n": float(np.mean([c["cs_power_at_3n"] for c in null]))}
    return out


def report(found: dict, confirm: dict) -> list[str]:
    lines = ["# Allocation of trials to pick the best of K candidates (stage 0 simulator, held-out tasks)", "",
             f"Truly best: highest exact pass rate on the held-out half. N: total trials on the search half. "
             f"'worse': P(named candidate > {WORSE:g} points worse on held-out). Optimism: in-race estimate minus "
             "held-out rate (minus search-half rate), points. 'Ceiling': P(best on search half = best on held-out).", ""]
    for key, entry in found.items():
        lines += [f"## {key}: {entry['cells']} splits; ceiling {entry['ceiling']:.2f}; median gap best - second on "
                  f"held-out {entry['gap_best_second']:.1f} points", "",
                  "| rule | held-out: N for P(best) >= 0.8; for P(worse) <= 0.1 | search half: the same | "
                  + " | ".join(f"N={b}" for b in GRID) + " |",
                  "| --- | --- | --- | " + " | ".join("---" for _ in GRID) + " |"]
        for rule in RULES:
            by = entry["rules"][rule]
            cells = [f"{v['correct']:.2f} / {v['worse2']:.2f}; {v['correct_s']:.2f} / {v['worse2_s']:.2f}; "
                     f"{v['optimism_held']:+.1f} ({v['optimism_search']:+.1f})" for v in (by[b] for b in GRID)]
            lines.append(f"| {rule} | {needed(by, lambda v: v['correct'] >= 0.8) or '> max'}; "
                         f"{needed(by, lambda v: v['worse2'] <= 0.1) or '> max'} | "
                         f"{needed(by, lambda v: v['correct_s'] >= 0.8) or '> max'}; "
                         f"{needed(by, lambda v: v['worse2_s'] <= 0.1) or '> max'} | " + " | ".join(cells) + " |")
        lines += ["", "Cells: held-out P(best) / P(worse); search-half P(best) / P(worse); optimism against the "
                      "held-out rate (against the search-half rate).", ""]
    lines += ["## Confirming a promotion on fresh trials (truly best child against the seed, one-sided 0.1)", "",
              f"Fixed sample sized for a {100 * TARGET:g}-point effect at power {POWER:g}; the betting sequence runs "
              "to three times that size.", "",
              "| selectors | pairs | mean effect | sd of a paired difference | fixed n | fixed power | CS power by n | "
              "CS power by 3n | CS median stop | false promotions: fixed / CS |", "| --- " * 10 + "|"]
    for sel, c in confirm.items():
        lines.append(f"| {sel} | {c['pairs']} | {100 * c['effect']:+.1f} | {c['sd']:.2f} | {c['n_fixed']:.0f} | "
                     f"{c['fixed_power']:.2f} | {c['cs_power_at_n']:.2f} | {c['cs_power_at_3n']:.2f} | "
                     f"{c['cs_median_stop']:.0f} | {c['null_fixed_rate']:.2f} / {c['null_cs_rate_at_3n']:.2f} |")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--reps", type=int, default=20)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--tasks", type=int, default=0, help="race on this many of the search half's tasks")
    parser.add_argument("--screen", action="store_true", help="K = 20 and 50 (stage 1's screen) on a longer grid")
    args = parser.parse_args()
    global GRID, SCHEMES
    if args.screen:      # module constants the forked workers inherit
        GRID, SCHEMES = SCREEN["grid"], SCREEN["schemes"]
    jobs = [(sel, seed, fold, args.reps, args.tasks) for seed in range(args.seeds) for sel in ("measured", 0.8) for fold in (0, 1)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        cells = list(pool.map(one_cell, jobs))
    found, confirm = summarize(cells), confirm_summary(cells)
    (results() / f"allocation{'_t%d' % args.tasks if args.tasks else ''}{'_screen' if args.screen else ''}.json").write_text(json.dumps({
        "seeds": args.seeds, "reps": args.reps, "tasks": args.tasks, "grid": GRID,
                                                           "summary": found, "confirm": confirm}, indent=1))
    print("\n".join(report(found, confirm)))


if __name__ == "__main__":
    sys.exit(main())
