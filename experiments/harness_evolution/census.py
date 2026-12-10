"""What the semantic operators yield on the seeds, measured: compile, one stand-in run each, and reuse under resume.

python -m experiments.harness_evolution.census [--out $HEVO_WORK/results/census.json]      (PYTHONPATH the repository checkout; prints the table, writes
                                                        the JSON readout and the table beside it as `.txt`)

For each seed (`PROGRAMS`) and each operator of `operators.OPERATORS`, every mutation (no sampling), and
`crossover` for each ordered pair of distinct seeds (a mutation of the first):
- compile: `experiments.mutants.check.compiled` on `seeds/`: `compiles`, `refused` per code (codes joined by a space),
  `crashes` per crash key, `distinct_digests` among those that compile, `equal_to_seed`. An operator that raises
  ValueError for a seed (its closed table) yields nothing there and is listed under `operator_errors`.
- executes: every compiled mutant runs one stand-in trial (`world.run_trial`, task `TASK`, trial `TRIAL`);
  `exit0` counts the runs that end with exit 0; `failed` lists the others by name with the stderr tail of a second,
  identical run (`prepare` and a subprocess; the trial is deterministic).
- reuse: per seed, the seed's stand-in runs of `TASK` for trials `TRIALS` (worlds kept until the end); scenario `most`
  is the trial whose run made the most provider calls, `fewest` the one with the fewest (ties: the lowest trial). A
  recorded run must exit 0 and be clean (calls logged = committed provider-class effects). Each compiled mutant whose
  digest differs from the seed's is written over the run's program, planned with `rebase.plan_resume` (read-only),
  and the seed's source restored; a ValueError with a string `.code` is a coded refusal, counted under its code; any
  other exception propagates. From a plan: `calls_kept_plan`, the run's committed provider-class effects less the
  cancelled ones; `alignment`, by the class of the first cancelled commit in journal order (`provider`: a snapshot
  before provider steps exists there; `command`: none does; `end`: nothing is cancelled) and `neutral`, an `end` plan
  whose `runs_first` is empty; `calls_kept_fork`, what a sound fork keeps with snapshots before provider steps only:
  `calls_kept_plan`, less one for `command`, never below zero. Figures per seed, operator and scenario, and over all
  operators per seed and scenario: `planned`, `plans`, `refused` per code, both kept counts as min/median/max and as
  the mean share of the run's provider calls, counts per alignment and of `neutral`.
Runs at most `WORKERS` stand-in runs at once; plans are made one at a time in this process.

Depends on: the repository's `orchestrator` package and `experiments.mutants` (`check.compiled`, `check.read_source`,
`check._committed`, `check.PROVIDER_CLASSES`), `world` and `operators` of this package. Writes only its two readouts and
temporary worlds under the system temporary directory, removed at exit.
"""
import argparse
import json
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.mutants.check import PROVIDER_CLASSES, _committed, compiled, read_source  # noqa: E402
from experiments.harness_evolution.operators import OPERATORS, crossover
from experiments.harness_evolution.paths import SEEDS, results
from experiments.harness_evolution.world import TIMEOUT, default_world, prepare, run_trial
from orchestrator.workflow.evaluated.rebase import plan_resume  # noqa: E402

PROGRAMS = ("single", "plan_check_repair", "candidates_select")
NAMES = (*OPERATORS, "crossover")
TASK, TRIAL, TRIALS = "check03", 0, range(10)
WORKERS = 4
WORLD = default_world()


def drawn_mutants(sources: dict[str, str]) -> tuple[list, dict[str, str]]:
    """Every `(program, mutation)` per seed and operator and per ordered pair of seeds, and the ValueError message of
    each operator that refuses a seed, by `program/operator`."""
    drawn, errors = [], {}
    for program, text in sources.items():
        for name, operator in OPERATORS.items():
            try:
                drawn += [(program, mutation) for mutation in operator(text)]
            except ValueError as error:      # a closed table refuses the seed: reported, never sampled around
                errors[f"{program}/{name}"] = str(error)
        drawn += [(program, mutation) for other in sources if other != program
                  if (mutation := crossover(text, sources[other]))]
    return drawn, errors


