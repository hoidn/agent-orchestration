"""Stage 0, part 2: two more free tests on the public Terminal-Bench 4.1 trials. No model is called.

    python -m experiments.harness_evolution.stage0_extra [--seeds 20] > $HEVO_WORK/results/stage0_extra.txt      (also writes results/stage0_extra.json)

TIERS. Do rankings of harness structures carry over from cheap models to strong ones? A structure is a composition
over three vendor slots (Claude Code, Codex, Antigravity): one attempt, best of two or three, a cascade of two or
three; 55 structures, each with a selector or detector of stated accuracy 0.8 at every tier (an assumption: the
selector is held equal across tiers). Each structure is scored at three tiers, a slot being filled by that vendor's
entry of the tier. Reported per pair of tiers: the rank correlation of the 55 scores; the strong-tier score of the
structure that is best at the cheaper tier against the best strong-tier score (the regret of searching cheap); and
the same with each structure named by role instead of vendor (slot 1 is the tier's strongest single entry, 3 its
weakest). Intervals: tasks resampled.

FAMILIES. Is specialisation to a task family visible? Two families from the board's categories: X = Software and
Operations (27 tasks), Y = Science and ML (25 tasks). Each family is cut in halves (search, held-out) per seed; the
loop of `search.py` (exact fitness, the gate at 0.1, 80 candidate evaluations, no router) runs on X's search half, on
Y's, and on their union (the generalist); each result is scored on both held-out halves. Specialisation is the
contrast [X-policy on X + Y-policy on Y] - [X-policy on Y + Y-policy on X], in points, over 2; a generalist gain is
the generalist against the seed on both. The same contrast is given for the simplest specialist there is, the single
entry that is best on a family's search half.
"""
import argparse
import json
import random
import statistics
import sys
from itertools import combinations_with_replacement, product
from pathlib import Path

from experiments.harness_evolution import simfit as sf
from experiments.harness_evolution.paths import results
from experiments.harness_evolution.search import Ledger, Problem, search

TIERS = {"cheap": {"C": "968da0aa", "O": "d717d657", "G": "5492a962"},      # Haiku 5.5, GPT-6 Luna, Gemini 4 Hydrogen
         "mid": {"C": "cf669033", "O": "ecdbb97b", "G": "aff443fe"},        # Sonnet 5.5, GPT-6.2 Sol, Gemini 4 Neon
         "strong": {"C": sf.OPUS, "O": sf.ASTRA62, "G": sf.CARBON}}         # Opus 5.5, GPT-6.2 Astra, Gemini 4 Carbon
ACC = ("acc", 0.8)
FAMILIES = {"X": ("Software", "Operations"), "Y": ("Science", "ML")}


def structures() -> dict[str, tuple]:
    """name -> (shape, slots): every structure over the three vendor slots."""
    out = {}
    for k in (1, 2, 3):
        for slots in combinations_with_replacement("COG", k):
            out[("best" if k > 1 else "one") + ":" + "".join(slots)] = ("one" if k == 1 else f"best{k}", slots)
    for k in (2, 3):
        for slots in product("COG", repeat=k):
            out["casc:" + "".join(slots)] = (f"casc{k}", slots)
    return out


def genome(shape: str, slots, tier: dict):
    arms = [("arm", tier[s]) for s in slots]
    if shape == "one":
        return arms[0]
    if shape.startswith("best"):
        return ("best", ACC, tuple(arms))
    tail = arms[-1]
    for arm in reversed(arms[:-1]):
        tail = ("casc", ACC, arm, tail)
    return tail


def spearman(a, b) -> float:
    rank = lambda v: [sorted(v).index(x) + (v.count(x) - 1) / 2 for x in v]
    ra, rb = rank(list(a)), rank(list(b))
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else float("nan")


def by_strength(scores: dict, names: list, shapes: dict) -> dict:
    """The same scores keyed by role, not vendor: each slot renamed 1, 2, 3 by its vendor's single-attempt score at
    this tier (1 = strongest), so "the strongest drafts, the second takes over" is one structure at every tier."""
    order = sorted("COG", key=lambda s: -scores["one:" + s])
    rank = {slot: str(i + 1) for i, slot in enumerate(order)}
    relabel = lambda n: (shapes[n][0], tuple(sorted(rank[s] for s in shapes[n][1])) if shapes[n][0].startswith("best")
                         else tuple(rank[s] for s in shapes[n][1]))
    return {relabel(n): scores[n] for n in names}


