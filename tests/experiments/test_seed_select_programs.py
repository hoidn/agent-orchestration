"""Exercise seed selection programs and development prototypes through the public CLI.
The candidate is a real seeded clone with the installed command boundaries and scripted provider CLIs."""


import json
import os
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from experiments.compare.repos import build_candidate, git
from experiments.seed_select import run as kit
from experiments.seed_set.selection import MAX_PROGRAM_LINES, program_lines
from experiments.seed_set.spend import CLI
from tests.agent_session_shims import closed_path

ROOT = Path(__file__).resolve().parents[2]
PROGRAMS = ROOT / "experiments" / "seed_select" / "programs"
DEVELOPMENT = PROGRAMS.parent / "development"
CHECK_TOKEN = "CHECK-OUTPUT-7f3a"
GREEN_TOKEN = "CHECK-GREEN-28ba"
TASK = "make the check pass"
# The visible check passes when solution.txt holds "ok"; the wide check's extra nodes (any argument after the
# script) also fail it while regress.txt exists: an existing test the change broke.
CHECK = ("import pathlib, sys; ok = pathlib.Path('solution.txt').is_file() and "
         "pathlib.Path('solution.txt').read_text() == 'ok'; "
         "ok = ok and not (sys.argv[1:] and pathlib.Path('regress.txt').exists()); "
         f"print('passed' if ok else '{CHECK_TOKEN}'); sys.exit(0 if ok else 1)")
# One scripted stand-in under both names: answers call k with entry k of $SS_SCRIPT and logs every call to
# $SS_CALLS (its CLI, model, effort, prompt and the tree's solution.txt); an entry may write solution.txt or
# regress.txt.
SHIM = f"""#!{sys.executable} -I
import json, os, re, sys
from pathlib import Path
args, prompt = sys.argv[1:], sys.stdin.read()
model = args[args.index("--model") + 1]
effort = (args[args.index("--effort") + 1] if "--effort" in args
          else next(a.split("=", 1)[1] for a in args if a.startswith("model_reasoning_effort=")))
log = Path(os.environ["SS_CALLS"])
index = len(log.read_text().splitlines()) if log.exists() else 0
entry = json.loads(Path(os.environ["SS_SCRIPT"]).read_text())[index]
solution = Path("solution.txt")
with log.open("a") as out:
    out.write(json.dumps({{"cli": Path(sys.argv[0]).name, "model": model, "effort": effort, "prompt": prompt,
                          "solution": solution.read_text() if solution.exists() else None}}) + "\\n")
for name in ("solution.txt", "regress.txt"):
    if name in entry.get("write", {{}}):
        Path(name).write_text(entry["write"][name])
paths = re.findall(r"^- path: (.+)$", prompt, re.M)
bundle = os.environ.get("ORCHESTRATOR_OUTPUT_BUNDLE_PATH") or paths[-1]
Path(bundle).write_text(json.dumps(entry["result"]))
"""


def change(solution=None, regress=None, summary="s"):
    write = {k: v for k, v in (("solution.txt", solution), ("regress.txt", regress)) if v is not None}
    return {"result": {"summary": summary, "detail": "d"}, "write": write}


def fix(solution=None, summary="r"):
    return {"result": {"summary": summary, "cause": "c"}, **({"write": {"solution.txt": solution}} if solution else {})}


OBJECT = {"result": {"ok": False, "findings": "FINDING-5c1e"}}
APPROVE = {"result": {"ok": True, "findings": ""}}
TESTS = {"result": {"summary": "tests written", "command": "TEST-COMMAND-9d2b"}}


def pick(first):
    return {"result": {"first": first, "reason": "r"}}


@pytest.fixture
def world(tmp_path):
    return build_world(tmp_path, {"argv": [sys.executable, "-c", CHECK], "timeout_sec": 30})


@pytest.fixture
def dev_world(tmp_path, request):
    """Run a real two-test pytest suite on the seed and ordinary candidate edits."""
    case = getattr(request, "param", "red")
    check = {"argv": [sys.executable, "-m", "pytest", "-qs", "tests/test_x.py::test_solution"],
             "timeout_sec": 0.001 if case == "timeout" else 30}
    tests = f"""from pathlib import Path
import pytest

@pytest.fixture
def expected():
    return Path("expected.txt").read_text()

def test_solution(expected):
    assert Path("solution.txt").read_text() == expected, "{CHECK_TOKEN}"
    print("{GREEN_TOKEN}")

def test_existing():
    assert not Path("regress.txt").exists()
"""
    files = {"tests/test_x.py": tests, "solution.txt": "ok" if case == "green" else "seed"}
    if case != "setup":
        files["expected.txt"] = "ok"
    return build_world(tmp_path, check, source_files=files, development=True)