def compile_figures(results: list[dict], seed: str) -> dict:
    built = [result["outcome"][1] for result in results if result["outcome"][0] == "compiles"]
    return {"mutants": len(results), "compiles": len(built),
            "refused": dict(Counter(" ".join(r["outcome"][1:]) for r in results if r["outcome"][0] == "refused")),
            "crashes": dict(Counter(" ".join(r["outcome"]) for r in results
                                    if r["outcome"][0] in ("crash", "traceback"))),
            "distinct_digests": len(set(built)), "equal_to_seed": built.count(seed)}


def execute(result: dict) -> dict | None:
    """One stand-in trial of a compiled mutant: None when it exits 0, else its name, exit and stderr tail."""
    with tempfile.TemporaryDirectory(prefix="hevo-census-") as scratch:
        trial = run_trial(Path(scratch) / "t", result["source"], result["program"], WORLD, TASK, TRIAL)
        if trial["exit"] == 0:
            return None
        stderr = f"timed out after {TIMEOUT} s"
        if trial["exit"] != -1:
            argv, env = prepare(Path(scratch) / "again", result["source"], result["program"], WORLD, TASK, TRIAL)
            stderr = subprocess.run(argv, cwd=Path(scratch) / "again" / "ws", env=env, capture_output=True, text=True,
                                    timeout=TIMEOUT).stderr
    return {"name": result["name"], "exit": trial["exit"], "stderr_tail": stderr[-800:]}


def recorded(program: str, source: str, scratch: Path, pool: ThreadPoolExecutor) -> list[dict]:
    """The scenarios `most` and `fewest` among the seed's runs of `TRIALS`, each with its world kept under `scratch`.
    Raises RuntimeError for a run that does not exit 0 or is not clean."""
    roots = {t: scratch / f"{program}-{t}" for t in TRIALS}
    trials = dict(zip(TRIALS, pool.map(lambda t: run_trial(roots[t], source, program, WORLD, TASK, t), TRIALS)))
    failed = {t: trial["exit"] for t, trial in trials.items() if trial["exit"] != 0}
    if failed:
        raise RuntimeError(f"the seed {program}'s stand-in runs failed, exit by trial: {failed}")
    most = max(TRIALS, key=lambda t: (trials[t]["calls"], -t))
    fewest = min(TRIALS, key=lambda t: (trials[t]["calls"], t))
    runs = []
    for scenario, t in (("most", most), ("fewest", fewest)):
        (run_root,) = (roots[t] / "ws" / ".orchestrate" / "runs").iterdir()
        steps = _committed(run_root)
        effects = sum(row.get("effect_class") in PROVIDER_CLASSES for row in steps)
        if effects != trials[t]["calls"]:
            raise RuntimeError(f"the run of {program} trial {t} is not clean: {trials[t]['calls']} calls logged for "
                               f"{effects} committed provider-class effects")
        runs.append({"scenario": scenario, "trial": t, "calls": effects, "steps": len(steps), "run_root": run_root,
                     "workspace": roots[t] / "ws", "path": roots[t] / "src" / f"{program}.orc"})
    return runs


def planned(run: dict, source: str, seed: str) -> dict:
    """The plan record of one mutant against one recorded run (module docstring), or `{refused: code}`."""
    run["path"].write_text(source, encoding="utf-8")
    try:
        plan = plan_resume(run["run_root"], run["workspace"])
    except ValueError as error:
        if not isinstance(getattr(error, "code", None), str):
            raise
        return {"refused": error.code}
    finally:
        run["path"].write_text(seed, encoding="utf-8")
    kept = run["calls"] - sum(entry.data["effect_class"] in PROVIDER_CLASSES for entry in plan.cancelled)
    first = plan.cancelled[0].data["effect_class"] if plan.cancelled else None
    alignment = "end" if first is None else "provider" if first in PROVIDER_CLASSES else "command"
    return {"kept_plan": kept, "kept_fork": max(0, kept - 1) if alignment == "command" else kept,
            "alignment": alignment, "first_cancelled_class": first, "neutral": first is None and not plan.runs_first,
            "runs_first": list(plan.runs_first), "cut_reason": plan.cut_reason}


