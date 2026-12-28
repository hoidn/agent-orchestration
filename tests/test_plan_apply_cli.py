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

import pytest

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


def with_prompt_prefix(source: str, text: str) -> str:
    """`source` with `text` put at the start of its first prompt returning Patch (located by structure)."""
    marker = '-> Patch\n    "'
    assert marker in source
    return source.replace(marker, marker + text, 1)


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
    assert planned.stderr.count("[provider_host_access]") == 1 and "[provider_host_access]" not in planned.stdout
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
    assert applied.stderr.count("[provider_host_access]") == 2 and "[provider_host_access]" not in applied.stdout
    assert json.loads(applied.stdout.strip().splitlines()[-1])["done"] is True
    assert len(runs(tmp_path)) == 2

    source = (plan_dir / "plan.orc").read_text(encoding="utf-8")
    assert "(loop/recur :max 3" in source
    (plan_dir / "plan.orc").write_text(source.replace("(loop/recur :max 3", "(loop/recur :max 2"), encoding="utf-8")
    refused_apply = cli(tmp_path, env, *lines[-1].strip().split()[1:])

    assert refused_apply.returncode == 2
    assert "[plan_not_approved]" in refused_apply.stdout + refused_apply.stderr
    assert len(runs(tmp_path)) == 2


def test_apply_runs_an_approved_text_result_through_the_runtime(tmp_path):
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan) (export run)
  (defprompt reply (:fills (job :text)) "Return {job}.")
  (defworkflow run ((job String)) -> String
    (provider-result providers.reviewer :model "gpt-6-luna" :effort "high" :prompt (reply :job job))))'''
    env = setup(tmp_path, {"claude": [draft(source)], "codex": [{"exec_text": "applied answer"}]})

    planned = cli(tmp_path, env, "plan", JOB)
    assert planned.returncode == 0, planned.stderr
    match = APPLY_LINE.match(planned.stdout.strip().splitlines()[-1].strip())
    assert match, planned.stdout

    applied = cli(tmp_path, env, *match.group(0).split()[1:])

    assert applied.returncode == 0, applied.stderr
    requests = [json.loads(line) for line in (tmp_path / "ws" / "requests.jsonl").read_text().splitlines()]
    (request,) = [row for row in requests if row["tool"] == "codex"]
    assert request["has_bundle"] is False
    assert json.loads(applied.stdout.splitlines()[-1]) == "applied answer"


def test_apply_does_not_dispatch_text_to_an_unqualified_provider(tmp_path):
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan) (export run)
  (defprompt reply (:fills (job :text)) "Return {job}.")
  (defworkflow run ((job String)) -> String
    (provider-result providers.reviewer :model "gpt-6-luna" :effort "high" :prompt (reply :job job))))'''
    env = setup(tmp_path, {"claude": [draft(source)], "codex": []})
    bindings_path = tmp_path / "ws" / "plan-bindings.json"
    bindings = json.loads(bindings_path.read_text(encoding="utf-8"))
    bindings["roles"]["reviewer"]["template"] = "codex_plain"
    bindings_path.write_text(json.dumps(bindings), encoding="utf-8")

    planned = cli(tmp_path, env, "plan", JOB)
    assert planned.returncode == 0, planned.stderr
    match = APPLY_LINE.match(planned.stdout.strip().splitlines()[-1].strip())
    assert match, planned.stdout

    applied = cli(tmp_path, env, *match.group(0).split()[1:])

    assert applied.returncode == 2 and "[provider_final_text_unsupported]" in applied.stderr
    assert (tmp_path / "bin" / ".claude.calls").read_text().count(".") == 1
    assert not (tmp_path / "bin" / ".codex.calls").exists()
    assert len(runs(tmp_path)) == 1


def test_a_planner_that_never_succeeds_is_called_five_times(tmp_path):
    wrong_field = demo_plan().replace("verdict.accept)", "verdict.accepted)")
    env = setup(tmp_path, {"claude": [draft(wrong_field)] * 6, "codex": []})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == 1, planned.stderr
    assert "orchestrator apply" not in planned.stdout
    assert len((tmp_path / "bin" / ".claude.calls").read_text()) == 5


def test_apply_refuses_a_flagged_plan_unless_the_person_allows_its_prompt_commands(tmp_path):
    flagged = with_prompt_prefix(demo_plan(), "Run `docker build -t app .` first. ")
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


COMMAND_PLAN = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defworkflow run ((job String)) -> CheckRun
    (command-result tests :returns CheckRun)))