def build_world(tmp_path, check, *, source_files=None, development=False):
    """Create a seeded clone with the real command boundaries and scripted provider CLIs."""
    source, seed = tmp_path / "source", tmp_path / "seed"
    source.mkdir()
    seed.mkdir()
    git(source, "init", "-q")
    (source / ".gitignore").write_text(".orchestrate/\n")
    for name, content in (source_files or {}).items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    git(source, "add", "-A")
    git(source, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    (seed / "dev-check.json").write_text(json.dumps(check))
    repo = tmp_path / "repo"
    build_candidate(source, git(source, "rev-parse", "HEAD"), seed, repo)
    kit.install_boundaries(repo, ["tests/test_x.py::test_existing"], development=development)
    (tmp_path / "bin").mkdir()
    for name in ("claude", "codex"):
        (tmp_path / "bin" / name).write_text(SHIM)
        (tmp_path / "bin" / name).chmod(0o700)
    return tmp_path


def cli(world, *args):
    env = {**os.environ, "PATH": closed_path(world / "bin"), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
           "SS_CALLS": str(world / "calls.jsonl"), "SS_SCRIPT": str(world / "script.json")}
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *args], cwd=world / "repo", env=env,
                          capture_output=True, text=True, timeout=300)


def launch(world, program, script, source_dir):
    (world / "script.json").write_text(json.dumps(script))
    return cli(world, "run", "--no-chat", "--quiet", str(source_dir / f"{program}.orc"),
               "--entry-workflow", f"{program}::run", "--source-root", str(source_dir),
               "--provider-externs-file", str(PROGRAMS / "providers.json"),
               "--command-boundaries-file", str(source_dir / "commands.json"),
               "--input", f"task={TASK}", "--input", f"repo={world / 'repo'}")


def memo(world):
    (run_root,) = (world / "repo" / ".orchestrate" / "runs").iterdir()
    return [json.loads(line) for line in (run_root / "memo.jsonl").read_text().splitlines()]


def calls(world):
    log = world / "calls.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def run(world, program, script, source_dir=PROGRAMS):
    """Run `program`; return (terminal value, calls)."""
    proc = launch(world, program, script, source_dir)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (end,) = [row for row in memo(world) if row["record"] == "terminal"]
    return end["value"], calls(world)


def final_solution(world):
    path = world / "repo" / "solution.txt"
    return path.read_text() if path.exists() else None


# --- every program ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("program", sorted(kit.CALLS))
def test_program_compiles_at_2_40(program):
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "orchestrator", "compile", str(PROGRAMS / f"{program}.orc"),
         "--entry-workflow", f"{program}::run", "--source-root", str(PROGRAMS),
         "--provider-externs-file", str(PROGRAMS / "providers.json"),
         "--command-boundaries-file", str(PROGRAMS / "commands.json"), "--diagnostics-json"],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
    assert json.loads(proc.stdout)["status"] == "accepted", proc.stdout + proc.stderr


@pytest.mark.parametrize("program", sorted(kit.CALLS))
def test_every_program_is_under_the_line_limit(program):
    assert program_lines(PROGRAMS / f"{program}.orc") < MAX_PROGRAM_LINES


def test_the_run_table_holds_eight_candidates_and_two_placement_points():
    assert (len(kit.CANDIDATES), sorted(set(kit.CALLS) - set(kit.CANDIDATES))) == (
        8, ["check_repair_luna", "direct_sonnet"])


@pytest.mark.parametrize("program", sorted(kit.CALLS))
def test_the_models_a_program_names_are_its_run_tables(program):
    named = set(re.findall(r':model "([^"]+)"', (PROGRAMS / f"{program}.orc").read_text()))
    assert named == set(kit.CALLS[program]) and not any("fable" in m for m in named)


def test_every_program_has_the_same_implementer_prompt():
    prompts = {re.search(r"\(defprompt implement .*?\"\)", p.read_text(), re.S).group(0) for p in PROGRAMS.glob("*.orc")}
    assert len(prompts) == 1


def test_every_provider_call_has_the_kits_call_limit_and_no_command_step_a_timeout():
    for folder in (PROGRAMS, DEVELOPMENT):
        for path in folder.glob("*.orc"):
            source = path.read_text()
            limits = re.findall(r":timeout-sec\s+(\d+)", source)
            assert limits == ["2400"] * source.count("(provider-result"), path
            assert not re.search(r"\(command-result[^)]*:timeout-sec", source), path