def tier_stats(per_task: dict, names: list, shapes: dict, tasks: list, low: str, high: str) -> dict:
    score = lambda tier, name: statistics.fmean(per_task[tier][name][t] for t in tasks)
    lo, hi = {n: score(low, n) for n in names}, {n: score(high, n) for n in names}
    pick = max(names, key=lo.get)
    rlo, rhi = by_strength(lo, names, shapes), by_strength(hi, names, shapes)
    roles = sorted(rlo)
    role_pick = max(roles, key=rlo.get)
    pairs = [(a, b) for i, a in enumerate(roles) for b in roles[i + 1:] if abs(rlo[a] - rlo[b]) >= 0.03]
    by_shape = lambda s, d: max(d[n] for n in names if shapes[n][0] == s)
    kinds = sorted({shapes[n][0] for n in names})
    shape_pick = max(kinds, key=lambda s: by_shape(s, lo))
    rho, role_rho = spearman([lo[n] for n in names], [hi[n] for n in names]), spearman([rlo[r] for r in roles], [rhi[r] for r in roles])
    return {"rho": rho, "role_rho": role_rho, "rho_gain": role_rho - rho,      # rho_gain: by role less by vendor, paired
            "regret": 100 * (max(hi.values()) - hi[pick]),
            "gain_kept": 100 * (hi[pick] - max(hi[n] for n in names if shapes[n][0] == "one")),
            "shape_regret": 100 * (max(hi.values()) - by_shape(shape_pick, hi)),
            "shape_rho": spearman([by_shape(s, lo) for s in kinds], [by_shape(s, hi) for s in kinds]),
            "role_regret": 100 * (max(rhi.values()) - rhi[role_pick]),
            "role_sign": 100 * statistics.fmean((rlo[a] > rlo[b]) == (rhi[a] > rhi[b]) for a, b in pairs) if pairs else float("nan"),
            "pick": pick, "best_high": max(names, key=hi.get),
            "role_pick": role_pick[0] + ":" + "".join(role_pick[1]),
            "role_best": (lambda r: r[0] + ":" + "".join(r[1]))(max(roles, key=rhi.get))}


def tiers_test(board, boots: int = 500) -> dict:
    world = sf.World(board, tuple(board.tasks), selectors=0.8, cost_cap=1e9)
    shapes = structures()
    names = sorted(shapes)
    per_task = {tier: {n: {t: world.exact(genome(*shapes[n], rows), t).y for t in board.tasks} for n in names}
                for tier, rows in TIERS.items()}
    rng, out = random.Random(0), {}
    for low, high in (("cheap", "strong"), ("mid", "strong"), ("cheap", "mid")):
        point = tier_stats(per_task, names, shapes, board.tasks, low, high)
        draws = [tier_stats(per_task, names, shapes, [rng.choice(board.tasks) for _ in board.tasks], low, high)
                 for _ in range(boots)]
        ci = lambda k: [sorted(d[k] for d in draws)[int(q * boots)] for q in (0.025, 0.975)]
        out[f"{low}->{high}"] = {**point, **{f"{k}_ci": ci(k) for k in (
            "rho", "regret", "gain_kept", "shape_regret", "shape_rho", "role_rho", "role_regret", "role_sign", "rho_gain")}}
    out["tier_scores"] = {tier: {s: 100 * statistics.fmean(per_task[tier]["one:" + s].values()) for s in "COG"} for tier in TIERS}
    return out


def halves(tasks: list, rng: random.Random) -> tuple[list, list]:
    tasks = sorted(tasks)
    rng.shuffle(tasks)
    return sorted(tasks[::2]), sorted(tasks[1::2])