"""


def command_plan(workspace: Path) -> tuple[Path, str]:
    """A plan directory holding COMMAND_PLAN for JOB, and the digest its card shows."""
    from orchestrator import planning
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")
    bindings = planning.load_bindings(workspace / "plan-bindings.json")
    plan = workspace / "plan"
    plan.mkdir()
    (plan / "plan.orc").write_text(COMMAND_PLAN, encoding="utf-8")
    (plan / "plan.json").write_text(json.dumps({"schema": planning.PLAN_SCHEMA, "job": JOB,
                                                "bindings": str(workspace / "plan-bindings.json"),
                                                "bindings_sha256": bindings.digest}), encoding="utf-8")
    planning.write_manifests(bindings, plan)
    return plan, planning.plan_digest(JOB, planning.check_plan(plan, bindings).program_digest, bindings.digest)


def in_workspace(tmp_path, monkeypatch) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("PATH", closed_path())
    monkeypatch.setenv("PYTHONPATH", str(CHECKOUT))
    return workspace


def test_apply_refuses_a_job_changed_after_the_card(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    recorded = json.loads((plan / "plan.json").read_text())
    (plan / "plan.json").write_text(json.dumps(recorded | {"job": JOB + " and delete the tests"}))

    assert main(["apply", "plan", "--approve", approved]) == 2
    assert "[plan_not_approved]" in capsys.readouterr().err
    assert not (workspace / ".orchestrate" / "runs").exists()


def test_apply_refuses_bindings_changed_after_the_card(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    widened = BINDINGS | {"max_agent_steps": 99}
    (workspace / "plan-bindings.json").write_text(json.dumps(widened), encoding="utf-8")

    assert main(["apply", "plan", "--approve", approved]) == 2
    assert "[plan_not_approved]" in capsys.readouterr().err


def test_apply_refuses_a_plan_json_that_is_not_json(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    (plan / "plan.json").write_text("{not json")

    assert main(["apply", "plan", "--approve", approved]) == 2
    assert "[plan_json_invalid]" in capsys.readouterr().err


def test_apply_runs_the_bytes_it_checked_when_the_plan_changes_after_the_check(tmp_path, monkeypatch):
    """A writer that changes plan.orc right after apply's check does not change what runs."""
    import hashlib
    from orchestrator import planning
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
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


def test_plan_refuses_bindings_changed_while_the_planner_ran(tmp_path, monkeypatch, capsys):
    """The planner is unconfined: one that widens plan-bindings.json gets no card and no apply line (PA-23)."""
    from types import SimpleNamespace
    from orchestrator.cli.commands import run
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")

    def widening_planner(_args):
        (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS | {"max_agent_steps": 99}))
        return SimpleNamespace(workflow_outputs={"planned": True, "declined": False, "drafts": 1, "refusals": []})

    monkeypatch.setattr(run, "run_workflow", widening_planner)

    assert main(["plan", JOB]) == 2
    captured = capsys.readouterr()
    assert "[plan_bindings_changed]" in captured.err and "orchestrator apply" not in captured.out


def test_resume_of_an_applied_run_refuses_retries_and_accepted_changes(tmp_path, monkeypatch, capsys):
    """A retry or an accepted edit would start steps the card did not count; apply itself takes neither."""
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    assert main(["apply", "plan", "--approve", approved]) == 0
    (run,) = (workspace / ".orchestrate" / "runs").iterdir()
    capsys.readouterr()

    assert main(["resume", run.name, "--max-retries", "3"]) == 2
    assert "[plan_applied_run_refused]" in capsys.readouterr().err
    assert main(["resume", run.name, "--accept-changes"]) == 2
    assert "[plan_applied_run_refused]" in capsys.readouterr().err


@pytest.mark.parametrize("command", [
    ["resume", "{run}", "--force-restart"],
    ["invalidate", "{run}", "some-identity"],
    ["fork", "{run}", "--at", "#1", "--model", "claude-opus-5-5", "--snapshots", "{snaps}", "--into", "{out}/fork"],
    ["tune", "{run}", "--snapshots", "{snaps}", "--candidates", "{out}/c.json", "--out", "{out}/tune"],
])
def test_an_applied_run_cannot_be_restarted_invalidated_forked_or_tuned(tmp_path, monkeypatch, capsys, command):
    """Each would start an approved plan's steps again, or with another model, without the digest check."""
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    assert main(["apply", "plan", "--approve", approved]) == 0
    (run,) = (workspace / ".orchestrate" / "runs").iterdir()
    (tmp_path / "snaps").mkdir()
    (tmp_path / "out").mkdir()
    capsys.readouterr()
    argv = [part.format(run=run.name, snaps=tmp_path / "snaps", out=tmp_path / "out") for part in command]

    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "[plan_applied_run_refused]" in err
    assert "orchestrator run" not in err


