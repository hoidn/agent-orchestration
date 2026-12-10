"""L3's zero-spend task preparation (docs/plans/2026-12-09-agent-plan-and-apply-plan.md, the L3 revision): seed-set
study 2's Tasks 6 to 9 on copies of the 23 T1 and T2 check-withheld packages, then FT-1's oracle check on every
candidate. Study 2's own files (experiments/seed_set/tasks, tasks.jsonl and its records) are read, never written; the
copies and every record live under experiments/plan_apply_check/l3/. No model is called.

  python -m experiments.plan_apply_check.l3_tasks copy                 copy the 23 packages (once)
  python -m experiments.plan_apply_check.l3_tasks rehide --work W      Task 6: one node per test function
  python -m experiments.plan_apply_check.l3_tasks fitness              Tasks 7 and 8: fitness.json from l3/audit.py
                                                                       and l3/review.json; each kept copy rewritten
  python -m experiments.plan_apply_check.l3_tasks leak --work W        Task 9: the leak audit of every copy
  python -m experiments.plan_apply_check.l3_tasks anchors --work W     Task 9: three guarded repetitions per kept copy
  python -m experiments.plan_apply_check.l3_tasks verify               Task 7's and 8's checks on every kept copy
  python -m experiments.plan_apply_check.l3_tasks oracle --work W      FT-1's oracle check on every candidate

Scoring uses this checkout's experiments/seed_set and experiments/compare, whose scoring path must equal FT-1's
oracle record's (both are `anchors.scoring_path_hash`).
"""

from __future__ import annotations

import argparse
import json
import runpy
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.compare import repos
from experiments.seed_set import anchors, build_tasks as b, forms, host, leak_audit, tiers

HERE = Path(__file__).resolve().parent / "l3"
TASKS = HERE / "tasks"
FT1_RT = Path("/home/ollie/ft1-rt")
FT1_SCORING_PATH = "4822bee704a895887687b0cd724a134f670848639535b6a2fe2688a3711eec63"
STUDY_2 = ("b18207f951", "8dbd13c7b8", "b4dd0caf18", "658374e119", "bb9f34adf6", "f4378f6036", "586d66242d",
           "fd107dae29", "2138361feb", "5581e78b2a", "53f2778113", "d1d4172d72", "c9527756fe", "02a0067be4",
           "4da856acda")  # the screened study-2 candidates; b18207f951 is already in FT-1's oracle record
ORACLE_REPS = 2


def rows() -> list[dict]:
    return [json.loads(line) for line in (b.HERE / "tasks.jsonl").read_text().splitlines()]


def candidates() -> list[dict]:
    """The usable T1 and T2 rows, each with a check-withheld package."""
    return [r for r in rows() if r["tier"] in ("T1", "T2") and not r.get("rejected") and r.get("withheld_id")]


def record(name: str) -> dict:
    path = HERE / name
    return json.loads(path.read_text()) if path.is_file() else {}


def write(name: str, value: dict) -> None:
    (HERE / name).write_text(json.dumps(dict(sorted(value.items())), indent=1, sort_keys=True) + "\n")


def copy() -> None:
    TASKS.mkdir(parents=True, exist_ok=False)
    for row in candidates():
        shutil.copytree(b.HERE / "tasks" / row["withheld_id"], TASKS / row["withheld_id"])
    print(len(candidates()), "packages copied")


def rehide(work: Path) -> None:
    done = record("hidden_sets.json")
    todo = [r for r in candidates() if r["withheld_id"] not in done]
    with ThreadPoolExecutor(4) as pool:
        for row, result in zip(todo, pool.map(
                lambda r: tiers.rehide_package(TASKS / r["withheld_id"], [r["visible"], *r["hidden"]], work), todo)):
            done = record("hidden_sets.json") | {row["withheld_id"]: result}
            write("hidden_sets.json", done)
            print(row["withheld_id"], result["nodes"], "nodes", result["seconds_one_rep"], "s", flush=True)


STATEMENT_HEAD = "What the change must do, as tests kept out of the repository check it:"
STATEMENT_TAIL = "The existing tests must keep passing."


def statement(commit: str, sentences: list[str]) -> str:
    message = subprocess.run(["git", "-C", str(b.ROOT), "log", "-1", "--format=%B", commit], check=True,
                             capture_output=True, text=True).stdout.strip()
    return "\n".join([message, "", STATEMENT_HEAD, *sentences, STATEMENT_TAIL]) + "\n"