def evolve(board, tasks, selectors, seed_text: str, routes: bool = False):
    world = sf.World(board, tuple(tasks), selectors=selectors, routes=routes)
    start = ("arm", sf.OPUS)
    problem = Problem(seed=start, key=sf.key, mutate=world.mutate, sample=world.sample, admit=world.admit,
                      evaluate=world.exact, units=list(tasks))
    result = search(problem, Ledger(max_units=80 * len(tasks)), random.Random(seed_text), generations=10 ** 6, children=5,
                    n0=len(tasks), n_max=len(tasks), alpha=0.1)
    return result["incumbent"]


def over_tasks(held: dict, a, b) -> dict:
    """The contrast ½[(a_X on X − b_X on X) + (a_Y on Y − b_Y on Y)] with the tasks as the sample: each task carries
    its difference in pass probability averaged over the splits that hold it out, and the standard error comes from
    the variance of those differences across the tasks of each family. `a` and `b` name a policy per family."""
    d = {f: [100 * (statistics.fmean(v[a[f]]) - statistics.fmean(v[b[f]])) for v in held[f].values()] for f in held}
    return {"mean_tasks": statistics.fmean(statistics.fmean(v) for v in d.values()),
            "se_tasks": sum(statistics.variance(v) / len(v) for v in d.values()) ** 0.5 / len(d),
            "sd_tasks": {f: statistics.stdev(v) for f, v in d.items()}}


