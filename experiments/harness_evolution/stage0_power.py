"""What stage 0's comparisons could resolve: each one's standard error, the smallest effect it would have detected,
and the tasks or trials an effect of 2 or 3 points needs.

    python -m experiments.harness_evolution.stage0_power > $HEVO_WORK/results/stage0_power.txt

Reads `stage0_runs.jsonl` (stage0.py), `stage0_extra.json` (stage0_extra.py) and `power.json` (power.py); calls no
model. A comparison's standard error is that of its mean per-task difference with the tasks as the sample (each task
carries its difference averaged over the split seeds, as in stage0_report.py), and its interval here is the normal
one, 1.96 standard errors either side. "Detectable" is the smallest true effect a two-sided test at 5% finds with 80%
power: 2.80 standard errors. A comparison whose interval includes zero is read as inconclusive, with the effects it
does exclude, and never as no effect; it is called a null only when it excludes an effect of 2 points either way.
"""
import json
import statistics
import sys
from collections import defaultdict
from statistics import NormalDist

from experiments.harness_evolution.paths import results
from experiments.harness_evolution.stage0_report import load, per_task, run_of

Z = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)
SIZES = (3.0, 2.0)      # points: the effects the owner asked about
MATTERS = min(SIZES)    # an interval inside (-MATTERS, +MATTERS) is a null; one that only includes zero is not
TASKS, TRIALS = 66, 5   # the public board: tasks, recorded trials per entry and task


def reading(mean: float, se: float) -> str:
    low, high = mean - 1.96 * se, mean + 1.96 * se
    if low > 0 or high < 0:
        return f"resolved, {'above' if low > 0 else 'below'} zero"
    if -MATTERS < low and high < MATTERS:
        return f"null at {MATTERS:g} points: the interval excludes an effect that large either way"
    return f"inconclusive: an effect up to {high:+.1f} (or down to {low:+.1f}) is not excluded"


def line(label: str, mean: float, se: float, needed) -> str:
    return (f"| {label} | {mean:+.1f} | {se:.2f} | {mean - 1.96 * se:+.1f} to {mean + 1.96 * se:+.1f} | {reading(mean, se)} | "
            f"{Z * se:.1f} | " + " | ".join(f"{needed(size):.0f}" for size in SIZES) + " |")


def differences(a: dict, b: dict) -> list[float]:
    return [100 * (a[t] - b[t]) for t in sorted(a)]


def policy_rows(groups: dict, header: dict) -> list[str]:
    """The gated loop at its largest budget against the seed, the leader and the random-proposal control."""
    lines = []
    for (setting, selectors), cells in groups.items():
        base = {name: per_task(cells, lambda c, n=name: c["baselines"][n]) for name in ("seed", "leader", "best_arm")}
        d = differences(base["best_arm"], base["seed"])
        lines.append(line(f"`{setting}`, {selectors}: the single entry best on the search half against the seed",
                          statistics.fmean(d), statistics.stdev(d) / len(d) ** 0.5,
                          lambda size, sd=statistics.stdev(d): (Z * sd / size) ** 2))
        for fitness, alpha in (("exact", 0.1), ("sampled", 0.2)):
            budget = str(header[fitness]["budgets"][-1])
            pick = lambda c, m="evolve": run_of(c, fitness, m, alpha)["budgets"][budget]
            mine = per_task(cells, pick)
            others = {"the seed": base["seed"], "the random control": per_task(cells, lambda c: pick(c, "random"))}
            if setting == "open":
                others["the leader"] = base["leader"]
            for name, other in others.items():
                d = differences(mine, other)
                sd = statistics.stdev(d)
                lines.append(line(f"`{setting}`, {selectors}, {fitness}: evolved (gate {alpha:g}) against {name}",
                                  statistics.fmean(d), sd / len(d) ** 0.5, lambda size, sd=sd: (Z * sd / size) ** 2))
    return lines


