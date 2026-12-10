"""The design document's two census tables, as Markdown, from `results/census.json` (census.py).

    python -m experiments.harness_evolution.census_tables > $HEVO_WORK/results/census_tables.md
"""
import json
from experiments.harness_evolution.paths import results

REPORT = json.loads((results() / "census.json").read_text())
SEEDS = REPORT["seeds"]
NAMES = list(next(iter(SEEDS.values()))["operators"])

print("| Operator | " + " | ".join(f"`{seed}`: mutants / compile / distinct programs / run to the end" for seed in SEEDS) + " |")
print("|---|" + "---|" * len(SEEDS))
total = {seed: [0, 0, 0, 0] for seed in SEEDS}
for name in NAMES:
    cells = []
    for seed, section in SEEDS.items():
        row = section["operators"][name]
        figures = [row["mutants"], row["compiles"], row["distinct_digests"], row["exit0"]]
        total[seed] = [a + b for a, b in zip(total[seed], figures)]
        cells.append(" / ".join(map(str, figures)) if row["mutants"] else "none applies")
    print(f"| `{name}` | " + " | ".join(cells) + " |")
print("| **all** | " + " | ".join("**" + " / ".join(map(str, total[seed])) + "**" for seed in SEEDS) + " |")
print(f"\nAll seeds: {sum(t[0] for t in total.values())} mutants, {sum(t[1] for t in total.values())} compile, "
      f"refused {sum(sum(s['operators'][n]['refused'].values()) for s in SEEDS.values() for n in NAMES)}, "
      f"equal to their seed {sum(s['operators'][n]['equal_to_seed'] for s in SEEDS.values() for n in NAMES)}.\n")

print("| Seed, recorded run | Provider calls in the run | Mutants planned | Kept by the plan, mean share of calls | Kept by a sound fork | "
      "Plan cuts at: a provider step / a command step / nothing (the run's end) | Neutral on this trial | Planner refuses |")
print("|---|---|---|---|---|---|---|---|")
for seed, section in SEEDS.items():
    for run in section["scenarios"]:
        figures = section["total"][run["scenario"]]
        share = lambda key: f"{100 * figures[key]['mean_share']:.0f}%" if figures[key] else "n/a"
        cut = figures["alignment"]
        refused = ", ".join(f"{n} `{code}`" for code, n in figures["refused"].items()) or "0"
        print(f"| `{seed}`, the run with the {run['scenario']} calls | {run['calls']} | {figures['plans']} of {figures['planned']} | "
              f"{share('calls_kept_plan')} | {share('calls_kept_fork')} | {cut.get('provider', 0)} / {cut.get('command', 0)} / "
              f"{cut.get('end', 0)} | {figures['neutral']} | {refused} |")
classes = REPORT["first_cancelled_classes"]
plans = sum(classes.values())
print(f"\nOver all {plans} plans the first cancelled step is a provider step in {classes.get('provider', 0)}, a command step in "
      f"{classes.get('command', 0)} ({100 * classes.get('command', 0) / plans:.0f}%), and nothing is cancelled in {classes.get('None', 0)}.")