def fitness_row(row: dict, verdicts: list, reviews: dict, existing: list[str]) -> dict:
    nodes = [row["visible"], *row["hidden"]]
    if len(verdicts) != len(nodes):
        raise SystemExit(f"{row['id']}: {len(verdicts)} verdicts for {len(nodes)} fail-to-pass nodes")
    review = reviews.get(row["id"], {})
    checks = []
    for index, (node, verdict) in enumerate(zip(nodes, verdicts)):
        fit, second, third = verdict
        check = {"node": node, "fit": fit, "why": second if fit else third,
                 "review": (review.get("nodes") or [None] * len(nodes))[index], "ruling": None}
        checks.append(check | ({"sentence": third} if fit else {"rule": second}))
    fit = [c["node"] for c in checks if c["fit"]]
    return {"id": row["withheld_id"], "task": row["id"], "commit": row["commit"], "tier": row["tier"],
            "auditor": runpy.run_path(str(HERE / "audit.py"))["AUDITOR"],
            "reviewer": reviews.get("_reviewer"), "statement_review": review.get("statement"),
            "checks": checks, "visible": fit[0] if fit else None, "existing": existing, "kept": len(fit) >= 2}


def rewrite(pkg: Path, row: dict, fitness_entry: dict) -> None:
    """A kept copy: the statement as intent.txt and the start of task.txt, hidden_tests.txt as the fit nodes then
    the existing-test nodes; when the first fit node is not the old visible one, dev-check.json names it and
    withheld/ is rebuilt as the builder builds it (each test file with every other fail-to-pass function removed)."""
    checks = fitness_entry["checks"]
    text = statement(row["commit"], [c["sentence"] for c in checks if c["fit"]])
    (pkg / "intent.txt").write_text(text)
    (pkg / "task.txt").write_text(text + "\n" + forms.WITHHELD_TASK)
    fit = [c["node"] for c in checks if c["fit"]]
    (pkg / "hidden_tests.txt").write_text("".join(f"{n}\n" for n in [*fit, *fitness_entry["existing"]]))
    config = json.loads((pkg / "seed/dev-check.json").read_text())
    if config["argv"][-1] != fit[0]:
        config["argv"][-1] = fit[0]
        (pkg / "seed/dev-check.json").write_text(json.dumps(config, indent=2) + "\n")
        others = {c["node"] for c in checks} - {fit[0]}
        for path in (pkg / "withheld").rglob("*.py"):
            rel = path.relative_to(pkg / "withheld").as_posix()
            names = {n.split("::", 1)[1] for n in others if n.startswith(rel + "::")}
            path.write_text(b.strip_functions((pkg / "hidden" / rel).read_text(), names))
    fitness_entry["statement_sha256"] = repos.sha256_file(pkg / "intent.txt")


def fitness() -> None:
    """fitness.json from the audit and the review; every kept copy rewritten (the copies are re-copied from study
    2's packages first, then Task 6's hidden set re-applied, so a rerun starts from the same bytes)."""
    audit = runpy.run_path(str(HERE / "audit.py"))["AUDIT"]
    reviews = json.loads((HERE / "review.json").read_text()) if (HERE / "review.json").is_file() else {}
    hidden_sets = record("hidden_sets.json")
    found = {}
    for row in candidates():
        pid = row["withheld_id"]
        if pid not in hidden_sets:
            raise SystemExit(f"{pid}: Task 6 has not run")
        entry = fitness_row(row, audit[row["id"]], reviews, hidden_sets[pid]["existing"])
        if entry["kept"]:
            pkg = TASKS / pid
            shutil.rmtree(pkg)
            shutil.copytree(b.HERE / "tasks" / pid, pkg)
            rewrite(pkg, row, entry)
        found[pid] = entry
    write("fitness.json", found)
    print(sum(e["kept"] for e in found.values()), "kept of", len(found))


def kept() -> list[str]:
    fitness = record("fitness.json")
    return [pid for pid, row in fitness.items() if row["kept"]]


