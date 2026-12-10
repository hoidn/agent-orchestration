"""Zero-spend rehearsal of the harness-evolution pilot on stand-ins, driven through `run_pilot.sh` in its rehearsal
mode on the smallest eligible package, scored by that package's real hidden set, ending in the real read-out. No
model is called and no real CLI is started.

The stand-ins are seed-set study 2's scripted `claude` and `codex` (tests/experiments/seed_set_offline_support.py,
as FT-1's rehearsal installs them, the `codex` also answering `login status` as a ChatGPT login), behind the comparison
harness's real shims, sandbox and model guard, on a closed PATH, with an empty HOME holding only stand-in logins.
Here they answer in the pilot programs' records: each call fills the fields its prompt's output contract names, a
reviewer (a contract with `ok`) never edits and always objects, and every other call counts its attempt in the tree
and applies the reference fix from attempt `FIX[model]` on (Haiku's second; Luna never). The runtime is a detached
worktree of a shared clone of this checkout's HEAD with the working tree's kit committed onto it, `single.orc`
replaced by `check_repair`'s body (three calls where the table allows one: the shim's cap must refuse the second),
and an oracle record measured on that runtime for the one package. The launches, one ledger:

  1. the wiring cell (`review_luna`, both CLIs in one unit), `check_repair` (Haiku) and `check_repair_luna` (Luna);
  2. `single` over its cap;
  3. `single_luna` cut by a stand-in usage limit: the launcher pauses (exit 4);
  4. `--after-limit`, then `retry`;
  5. `takeover` whose Luna session records another model: the audit stops the pilot (exit 5).

The launcher is given a GEMINI_API_KEY, which must not reach it.

  PATH=<checkout>/experiments/thread_m/no_provider:$PATH PYTHONPATH=<checkout> \\
      python -m experiments.harness_evolution.pilot_rehearsal ROOT      # ROOT new; ROOT/rehearsal.json kept
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump, load
from experiments.ft1 import rehearsal as ft1_rehearsal
from experiments.ft1 import stage_a
from experiments.harness_evolution import pilot
from experiments.harness_evolution.pilot import H, L
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import OUTSIDE_SANDBOX_MOUNTS, write_test_sandbox_config
from tests.experiments.seed_set_offline_support import CODEX_STUB, STUB, stand_in_codex_login, stand_in_login

CHECKOUT = Path(__file__).resolve().parents[2]
KIT = Path("experiments/harness_evolution")
TASK = "0549625e53-withheld"  # the smallest eligible package: two hidden nodes, a 113-line withheld test file
FIX = {H: 2, L: None}  # the unit's first implementing call that applies the reference fix, by model; None: never
OVERRIDES = {"single.orc": ("check_repair.orc", "(defmodule check_repair)", "(defmodule single)")}
FIELDS = r'''fields = dict(re.findall(r'^\s*"(\w+)": <(\w+)>', prompt.rsplit("## Output Contract", 1)[-1], re.M))
'''
REVIEWER = '''elif "ok" in fields:  # a reviewer: never edits, always objects
    result = {"ok": False, "findings": "stand-in objection"}
else:
    counter = Path(".orchestrate/stub-attempts")'''
RESULT = 'result = {"summary": f"attempt {attempt}", "account": "applied the reference fix" if fixes else "none"}'


def shaped(text):
    """A seed-set stand-in answering in the record its prompt's output contract names (`FIELDS`), with a reviewer."""
    for old, new in (("key, entry = next(", FIELDS + "key, entry = next("),
                     ('else:\n    counter = Path(".orchestrate/stub-attempts")', REVIEWER),
                     (RESULT, 'result = {name: f"attempt {attempt}" for name in fields}')):
        if text.count(old) != 1:
            raise SystemExit(f"the seed-set stand-in has changed: {old!r} is not found once")
        text = text.replace(old, new)
    return text


def install_stand_ins(fakebin, home):
    (fakebin / "claude").write_text(shaped(STUB))
    (fakebin / "codex").write_text(shaped(CODEX_STUB).replace(
        "from pathlib import Path\n", "from pathlib import Path\n" + ft1_rehearsal.LOGIN_STATUS, 1))
    for name in ("claude", "codex"):
        (fakebin / name).chmod(0o755)
    stand_in_login(home / ".claude")
    stand_in_codex_login(home / ".codex")


def stand_in_plan(**extra):
    package = stage_a.package(TASK)
    return {"tasks": {TASK: {"marker": (package / "task.txt").read_text().strip(), "fix": FIX,
                             "visible": [sys.executable, "-c", ""],
                             "patch": (package / "anchors" / f"{TASK}-upstream.diff").read_text()}}, **extra}


def runtime_of(root):
    """A detached worktree of a shared clone of this checkout at HEAD, with the working tree's kit, the overrides
    and the oracle record for `TASK` committed."""
    git = ft1_rehearsal.git
    git("clone", "-q", "--shared", "--no-checkout", CHECKOUT, root / "main")
    git("-C", root / "main", "worktree", "add", "-q", "--detach", root / "runtime", "HEAD")
    runtime = root / "runtime"
    shutil.rmtree(runtime / KIT, ignore_errors=True)
    shutil.copytree(CHECKOUT / KIT, runtime / KIT, ignore=shutil.ignore_patterns("__pycache__", "pilot_oracle.json"))
    programs = runtime / KIT / "pilot_programs"
    for name, (source, old, new) in OVERRIDES.items():
        (programs / name).write_text((programs / source).read_text().replace(old, new))
    measure = (f"from pathlib import Path; from experiments.harness_evolution import pilot; "
               f"pilot.oracle(Path({str(runtime)!r}), quotas={{{pilot.tier_of(TASK)!r}: 1}}, only=({TASK!r},))")
    subprocess.run([sys.executable, "-P", "-c", measure], cwd=runtime, check=True, capture_output=True, text=True,
                   env={"PATH": closed_path(), "PYTHONPATH": str(runtime), "HOME": str(root)})
    git("-C", runtime, "add", "-A", KIT)
    git("-C", runtime, "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid", "commit", "-qm",
        "hevo pilot kit")
    return runtime, git("-C", runtime, "rev-parse", "HEAD")


