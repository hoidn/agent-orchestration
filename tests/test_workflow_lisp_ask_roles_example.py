"""`workflows/examples/ask_roles.orc`: three roles bound once with `std/ask` (Task P5 of the staged-authoring plan).

The documented compile command builds the example; a run through `orchestrator run` against the scripted `claude`
of `tests/agent_session_shims.py` (on a closed `PATH`, so no provider is reached) ends with the reviewer's verdict;
a run killed inside a role call in the map resumes with one more dispatch of that call and none of a committed one.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from tests.agent_session_shims import FAKE_CLAUDE, closed_path

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "workflows" / "examples" / "ask_roles.orc"
PROVIDERS = REPO / "workflows" / "examples" / "inputs" / "ask_roles" / "providers.json"
ANCHOR = 'if mode == "timeout":'
SHIM = FAKE_CLAUDE.replace(ANCHOR, 'if step.get("kill"):\n    os.kill(os.getppid(), 9); sys.exit(1)\n' + ANCHOR, 1)
PLAN = {"result": {"steps": ["write a.txt", "write b.txt"]}}
VERDICT = {"result": {"approved": True, "findings": []}}
KILL = {"kill": True}


def change(name: str) -> dict:
    return {"result": {"summary": f"wrote {name}"}, "files": {name: "ok\n"}}


def _orchestrator(world: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": closed_path(world / "bin"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
           "HOME": str(world), "TMPDIR": str(world), "CLAUDE_CONFIG_DIR": str(world / "claude"),
           "AGENT_SHIM_PLAN": json.dumps({"claude": json.loads((world / "plan.json").read_text())})}
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=world / "repo", env=env,
                          capture_output=True, text=True, check=False, timeout=300)


def _world(tmp_path: Path, answers: list[dict]) -> Path:
    world = tmp_path / "world"
    (world / "repo").mkdir(parents=True)
    (world / "bin").mkdir()
    (world / "bin" / "claude").write_text(f"#!{sys.executable}\n" + SHIM, encoding="utf-8")
    (world / "bin" / "claude").chmod(0o700)
    (world / "plan.json").write_text(json.dumps(answers), encoding="utf-8")
    return world


def _run(world: Path, *inputs: str) -> subprocess.CompletedProcess[str]:
    return _orchestrator(world, "run", str(EXAMPLE), "--provider-externs-file", str(PROVIDERS),
                         "--input", "task=write a.txt and b.txt", "--input", "timeout=60",
                         *(flag for item in inputs for flag in ("--input", item)))


def _memo(world: Path) -> list[dict]:
    (memo,) = (world / "repo").glob(".orchestrate/runs/*/memo.jsonl")
    return [json.loads(line) for line in memo.read_text(encoding="utf-8").splitlines()]


def _models(world: Path) -> list[str]:
    requests = [json.loads(line) for line in (world / "repo" / "requests.jsonl").read_text().splitlines()]
    return [row["argv"][row["argv"].index("--model") + 1] for row in requests]


def test_documented_command_compiles_the_example_to_a_closed_program() -> None:
    header = EXAMPLE.read_text(encoding="utf-8").split("python -m orchestrator compile", 1)[1].split("\n\n", 1)[0]
    argv = shlex.split("compile " + " ".join(line.strip(" ;\\") for line in header.splitlines()))
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=REPO, env=env,
                            capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    built = json.loads(result.stdout)
    assert (built["entry_workflow"], built["sites"]) == ("ask_roles::run", 3)


def test_stand_in_run_ends_with_the_reviewers_verdict_and_each_role_launches_its_model(tmp_path):
    world = _world(tmp_path, [PLAN, change("a.txt"), change("b.txt"), VERDICT])
    done = _run(world)

    assert done.returncode == 0, done.stderr
    assert (json.loads(done.stdout.splitlines()[-1]), _models(world)) == (VERDICT["result"], [
        "claude-opus-5-5", "claude-sonnet-5-5", "claude-sonnet-5-5", "claude-opus-5-5"])


def test_roles_take_their_models_from_the_inputs(tmp_path):
    """Design §4.4: a workflow binds its roles from its inputs (review of P3 and P5, finding 4)."""
    world = _world(tmp_path, [PLAN, change("a.txt"), change("b.txt"), VERDICT])
    done = _run(world, "plan_model=claude-sonnet-5-5", "code_model=claude-haiku-5-5")

    assert done.returncode == 0, done.stderr
    assert _models(world) == ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-haiku-5-5", "claude-sonnet-5-5"]


def test_role_called_in_a_parallel_map_launches_once_per_item_in_its_directory(tmp_path):
    """The example's map made parallel (closeout of the staged-authoring plan): each coder call runs in its item's
    directory and the run ends with the reviewer's verdict."""
    world = _world(tmp_path, [{"result": {"steps": ["wa", "wb"]}}, change("out.txt"), change("out.txt"), VERDICT])
    serial = "(list/map-effect ((step (list/take plan.steps 4))) :max 4"
    source = EXAMPLE.read_text(encoding="utf-8")
    assert source.count(serial) == 1
    (world / "ask_roles.orc").write_text(source.replace(serial, serial + " :parallel 2 :workspace step"), encoding="utf-8")
    for item in ("wa", "wb"):
        (world / "repo" / item).mkdir()
    done = _orchestrator(world, "run", str(world / "ask_roles.orc"), "--provider-externs-file", str(PROVIDERS),
                         "--input", "task=write out.txt", "--input", "timeout=60")

    assert done.returncode == 0, done.stderr
    per_item = [len((world / "repo" / item / "requests.jsonl").read_text().splitlines()) for item in ("wa", "wb")]
    assert (json.loads(done.stdout.splitlines()[-1]), per_item, len(_models(world))) == (VERDICT["result"], [1, 1], 2)


def test_kill_inside_a_role_call_in_the_map_resumes_with_one_dispatch_of_that_call(tmp_path):
    world = _world(tmp_path, [PLAN, change("a.txt"), KILL, change("b.txt"), VERDICT])
    killed = _run(world)
    assert killed.returncode != 0
    (run,) = (world / "repo" / ".orchestrate" / "runs").iterdir()
    interrupted = _memo(world)[-1]
    committed = {row["identity"] for row in _memo(world) if row.get("record") == "committed"}
    before = len(_memo(world))

    resumed = _orchestrator(world, "resume", run.name)

    assert resumed.returncode == 0, resumed.stderr
    later = [row["identity"] for row in _memo(world)[before:] if row.get("record") == "started"]
    assert (interrupted["record"], len(committed), later.count(interrupted["identity"]), committed & set(later)) == (
        "started", 2, 1, set())
    assert json.loads(resumed.stdout.splitlines()[-1]) == VERDICT["result"]
