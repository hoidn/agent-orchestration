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
    "planner": {"template": "claude_unrestricted_workspace", "model": "claude-haiku-5-5", "effort": "high"},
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
    return {"result": {"source": source}}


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
