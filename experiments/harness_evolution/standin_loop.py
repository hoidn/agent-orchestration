"""The whole loop on stand-in agents: mutate, compile, evaluate with reuse, select, record. No model is called.

    python -m experiments.harness_evolution.standin_loop --family check [--mode evolve] [--max-units 160] [--workers 6] [--out $HEVO_WORK/results/standin_check]

A candidate is a harness program (`.orc` source). A child is one semantic mutation of its parent (`operators.py`), or
a crossover with a seed. Admission is the ordinary compiler (`experiments.mutants.check.outcome`): a refused child
costs nothing and its code is logged; a child's identity is its program digest, so two edits that compile to one
program share their evaluations. A unit is one trial of one stand-in task (`world.run_trial`: the program run by
`python -m orchestrator run` against the scripted stand-in CLIs, then the hidden verifier); its cost is the run's
priced usage.

Reuse, beyond the ledger's memo. Each evaluated run is kept. Before a child is run on a unit its parent has run, the
child is planned against the parent's journal (`rebase.plan_resume`, read-only). If the plan cancels nothing and has
nothing to run, the child's run of that trial would repeat the parent's effects exactly, so the parent's outcome is
taken over at no cost (`reuse: neutral`); such outcomes guide the race only, and before a gate the loop replaces
them by whole runs (`search.Ledger.confirm`). Otherwise the child is run whole, and the calls a sound fork would have
kept (`census.planned`) are added to `fork_calls_kept`: what `fork` under an edited program would save, which this
loop does not yet do (the design document, "What the language needs").

The search set is the first half of the family's tasks; the held-out half and the other family are scored once, after
the search has stopped, for the seed and for the final program (`Ledger.holdout`, which seals the ledger).

Output directory: `ledger.jsonl` (every row), `final.orc` (the final program), `summary.json`, `runs/` (each run).
Depends on: `search`, `world`, `operators` and `census` of this package, `experiments.mutants` (apply, outcome).
"""
import argparse
import hashlib
import json
import random
import shutil
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from experiments.harness_evolution import census, operators
from experiments.harness_evolution import world as W
from experiments.harness_evolution.paths import SEEDS, results
from experiments.harness_evolution.search import Ledger, Obs, Problem, search
from experiments.mutants.check import outcome
from experiments.mutants.operators import apply

SEED_NAMES = ("single", "plan_check_repair", "candidates_select")


@dataclass(frozen=True)
class Candidate:
    program: str            # the module's name: a child keeps its parent's
    source: str
    parent: str | None      # the parent's digest
    how: str                # the mutation that made it


class StandinProblem:
    """The `Problem` callbacks over harness programs, and where runs are kept."""

    def __init__(self, world: dict, out: Path):
        self.world, self.out = world, out
        self.work = out / "compile"                       # the seeds' manifests and the program being compiled
        shutil.copytree(SEEDS, self.work)
        self.seeds = {name: (SEEDS / f"{name}.orc").read_text() for name in SEED_NAMES}
        self.digests: dict[str, tuple] = {}               # sha of (program, source) -> compile outcome
        self.stats = Counter()
        self.plan_lock = threading.Lock()                 # the planner and the compiler run one at a time

    def _outcome(self, candidate: Candidate) -> tuple:
        k = hashlib.sha256(f"{candidate.program}\n{candidate.source}".encode()).hexdigest()
        if k not in self.digests:
            (self.work / f"{candidate.program}.orc").write_text(candidate.source)
            self.digests[k] = outcome(self.work, candidate.program)
            (self.work / f"{candidate.program}.orc").write_text(self.seeds[candidate.program])
        return self.digests[k]

    def admit(self, candidate: Candidate) -> str | None:
        with self.plan_lock:
            result = self._outcome(candidate)
        return None if result[0] == "compiles" else " ".join(result)

    def key(self, candidate: Candidate) -> str:
        return self._outcome(candidate)[1]

    def mutate(self, parent: Candidate, rng: random.Random) -> Candidate | None:
        if rng.random() < 0.1:                             # crossover with a seed at the draft boundary
            mate = rng.choice(SEED_NAMES)
            found = [(mate, operators.crossover(parent.source, self.seeds[mate]))]
            found = [(name, m) for name, m in found if m is not None]
        else:
            name = rng.choice(list(operators.OPERATORS))
            found = [(name, m) for m in operators.OPERATORS[name](parent.source)]
        if not found:
            return None
        name, mutation = rng.choice(found)
        return Candidate(parent.program, apply(parent.source, mutation), self.key(parent), f"{name}/{mutation.params}")

    def sample(self, rng: random.Random) -> Candidate:
        """The control's proposal: a seed followed by up to four admitted mutations, none of them selected."""
        name = rng.choice(SEED_NAMES)
        candidate = Candidate(name, self.seeds[name], None, "seed")
        for _ in range(rng.randrange(5)):
            child = self.mutate(candidate, rng)
            if child is not None and self.admit(child) is None:
                candidate = Candidate(child.program, child.source, None, f"{candidate.how}+{child.how}")
        return candidate

    def _dir(self, digest: str, unit: tuple) -> Path:
        return self.out / "runs" / digest.split(":")[-1][:16] / f"{unit[0]}-{unit[1]}"

    def _taken_over(self, candidate: Candidate, unit: tuple) -> Obs | None:
        """The parent's outcome on the unit when the child's plan over the parent's run is neutral, else None."""
        parent = self._dir(candidate.parent, unit) if candidate.parent else None
        if parent is None or not (parent / "result.json").exists():
            return None
        source = parent / "src" / f"{candidate.program}.orc"
        if not source.exists():                            # the parent ran under another module name (a crossover)
            return None
        (run_root,) = (parent / "ws" / ".orchestrate" / "runs").iterdir()
        done = json.loads((parent / "result.json").read_text())
        run = {"run_root": run_root, "workspace": parent / "ws", "path": source, "calls": done["calls"]}
        with self.plan_lock:
            plan = census.planned(run, candidate.source, source.read_text())
        if plan.get("neutral"):
            self.stats["neutral"] += 1
            return Obs(float(done["passed"]), done["cost_usd"], spent=0.0, reuse="neutral")
        self.stats["planned_not_neutral"] += 1
        self.stats["fork_calls_kept"] += plan.get("kept_fork", 0)
        self.stats["fork_calls_of"] += done["calls"]
        return None

    def evaluate(self, candidate: Candidate, unit: tuple) -> Obs:
        return self._taken_over(candidate, unit) or self.whole(candidate, unit)

    def whole(self, candidate: Candidate, unit: tuple) -> Obs:
        root = self._dir(self.key(candidate), unit)
        if root.exists():
            shutil.rmtree(root)
        done = W.run_trial(root, candidate.source, candidate.program, self.world, unit[0], unit[1])
        (root / "result.json").write_text(json.dumps(done))
        self.stats["runs"] += 1
        self.stats["calls"] += done["calls"]
        return Obs(float(done["passed"]), done["cost_usd"])


