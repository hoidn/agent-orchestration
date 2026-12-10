"""Tables from `results/stage0_runs.jsonl` (stage0.py).

    python -m experiments.harness_evolution.stage0_report > $HEVO_WORK/results/stage0_report.txt

Every score is an exact pass rate, in percent, of a frozen policy on held-out tasks, each task scored by the policy
found on the half that does not contain it, averaged over the split seeds. A difference between two policies is given
with a 95% interval from resampling the 66 tasks (2,000 draws; each task carries its difference averaged over the
seeds), which is the uncertainty of a claim about new tasks of this benchmark's kind, and with the share of split
halves in which it is positive. Search-set scores of the same policies are shown beside them: the gap is what
selection on the search half flattered.
"""
import hashlib
import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from experiments.harness_evolution.paths import results, study

STUDY = study()
RUNS = results() / "stage0_runs.jsonl"


def load():
    lines = [json.loads(line) for line in RUNS.read_text().splitlines()]
    return lines[0]["header"], lines[1:]


def per_task(cells: list[dict], pick) -> dict[str, float]:
    """task -> the picked policy's held-out pass probability, averaged over the seeds (one fold holds each task)."""
    found = defaultdict(list)
    for cell in cells:
        for task, p in pick(cell)["held_tasks"].items():
            found[task].append(p)
    return {task: statistics.fmean(v) for task, v in found.items()}


def interval(a: dict, b: dict, rng: random.Random, draws: int = 2000) -> tuple[float, float, float]:
    tasks = sorted(a)
    d = [100 * (a[t] - b[t]) for t in tasks]
    means = sorted(statistics.fmean(rng.choices(d, k=len(d))) for _ in range(draws))
    return statistics.fmean(d), means[int(0.025 * draws)], means[int(0.975 * draws) - 1]


def run_of(cell: dict, fitness: str, mode: str, alpha: float) -> dict:
    return next(r for r in cell["runs"] if (r["fitness"], r["mode"], r["alpha"]) == (fitness, mode, alpha))


def share_positive(cells, pick_a, pick_b) -> float:
    return 100 * statistics.fmean(pick_a(c)["held"][0] > pick_b(c)["held"][0] for c in cells)


def gate_table(cells: list[dict], fitness: str) -> list[str]:
    """Per mode and gate level: how often a promotion put a truly better candidate in place (exact scores, which the
    loop never sees for the held-out half, nor for the search half under sampled fitness), and how many clearly
    better finalists (5 points or more on the search half) the gate turned away."""
    share = lambda hits, of: f"{100 * hits / of:.0f}% of {of}" if of else "none"
    lines = ["| mode, gate level | gate decisions | promotions | promoted candidate truly better on the search half | "
             "truly better on the held-out half | finalists 5 points or more better on the search half that were turned away |",
             "|---|---|---|---|---|---|"]
    for mode, alpha in sorted({(r["mode"], r["alpha"]) for c in cells for r in c["runs"] if r["fitness"] == fitness}):
        gates = [g for c in cells for g in run_of(c, fitness, mode, alpha)["gates"]]
        promoted = [g for g in gates if g["promoted"]]
        clear = [g for g in gates if g["search"][1] - g["search"][0] >= 5]
        lines.append(f"| {mode}, {alpha:g} | {len(gates)} | {len(promoted)} | "
                     f"{share(sum(g['search'][1] > g['search'][0] for g in promoted), len(promoted))} | "
                     f"{share(sum(g['held'][1] > g['held'][0] for g in promoted), len(promoted))} | "
                     f"{share(sum(not g['promoted'] for g in clear), len(clear))} |")
    return lines


