"""`workflows/examples/panel_review.orc`: the README's panel-review loop.

The documented compile command builds the example. Runs through `orchestrator run` use one stand-in script installed
as `claude`, `codex` and `agy` on a closed `PATH`, so no provider is reached. The stand-in answers by where it runs:
in the workspace it is the author (it writes `drafts/doc-<n>.md` and returns that path); in `reviews/<who>` it is
that reviewer. A reviewer's round is the number of drafts so far, less one, so a retried call answers for its own round.
Each reviewer records its start, waits up to `BARRIER_SEC` for the round's other two to start, and records its end:
a round whose three intervals overlap was launched side by side.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from tests.agent_session_shims import closed_path

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "workflows" / "examples" / "panel_review.orc"
PROVIDERS = REPO / "workflows" / "examples" / "inputs" / "panel_review" / "providers.json"
REVIEWERS = ("claude", "codex", "gemini")
NEVER = 99

STAND_IN = r'''import json, os, sys, time
from pathlib import Path
if "--input-format" in sys.argv:       # open stream input: the prompt is the first line
    sys.stdin.readline()
else:
    sys.stdin.read()
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
kit = Path(os.environ["STAND_IN_KIT"])
plan = json.loads((kit / "plan.json").read_text())
bundle = Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
drafts = len(list(root.glob("drafts/doc-*.md")))
if Path.cwd() == root:
    doc = f"drafts/doc-{drafts + 1}.md"
    (root / "drafts").mkdir(exist_ok=True)
    if not plan.get("missing_doc"):
        (root / doc).write_text("draft\n")
    bundle.write_text(json.dumps(doc))
    sys.exit(0)
who, round_ = Path.cwd().name, drafts - 1
with (kit / "calls.jsonl").open("a") as calls:
    calls.write(json.dumps({"who": who, "round": round_, "start": time.time()}) + "\n")
    calls.flush()
(kit / f"started-{who}-{round_}").write_text("")
deadline = time.monotonic() + BARRIER_SEC
while not all((kit / f"started-{w}-{round_}").exists() for w in ("claude", "codex", "gemini")):
    if time.monotonic() > deadline:
        break
    time.sleep(0.05)
accept = round_ >= plan[who]
verdict = {"accept": "yes"} if plan.get("invalid") == [who, round_] else {"accept": accept, "findings": [] if accept else ["unclear"]}
bundle.write_text(json.dumps(verdict))
with (kit / "ends.jsonl").open("a") as ends:
    ends.write(json.dumps({"who": who, "round": round_, "end": time.time()}) + "\n")
'''
BARRIER_SEC = 10


def _world(tmp_path: Path, plan: dict) -> Path:
    world = tmp_path / "world"
    for directory in ("bin", "kit", *(f"repo/reviews/{who}" for who in REVIEWERS)):
        (world / directory).mkdir(parents=True)
    for cli in ("claude", "codex", "agy"):
        (world / "bin" / cli).write_text(f"#!{sys.executable}\nBARRIER_SEC = {BARRIER_SEC}\n" + STAND_IN,
                                         encoding="utf-8")
        (world / "bin" / cli).chmod(0o700)
    (world / "kit" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return world


def _orchestrator(world: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": closed_path(world / "bin"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
           "HOME": str(world), "TMPDIR": str(world), "STAND_IN_KIT": str(world / "kit")}
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=world / "repo", env=env,
                          capture_output=True, text=True, check=False, timeout=300)


def _run(world: Path) -> subprocess.CompletedProcess[str]:
    return _orchestrator(world, "run", str(EXAMPLE), "--provider-externs-file", str(PROVIDERS),
                         "--input", "task=write a one-page design note")


def _rows(world: Path, name: str) -> list[dict]:
    path = world / "kit" / name
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _outcome(done: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(done.stdout.splitlines()[-1])


def test_documented_command_compiles_the_example_to_a_closed_program() -> None:
    header = EXAMPLE.read_text(encoding="utf-8").split("python -m orchestrator compile", 1)[1].split("\n\n", 1)[0]
    argv = shlex.split("compile " + " ".join(line.strip(" ;\\") for line in header.splitlines()))
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=REPO, env=env,
                            capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    built = json.loads(result.stdout)
    assert (built["entry_workflow"], built["sites"]) == ("panel_review::run", 5)


def test_panel_that_accepts_in_round_three_converges_with_that_round(tmp_path):
    world = _world(tmp_path, {"claude": 1, "codex": 2, "gemini": 2})
    done = _run(world)

    assert done.returncode == 0, done.stderr
    assert _outcome(done) == {"converged": True, "doc": "drafts/doc-3.md", "rounds": 3}


def test_panel_that_never_accepts_ends_not_converged_at_the_bound(tmp_path):
    world = _world(tmp_path, dict.fromkeys(REVIEWERS, NEVER))
    done = _run(world)

    assert done.returncode == 0, done.stderr
    outcome = _outcome(done)
    assert (outcome["converged"], outcome["rounds"], len(_rows(world, "calls.jsonl"))) == (False, 4, 12)


def test_the_three_reviewers_of_a_round_run_side_by_side(tmp_path):
    world = _world(tmp_path, {"claude": 1, "codex": 1, "gemini": 1})
    assert _run(world).returncode == 0
    starts, ends = _rows(world, "calls.jsonl"), _rows(world, "ends.jsonl")

    overlapping = [max(r["start"] for r in starts if r["round"] == n) < min(r["end"] for r in ends if r["round"] == n)
                   for n in (0, 1)]
    assert overlapping == [True, True]


def _failed_codes(world: Path) -> list[str]:
    (memo,) = (world / "repo").glob(".orchestrate/runs/*/memo.jsonl")
    return [row["code"] for row in map(json.loads, memo.read_text().splitlines()) if row.get("record") == "failed"]


def test_a_draft_path_that_does_not_exist_fails_before_any_review(tmp_path):
    world = _world(tmp_path, {**dict.fromkeys(REVIEWERS, 0), "missing_doc": True})
    failed = _run(world)

    assert (failed.returncode != 0, _failed_codes(world), _rows(world, "calls.jsonl")) == (
        True, ["provider_result_invalid"], [])


def test_invalid_verdict_fails_the_run_and_resume_reruns_only_that_review(tmp_path):
    world = _world(tmp_path, {"claude": 2, "codex": 2, "gemini": 2, "invalid": ["codex", 2]})
    failed = _run(world)
    assert (failed.returncode != 0, _failed_codes(world)) == (True, ["provider_result_invalid"])
    before = len(_rows(world, "calls.jsonl"))
    (world / "kit" / "plan.json").write_text(json.dumps({"claude": 2, "codex": 2, "gemini": 2}), encoding="utf-8")
    (run,) = (world / "repo" / ".orchestrate" / "runs").iterdir()

    resumed = _orchestrator(world, "resume", run.name)

    assert resumed.returncode == 0, resumed.stderr
    again = [(row["who"], row["round"]) for row in _rows(world, "calls.jsonl")[before:]]
    assert (again, len(list((world / "repo" / "drafts").iterdir())), _outcome(resumed)) == (
        [("codex", 2)], 3, {"converged": True, "doc": "drafts/doc-3.md", "rounds": 3})