def split(world: dict, family: str) -> tuple[list[str], list[str]]:
    tasks = sorted(t for t, spec in world["tasks"].items() if spec["family"] == family)
    return tasks[:len(tasks) // 2], tasks[len(tasks) // 2:]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", default="check", choices=("check", "plan"))
    parser.add_argument("--mode", default="evolve", choices=("evolve", "random"))
    parser.add_argument("--seed-program", default="single", choices=SEED_NAMES)
    parser.add_argument("--max-units", type=int, default=160)
    parser.add_argument("--max-cost", type=float, default=25.0)
    parser.add_argument("--generations", type=int, default=5)
    parser.add_argument("--children", type=int, default=6)
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--alpha", type=float, default=0.2)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--rng", type=int, default=0)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    out = args.out or results() / f"standin_{args.family}_{args.mode}"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    world = W.default_world()
    search_tasks, held = split(world, args.family)
    other = split(world, "plan" if args.family == "check" else "check")[1]
    case = StandinProblem(world, out)
    seed = Candidate(args.seed_program, case.seeds[args.seed_program], None, "seed")
    units = [(task, trial) for trial in range(args.trials) for task in search_tasks]
    with ThreadPoolExecutor(args.workers) as pool:
        problem = Problem(seed=seed, key=case.key, mutate=case.mutate, sample=case.sample, admit=case.admit,
                          evaluate=case.evaluate, units=units, pmap=pool.map, whole=case.whole)
        ledger = Ledger(max_units=args.max_units, max_cost=args.max_cost, path=out / "ledger.jsonl")
        result = search(problem, ledger, random.Random(args.rng), mode=args.mode, generations=args.generations,
                        children=args.children, n0=len(search_tasks), eta=2, n_max=len(units), alpha=args.alpha)
        final = result["incumbent"]
        (out / "final.orc").write_text(final.source)
        held_units = {"held_out": [(t, 100 + j) for j in range(args.trials) for t in held],
                      "other_family": [(t, 100 + j) for j in range(args.trials) for t in other]}
        scores = {}
        for label, candidate in (("seed", seed), ("final", final)):      # the held-out sets, opened once
            for name, some in held_units.items():
                found = ledger.holdout(problem, candidate, some)
                scores[f"{label}/{name}"] = {"pass_rate": fmean(o.y for o in found), "usd": fmean(o.cost for o in found),
                                             "trials": len(found)}
    rows = ledger.rows
    summary = {"family": args.family, "mode": args.mode, "stopped": result["stopped"], "generations": result["generations"],
               "promotions": result["promotions"], "final": {"digest": case.key(final), "how": final.how},
               "lineage": [row["finalist"] for row in rows if row["row"] == "gate" and row["promoted"]],
               "search_units_paid": ledger.units, "search_usd": round(ledger.cost, 4),
               "memo_hits": sum(row["row"] == "eval" and row["reused"] for row in rows),
               "refused": dict(Counter(row["code"] for row in rows if row["row"] == "refused")),
               "reuse": dict(case.stats), "scores": scores}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