def reuse_figures(records: list[dict], calls: int) -> dict:
    plans = [record for record in records if "refused" not in record]

    def spread(key):
        values = [record[key] for record in plans]
        return {"min": min(values), "median": statistics.median(values), "max": max(values),
                "mean_share": round(statistics.mean(value / calls for value in values), 3)} if values else None
    return {"planned": len(records), "plans": len(plans),
            "refused": dict(Counter(record["refused"] for record in records if "refused" in record)),
            "calls_kept_plan": spread("kept_plan"), "calls_kept_fork": spread("kept_fork"),
            "alignment": dict(Counter(record["alignment"] for record in plans)),
            "neutral": sum(record["neutral"] for record in plans)}


def _operator_section(mine: list[dict], seed: str, failed: dict, runs: list[dict], plans: dict) -> dict:
    """One seed's figures for one operator, from its mutants' compile results."""
    ran = [r for r in mine if r["outcome"][0] == "compiles"]
    reuse = {run["scenario"]: reuse_figures([plans[key] for r in ran if (key := (r["name"], run["scenario"])) in plans],
                                            run["calls"]) for run in runs}
    return {**compile_figures(mine, seed), "executes": len(ran), "exit0": sum(r["name"] not in failed for r in ran),
            "failed": [failed[r["name"]] for r in ran if r["name"] in failed], "reuse": reuse}


def _seed_section(program: str, results: list[dict], seed: str, failed: dict, runs: list[dict], plans: dict) -> dict:
    operators = {name: _operator_section([r for r in results if r["program"] == program and r["operator"] == name],
                                         seed, failed, runs, plans) for name in NAMES}
    total = {run["scenario"]: reuse_figures([plan for (name, scenario), plan in plans.items()
                                             if scenario == run["scenario"] and name.startswith(program + "/")],
                                            run["calls"]) for run in runs}
    scenarios = [{key: run[key] for key in ("scenario", "trial", "calls", "steps")} for run in runs]
    return {"digest": seed, "operators": operators, "scenarios": scenarios, "total": total}


def _refusals(results: list[dict]) -> dict[str, dict]:
    """Per refusal (codes joined by a space): its count, the first mutant refused with it and that mutant's cause."""
    found: dict[str, dict] = {}
    for r in (r for r in results if r["outcome"][0] == "refused"):
        entry = found.setdefault(" ".join(r["outcome"][1:]), {"count": 0, "example": r["name"], "cause": r["cause"]})
        entry["count"] += 1
    return found


def _examples(plans: dict) -> dict[str, dict]:
    """Per operator, the first mutant planned without refusal: its plan's `runs_first` and `cut_reason`."""
    examples = {}
    for (name, scenario), plan in plans.items():
        if "refused" not in plan:
            example = {"name": name, "scenario": scenario, "runs_first": plan["runs_first"],
                       "cut_reason": plan["cut_reason"]}
            examples.setdefault(name.split("/")[1], example)
    return examples