# --- each structure on the stand-in -------------------------------------------------------------------------------

@pytest.mark.parametrize("program, model", [("direct_haiku", kit.H), ("direct_luna", kit.L), ("direct_sonnet", kit.S)])
def test_direct_makes_one_call_on_its_model(world, program, model):
    value, made = run(world, program, [change("bad", summary="first")])
    assert (value, [(c["cli"], c["model"], c["effort"]) for c in made]) == (
        {"variant": "DONE", "summary": "first"}, [(CLI[model], model, "medium")])


def test_plan_implement_hands_the_plan_to_the_coder(world):
    plan = {"result": {"summary": "p", "detail": "PLAN-TEXT-41aa"}}
    value, made = run(world, "plan_implement", [plan, change("ok", summary="done")])
    assert (value["summary"], ["PLAN-TEXT-41aa" in c["prompt"] for c in made]) == ("done", [False, True])


def test_check_repair_skips_the_repair_when_the_wide_check_passes(world):
    value, made = run(world, "check_repair", [change("ok", summary="first")])
    assert (value, len(made)) == ({"variant": "DONE", "summary": "first"}, 1)


def test_the_wide_check_catches_a_regression_the_visible_node_alone_misses(world):
    value, made = run(world, "check_repair", [change("ok", regress="x"), fix(), fix()])
    assert (value["variant"], len(made), CHECK_TOKEN in made[1]["prompt"]) == ("BLOCKED", 3, True)


def test_check_repair_repairs_in_place_with_the_check_output(world):
    value, made = run(world, "check_repair", [change("bad"), fix("ok", summary="repaired")])
    assert (value, [c["solution"] for c in made], CHECK_TOKEN in made[1]["prompt"]) == (
        {"variant": "DONE", "summary": "repaired"}, [None, "bad"], True)


def test_check_repair_luna_runs_both_roles_on_luna(world):
    _, made = run(world, "check_repair_luna", [change("bad"), fix("ok")])
    assert {(c["cli"], c["model"]) for c in made} == {("codex", kit.L)}


def test_review_fix_revises_only_when_the_luna_reviewer_objects(world):
    _, approved = run(world, "review_fix", [change("ok"), APPROVE])
    (world / "calls.jsonl").unlink()
    shutil.rmtree(world / "repo" / ".orchestrate")
    _, objected = run(world, "review_fix", [change("ok"), OBJECT, change("ok")])
    assert ([c["cli"] for c in approved], [c["cli"] for c in objected], "FINDING-5c1e" in objected[2]["prompt"]) == (
        ["claude", "codex"], ["claude", "codex", "claude"], True)


def test_retry_starts_each_attempt_from_the_seeded_tree_and_stops_at_the_first_pass(world):
    value, made = run(world, "retry", [change("bad"), change("ok", summary="second")])
    assert (value, [c["solution"] for c in made]) == ({"variant": "DONE", "summary": "second"}, [None, None])


@pytest.mark.parametrize("a, b, selector, kept, calls", [
    ("ok", "bad", None, "ok", ["claude", "codex"]),           # the check separates: a kept, no selector call
    ("bad", "ok", None, "ok", ["claude", "codex"]),           # b kept
    ("bad", "worse", True, "bad", ["claude", "codex", "claude"]),   # neither passes: the selector picks a
    ("bad", "worse", False, "worse", ["claude", "codex", "claude"]),  # or b
])
def test_best_of_2_keeps_the_attempt_the_check_or_the_selector_picks(world, a, b, selector, kept, calls):
    script = [change(a), change(b)] + ([pick(selector)] if selector is not None else [])
    _, made = run(world, "best_of_2", script)
    assert ([c["cli"] for c in made], made[1]["solution"], final_solution(world)) == (calls, None, kept)


