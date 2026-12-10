"""The stand-in world: tasks with scripted pass rates, and one trial of a harness program on one of them.

No model is called. A trial is `python -m orchestrator run` of a `.orc` program in a fresh workspace, with the
stand-in `claude` and `codex` (`standin/agent.py`, installed per trial) alone on a closed PATH (`tests/agent_session_shims.closed_path`);
after the run the hidden verifier (here: one field of the task's state file, which no step reads) decides pass or
fail, and the priced cost is the run's recorded usage times the packaged price table.

The world file (`default_world()`; every field is a stated number, none is measured):
  seed        the world's generator seed
  skill       per model, the base chance that an implement call solves a task of difficulty 0
  effort      per effort, a multiplier of skill
  tokens      per role, [input, output] tokens a call reports (priced by the model's row of the price table)
  families    per family: plan_bonus (added to an implement call's chance when its prompt holds a plan), near_miss
              (share of failed implementations that pass the visible check and fail the hidden one), fix (chance
              that a repair or a revision fixes a failing tree, for a model of skill 0.5), review_accuracy
  tasks       per task: its family and its difficulty in [0, 1); a task's workspace holds 3 + round(40 * difficulty)
              files, so `ws.py signal` gives a harness a number that tracks difficulty before any agent has run
Family "plan" rewards a planning step and has few near misses; family "check" gains nothing from a plan and much from
the visible check and repairs. The two exist so that a search has something family-specific to find.

Depends on: the repository's `orchestrator` package (run as a subprocess with PYTHONPATH set to the checkout),
`tests.agent_session_shims.closed_path`, `orchestrator.providers.usage.summed_usage` and the price table.
"""
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

from orchestrator.providers.pricing import load_price_table
from orchestrator.providers.usage import summed_usage
from tests.agent_session_shims import closed_path

from experiments.harness_evolution.paths import KIT, REPO, SEEDS

TIMEOUT = 300  # seconds for one stand-in trial; 3 to 8 s measured


def default_world(seed: int = 0, tasks_per_family: int = 12) -> dict:
    rng = random.Random(f"world|{seed}")
    tasks = {f"{family}{i:02d}": {"family": family, "difficulty": round(rng.uniform(0.0, 0.6), 2)}
             for family in ("plan", "check") for i in range(tasks_per_family)}
    return {
        "seed": seed,
        "skill": {"claude-haiku-5-5": 0.40, "claude-sonnet-5-5": 0.65, "gpt-6-luna": 0.36},
        "effort": {"low": 0.85, "medium": 1.0, "high": 1.08, "xhigh": 1.12, "max": 1.15},
        "tokens": {"plan": [40000, 2000], "implement": [300000, 12000], "repair": [150000, 6000],
                   "review": [120000, 3000]},
        "families": {"plan": {"plan_bonus": 0.30, "near_miss": 0.05, "fix": 0.25, "review_accuracy": 0.7},
                     "check": {"plan_bonus": 0.0, "near_miss": 0.10, "fix": 0.70, "review_accuracy": 0.7}},
        "tasks": tasks,
    }


def hidden_check(workspace: Path) -> bool:
    """The hidden verifier of a stand-in task: the field of work.json that no step of a harness reads."""
    state = workspace / "work.json"
    return state.exists() and bool(json.loads(state.read_text())["hidden"])


def priced_usd(run_root: Path) -> float:
    usages = [json.loads(path.read_text()) for path in sorted(run_root.rglob("usage.json"))]
    return summed_usage(usages, load_price_table())["cost_usd"] if usages else 0.0


def prepare(root: Path, source: str, program: str, world: dict, task: str, trial: int) -> tuple[list[str], dict]:
    """A fresh world under `root` (which must not exist): `src/` with the program and the seeds' manifests, `ws/`
    the workspace with the task's command scripts, `bin/` the stand-in CLIs. Returns the run's argv and its closed environment."""
    src, ws = root / "src", root / "ws"
    src.mkdir(parents=True)
    shutil.copytree(KIT / "standin" / "task", ws)
    (ws / "module").mkdir()      # a harder task has more files: what `ws.py signal` reports
    for i in range(3 + round(40 * world["tasks"][task]["difficulty"])):
        (ws / "module" / f"part{i:02d}.txt").write_text("stand-in source\n")
    (src / f"{program}.orc").write_text(source, encoding="utf-8")
    for name in ("providers.json", "commands.json"):
        shutil.copy(SEEDS / name, src / name)
    (root / "world.json").write_text(json.dumps(world))
    (root / "bin").mkdir()
    for cli in ("claude", "codex"):      # the stand-in under both names, run by this interpreter
        (root / "bin" / cli).write_text(f"#!{sys.executable}\n" + (KIT / "standin" / "agent.py").read_text())
        (root / "bin" / cli).chmod(0o700)
    env = {"PATH": closed_path(root / "bin"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
           "HOME": str(root / "home"), "CLAUDE_CONFIG_DIR": str(root / "home" / "claude"),
           "CODEX_HOME": str(root / "home" / "codex"), "HEVO_WORLD": str(root / "world.json"), "HEVO_TASK": task,
           "HEVO_TRIAL": str(trial), "HEVO_CALLS": str(root / "calls.jsonl"), "LANG": "C.UTF-8"}
    argv = [sys.executable, "-m", "orchestrator", "run", "--no-chat", "--quiet", str(src / f"{program}.orc"),
            "--entry-workflow", f"{program}::run", "--input", f"task=stand-in task {task}", "--input", f"repo={ws}"]
    return argv, env


def run_trial(root: Path, source: str, program: str, world: dict, task: str, trial: int) -> dict:
    """One trial: `{passed, visible, cost_usd, calls, seconds, exit}`. A run that fails or times out is a failed
    trial whose recorded cost still counts."""
    argv, env = prepare(root, source, program, world, task, trial)
    started = time.monotonic()
    try:
        code = subprocess.run(argv, cwd=root / "ws", env=env, capture_output=True, text=True, timeout=TIMEOUT).returncode
    except subprocess.TimeoutExpired:
        code = -1
    ws, calls = root / "ws", root / "calls.jsonl"
    runs = list((ws / ".orchestrate" / "runs").glob("*")) if (ws / ".orchestrate" / "runs").exists() else []
    state = json.loads((ws / "work.json").read_text()) if (ws / "work.json").exists() else {"visible": False}
    return {"passed": code == 0 and hidden_check(ws), "visible": bool(state["visible"]),
            "cost_usd": sum(priced_usd(run) for run in runs),
            "calls": len(calls.read_text().splitlines()) if calls.exists() else 0,
            "seconds": round(time.monotonic() - started, 2), "exit": code}


if __name__ == "__main__":      # python -m experiments.harness_evolution.world PROGRAM [TASK [TRIAL]]: one trial, printed
    import tempfile
    name = sys.argv[1]
    task = sys.argv[2] if len(sys.argv) > 2 else "check00"
    trial = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    with tempfile.TemporaryDirectory(prefix="hevo-") as scratch:
        print(json.dumps(run_trial(Path(scratch) / "t", (SEEDS / f"{name}.orc").read_text(), name, default_world(), task, trial)))