def measure() -> dict:
    """The readout (module docstring)."""
    sources = {program: read_source(SEEDS / f"{program}.orc") for program in PROGRAMS}
    drawn, errors = drawn_mutants(sources)
    results, digests = compiled(SEEDS, sources, drawn)
    built = [r for r in results if r["outcome"][0] == "compiles"]
    with ThreadPoolExecutor(WORKERS) as pool, tempfile.TemporaryDirectory(prefix="hevo-census-") as scratch:
        failed = {f["name"]: f for f in pool.map(execute, built) if f}
        runs = {program: recorded(program, sources[program], Path(scratch), pool) for program in PROGRAMS}
        plans = {(r["name"], run["scenario"]): planned(run, r["source"], sources[r["program"]])
                 for r in built if r["outcome"][1] != digests[r["program"]] for run in runs[r["program"]]}
    classes = Counter(str(plan["first_cancelled_class"]) for plan in plans.values() if "refused" not in plan)
    return {"task": TASK, "trial": TRIAL, "scenario_trials": list(TRIALS), "workers": WORKERS,
            "executes": "every compiled mutant, one trial each (no sampling)", "operator_errors": errors,
            "seeds": {program: _seed_section(program, results, digests[program], failed, runs[program], plans)
                      for program in PROGRAMS},
            "refusals": _refusals(results), "plan_examples": _examples(plans), "first_cancelled_classes": dict(classes)}


def _spread(figure: dict | None) -> str:
    return "-" if figure is None else "{min}/{median}/{max} ({mean_share:.0%})".format(**figure)


def table(report: dict) -> str:
    lines = []
    for program, seed in report["seeds"].items():
        runs = "; ".join(f"{s['scenario']}: trial {s['trial']}, {s['calls']} provider calls, {s['steps']} steps"
                         for s in seed["scenarios"])
        lines += ["", f"== {program}   reuse runs ({runs})",
                  f"{'operator':<13}{'mutants':>8}{'compile':>8}{'refused':>8}{'crash':>6}{'distinct':>9}{'=seed':>6}"
                  f"{'exit0/ran':>10}"]
        for name, row in seed["operators"].items():
            lines.append(f"{name:<13}{row['mutants']:>8}{row['compiles']:>8}{sum(row['refused'].values()):>8}"
                         f"{sum(row['crashes'].values()):>6}{row['distinct_digests']:>9}{row['equal_to_seed']:>6}"
                         f"{str(row['exit0']) + '/' + str(row['executes']):>10}")
            lines += [f"{'':<13}refused {count} {codes}" for codes, count in row["refused"].items()]
            lines += [f"{'':<13}failed run {f['name']} exit {f['exit']}" for f in row["failed"]]
        lines.append(f"  reuse    {'scenario':<8}{'planned':>8}{'plans':>6}  {'kept by plan':<18}{'kept by fork':<18}"
                     "provider/command/end neutral  refused")
        for name, row in [*seed["operators"].items(), ("TOTAL", {"reuse": seed["total"]})]:
            for scenario, fig in row["reuse"].items():
                align = "/".join(str(fig["alignment"].get(key, 0)) for key in ("provider", "command", "end"))
                lines.append(f"  {name:<13}{scenario:<8}{fig['planned']:>4}{fig['plans']:>6}  "
                             f"{_spread(fig['calls_kept_plan']):<18}{_spread(fig['calls_kept_fork']):<18}"
                             f"{align:<21}{fig['neutral']:>7}  {fig['refused'] or ''}")
    lines += ["", "operator errors (no mutation of that seed):"]
    lines += [f"  {key}: {message}" for key, message in report["operator_errors"].items()]
    lines += ["", "refusals (count, example):"]
    lines += [f"  {code}: {entry['count']}, {entry['example']}" for code, entry in report["refusals"].items()]
    lines += ["", "one plan per operator (runs_first; cut_reason):"]
    lines += [f"  {op}: {ex['name']} [{ex['scenario']}] runs_first={ex['runs_first']}; cut_reason={ex['cut_reason']}"
              for op, ex in report["plan_examples"].items()]
    lines.append(f"first cancelled commit classes over plans: {report['first_cancelled_classes']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile, run and plan every operator's mutants of the seeds.")
    parser.add_argument("--out", type=Path, default=results() / "census.json")
    args = parser.parse_args()
    report = measure()
    text = table(report)
    print(text)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.out.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
