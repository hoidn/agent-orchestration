"""`orchestrator plan "<job>"` then `orchestrator apply <dir> --approve <digest>` with stand-in agents.

The planner, worker and reviewer are the fake `claude` and `codex` of `tests/agent_session_shims.py` on a closed PATH;
the planner returns drafts from a queue.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from tests.agent_session_shims import FAKE_CLAUDE, FAKE_CODEX, closed_path

CHECKOUT = Path(__file__).resolve().parents[1]
REFERENCE = CHECKOUT / "orchestrator" / "planning_assets" / "reference.md"
JOB = "Fix pages() in pager.py so the tests pass; have a second model review the change"
BINDINGS = {
    "schema": "orchestrator-plan-bindings.v1",
    "planner": {"template": "claude_unrestricted_workspace", "model": "claude-opus-5-5", "effort": "high"},
    "roles": {
        "worker": {"template": "claude_unrestricted_workspace", "model": "claude-sonnet-5-5", "effort": "high",
                   "use": "writes and edits files"},
        "reviewer": {"template": "codex_unrestricted_workspace", "model": "gpt-6-luna", "effort": "high",
                     "use": "reviews; changes no files"},
    },
    "commands": {"tests": {"argv": ["python", "-c", "print('1 passed')"], "use": "the test suite"}},
    "max_agent_steps": 12,
}
APPLY_LINE = re.compile(r"^orchestrator apply (\S+) --approve (sha256:[0-9a-f]{64})$")


def demo_plan() -> str:
    """The complete plan of the reference, bound to the test's roles."""
    text = REFERENCE.read_text(encoding="utf-8")
    source = next(block for block in re.findall(r"```lisp\n(.*?)```", text, re.S)
                  if block.startswith("(workflow-lisp") and "defworkflow run" in block and "loop/recur" in block)
    lines = []
    for line in source.splitlines():
        model, effort = ("gpt-6-luna", "high") if "providers.reviewer" in line else ("claude-sonnet-5-5", "high")
        lines.append(line.replace('"MODEL"', f'"{model}"').replace('"EFFORT"', f'"{effort}"'))
    return "\n".join(lines) + "\n"


def draft(source: str) -> dict:
    return {"result": {"source": source, "declined": False, "reason": "", "missing": []}}


def decline(reason: str, *missing: str) -> dict:
    return {"result": {"source": "", "declined": True, "reason": reason, "missing": list(missing)}}


def setup(tmp_path: Path, plan: dict) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool, body in (("codex", FAKE_CODEX), ("claude", FAKE_CLAUDE)):
        (bin_dir / tool).write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
        (bin_dir / tool).chmod(0o700)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if not key.startswith(("CLAUDE", "CODEX"))}
    env.update(PATH=closed_path(bin_dir), PYTHONPATH=str(CHECKOUT), AGENT_SHIM_PLAN=json.dumps(plan),
               CODEX_HOME=str(tmp_path / "codex-home"), CLAUDE_CONFIG_DIR=str(tmp_path / "claude-home"))
    return env


def cli(tmp_path: Path, env: dict[str, str], *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=tmp_path / "ws", env=env,
                          capture_output=True, text=True, timeout=300, check=False)


def runs(tmp_path: Path) -> list[Path]:
    root = tmp_path / "ws" / ".orchestrate" / "runs"
    return sorted(root.iterdir()) if root.is_dir() else []


def test_plan_then_apply_with_a_stand_in_planner(tmp_path):
    valid = demo_plan()
    wrong_field = valid.replace("verdict.accept)", "verdict.accepted)")
    wrong_fill = valid.replace(":files s.patch.files", ":files s.patch.summary")
    assert wrong_field != valid and wrong_fill != valid
    env = setup(tmp_path, {
        "claude": [draft(wrong_field), draft(wrong_fill), draft(valid),
                   {"result": {"summary": "fixed pages()", "files": ["pager.py"]}}],
        "codex": [{"result": {"accept": True, "findings": []}}],
    })

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == 0, planned.stderr
    lines = planned.stdout.strip().splitlines()
    match = APPLY_LINE.match(lines[-1].strip())
    assert match, planned.stdout
    plan_dir = (tmp_path / "ws" / match.group(1)).resolve()
    assert {"plan.orc", "providers.json", "commands.json", "plan.json"} <= {p.name for p in plan_dir.iterdir()}
    refused = [line for line in lines if "refused" in line]
    assert len(refused) == 2
    assert "[record_field_unknown]" in refused[0]
    assert "[prompt_slot_type_mismatch]" in refused[1]

    applied = cli(tmp_path, env, *lines[-1].strip().split()[1:])

    assert applied.returncode == 0, applied.stderr
    assert json.loads(applied.stdout.strip().splitlines()[-1])["done"] is True
    assert len(runs(tmp_path)) == 2

    source = (plan_dir / "plan.orc").read_text(encoding="utf-8")
    (plan_dir / "plan.orc").write_text(source.replace("Change no files.", "Change no files. "), encoding="utf-8")
    refused_apply = cli(tmp_path, env, *lines[-1].strip().split()[1:])

    assert refused_apply.returncode == 2
    assert "[plan_not_approved]" in refused_apply.stdout + refused_apply.stderr
    assert len(runs(tmp_path)) == 2