def leak(work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    found = {}
    for row in candidates():
        found[row["withheld_id"]] = {"failed": leak_audit.audit(TASKS / row["withheld_id"], work, [row["commit"]])}
        print(row["withheld_id"], found[row["withheld_id"]]["failed"] or "clean", flush=True)
    write("leak_audit.json", found)


def anchor_check(work: Path) -> None:
    if (path := anchors.scoring_path_hash(b.ROOT)) != FT1_SCORING_PATH:
        raise SystemExit(f"scoring path {path} is not FT-1's {FT1_SCORING_PATH}")
    found = record("anchor_stability.json")
    todo = [pid for pid in kept() if found.get(pid, {}).get("sha256") != b.package_hash(TASKS / pid)]
    with ThreadPoolExecutor(anchors.WIDTH) as pool:
        for pid, entry in zip(todo, pool.map(lambda pid: anchors.check(TASKS / pid, work), todo)):
            found = record("anchor_stability.json") | {pid: entry | {"scoring_path": FT1_SCORING_PATH}}
            write("anchor_stability.json", found)
            print(pid, "stable" if entry["stable"] else f"UNSTABLE {entry['reference_failing']}", flush=True)


def verify() -> list[str]:
    """Task 7's and Task 8's code checks (`tiers.fitness_problem`) on every kept copy, then a stable anchor entry at
    its hash and a clean leak audit."""
    fitness, stability, leaks = record("fitness.json"), record("anchor_stability.json"), record("leak_audit.json")
    problems = []
    for pid, row in fitness.items():
        why = tiers.fitness_problem(TASKS / pid, row)
        if row["kept"] and not why:
            entry = stability.get(pid)
            why = ("anchors not measured" if not entry or entry["sha256"] != b.package_hash(TASKS / pid) else
                   None if entry["stable"] else "anchors unstable")
            why = why or (f"leak audit {leaks[pid]['failed']}" if leaks.get(pid, {}).get("failed") else None)
        problems += [f"{pid}: {why}"] if why else []
    return problems


def package_of(task: str) -> Path:
    return TASKS / task if (TASKS / task).is_dir() else FT1_RT / "experiments/seed_set/tasks" / task


def expected(task: str) -> list[str]:
    """The nodes the base must fail: its anchor record's base failures (study 2's for its tasks, L3's for copies),
    which must head the package's hidden list."""
    source = HERE / "anchor_stability.json" if (TASKS / task).is_dir() else FT1_RT / "experiments/seed_set" / \
        "anchor_stability.json"
    entry = json.loads(source.read_text())[task]
    if entry["sha256"] != b.package_hash(package_of(task)):
        raise SystemExit(f"{task}: the anchor record is of another package version")
    failing = sorted(entry["runs"][0][f"{task}-base"])
    hidden = (package_of(task) / "hidden_tests.txt").read_text().split()
    if not failing or failing != sorted(hidden[:len(failing)]):
        raise SystemExit(f"{task}: the recorded base failures are not the head of hidden_tests.txt")
    return failing


def oracle_task(task: str) -> dict:
    """FT-1's `oracle_task`: twice, the reference and the untouched base on fresh clones scored behind the guard;
    passes when the reference fails nothing and the base fails exactly the expected nodes every time."""
    pkg, failing, runs = package_of(task), expected(task), []
    for _ in range(ORACLE_REPS):
        started = time.monotonic()
        reference = host.hidden_check(pkg, pkg / "anchors" / f"{task}-upstream.diff", FT1_RT)
        base = host.hidden_check(pkg, pkg / "anchors" / f"{task}-base.diff", FT1_RT)
        runs.append({"reference": reference, "base": base, "seconds": round(time.monotonic() - started, 1)})
    passed = all(r["reference"]["passed"] is True and r["base"]["passed"] is False
                 and sorted(r["base"]["failing"]) == failing for r in runs)
    return {"sha256": b.package_hash(pkg), "passed": passed, "expected_base_failing": failing, "runs": runs}


def oracle() -> None:
    if (path := anchors.scoring_path_hash(b.ROOT)) != FT1_SCORING_PATH:
        raise SystemExit(f"scoring path {path} is not FT-1's {FT1_SCORING_PATH}")
    found = record("oracle.json")
    order = [f"{t}-withheld" for t in STUDY_2[1:]] + [pid for pid in kept() if not verify_one(pid)]
    todo = [t for t in order if found.get(t, {}).get("sha256") != b.package_hash(package_of(t))]
    with ThreadPoolExecutor(4) as pool:
        for task, entry in zip(todo, pool.map(oracle_task, todo)):
            found = record("oracle.json") | {task: entry | {"scoring_path": FT1_SCORING_PATH}}
            write("oracle.json", found)
            print(task, "passed" if entry["passed"] else "FAILED", [r["seconds"] for r in entry["runs"]], flush=True)


def verify_one(pid: str) -> list[str]:
    return [p for p in verify() if p.startswith(f"{pid}:")]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("copy", "rehide", "fitness", "leak", "anchors", "verify", "oracle"))
    parser.add_argument("--work", type=Path)
    args = parser.parse_args(argv)
    if args.command == "copy":
        copy()
    elif args.command == "verify":
        problems = verify()
        print("\n".join(problems) or "verified")
        return 1 if problems else 0
    elif args.command == "oracle":
        oracle()
    elif args.command == "fitness":
        fitness()
    else:
        {"rehide": rehide, "leak": leak, "anchors": anchor_check}[args.command](args.work.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
