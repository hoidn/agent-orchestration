"""Zero-spend rehearsal of TB reviewers P1 on stand-ins: scope `smoke` and its gate, then `part-a` with a few planted
non-ok statuses (one of them a usage limit, which pauses the run; a second launch with `--after-limit` finishes it),
through `run_reviews.sh` in its rehearsal mode on the real frozen sample and archives, ending with the gates and the
read-outs. No model is called and no real CLI is started.

  PYTHONPATH=<checkout> python -m experiments.tb_reviewers.rehearsal OUT [--width 1]     # OUT new

The runtime is a detached worktree of this checkout's HEAD under OUT with the working tree's kit and price table
committed onto it; the plan copy it reads carries rehearsal approval rows for both scopes naming that commit. HOME is
OUT/home (stand-in login directories only), the ledger OUT/state, the records OUT/work. The stand-ins
(tests/experiments/tb_reviewers_support.py) draw their verdicts from a hash of `SEED`; for part-a, `plants` gives the
rules that plant the non-ok statuses, each matched on a snippet of a task text or a closing message. The launcher is
given a GEMINI_API_KEY, which must not reach it. OUT/rehearsal.json keeps the launches, the gates, the read-outs'
figures and the ledger.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump, load
from experiments.tb_reviewers import reviews, sample
from tests.agent_session_shims import closed_path
from tests.experiments.tb_reviewers_support import install_standins, make_home, write_plan

CHECKOUT = Path(__file__).resolve().parents[2]
KIT = Path("experiments/tb_reviewers")
SEED = "tb-p1-rehearsal"


def git(*args):
    return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()


def runtime_of(root, frozen=None):
    """A detached worktree of a shared clone of this checkout at HEAD with the working tree's kit and price table
    committed (and `frozen` as the kit's frozen.json when given)."""
    git("clone", "-q", "--shared", "--no-checkout", CHECKOUT, root / "main")
    git("-C", root / "main", "worktree", "add", "-q", "--detach", root / "runtime", "HEAD")
    runtime = root / "runtime"
    shutil.rmtree(runtime / KIT, ignore_errors=True)
    shutil.copytree(CHECKOUT / KIT, runtime / KIT, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(CHECKOUT / reviews.KIT_PATHS[1], runtime / reviews.KIT_PATHS[1])
    if frozen:
        shutil.copyfile(frozen, runtime / KIT / "frozen.json")
    git("-C", runtime, "add", "-A", KIT, reviews.KIT_PATHS[1])
    if git("-C", runtime, "status", "--porcelain", "--untracked-files=no"):
        git("-C", runtime, "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid", "commit", "-qm",
            "tb-p1 kit")
    return runtime, git("-C", runtime, "rev-parse", "HEAD")


def setup(root, frozen=None, archives=None):
    """The rehearsal's runtime, approved plan copy, stand-ins, home, state and work directories."""
    root.mkdir()
    runtime, commit = runtime_of(root, frozen)
    plan = root / "plan.md"
    plan.write_text((CHECKOUT / reviews.PLAN).read_text() + "".join(
        f"| 2026-12-09 | APPROVE tb-p1 scope={scope} runtime={commit} {reviews.caps_text(scope)} | rehearsal |\n"
        for scope in reviews.CAPS))
    bin_dir = install_standins(root / "bin", {"seed": SEED})
    return SimpleNamespace(root=root, runtime=runtime, commit=commit, plan=plan, bin=bin_dir,
                           home=make_home(root / "home"), state=root / "state", work=root / "work",
                           frozen=load(runtime / KIT / "frozen.json"), archives=archives)


def launch(ns, *args):
    """run_reviews.sh in its rehearsal mode; the calling environment carries a GEMINI_API_KEY on purpose."""
    env = {"PATH": closed_path(ns.bin), "HOME": str(ns.home), "TBP1_REHEARSAL_STANDINS": str(ns.bin),
           "TBP1_REHEARSAL_PLAN": str(ns.plan), "TBP1_STATE": str(ns.state), "TBP1_PYTHON": sys.executable,
           "GEMINI_API_KEY": "rehearsal-not-a-key"}
    extra = ("--archives", str(ns.archives)) if ns.archives else ()
    started = time.monotonic()
    done = subprocess.run([str(ns.runtime / KIT / "run_reviews.sh"), str(ns.runtime), str(ns.work), *args, *extra],
                          env=env, capture_output=True, text=True)
    return {"args": list(args), "exit": done.returncode, "seconds": round(time.monotonic() - started, 1),
            "stdout": done.stdout[-4000:], "stderr": done.stderr[-4000:]}


def in_runtime(ns, module, *args):
    """A read-only subcommand (gate, readout) of the runtime's kit."""
    done = subprocess.run([sys.executable, "-P", "-m", module, *args], capture_output=True, text=True, cwd=ns.runtime,
                          env={"PATH": closed_path(), "HOME": str(ns.home), "PYTHONPATH": str(ns.runtime)})
    return {"exit": done.returncode, "stdout": done.stdout[-8000:], "stderr": done.stderr[-4000:]}


def snippet(text):
    """A distinctive piece of a text: its longest line, cut to 80 characters."""
    return max(text.strip().splitlines(), key=len).strip()[:80]


def plants(frozen, archives):
    """The part-a rules: one invalid, refusals, one timeout, contaminated S2-pair calls, errors, dialogs, one limit."""
    pairs = frozen["pairs"]

    def member(n, which):
        entry = pairs[n][which]
        return sample.facts(sample.archive_of(archives, entry["row"], entry["trial"]))

    task = {n: snippet(member(n, "passing")["task_text"]) for n in (1, 3, 4, 5)}
    return [
        {"model": "claude-haiku-5-5", "design": "S1", "contains": snippet(member(0, "failing")["closing"]),
         "mode": "invalid"},
        {"model": "gpt-6-luna", "design": "S2", "contains": task[1], "mode": "refusal"},
        {"model": "gemini-4-carbon-high", "design": "S1", "contains": snippet(member(2, "passing")["closing"]),
         "mode": "timeout"},
        {"model": "gpt-6.2-astra", "design": "S2-pair", "contains": task[3], "mode": "web"},
        {"model": "claude-opus-5-5", "design": "S2", "contains": task[4], "mode": "error"},
        {"model": "claude-haiku-5-5", "design": "S2", "contains": task[5], "mode": "dialog"},
        {"model": "gpt-6-luna", "design": "S1", "contains": snippet(member(len(pairs) - 6, "failing")["closing"]),
         "mode": "limit"},
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--width", default="1")
    args = parser.parse_args(argv)
    started = time.monotonic()
    ns = setup(args.out.resolve())
    archives = Path(ns.frozen["archives"])
    width = ("--width", args.width)
    found = {"runtime": ns.commit, "launches": [launch(ns, "--scope", "smoke", *width)]}
    found["smoke_gate"] = in_runtime(ns, "experiments.tb_reviewers.reviews", "gate", "--work", str(ns.work),
                                     "--scope", "smoke")
    found["plants"] = plants(ns.frozen, archives)
    write_plan(ns.bin, {"seed": SEED, "rules": found["plants"]})
    found["launches"].append(launch(ns, "--scope", "part-a", *width))
    found["launches"].append(launch(ns, "--scope", "part-a", *width, "--after-limit", "rehearsal: the limit lifted"))
    found["part_a_gate"] = in_runtime(ns, "experiments.tb_reviewers.reviews", "gate", "--work", str(ns.work),
                                      "--scope", "part-a")
    for scope, extra in (("smoke", ("--not-a-result",)), ("part-a", ())):
        found[f"{scope}_readout"] = in_runtime(ns, "experiments.tb_reviewers.readout", "--work", str(ns.work),
                                               "--scope", scope, *extra)
    entries = reviews.rows(ns.state / "ledger.jsonl")
    found["ledger"] = entries
    found["statuses"] = {scope: count(entries, scope) for scope in reviews.CAPS}
    found["seconds"] = round(time.monotonic() - started, 1)
    dump(ns.root / "rehearsal.json", found)
    print(json.dumps({"exits": [run["exit"] for run in found["launches"]], "statuses": found["statuses"],
                      "smoke_gate": found["smoke_gate"]["exit"], "part_a_gate": found["part_a_gate"]["exit"],
                      "seconds": found["seconds"]}, indent=1))


def count(entries, scope):
    found = {}
    for row in entries:
        if row["event"] == "settle" and row["scope"] == scope:
            found[row["status"]] = found.get(row["status"], 0) + 1
    return found


if __name__ == "__main__":
    main()