def test_a_planner_that_never_succeeds_is_called_five_times(tmp_path):
    wrong_field = demo_plan().replace("verdict.accept)", "verdict.accepted)")
    env = setup(tmp_path, {"claude": [draft(wrong_field)] * 6, "codex": []})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == 1, planned.stderr
    assert "orchestrator apply" not in planned.stdout
    assert len((tmp_path / "bin" / ".claude.calls").read_text()) == 5


def test_apply_refuses_a_flagged_plan_unless_the_person_allows_its_prompt_commands(tmp_path):
    flagged = demo_plan().replace("Report what you changed.", "Run `docker build -t app .` first. Report what you changed.")
    assert flagged != demo_plan()
    env = setup(tmp_path, {"claude": [draft(flagged), {"result": {"summary": "fixed pages()", "files": ["pager.py"]}}],
                           "codex": [{"result": {"accept": True, "findings": []}}]})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == 0, planned.stderr
    assert "[plan_prompt_command_ungranted]" in planned.stdout and "docker" in planned.stdout
    apply_line = planned.stdout.strip().splitlines()[-1].strip().split()[1:]
    refused = cli(tmp_path, env, *apply_line)
    assert refused.returncode == 2 and "[plan_prompt_command_ungranted]" in refused.stderr
    assert runs(tmp_path) == runs(tmp_path)[:1]
    allowed = cli(tmp_path, env, *apply_line, "--allow-prompt-commands")
    assert allowed.returncode == 0, allowed.stderr


def test_the_plan_rows_run_the_runtime_in_a_workspace_with_its_own_orchestrator_package(tmp_path):
    """A workspace that is itself a checkout of this repository holds an `orchestrator/` package; the check and
    exec rows must not import it."""
    env = setup(tmp_path, {"claude": [draft(demo_plan()), {"result": {"summary": "fixed pages()", "files": []}}],
                           "codex": [{"result": {"accept": True, "findings": []}}]})
    shadow = tmp_path / "ws" / "orchestrator"
    shadow.mkdir()
    (shadow / "__init__.py").write_text("raise SystemExit('the workspace orchestrator package was imported')\n")

    def safe_cli(*arguments):
        return subprocess.run([sys.executable, "-B", "-P", "-m", "orchestrator", *arguments], cwd=tmp_path / "ws",
                              env=env, capture_output=True, text=True, timeout=300, check=False)

    planned = safe_cli("plan", JOB)
    assert planned.returncode == 0, planned.stderr
    applied = safe_cli(*planned.stdout.strip().splitlines()[-1].strip().split()[1:])
    assert applied.returncode == 0, applied.stderr


DECLINED = 3


def test_a_planner_that_declines_writes_no_plan_and_says_what_is_missing(tmp_path):
    env = setup(tmp_path, {"claude": [decline("the job needs docker", "a command row for docker build")], "codex": []})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == DECLINED, planned.stderr
    assert "the job needs docker" in planned.stdout and "a command row for docker build" in planned.stdout
    assert "orchestrator apply" not in planned.stdout
    assert not list((tmp_path / "ws" / ".orchestrate" / "plans").glob("*/plan.orc"))
    assert len((tmp_path / "bin" / ".claude.calls").read_text()) == 1


def test_a_planner_that_declines_after_a_refused_draft(tmp_path):
    wrong_field = demo_plan().replace("verdict.accept)", "verdict.accepted)")
    env = setup(tmp_path, {"claude": [draft(wrong_field), decline("no role may review", "a reviewer role")],
                           "codex": []})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == DECLINED, planned.stderr
    assert "[record_field_unknown]" in planned.stdout and "a reviewer role" in planned.stdout
    assert "orchestrator apply" not in planned.stdout
    assert not list((tmp_path / "ws" / ".orchestrate" / "plans").glob("*/plan.orc"))


COMMAND_PLAN = """(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defworkflow run ((job String)) -> CheckRun
    (command-result tests :returns CheckRun)))
"""


def test_apply_runs_the_bytes_it_checked_when_the_plan_changes_after_the_check(tmp_path, monkeypatch):
    """A writer that changes plan.orc right after apply's check does not change what runs."""
    import hashlib
    from orchestrator import planning
    from orchestrator.cli.main import main
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("PATH", closed_path())
    monkeypatch.setenv("PYTHONPATH", str(CHECKOUT))
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")
    bindings = planning.load_bindings(workspace / "plan-bindings.json")
    plan = workspace / "plan"
    plan.mkdir()
    (plan / "plan.orc").write_text(COMMAND_PLAN, encoding="utf-8")
    (plan / "plan.json").write_text(json.dumps({"schema": planning.PLAN_SCHEMA, "job": JOB,
                                                "bindings": str(workspace / "plan-bindings.json")}), encoding="utf-8")
    planning.write_manifests(bindings, plan)
    approved = planning.check_plan(plan, bindings).program_digest
    other = COMMAND_PLAN.replace("(defworkflow run", "; changed after the check\n  (defworkflow run")
    real_check = planning.check_plan

    def check_then_change(directory, loaded, **options):
        result = real_check(directory, loaded, **options)
        (plan / "plan.orc").write_text(other, encoding="utf-8")
        return result

    monkeypatch.setattr(planning, "check_plan", check_then_change)

    assert main(["apply", "plan", "--approve", approved]) == 0
    (state,) = (workspace / ".orchestrate" / "runs").glob("*/state.json")
    assert json.loads(state.read_text())["workflow_checksum"] == \
        "sha256:" + hashlib.sha256(COMMAND_PLAN.encode()).hexdigest()