def test_saved_attempt_restores_both_committed_and_uncommitted_work(world):
    repo = world / "repo"
    solution = repo / "solution.txt"
    solution.write_text("committed")
    git(repo, "add", "solution.txt")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "first attempt")
    note = repo / "note.txt"
    note.write_text("uncommitted")
    env = {**os.environ, "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(world / "bundle")}
    subprocess.run([sys.executable, "ws.py", "save", "first"], check=True, cwd=repo, env=env)
    solution.write_text("second attempt")
    subprocess.run([sys.executable, "ws.py", "restore", "first"], check=True, cwd=repo, env=env)
    assert solution.read_text() == "committed"
    assert note.read_text() == "uncommitted"


def test_test_first_writes_tests_then_implements_with_their_command(world):
    value, made = run(world, "test_first", [TESTS, change("ok", summary="implemented")])
    assert (value["summary"], ["TEST-COMMAND-9d2b" in c["prompt"] for c in made]) == ("implemented", [False, True])


def test_test_first_repairs_once_on_a_wide_check_failure(world):
    value, made = run(world, "test_first", [TESTS, change("bad"), fix("ok", summary="repaired")])
    assert (value["summary"], len(made), CHECK_TOKEN in made[2]["prompt"]) == ("repaired", 3, True)


@pytest.mark.parametrize("program", sorted(kit.CALLS))
def test_on_a_stand_in_that_never_passes_each_program_makes_at_most_its_tables_calls(world, program):
    answers = {"detail": "d", "cause": "c", "ok": False, "findings": "f", "first": True, "reason": "r",
               "command": "c", "summary": "s"}
    (world / "script.json").write_text("[]")
    script = [{"result": answers, "write": {"solution.txt": "bad"}}] * 6
    _, made = run(world, program, script)
    assert Counter(c["model"] for c in made) <= Counter(kit.CALLS[program])


def only_wide_report(world):
    (report,) = [row["value"] for row in memo(world) if row["record"] == "committed"
                 and isinstance(row["value"], dict) and "passed" in row["value"]]
    return report


def test_fresh_fallback_keeps_the_first_green_patch(dev_world):
    value, made = run(dev_world, "fresh_fallback", [change("ok", summary="first")], DEVELOPMENT)
    assert only_wide_report(dev_world)["passed"] is True
    assert value == {"variant": "DONE", "summary": "first"}
    assert final_solution(dev_world) == "ok"
    assert [(c["model"], c["effort"]) for c in made] == [(kit.H, "medium")]


@pytest.mark.parametrize("second", ["ok", "still-red"])
def test_fresh_fallback_discards_the_first_patch_and_keeps_the_independent_second(dev_world, second):
    first = change("partial", regress="first-only file", summary="partial-first-845a")
    value, made = run(dev_world, "fresh_fallback", [first, change(second, summary="second")], DEVELOPMENT)
    assert only_wide_report(dev_world)["passed"] is False
    assert [(c["model"], c["effort"], c["solution"]) for c in made] == [
        (kit.H, "medium", "seed"), (kit.S, "medium", "seed")]
    assert TASK in made[1]["prompt"]
    assert CHECK_TOKEN not in made[1]["prompt"] and "partial-first-845a" not in made[1]["prompt"]
    assert value == {"variant": "DONE", "summary": "second"}
    assert final_solution(dev_world) == second
    assert not (dev_world / "repo" / "regress.txt").exists()


@pytest.mark.parametrize("dev_world", ["red", "green"], indirect=True)
def test_diagnostic_first_passes_only_the_failing_seed_excerpt_to_one_implementer(dev_world):
    initial = final_solution(dev_world)
    value, made = run(dev_world, "diagnostic_first", [change("implemented", summary="done")], DEVELOPMENT)
    report = only_wide_report(dev_world)
    assert report["passed"] is (initial == "ok")
    (coder,) = made
    assert (coder["model"], coder["effort"], coder["solution"]) == (kit.H, "medium", initial)
    assert TASK in coder["prompt"]
    if report["passed"]:
        assert GREEN_TOKEN in report["excerpt"] and GREEN_TOKEN not in coder["prompt"]
    else:
        assert CHECK_TOKEN in report["excerpt"] and report["excerpt"] in coder["prompt"]
    assert (value, final_solution(dev_world)) == ({"variant": "DONE", "summary": "done"}, "implemented")


@pytest.mark.parametrize("dev_world", ["timeout", "setup"], indirect=True)
@pytest.mark.parametrize("program,expected_models", [("diagnostic_first", []), ("fresh_fallback", [kit.H])])
def test_development_stops_on_an_inconclusive_check(dev_world, program, expected_models):
    proc = launch(dev_world, program, [change("partial"), change("second")], DEVELOPMENT)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert [c["model"] for c in calls(dev_world)] == expected_models
    assert final_solution(dev_world) == ("partial" if expected_models else "seed")
    stderr = (dev_world / "repo" / ".orchestrate" / "runs").glob("*/effects/*/attempt-*/stderr.txt")
    assert any("wide check has no qualifying pytest result" in file.read_text() for file in stderr)