def families_test(board, seeds: int, selectors) -> dict:
    fam = {name: [t for t in board.tasks if board.category[t] in cats] for name, cats in FAMILIES.items()}
    world = sf.World(board, tuple(board.tasks), selectors=selectors)
    rows, per_task = [], {f: {} for f in fam}      # per_task: family -> task -> policy -> held-out pass probabilities
    for seed in range(seeds):
        rng = random.Random(f"families|{seed}")
        cut = {name: halves(tasks, rng) for name, tasks in fam.items()}
        for fold in (0, 1):
            search_set = {n: cut[n][fold] for n in fam}
            held = {n: cut[n][1 - fold] for n in fam}
            union = search_set["X"] + search_set["Y"]
            tag = f"{selectors}|{seed}|{fold}"
            policies = {"X": evolve(board, search_set["X"], selectors, tag + "|X"),
                        "Y": evolve(board, search_set["Y"], selectors, tag + "|Y"),
                        "G": evolve(board, union, selectors, tag + "|G"),
                        "G+router": evolve(board, union, selectors, tag + "|GR", routes=True),
                        "seed": ("arm", sf.OPUS)}
            arm_best = lambda tasks: max(sf.POOL, key=lambda r: world.truth(("arm", r), tasks)[0])
            policies.update({"armX": ("arm", arm_best(search_set["X"])), "armY": ("arm", arm_best(search_set["Y"])),
                             "armG": ("arm", arm_best(union))})
            rows.append({name: {f: world.truth(g, held[f])[0] for f in fam} for name, g in policies.items()})
            for f in fam:
                for task in held[f]:
                    for name, g in policies.items():
                        per_task[f].setdefault(task, {}).setdefault(name, []).append(world.exact(g, task).y)
    mean = lambda name, f: statistics.fmean(r[name][f] for r in rows)
    contrast = lambda a, b: [((r[a]["X"] + r[b]["Y"]) - (r[a]["Y"] + r[b]["X"])) / 2 for r in rows]
    spread = lambda v: {"mean": statistics.fmean(v), "se": statistics.stdev(v) / len(v) ** 0.5,
                        "share_positive": statistics.fmean(x > 0 for x in v)}
    same = lambda name: {f: name for f in fam}
    tasks = lambda a, b: over_tasks(per_task, a, b)
    return {"sizes": {n: len(t) for n, t in fam.items()}, "splits": len(rows),
            "held_out_scores": {name: {f: mean(name, f) for f in fam} for name in rows[0]},
            "specialisation_evolved": spread(contrast("X", "Y")) | tasks({"X": "X", "Y": "Y"}, {"X": "Y", "Y": "X"}),
            "specialisation_best_arm": spread(contrast("armX", "armY"))
            | tasks({"X": "armX", "Y": "armY"}, {"X": "armY", "Y": "armX"}),
            "specialist_minus_generalist": spread([(r["X"]["X"] + r["Y"]["Y"] - r["G"]["X"] - r["G"]["Y"]) / 2 for r in rows])
            | tasks({"X": "X", "Y": "Y"}, same("G")),
            "generalist_minus_seed": spread([(r["G"]["X"] + r["G"]["Y"] - r["seed"]["X"] - r["seed"]["Y"]) / 2 for r in rows])
            | tasks(same("G"), same("seed")),
            "router_minus_generalist": spread([(r["G+router"]["X"] + r["G+router"]["Y"] - r["G"]["X"] - r["G"]["Y"]) / 2 for r in rows])
            | tasks(same("G+router"), same("G"))}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    args = parser.parse_args()
    board = sf.load_board()
    out = {"tiers": tiers_test(board), "families": {str(s): families_test(board, args.seeds, s) for s in (0.8, "measured")}}
    (results() / "stage0_extra.json").write_text(json.dumps(out, indent=1))
    print("# Stage 0, part 2\n\n## Tiers: do structure rankings carry over?\n")
    print("Single-slot scores by tier (Claude Code, Codex, Antigravity): " + "; ".join(
        f"{tier} {v['C']:.1f}/{v['O']:.1f}/{v['G']:.1f}" for tier, v in out["tiers"]["tier_scores"].items()) + "\n")
    print("Structures named by vendor (C Claude Code, O Codex, G Antigravity):\n")
    print("| searched at -> used at | rank correlation, 55 structures | regret at the upper tier, points | gain kept over the best single slot, points | picked | best at the upper tier |")
    print("|---|---|---|---|---|---|")
    pairs = {pair: r for pair, r in out["tiers"].items() if pair != "tier_scores"}
    f = lambda r, k: f"{r[k]:.2f} ({r[k + '_ci'][0]:.2f} to {r[k + '_ci'][1]:.2f})"
    for pair, r in pairs.items():
        print(f"| {pair} | {f(r, 'rho')} | {f(r, 'regret')} | {f(r, 'gain_kept')} | {r['pick']} | {r['best_high']} |")
    print("\nThe same structures named by role (1 the tier's strongest single slot, 3 its weakest); sign agreement is over "
          "pairs of structures at least 3 points apart at the lower tier:\n")
    print("| searched at -> used at | rank correlation | regret at the upper tier, points | pairs ordered the same way % | picked | best at the upper tier |")
    print("|---|---|---|---|---|---|")
    for pair, r in pairs.items():
        print(f"| {pair} | {f(r, 'role_rho')} | {f(r, 'role_regret')} | {f(r, 'role_sign')} | {r['role_pick']} | {r['role_best']} |")
    print("\nRank correlation by role less by vendor, the same resampled tasks for both (an interval that includes zero "
          "does not tell the two namings apart): " + "; ".join(f"{pair} {f(r, 'rho_gain')}" for pair, r in pairs.items()))
    print("\nBy shape alone (the best vendor assignment of each of the 5 shapes at each tier): rank correlation "
          + "; ".join(f"{pair} {r['shape_rho']:.2f}" for pair, r in pairs.items())
          + ". No cost is counted here, so a shape with more attempts never ranks lower: this line says little.")
    for selectors, r in out["families"].items():
        print(f"\n## Families, selectors {selectors}: X = Software and Operations ({r['sizes']['X']} tasks), "
              f"Y = Science and ML ({r['sizes']['Y']} tasks); {r['splits']} splits\n")
        print("| policy | held-out X | held-out Y |\n|---|---|---|")
        for name, v in r["held_out_scores"].items():
            print(f"| {name} | {v['X']:.1f} | {v['Y']:.1f} |")
        print()
        for k in ("specialisation_evolved", "specialisation_best_arm", "specialist_minus_generalist",
                  "generalist_minus_seed", "router_minus_generalist"):
            v = r[k]
            print(f"- {k}: {v['mean']:+.2f} points (standard error with the tasks as the sample {v['se_tasks']:.2f}; "
                  f"over splits, which re-use the same tasks and so understate it, {v['se']:.2f}; positive in "
                  f"{100 * v['share_positive']:.0f}% of splits)")


if __name__ == "__main__":
    main()