def leader_noise(cells: list[dict], header: dict) -> str:
    """How much of the spread of the per-task differences against the leader is the leader's own five-trial noise."""
    leader = per_task(cells, lambda c: c["baselines"]["leader"])
    pick = lambda c: run_of(c, "exact", "evolve", 0.1)["budgets"][str(header["exact"]["budgets"][-1])]
    spread = statistics.variance(differences(per_task(cells, pick), leader))
    noise = 100 ** 2 * statistics.fmean(p * (1 - p) / (TRIALS - 1) for p in leader.values())
    return (f"Of the variance of the {len(leader)} per-task differences against the leader ({spread:.0f} points squared), "
            f"{noise:.0f} ({100 * noise / spread:.0f}%) is the noise of the leader's own {TRIALS} recorded trials a task "
            f"(unbiased, p(1-p)/{TRIALS - 1}); the evolved policy's entries add their own, not separated here. More "
            f"trials a task shrink that part only; the rest is how much the difference really varies between tasks.")


def family_rows(extra: dict) -> list[str]:
    lines = []
    for selectors, found in extra["families"].items():
        for name in ("specialisation_evolved", "specialisation_best_arm", "specialist_minus_generalist",
                     "router_minus_generalist", "generalist_minus_seed"):
            v = found[name]
            spread = sum(sd ** 2 for sd in v["sd_tasks"].values())
            lines.append(line(f"families, {selectors}: {name.replace('_', ' ')}", v["mean_tasks"], v["se_tasks"],
                              lambda size, spread=spread: Z ** 2 * spread / (4 * size ** 2)))
    return lines


def fixed_rows(kinds: dict) -> list[str]:
    """The board's own convention, tasks fixed: only trial noise counts (power.py's s2_trial of one paired task-trial)."""
    lines = []
    for name, v in kinds.items():
        se = 100 * (v["s2_trial"] / (TASKS * TRIALS)) ** 0.5
        trials = [Z ** 2 * v["s2_trial"] / (size / 100) ** 2 for size in SIZES]
        lines.append(f"| {name} | {v['s2_trial']:.3f} | {se:.2f} | {Z * se:.1f} | "
                     + " | ".join(f"{n:.0f} ({n / TASKS:.0f} a task)" for n in trials) + " |")
    return lines


def main() -> None:
    header, records = load()
    groups = defaultdict(list)
    for record in records:
        groups[record["setting"], str(record["selectors"])].append(record)
    head = ("| comparison | estimate, points | standard error | 95% interval | reading | detectable at 5% two-sided, 80% "
            "power | {} |\n|---|---|---|---|---|---|---|---|")
    print("# Stage 0: what each comparison could resolve\n")
    print(f"Detectable = {Z:.2f} standard errors. No comparison below is evidence of no effect unless its interval "
          "excludes the effect sizes that matter.\n")
    print("## Policies on held-out tasks (new tasks of this benchmark's kind; 66 tasks, each held out once a seed)\n")
    print(head.format(" | ".join(f"new tasks for {size:g} points, at {TRIALS} trials a task" for size in SIZES)))
    print("\n".join(policy_rows(groups, header)))
    print("\n" + leader_noise(groups["open", "0.8"], header) + "\n")
    print("## Family contrasts (27 and 25 tasks, each held out in half of 40 splits)\n")
    print(head.format(" | ".join(f"tasks a family for {size:g} points" for size in SIZES)))
    print("\n".join(family_rows(json.loads((results() / "stage0_extra.json").read_text()))))
    print(f"\n## Two systems on the board's {TASKS} tasks, tasks fixed (the leaderboard's convention)\n")
    print(f"| kind of pair | s2_trial | standard error at {TRIALS} trials a task | detectable | "
          + " | ".join(f"paired task-trials for {size:g} points" for size in SIZES) + " |\n|---|---|---|---|---|---|")
    print("\n".join(fixed_rows(json.loads((results() / "power.json").read_text()))))


if __name__ == "__main__":
    sys.exit(main())