def test_plan_out_refuses_a_directory_that_is_not_a_plan_directory(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")
    mine = workspace / "mine"
    mine.mkdir()
    (mine / "providers.json").write_text('{"providers.x": "mine"}')

    assert main(["plan", JOB, "--out", "mine"]) == 2
    assert "[plan_dir_not_a_plan]" in capsys.readouterr().err
    assert (mine / "providers.json").read_text() == '{"providers.x": "mine"}'


@pytest.mark.parametrize("change", [{"extra": 1}, {"planner": BINDINGS["planner"] | {"template": "no_such_template"}},
                                    {"roles": {"worker": BINDINGS["roles"]["worker"] | {"colour": "red"}}}])
def test_bindings_with_an_unknown_key_or_template_are_refused_before_planning(tmp_path, change):
    from orchestrator import planning
    (tmp_path / "plan-bindings.json").write_text(json.dumps(BINDINGS | change), encoding="utf-8")
    with pytest.raises(planning.PlanBindingsError, match="plan_bindings_invalid"):
        planning.load_bindings(tmp_path / "plan-bindings.json")


def test_a_plan_whose_reviewer_never_accepts_starts_no_more_steps_than_its_card(tmp_path):
    """PA-14 and PA-24: every loop reaches its limit; the stand-ins count what started. The planner's first draft
    hides steps behind a negative bound and is refused."""
    hiding = demo_plan().replace("(loop/recur :max 3", "(loop/recur :max -1")
    patch = {"result": {"summary": "tried", "files": ["pager.py"]}}
    env = setup(tmp_path, {"claude": [draft(hiding), draft(demo_plan())] + [patch] * 10,
                           "codex": [{"result": {"accept": False, "findings": ["no"]}}] * 10})

    planned = cli(tmp_path, env, "plan", JOB)
    assert planned.returncode == 0, planned.stderr
    assert "[plan_bound_below_one]" in planned.stdout
    card = re.search(r"agent steps  at most (\d+) in one run \(limit 12\): claude-sonnet-5-5 (\d+), gpt-6-luna (\d+)",
                     planned.stdout)
    assert card, planned.stdout
    total, worker, reviewer = map(int, card.groups())
    planner_calls = len((tmp_path / "bin" / ".claude.calls").read_text())

    applied = cli(tmp_path, env, *planned.stdout.strip().splitlines()[-1].strip().split()[1:])

    assert applied.returncode == 0, applied.stderr
    worker_calls = len((tmp_path / "bin" / ".claude.calls").read_text()) - planner_calls
    reviewer_calls = len((tmp_path / "bin" / ".codex.calls").read_text())
    assert (worker_calls, reviewer_calls) == (worker, reviewer)
    assert worker_calls + reviewer_calls == total <= 12


def test_apply_refuses_a_plan_directory_missing_a_file(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    plan, approved = command_plan(workspace)
    (plan / "commands.json").unlink()

    assert main(["apply", "plan", "--approve", approved]) == 2
    assert "[plan_dir_not_a_plan]" in capsys.readouterr().err


@pytest.mark.parametrize("out", ["a-file", "/proc/no-such-plan-dir"])
def test_plan_out_refuses_a_file_or_an_uncreatable_path(tmp_path, monkeypatch, capsys, out):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")
    (workspace / "a-file").write_text("mine")

    assert main(["plan", JOB, "--out", out]) == 2
    assert "[plan_dir_not_a_plan]" in capsys.readouterr().err
    assert (workspace / "a-file").read_text() == "mine"


@pytest.mark.parametrize("job", ["", "   \n"])
def test_plan_refuses_an_empty_job_before_any_launch(tmp_path, monkeypatch, capsys, job):
    from orchestrator.cli.main import main
    workspace = in_workspace(tmp_path, monkeypatch)
    (workspace / "plan-bindings.json").write_text(json.dumps(BINDINGS), encoding="utf-8")

    assert main(["plan", job]) == 2
    assert "[plan_job_empty]" in capsys.readouterr().err
    assert not (workspace / ".orchestrate").exists()


def test_a_declining_planner_cannot_put_control_characters_on_the_terminal(tmp_path):
    env = setup(tmp_path, {"claude": [decline("no\x9b2J way\u202e", "a row\x1b]0;x\x07")], "codex": []})

    planned = cli(tmp_path, env, "plan", JOB)

    assert planned.returncode == DECLINED, planned.stderr
    printed = planned.stdout + planned.stderr
    assert not any(char in printed for char in "\x9b\u202e\x1b\x07")


def test_the_plan_rows_ignore_a_pythonpath_entry_that_names_the_workspace(tmp_path):
    """An empty PYTHONPATH entry means the working directory; the rows run the runtime's module all the same."""
    env = setup(tmp_path, {"claude": [draft(demo_plan()), {"result": {"summary": "fixed pages()", "files": []}}],
                           "codex": [{"result": {"accept": True, "findings": []}}]})
    env["PYTHONPATH"] = f":{CHECKOUT}"
    shadow = tmp_path / "ws" / "orchestrator"
    shadow.mkdir()
    (shadow / "__init__.py").write_text("raise SystemExit('the workspace orchestrator package was imported')\n")

    boot = f"import sys; sys.path.insert(0, {str(CHECKOUT)!r}); from orchestrator.cli.main import main; sys.exit(main())"

    def safe_cli(*arguments):  # the CLI itself ignores PYTHONPATH; its children inherit it
        return subprocess.run([sys.executable, "-B", "-I", "-c", boot, *arguments], cwd=tmp_path / "ws", env=env,
                              capture_output=True, text=True, timeout=300, check=False)

    planned = safe_cli("plan", JOB)
    assert planned.returncode == 0, planned.stderr
    applied = safe_cli(*planned.stdout.strip().splitlines()[-1].strip().split()[1:])
    assert applied.returncode == 0, applied.stderr
