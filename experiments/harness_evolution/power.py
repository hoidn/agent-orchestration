"""Power arithmetic from the public Terminal-Bench 4.1 trials: how many task-trials tell two harnesses apart.

    python -m experiments.harness_evolution.power > $HEVO_WORK/results/power.txt

For two harnesses A and B run on the same T tasks, k trials each, the estimate of their difference in pass rate has
variance (s2_task + s2_trial / k) / T when the claim is about new tasks of the family, and s2_trial / (T k) when the
tasks are fixed (the leaderboard's convention), where per task t with pass probabilities a_t and b_t
    s2_trial = mean_t [ a_t (1 - a_t) + b_t (1 - b_t) ]      the trial noise of one paired task-trial
    s2_task  = var_t  [ a_t - b_t ]                           how much the difference itself varies between tasks
Both are estimated here from five recorded trials per entry and task, without bias: p(1-p) by 5/4 p^(1-p^), and
s2_task by the variance of the observed differences less their trial noise. A one-sided test at 5% with 80% power
needs (1.645 + 0.842)^2 = 6.18 times the variance over the squared difference.

Pairs: the public record holds no pair "a harness and its mutant", so three kinds of pair stand in for it, from
the most alike to the least: one agent and model at two adjacent effort levels (the nearest public thing to one
edit of one setting), two models of one vendor's agent, and two vendors' agents among the top entries.
"""
import json
import statistics
import sys
from itertools import combinations
from pathlib import Path

from experiments.harness_evolution.paths import results, study

TRIALS = json.loads((study() / "coded" / "trials.json").read_text())
ROWS, T = TRIALS["rows"], TRIALS["trials"]
TASKS = sorted(TRIALS["tasks"])
Z2 = (1.645 + 0.842) ** 2
LADDER = ["low", "medium", "high", "xhigh", "max"]
K = 5


def rate(row, task):
    return sum(t["ok"] for t in T[row][task]) / K


def components(a, b):
    """(difference in points, s2_trial, s2_task) for two entries."""
    pa, pb = [rate(a, t) for t in TASKS], [rate(b, t) for t in TASKS]
    noise = [K / (K - 1) * (x * (1 - x) + y * (1 - y)) for x, y in zip(pa, pb)]
    s2_trial = statistics.fmean(noise)
    s2_task = max(0.0, statistics.variance([x - y for x, y in zip(pa, pb)]) - s2_trial / K)
    return 100 * (statistics.fmean(pa) - statistics.fmean(pb)), s2_trial, s2_task


def tasks_needed(delta, s2_trial, s2_task, k):
    return Z2 * (s2_task + s2_trial / k) / delta ** 2


def pairs():
    by_model = {}
    for row, meta in ROWS.items():
        by_model.setdefault((meta["agent"], meta["label"]), {})[meta["effort"]] = row
    effort = [(m[lo], m[hi]) for m in by_model.values() for lo, hi in zip(LADDER, LADDER[1:]) if lo in m and hi in m]
    top = sorted(ROWS, key=lambda r: -ROWS[r]["row_score"])[:16]
    same = [(a, b) for a, b in combinations(top, 2) if ROWS[a]["agent"] == ROWS[b]["agent"] and ROWS[a]["label"] != ROWS[b]["label"]]
    cross = [(a, b) for a, b in combinations(top, 2) if ROWS[a]["agent"] != ROWS[b]["agent"]]
    return {"adjacent effort, one agent and model": effort, "two models, one agent (top 16)": same,
            "two agents (top 16)": cross}


def main():
    print("# Power arithmetic from the public Terminal-Bench 4.1 trials (70 entries, 66 tasks, 5 trials each)\n")
    one = [statistics.fmean(K / (K - 1) * rate(r, t) * (1 - rate(r, t)) for t in TASKS) for r in ROWS if ROWS[r]["row_score"] >= 50]
    print(f"Within-task trial variance of one entry, mean over tasks, entries scoring 50 or more: median "
          f"{statistics.median(one):.3f} (range {min(one):.3f} to {max(one):.3f}); a coin would give 0.25. "
          f"Share of (entry, task) cells with 0 or 5 passes of 5, same entries: "
          f"{100 * statistics.fmean(rate(r, t) in (0, 1) for r in ROWS if ROWS[r]['row_score'] >= 50 for t in TASKS):.0f}%.\n")
    summary = {}
    for name, found in pairs().items():
        comps = [components(a, b) for a, b in found]
        s2_trial = statistics.median(c[1] for c in comps)
        s2_task = statistics.median(c[2] for c in comps)
        summary[name] = (s2_trial, s2_task)
        print(f"## {name}: {len(found)} pairs\n")
        print(f"s2_trial median {s2_trial:.3f} (range {min(c[1] for c in comps):.3f} to {max(c[1] for c in comps):.3f}); "
              f"s2_task median {s2_task:.3f} (range {min(c[2] for c in comps):.3f} to {max(c[2] for c in comps):.3f}); "
              f"absolute score difference median {statistics.median(abs(c[0]) for c in comps):.1f} points\n")
        print("| true difference | tasks fixed: paired task-trials per arm | new tasks, k=1: tasks | k=3: tasks | k=5: tasks | k unbounded: tasks |")
        print("|---|---|---|---|---|---|")
        for delta in (0.05, 0.10, 0.15):
            fixed = Z2 * s2_trial / delta ** 2
            cells = [tasks_needed(delta, s2_trial, s2_task, k) for k in (1, 3, 5)] + [Z2 * s2_task / delta ** 2]
            print(f"| {100 * delta:.0f} points | {fixed:.0f} | " + " | ".join(f"{c:.0f}" for c in cells) + " |")
        print()
    print("## What a half of the benchmark (33 tasks) and FT-1's 8 tasks can see\n")
    print("Smallest true difference detected with 80% power at 5% one-sided, by the kind of pair:\n")
    print("| pair | 33 new tasks, k=1 | 33 new tasks, k=5 | 33 fixed tasks, k=5 | 66 fixed tasks, k=5 | 8 fixed tasks, k=5 | 8 fixed tasks, k=20 |")
    print("|---|---|---|---|---|---|---|")
    for name, (s2_trial, s2_task) in summary.items():
        new = lambda tasks, k: 100 * (Z2 * (s2_task + s2_trial / k) / tasks) ** 0.5
        fixed = lambda tasks, k: 100 * (Z2 * s2_trial / (tasks * k)) ** 0.5
        print(f"| {name} | {new(33, 1):.1f} | {new(33, 5):.1f} | {fixed(33, 5):.1f} | {fixed(66, 5):.1f} | {fixed(8, 5):.1f} | {fixed(8, 20):.1f} |")
    json.dump({name: {"s2_trial": a, "s2_task": b} for name, (a, b) in summary.items()},
              open(results() / "power.json", "w"), indent=1)


if __name__ == "__main__":
    sys.exit(main())