def setup(root):
    """The rehearsal's runtime, approved plan copy, stand-ins, home and sandbox declaration (the directory under the
    sandbox-visible cache is made last, so a failing setup leaves nothing there)."""
    root.mkdir()
    runtime, commit = runtime_of(root)
    plan = root / "plan.md"
    plan.write_text((CHECKOUT / pilot.PLAN).read_text() + f"| 2026-12-09 | APPROVE {pilot.STATE} scope=pilot "
                    f"runtime={commit} {pilot.caps_text('pilot')} | rehearsal on stand-ins |\n")
    OUTSIDE_SANDBOX_MOUNTS.mkdir(parents=True, exist_ok=True)
    outside = Path(tempfile.mkdtemp(dir=OUTSIDE_SANDBOX_MOUNTS))  # what the sandbox must see: not under /tmp
    home, fakebin, stub_plan = root / "home", outside / "fakebin", outside / "stub-plan.json"
    for directory in (home, fakebin):
        directory.mkdir()
    install_stand_ins(fakebin, home)
    dump(stub_plan, stand_in_plan())
    with ft1_rehearsal.home_as(home):
        declaration = write_test_sandbox_config(fakebin, root / "sandbox.json", readonly_files=(stub_plan,),
                                                environment_names=("SEED_SET_STUB_PLAN",))
    return SimpleNamespace(root=root, outside=outside, home=home, fakebin=fakebin, runtime=runtime, commit=commit,
                           stub_plan=stub_plan, sandbox=declaration, plan=plan, work=outside / "work",
                           ledger=home / ".local" / "state" / pilot.STATE / "ledger.jsonl")


def launch(ns, *args):
    """run_pilot.sh in its rehearsal mode; the calling environment carries a GEMINI_API_KEY on purpose."""
    env = {"PATH": closed_path(ns.fakebin), "HOME": str(ns.home), "HEVO_REHEARSAL_STANDINS": str(ns.fakebin),
           "HEVO_REHEARSAL_PLAN": str(ns.plan), "SEED_SET_STUB_PLAN": str(ns.stub_plan),
           "COMPARE_SANDBOX": str(ns.sandbox), "HEVO_PYTHON": sys.executable, "GEMINI_API_KEY": "rehearsal-not-a-key"}
    started = time.monotonic()
    done = subprocess.run([str(ns.runtime / KIT / "run_pilot.sh"), str(ns.runtime), str(ns.work), *args],
                          env=env, capture_output=True, text=True)
    return {"args": list(args), "exit": done.returncode, "seconds": round(time.monotonic() - started, 1),
            "stdout": done.stdout[-6000:], "stderr": done.stderr[-6000:]}


def cell(program, trial=0):
    return f"{TASK}/{program}/{trial}"


def rehearse(ns):
    """The five launches of the module's docstring, in order, on one ledger; their results and the ledger."""
    launches = [launch(ns, "--cells", cell("review_luna"), cell("check_repair"), cell("check_repair_luna")),
                launch(ns, "--cells", cell("single"))]
    dump(ns.stub_plan, stand_in_plan(usage_limit={"task": TASK, "model": L, "reset": int(time.time())}))
    launches.append(launch(ns, "--cells", cell("single_luna")))
    dump(ns.stub_plan, stand_in_plan())
    launches.append(launch(ns, "--cells", cell("retry"), "--after-limit", "rehearsal: the stand-in's limit was lifted"))
    dump(ns.stub_plan, stand_in_plan(rollout_model="gpt-6.1-sol"))
    launches.append(launch(ns, "--cells", cell("takeover")))
    return {"runtime": ns.commit, "launches": launches, "ledger": stage_a.rows(ns.ledger),
            "readout": load(ns.work / "results" / "readout.json"), "units": unit_facts(ns)}


def unit_facts(ns):
    """{cell: the settled unit's hevo.json} of every unit that reached its settlement."""
    found = {}
    for row in stage_a.events(stage_a.rows(ns.ledger), "settle").values():
        if row.get("records") and Path(row["records"], "hevo.json").is_file():
            found[row["cell"]] = load(Path(row["records"], "hevo.json"))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    args = parser.parse_args(argv)
    ns = setup(args.root.resolve())
    try:
        found = rehearse(ns)
        dump(ns.root / "rehearsal.json", found)
        print(json.dumps({"exits": [run["exit"] for run in found["launches"]],
                          "settled": {c: {k: r.get(k) for k in ("status", "passed", "calls_by_cli", "usd", "why")}
                                      for c, r in stage_a.events(found["ledger"], "settle").items()}}, indent=1))
        print((ns.work / "results" / "readout.md").read_text())
    finally:
        ft1_rehearsal.cleanup(ns)


if __name__ == "__main__":
    main()
