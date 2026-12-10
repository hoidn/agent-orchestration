"""Exercise S1 twice on a clean checkout with synthetic logins and scripted CLIs.

Run with FT-1's scoring interpreter. The output directory must be new, outside
the checkout and visible to the comparison sandbox. It retains the wide oracle,
synthetic ledger, stage readout and a verdict on the repair path and resume.
"""

import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys

from experiments.compare import repos
from experiments.ft1.rehearsal import home_as
from experiments.harness_evolution.pilot_rehearsal import install_stand_ins
from experiments.seed_select import run as kit
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import write_test_sandbox_config


def verdict(cells, ledger):
    expected = {"direct_luna": (False, 1), "check_repair_luna": (True, 2)}
    starts = Counter(row["cell"] for row in ledger if row["event"] == "start")
    if len(cells) != 2 or starts != Counter({cell["cell"]: 1 for cell in cells}):
        return False
    observed = {}
    for cell in cells:
        if (cell["status"] != "observed" or cell.get("tokens") is None or cell.get("usd") is None
                or set(cell["calls_by_cli"]) - {"codex", "claude"} or cell["calls_by_cli"].get("claude")):
            return False
        observed[cell["cell"].split("/")[2]] = (cell["passed"], cell["calls_by_cli"].get("codex"))
    return observed == expected


def rehearse(output):
    runtime = kit.CHECKOUT
    commit = repos.runtime_commit(runtime)
    kit.require_qualified(runtime, [kit.SMOKE])
    repos.guard(repos.main_checkout(runtime), output)
    repos.visible_in_sandbox(output)
    output.mkdir(mode=0o700)
    home, bins, work = (output / name for name in ("home", "standins", "work"))
    home.mkdir()
    bins.mkdir()
    install_stand_ins(bins, home)
    pkg = kit.package(kit.SMOKE)
    script, plan, oracle = (output / name for name in ("answers.json", "plan.md", "wide-oracle.json"))
    repos.dump(script, {"tasks": {kit.SMOKE: {"marker": (pkg / "task.txt").read_text().strip(),
               "fix": {kit.L: 2}, "visible": [sys.executable, "-c", ""],
               "patch": (pkg / "anchors" / f"{kit.SMOKE}-upstream.diff").read_text()}}})
    with home_as(home):
        declaration = write_test_sandbox_config(bins, output / "sandbox.json", readonly_files=(script,),
                                                environment_names=("SEED_SET_STUB_PLAN",))
    plan.write_text(f"| 2026-12-10 | APPROVE seed-select scope=s1 runtime={commit} "
                    f"{kit.caps_text('s1', [kit.SMOKE])} | synthetic rehearsal only |\n")
    kit.wide_oracle(runtime, [kit.SMOKE], oracle)
    command = [str(kit.KIT / "run_seed_select.sh"), str(runtime), str(work), "s1", str(oracle)]
    env = {"PATH": closed_path(bins), "HOME": str(home), "SEED_SELECT_PYTHON": sys.executable,
           "SEED_SELECT_STANDINS": str(bins), "SEED_SELECT_REHEARSAL_PLAN": str(plan),
           "SEED_SET_STUB_PLAN": str(script), "COMPARE_SANDBOX": str(declaration)}
    ledger_path = home / ".local" / "state" / kit.STATE / "ledger.jsonl"
    initial_cells = None
    for name in ("first", "resume"):
        with (output / f"{name}.log").open("w") as log:
            done = subprocess.run(command, env=env, cwd=runtime, stdout=log, stderr=subprocess.STDOUT)
        if done.returncode:
            raise SystemExit(f"{name} exited {done.returncode}; see {log.name}")
        readout = repos.load(work / "results" / "readout-s1.json")
        if readout["mode"] != "rehearsal":
            raise SystemExit(f"{name}: stage readout has no rehearsal provenance")
        cells = readout["cells"]
        if not verdict(cells, kit.rows(ledger_path)):
            raise SystemExit(f"{name}: unexpected observations or physical starts; see {log.name}")
        if name == "first":
            initial_cells = cells
        elif cells != initial_cells:
            raise SystemExit(f"resume changed settled cells; see {log.name}")
    repos.dump(output / "rehearsal.json", {"mode": "rehearsal", "runtime": commit, "passed": True, "cells": cells})
    print(f"S1 stand-in rehearsal passed on {commit[:12]}: {output / 'rehearsal.json'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    rehearse(parser.parse_args().output.resolve())
