"""Zero-spend rehearsal of FT-1 stage A on stand-ins: every arm on every selected task (or the tasks named), driven
through `run_stage_a.sh` in its rehearsal mode, scored by the packages' real hidden sets, ending in the real
readout. No model is called and no real CLI is started.

The stand-ins are seed-set study 2's scripted `claude` and `codex` (tests/experiments/seed_set_offline_support.py;
the `claude` also prints an init event offering a built-in tool outside the frozen allowlist unless its settings
deny it, and the `codex` answers `login status` as a ChatGPT login), behind the comparison harness's real shims, sandbox and
model guard, on a closed PATH, with an empty HOME that holds only stand-in login files. Per task (its place k in the
selection) they write the reference fix, a wrong fix, or nothing, by `SCENARIOS[k % 4]`: which arm's model fixes on
which of its calls in the unit (a pipeline's calls are its plan, change and repair). The full rehearsal also cuts one
Luna cell with a usage limit: the launcher pauses (exit 4), the cell stays void at its worst case, and a second
launch with `--after-limit` finishes the rest. The launcher is given a GEMINI_API_KEY, which must not reach it.

  PATH=<checkout>/experiments/thread_m/no_provider:$PATH PYTHONPATH=<checkout> \\
      python -m experiments.ft1.rehearsal ROOT [--only TASK ...]     # ROOT new; about an hour for all eight

The runtime is a detached worktree of this checkout's HEAD under ROOT with the working tree's experiments/ft1
committed onto it; the plan copy it reads carries a rehearsal approval row naming that commit. The agents' trees
live under the harness tests' sandbox-visible cache and are removed at the end; ROOT/rehearsal.json keeps the
launches' exits and the readout.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump, load
from experiments.ft1 import stage_a
from experiments.ft1.stage_a import H, L, S
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import OUTSIDE_SANDBOX_MOUNTS, open_up, write_test_sandbox_config
from tests.experiments.seed_set_offline_support import CODEX_STUB, STUB, stand_in_codex_login, stand_in_login

CHECKOUT = Path(__file__).resolve().parents[2]
KIT = Path("experiments/ft1")
WRONG = ("diff --git a/ft1_stand_in_note.py b/ft1_stand_in_note.py\nnew file mode 100644\n--- /dev/null\n"
         "+++ b/ft1_stand_in_note.py\n@@ -0,0 +1 @@\n+# a stand-in's wrong fix: nothing the hidden tests check\n")
# (patch, {model: the unit's first call that applies it, None for never}); Sonnet's calls in the pipeline are plan 1,
# change 2, repair 3, and a Sonnet single agent has call 1 only
SCENARIOS = [("reference", {H: 1, S: 1, L: None}),   # Haiku, Sonnet and the pipeline (at its plan) fix; Luna nothing
             ("reference", {H: 1, S: 2, L: 1}),      # the pipeline fixes at its change; Sonnet alone does nothing
             ("wrong", {H: 1, S: 1, L: 1}),          # every arm writes a wrong fix
             ("reference", {H: None, S: 3, L: 1})]   # the pipeline fixes at its repair; Luna fixes
# The init event a Claude CLI prints first, listing a built-in tool added after the frozen allowlist (McpTaskCheck)
# unless the managed or the user settings deny it, as the real CLI dropped the denied web tools (study 2, 2026-12-07)
INIT_EVENT = (
    'import json as _json\n_denied = set()\n'
    'for _path in (Path("/etc/claude-code/managed-settings.json"), Path(os.environ["HOME"], ".claude", "settings.json")):\n'
    '    if _path.is_file():\n'
    '        _denied |= set((_json.loads(_path.read_text()).get("permissions") or {}).get("deny") or [])\n'
    'print(_json.dumps({"type": "system", "subtype": "init", "tools": sorted(\n'
    '    {"Bash", "Edit", "Read", "Write", "McpTaskCheck"} - _denied)}), flush=True)\n')
MODEL_LINE = 'model = sys.argv[sys.argv.index("--model") + 1]\n'
LOGIN_STATUS = 'if sys.argv[1:] == ["login", "status"]:\n    print("Logged in using ChatGPT")\n    sys.exit(0)\n'


def git(*args):
    return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()


@contextmanager
def home_as(home):
    """HOME set to `home` while the test sandbox declaration is discovered (it reads the home's skills)."""
    before = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        yield
    finally:
        os.environ["HOME"] = before


def stand_in_plan(selected, only):
    """The stand-ins' plan over the tasks they run: each task's marker (its statement), patch and fixing calls."""
    tasks = {}
    for k, task in enumerate(selected):
        if only and task not in only:
            continue
        patch, fix = SCENARIOS[k % len(SCENARIOS)]
        package = stage_a.package(task)
        tasks[task] = {"marker": (package / "task.txt").read_text().strip(), "fix": fix, "visible": [sys.executable, "-c", ""],
                       "patch": WRONG if patch == "wrong" else (package / "anchors" / f"{task}-upstream.diff").read_text()}
    return {"tasks": dict(sorted(tasks.items(), key=lambda item: -len(item[1]["marker"])))}


def claude_stand_in():
    """Study 2's scripted `claude`, printing `INIT_EVENT` first on every call."""
    if MODEL_LINE not in STUB:
        raise SystemExit("the scripted claude no longer reads its --model as the rehearsal expects")
    return STUB.replace(MODEL_LINE, MODEL_LINE + INIT_EVENT, 1)


def install_stand_ins(fakebin, home):
    (fakebin / "claude").write_text(claude_stand_in())
    (fakebin / "codex").write_text(CODEX_STUB.replace("from pathlib import Path\n", "from pathlib import Path\n"
                                                      + LOGIN_STATUS, 1))
    for name in ("claude", "codex"):
        (fakebin / name).chmod(0o755)
    stand_in_login(home / ".claude")
    stand_in_codex_login(home / ".codex")


def runtime_of(root):
    """A detached worktree of a shared clone of this checkout at HEAD, with the working tree's kit committed."""
    git("clone", "-q", "--shared", "--no-checkout", CHECKOUT, root / "main")
    git("-C", root / "main", "worktree", "add", "-q", "--detach", root / "runtime", "HEAD")
    runtime = root / "runtime"
    shutil.rmtree(runtime / KIT, ignore_errors=True)
    shutil.copytree(CHECKOUT / KIT, runtime / KIT, ignore=shutil.ignore_patterns("__pycache__"))
    git("-C", runtime, "add", "-A", KIT)
    if git("-C", runtime, "status", "--porcelain", "--untracked-files=no"):
        git("-C", runtime, "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid", "commit",
            "-qm", "ft1 kit")
    return runtime, git("-C", runtime, "rev-parse", "HEAD")


def setup(root, only=()):
    """The rehearsal's runtime, approved plan copy, stand-ins, home and sandbox declaration (the directory under the
    sandbox-visible cache is made last, so a failing setup leaves nothing there)."""
    root.mkdir()
    runtime, commit = runtime_of(root)
    selected = load(stage_a.ORACLE)["selected"]
    plan = root / "plan.md"
    plan.write_text((CHECKOUT / stage_a.PLAN).read_text() + f"| 2026-12-09 | APPROVE ft1-stage-a scope=stage-a "
                    f"runtime={commit} {stage_a.caps_text('stage-a')} | rehearsal on stand-ins |\n")
    OUTSIDE_SANDBOX_MOUNTS.mkdir(parents=True, exist_ok=True)
    outside = Path(tempfile.mkdtemp(dir=OUTSIDE_SANDBOX_MOUNTS))  # what the sandbox must see: not under /tmp
    home, fakebin, stub_plan = root / "home", outside / "fakebin", outside / "stub-plan.json"
    for directory in (home, fakebin):
        directory.mkdir()
    install_stand_ins(fakebin, home)
    dump(stub_plan, stand_in_plan(selected, only))
    with home_as(home):
        sandbox = write_test_sandbox_config(fakebin, root / "sandbox.json", readonly_files=(stub_plan,),
                                            environment_names=("SEED_SET_STUB_PLAN",))
    return SimpleNamespace(root=root, outside=outside, home=home, fakebin=fakebin, runtime=runtime, commit=commit,
                           selected=selected, stub_plan=stub_plan, sandbox=sandbox, plan=plan, work=outside / "work",
                           ledger=home / ".local" / "state" / "ft1-stage-a" / "ledger.jsonl")


def launch(ns, *args):
    """run_stage_a.sh in its rehearsal mode; the calling environment carries a GEMINI_API_KEY on purpose."""
    env = {"PATH": closed_path(ns.fakebin), "HOME": str(ns.home), "FT1_REHEARSAL_STANDINS": str(ns.fakebin),
           "FT1_REHEARSAL_PLAN": str(ns.plan), "SEED_SET_STUB_PLAN": str(ns.stub_plan),
           "COMPARE_SANDBOX": str(ns.sandbox), "FT1_PYTHON": sys.executable,
           "GEMINI_API_KEY": "rehearsal-not-a-key"}
    started = time.monotonic()
    done = subprocess.run([str(ns.runtime / KIT / "run_stage_a.sh"), str(ns.runtime), str(ns.work), *args],
                          env=env, capture_output=True, text=True)
    return {"exit": done.returncode, "seconds": round(time.monotonic() - started, 1),
            "stdout": done.stdout[-6000:], "stderr": done.stderr[-6000:]}


def cleanup(ns):
    open_up(ns.outside)
    subprocess.run(["chmod", "-R", "u+rwx", str(ns.outside)], check=False)
    shutil.rmtree(ns.outside)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("--only", nargs="*", default=())
    args = parser.parse_args(argv)
    ns = setup(args.root.resolve(), tuple(args.only))
    try:
        limited = [task for task in ns.selected if not args.only or task in args.only][-1]
        stub = load(ns.stub_plan)
        dump(ns.stub_plan, stub | {"usage_limit": {"task": limited, "model": L, "reset": int(time.time())}})
        only = ("--only", *args.only) if args.only else ()
        first = launch(ns, *only)
        dump(ns.stub_plan, stub)
        second = launch(ns, *only, "--after-limit", "rehearsal: the stand-in's limit was lifted")
        found = load(ns.work / "results" / "readout.json")
        dump(ns.root / "rehearsal.json", {"runtime": ns.commit, "limited": f"{limited}/luna",
                                          "launches": [first, second], "readout": found,
                                          "ledger": stage_a.rows(ns.ledger)})
        print(json.dumps({"exits": [first["exit"], second["exit"]], "gate": found["gate"]}, indent=1))
        print((ns.work / "results" / "readout.md").read_text())
    finally:
        cleanup(ns)


if __name__ == "__main__":
    main()
