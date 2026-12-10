"""Zero-spend rehearsal of the proposer smoke on stand-ins: `run_proposer.sh` in its rehearsal mode, scope `first5`,
with the stand-in `claude`, `codex` and `agy` of `standin.py` on a closed PATH, an empty HOME (so the run's ledger is
ROOT/first5/home/.local/state/hevo-e1/ledger.jsonl) and an approved plan copy, then the read-out. No model is called
and no real CLI is started.

  PYTHONPATH=<checkout> python -m experiments.harness_evolution.proposer.rehearsal ROOT     # ROOT new; a few minutes

The runtime is a detached worktree of a shared clone of this checkout's HEAD with the working tree's proposer kit
committed onto it (`CARRIED`); the plan copy carries a rehearsal approval row naming that commit. The
stand-ins follow `first5_plan`: per job, the parent unchanged, a mechanical mutant (one operator edit), a novel
program (a changed prompt body, or two operator edits), a program that does not parse, no program, or a metered
failure. The launcher is given a GEMINI_API_KEY, which must not reach it.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump
from experiments.harness_evolution.operators import OPERATORS
from experiments.harness_evolution.paths import SEEDS
from experiments.harness_evolution.proposer import smoke
from experiments.mutants.check import outcome, read_source
from experiments.mutants.operators import apply
from tests.agent_session_shims import closed_path

CHECKOUT = Path(__file__).resolve().parents[3]
KIT = Path("experiments/harness_evolution/proposer")
CARRIED = (KIT,)  # working-tree paths committed onto the runtime
UNPARSABLE = "(workflow-lisp ("
# per author, its first five jobs: the kind of child its stand-in writes (`children`)
FIRST5 = {"opus": ("parent", "mutant", "prompt", "unparsable", "parent"),
          "astra": ("two_edits", "parent", "none", "mutant", "prompt"),
          "carbon": ("parent", "mutant", "prompt", "parent", "none"),
          "haiku": ("error", "parent", "unparsable", "error", "parent"),
          "luna": ("mutant", "two_edits", "parent", "parent", "mutant")}


def git(*args):
    return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()


def compile_text(seed, text):
    """`outcome` of `text` compiled as `<seed>.orc` in a temporary copy of the seeds."""
    with tempfile.TemporaryDirectory(prefix="hevo-rehearsal-") as scratch:
        work = Path(scratch) / "seeds"
        shutil.copytree(SEEDS, work)
        (work / f"{seed}.orc").write_text(text, encoding="utf-8")
        return outcome(work, seed)


def first_compiling(seed, text, operator):
    return next(new for m in OPERATORS[operator](text) if compile_text(seed, new := apply(text, m))[0] == "compiles")


def children(seed):
    """The child texts a stand-in writes for a job of `seed`, by kind (None: it writes nothing)."""
    text = read_source(SEEDS / f"{seed}.orc")
    mutant = first_compiling(seed, text, "setting")
    return {"parent": text, "mutant": mutant, "two_edits": first_compiling(seed, mutant, "route"),
            "prompt": text.replace("Implement this change there:", "Make this change there, keeping it small:"),
            "unparsable": UNPARSABLE, "none": None, "error": text}


def first5_plan():
    """(the stand-ins' plan, the expected settle per job: status, compile outcome, digest, kind)."""
    texts = {seed: children(seed) for seed in smoke.SEED_ORDER}
    plan, expected = {"jobs": {}}, {}
    for job in smoke.scoped("first5"):
        kind = FIRST5[job["author"]][job["n"] - 1]
        child = texts[job["seed"]][kind]
        plan["jobs"][job["id"]] = ({"child": "none" if child is None else child}
                                   | ({"exit": 3} if kind == "error" else {}))
        status = {"none": "invalid", "error": "error"}.get(kind, "ok")
        found = compile_text(job["seed"], child) if status == "ok" else (None,)
        expected[job["id"]] = {"status": status, "compile": found[0], "kind": kind,
                               "digest": found[1] if found[0] == "compiles" else None}
    return plan, expected


def runtime_of(root):
    """A detached worktree of a shared clone of this checkout at HEAD, with `CARRIED` from the working tree."""
    head = git("-C", CHECKOUT, "rev-parse", "HEAD")
    git("clone", "-q", "--shared", "--no-checkout", CHECKOUT, root / "main")
    git("-C", root / "main", "worktree", "add", "-q", "--detach", root / "runtime", head)
    runtime = root / "runtime"
    for path in CARRIED:
        if (CHECKOUT / path).is_dir():
            shutil.rmtree(runtime / path, ignore_errors=True)
            shutil.copytree(CHECKOUT / path, runtime / path,
                            ignore=shutil.ignore_patterns("__pycache__", ".orchestrate"))
        else:
            shutil.copyfile(CHECKOUT / path, runtime / path)
    git("-C", runtime, "add", "-A", *CARRIED)
    if git("-C", runtime, "status", "--porcelain", "--untracked-files=no"):
        git("-C", runtime, "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid", "commit", "-qm",
            "proposer kit")
    return runtime, git("-C", runtime, "rev-parse", "HEAD")


def approved(commit, scope="first5", extra=""):
    """The plan's text with a rehearsal approval row naming `commit` and the kit's caps text, then `extra`."""
    return ((CHECKOUT / smoke.PLAN).read_text() + f"| 2026-12-09 | APPROVE hevo-e1 scope={scope} runtime={commit} "
            f"{smoke.caps_text(scope)} | rehearsal on stand-ins |\n" + extra)


def scenario(root, runtime, inputs, plan, plan_text):
    """A fresh home, work root (holding a copy of `inputs`), stand-in directory and plan copy under `root`."""
    home, work, bins = root / "home", root / "work", root / "bin"
    for directory in (root, home, work, bins):
        directory.mkdir()
    shutil.copytree(inputs, work / "inputs")
    for cli in ("claude", "codex", "agy"):
        (bins / cli).write_text(f"#!{sys.executable}\n" + (CHECKOUT / KIT / "standin.py").read_text())
        (bins / cli).chmod(0o755)
    dump(bins / "plan.json", plan)
    (root / "plan.md").write_text(plan_text)
    return SimpleNamespace(root=root, runtime=runtime, home=home, work=work, bin=bins, plan=root / "plan.md",
                           ledger=home / ".local" / "state" / "hevo-e1" / "ledger.jsonl")


def launch(ns, *args):
    """run_proposer.sh in its rehearsal mode; the calling environment carries a GEMINI_API_KEY on purpose."""
    env = {"PATH": closed_path(ns.bin), "HOME": str(ns.home), "HEVO_REHEARSAL_STANDINS": str(ns.bin),
           "HEVO_REHEARSAL_PLAN": str(ns.plan), "HEVO_PYTHON": sys.executable, "GEMINI_API_KEY": "rehearsal-not-a-key"}
    done = subprocess.run([str(ns.runtime / KIT / "run_proposer.sh"), str(ns.runtime), str(ns.work), *args], env=env,
                          capture_output=True, text=True)
    return {"exit": done.returncode, "stdout": done.stdout[-6000:], "stderr": done.stderr[-6000:]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root.resolve()
    root.mkdir()
    runtime, commit = runtime_of(root)
    smoke.build_inputs(root / "inputs-src", sets=2)
    plan, expected = first5_plan()
    ns = scenario(root / "first5", runtime, root / "inputs-src" / "inputs", plan, approved(commit))
    launched = launch(ns, "--scope", "first5")
    print(json.dumps({"exit": launched["exit"], "stderr": launched["stderr"][-2000:]}, indent=1))
    found = smoke.write_readout(ns.work, ns.ledger)
    settled = {row["id"]: row for row in found["proposals"] if row["status"] != "not run"}
    print(json.dumps({job: [want, {k: settled.get(job, {}).get(k) for k in ("status", "compile", "digest")}]
                      for job, want in expected.items()}, indent=1))


if __name__ == "__main__":
    main()