def section(setting: str, selectors, cells: list[dict], header: dict, rng: random.Random) -> None:
    print(f"\n## Setting `{setting}`, selectors {selectors}: {len(cells)} split halves ({len(cells) // 2} seeds)\n")
    base = {name: per_task(cells, lambda c, n=name: c["baselines"][n]) for name in ("seed", "best_arm", "leader")}
    held = lambda name: statistics.fmean(c["baselines"][name]["held"][0] for c in cells)
    cost = lambda name: statistics.fmean(c["baselines"][name]["held"][1] for c in cells)
    print("Baselines on held-out halves: " + "; ".join(
        f"{label} {held(name):.1f} at USD {cost(name):.2f}" for name, label in
        (("seed", "the seed"), ("best_arm", "the single entry that is best on the search half"), ("leader", "the leader"))) + ".\n")
    for fitness, unit in (("exact", "candidate evaluations"), ("sampled", "task-trials")):
        spec = header[fitness]
        print(f"### Fitness `{fitness}` (budget in {unit})\n")
        print("| budget | mode, gate level | search half | held-out | USD per task | against the seed | against the best single entry | "
              "against the leader | against the control at the same gate | halves better than the seed |")
        print("|---|---|---|---|---|---|---|---|---|---|")
        for budget in map(str, spec["budgets"]):
            for alpha in spec["alphas"]:
                for mode in ("evolve", "random"):
                    pick = lambda c, m=mode: run_of(c, fitness, m, alpha)["budgets"][budget]
                    mine = per_task(cells, pick)
                    cell = lambda other: "{:+.1f} ({:+.1f} to {:+.1f})".format(*interval(mine, other, rng))
                    control = cell(per_task(cells, lambda c: run_of(c, fitness, "random", alpha)["budgets"][budget])) if mode == "evolve" else ""
                    print(f"| {budget} | {mode}, {alpha:g} | {statistics.fmean(pick(c)['search'][0] for c in cells):.1f} | "
                          f"{statistics.fmean(pick(c)['held'][0] for c in cells):.1f} | "
                          f"{statistics.fmean(pick(c)['held'][1] for c in cells):.2f} | {cell(base['seed'])} | "
                          f"{cell(base['best_arm'])} | {cell(base['leader'])} | {control} | "
                          f"{share_positive(cells, pick, lambda c: c['baselines']['seed']):.0f}% |")
        print()
        print("Gate decisions, all budgets:\n")
        print("\n".join(gate_table(cells, fitness)))
        refused = defaultdict(int)
        admitted = 0
        for c in cells:
            for r in c["runs"]:
                if r["fitness"] == fitness and r["mode"] == "evolve":
                    admitted += r["proposed_admitted"]
                    for code, n in r["refused"].items():
                        refused[code] += n
        total = admitted + sum(refused.values())
        print(f"\nProposals of the evolution runs: {total}; refused before any evaluation {sum(refused.values())} "
              f"({100 * sum(refused.values()) / total:.0f}%): " + ", ".join(f"{k} {v}" for k, v in sorted(refused.items())) + ".\n")
    top = defaultdict(int)
    for c in cells:
        top[run_of(c, "exact", "evolve", 0.1)["budgets"][str(header["exact"]["budgets"][-1])]["policy"]] += 1
    print("Most frequent final policies (exact fitness, gate 0.1, largest budget): " +
          "; ".join(f"{n}x {p}" for p, n in sorted(top.items(), key=lambda x: -x[1])[:4]) + "\n")


def headline(groups: dict, header: dict, rng: random.Random) -> None:
    """One table for the design document: each setting at its largest budgets."""
    print("\n## Headline: largest budgets (exact: " + str(header["exact"]["budgets"][-1]) + " candidate evaluations; sampled: "
          + str(header["sampled"]["budgets"][-1]) + " task-trials)\n")
    print("| setting, selectors | fitness | loop | search half | held-out | optimism | held-out against the seed | "
          "against the leader | against the random control, same gate | promotions truly better on held-out |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for (setting, selectors), cells in groups.items():
        base = {name: per_task(cells, lambda c, n=name: c["baselines"][n]) for name in ("seed", "leader")}
        for fitness, alphas in (("exact", (0.1, 1.0)), ("sampled", (0.2, 1.0))):
            budget = str(header[fitness]["budgets"][-1])
            for alpha in alphas:
                pick = lambda c, m="evolve": run_of(c, fitness, m, alpha)["budgets"][budget]
                mine = per_task(cells, pick)
                control = per_task(cells, lambda c: pick(c, "random"))
                cell = lambda other: "{:+.1f} ({:+.1f} to {:+.1f})".format(*interval(mine, other, rng))
                search = statistics.fmean(pick(c)["search"][0] for c in cells)
                held = statistics.fmean(pick(c)["held"][0] for c in cells)
                promoted = [g for c in cells for g in run_of(c, fitness, "evolve", alpha)["gates"] if g["promoted"]]
                right = sum(g["held"][1] > g["held"][0] for g in promoted)
                gate = f"gate {alpha:g}" if alpha < 1 else "best observed wins"
                print(f"| `{setting}`, {selectors} | {fitness} | evolution, {gate} | {search:.1f} | {held:.1f} | {search - held:+.1f} | "
                      f"{cell(base['seed'])} | {cell(base['leader'])} | {cell(control)} | "
                      f"{100 * right / len(promoted):.0f}% of {len(promoted)} |" if promoted else
                      f"| `{setting}`, {selectors} | {fitness} | evolution, {gate} | {search:.1f} | {held:.1f} | {search - held:+.1f} | "
                      f"{cell(base['seed'])} | {cell(base['leader'])} | {cell(control)} | none |")


def main() -> None:
    header, records = load()
    print("# Stage 0: evolution of composition policies on the public Terminal-Bench 4.1 trials\n")
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    print("Inputs (sha256, first 12): " + ", ".join(f"{p.name} {digest(p)}" for p in (
        STUDY / "simulator.py", STUDY / "coded" / "trials.json", STUDY / "coded" / "selector_scores.json",
        STUDY / "coded" / "consensus_sims.json")) + f". Cells read: {len(records)}.")
    groups = defaultdict(list)
    for record in records:
        groups[record["setting"], str(record["selectors"])].append(record)
    rng = random.Random(0)
    groups = {k: [c for c in cells if sum(1 for d in cells if d["seed"] == c["seed"]) == 2]     # both halves of a seed
              for k, cells in groups.items()}
    headline(groups, header, rng)
    for (setting, selectors), cells in groups.items():
        section(setting, selectors, cells, header, rng)


if __name__ == "__main__":
    sys.exit(main())
