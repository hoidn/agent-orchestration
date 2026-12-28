"""A declared prompt file that cannot be read fails the step before any provider launch.

Through the public CLI with stand-in providers on a closed PATH. Assertions are on exit codes,
diagnostic codes, the attempts `report --format json` shows and the stand-in's launch record,
never on prompt or message text.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

from tests.agent_session_shims import closed_path, install_agent_shims
from tests.stand_in_kit import kill_processes_under

SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (provider-result providers.review :prompt prompts.one :inputs (message)
      :model "m" :effort "low" :returns Result)))'''

# An `asset_file` prompt must exist when `run` launches (design E2, refused with `prompt_asset_missing`); the read
# failure applies to one that becomes unreadable after the launch. So its fixture runs a command first that breaks
# the prompt as `break.json` says, and the provider step then reads it.
BREAKING_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (let* ((broken (command-result breaker :argv ("python" "break.py") :returns String)))
      (provider-result providers.review :prompt prompts.one :inputs (message broken)
        :model "m" :effort "low" :returns Result))))'''

BREAKER = r"""import json, os
from pathlib import Path
state, prompt = json.loads(Path("break.json").read_text()), Path("one.md")
if state in ("missing", "directory"):
    prompt.unlink()
if state == "directory":
    prompt.mkdir()
if state == "unreadable":
    prompt.chmod(0)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(state))
"""

# Stand-in provider: records each launch in calls.log, then hangs when SHIM_HANG is set, else returns {"ok": true}.
SHIM = r"""import os, sys, time
from pathlib import Path
sys.stdin.buffer.read()
with Path("calls.log").open("a") as stream:
    stream.write("launched\n")
if os.environ.get("SHIM_HANG"):
    time.sleep(60)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}')
"""


def _fixture(root: Path, kind: str) -> Path:
    (root / "main.orc").write_text(SOURCE, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.review": "codex"}), encoding="utf-8")
    (root / "prompts.json").write_text(json.dumps({"prompts.one": {kind: "one.md"}}), encoding="utf-8")
    shim = root / "bin" / "codex"
    shim.parent.mkdir()
    shim.write_text(f"#!{sys.executable}\n" + SHIM, encoding="utf-8")
    shim.chmod(0o700)
    if kind == "asset_file":
        (root / "main.orc").write_text(BREAKING_SOURCE, encoding="utf-8")
        (root / "break.py").write_text(BREAKER, encoding="utf-8")
        (root / "commands.json").write_text(json.dumps(
            {"breaker": {"stable_command": ["python", "break.py"], "closure": ["break.py"]}}), encoding="utf-8")
        (root / "one.md").write_text("Authored prompt.\n", encoding="utf-8")
        (root / "break.json").write_text(json.dumps("missing"), encoding="utf-8")
    return root / "one.md"


def _break(path: Path, state: str) -> None:
    if (path.parent / "break.json").exists():      # an asset_file prompt: broken by the run's command, after launch
        (path.parent / "break.json").write_text(json.dumps(state), encoding="utf-8")
    elif state == "directory":
        path.mkdir()
    elif state == "unreadable":
        path.write_text("Authored prompt.\n", encoding="utf-8")
        path.chmod(0)


def _restore(path: Path) -> None:
    if path.is_dir():
        path.rmdir()
    elif path.exists():
        path.chmod(0o600)
    path.write_text("Authored prompt.\n", encoding="utf-8")


def _orchestrator(root: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": closed_path(root / "bin"),
           "PYTHONPATH": str(Path(__file__).parents[1]), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=root, env=env,
                          capture_output=True, text=True, check=False, timeout=120)


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                         "--prompt-externs-file", "prompts.json", "--input", "message=hi")


def _report(root: Path) -> dict:
    shown = _orchestrator(root, "report", "--format", "json")
    assert shown.returncode == 0, shown.stderr
    return json.loads(shown.stdout)


def _provider_steps(root: Path) -> list[dict]:
    """The report's provider steps (an `asset_file` fixture also runs its breaking command)."""
    return [step for step in _report(root)["steps"] if step["kind"] == "provider"]


def _launches(root: Path) -> int:
    log = root / "calls.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


STATES = ["missing", "directory"] + ([] if os.geteuid() == 0 else ["unreadable"])


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("kind", ["input_file", "asset_file"])
def test_unreadable_prompt_file_fails_with_its_source_code(tmp_path, kind, state):
    _break(_fixture(tmp_path, kind), state)
    failed = _run(tmp_path)
    assert (failed.returncode, f"[{kind}_read_failed]" in failed.stderr) == (1, True), failed.stderr


@pytest.mark.parametrize("kind", ["input_file", "asset_file"])
def test_unreadable_prompt_file_never_launches_the_provider(tmp_path, kind):
    _fixture(tmp_path, kind)
    _run(tmp_path)
    assert _launches(tmp_path) == 0


@pytest.mark.parametrize("kind", ["input_file", "asset_file"])
def test_unreadable_prompt_file_records_no_attempt(tmp_path, kind):
    _fixture(tmp_path, kind)
    _run(tmp_path)
    assert _provider_steps(tmp_path) == []


@pytest.mark.parametrize("kind", ["input_file", "asset_file"])
def test_resume_after_restoring_the_prompt_file_runs_the_step_once(tmp_path, kind):
    path = _fixture(tmp_path, kind)
    _run(tmp_path)
    _restore(path)
    resumed = _orchestrator(tmp_path, "resume", _report(tmp_path)["run"]["run_id"])
    assert resumed.returncode == 0, resumed.stderr
    assert (_launches(tmp_path), [step["attempt"] for step in _provider_steps(tmp_path)]) == (1, [1])


def test_resume_with_the_prompt_file_still_missing_fails_again_without_a_launch(tmp_path):
    _fixture(tmp_path, "input_file")
    _run(tmp_path)
    resumed = _orchestrator(tmp_path, "resume", _report(tmp_path)["run"]["run_id"])
    assert ("[input_file_read_failed]" in resumed.stderr, _launches(tmp_path)) == (True, 0), resumed.stderr


def test_deleting_a_committed_prompt_file_refuses_resume_without_a_launch(tmp_path):
    path = _fixture(tmp_path, "input_file")
    path.write_text("Authored prompt.\n", encoding="utf-8")
    assert _run(tmp_path).returncode == 0
    path.unlink()
    refused = _orchestrator(tmp_path, "resume", _report(tmp_path)["run"]["run_id"])
    assert (refused.returncode, "[effect_input_diverged]" in refused.stderr, _launches(tmp_path)) == (2, True, 1), \
        refused.stderr


def _kill_while_the_provider_runs(root: Path) -> None:
    """Start a run whose stand-in hangs; SIGKILL the orchestrator once the stand-in has launched."""
    env = {**os.environ, "PATH": closed_path(root / "bin"), "SHIM_HANG": "1",
           "PYTHONPATH": str(Path(__file__).parents[1]), "PYTHONDONTWRITEBYTECODE": "1"}
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "orchestrator", "run", "main.orc", "--provider-externs-file", "providers.json",
         "--prompt-externs-file", "prompts.json", "--input", "message=hi"],
        cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        while _launches(root) == 0 and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _launches(root) == 1
    finally:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)
        assert kill_processes_under(root) == []


def test_resume_at_a_pending_start_with_the_prompt_file_deleted_refuses_in_preflight(tmp_path):
    path = _fixture(tmp_path, "input_file")
    path.write_text("Authored prompt.\n", encoding="utf-8")
    _kill_while_the_provider_runs(tmp_path)
    path.unlink()
    refused = _orchestrator(tmp_path, "resume", _report(tmp_path)["run"]["run_id"])
    assert (refused.returncode, "[input_file_read_failed]" in refused.stderr, _launches(tmp_path)) == (2, True, 1), \
        refused.stderr


PRE_CHANGE = Path(__file__).parent / "fixtures" / "prompt_file_absent_pre_change"


def _prompt_workspace(root: Path) -> None:
    """Copy the pre-check sources and stand-in into a temporary workspace."""
    for name in ("main.orc", "providers.json", "prompts.json", "two.md"):
        shutil.copy2(PRE_CHANGE / name, root / name)
    shim = root / "bin" / "codex"
    shim.parent.mkdir()
    shim.write_text(f"#!{sys.executable}\n" + (PRE_CHANGE / "codex_shim.py").read_text(encoding="utf-8"),
                    encoding="utf-8")
    shim.chmod(0o700)


def _pre_change_run(root: Path) -> str:
    _prompt_workspace(root)
    shutil.copytree(PRE_CHANGE / "runs", root / ".orchestrate" / "runs")
    (run_id,) = [path.name for path in (root / ".orchestrate" / "runs").iterdir()]
    return run_id


def _changed_prompt_run(root: Path) -> str:
    """Commit the first provider call, fail the second, then change the first prompt input."""
    _prompt_workspace(root)
    source = root / "main.orc"
    source.write_text(source.read_text().replace('(:target-dsl "2.40")', '(:target-dsl "2.41")', 1))
    (root / "one.md").write_text("old")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SHIM_FAIL_CALL", "2")
        result = _run(root)
    assert result.returncode == 1 and "[provider_exit_nonzero]" in result.stderr, result.stderr
    assert _launches(root) == 2
    (root / "calls.log").unlink()
    (root / "one.md").write_bytes(b"")
    return _report(root)["run"]["run_id"]


@pytest.mark.parametrize("prompt_file", ["absent", "created"])
def test_retired_run_refuses_resume_regardless_of_the_prompt_file(tmp_path, prompt_file):
    from tests.test_release_recovery import _snapshot

    run_id = _pre_change_run(tmp_path)
    if prompt_file == "created":
        (tmp_path / "one.md").write_bytes(b"")
    before = _snapshot(tmp_path)
    refused = _orchestrator(tmp_path, "resume", run_id)
    assert _snapshot(tmp_path) == before
    assert (refused.returncode, "[run_target_retired]" in refused.stderr, _launches(tmp_path)) == (2, True, 0), \
        refused.stderr


def test_retired_run_refuses_invalidation(tmp_path):
    from tests.test_release_recovery import _snapshot

    run_id = _pre_change_run(tmp_path)
    before = _snapshot(tmp_path)
    refused = _orchestrator(tmp_path, "invalidate", run_id, "workflow:main::run / one")
    assert refused.returncode == 2 and "[run_target_retired]" in refused.stderr, refused.stderr
    assert _snapshot(tmp_path) == before


def test_invalidate_and_resume_recovers_a_step_with_a_changed_prompt_file(tmp_path):
    run_id = _changed_prompt_run(tmp_path)
    assert _orchestrator(tmp_path, "invalidate", run_id, "workflow:main::run / one").returncode == 0
    resumed = _orchestrator(tmp_path, "resume", run_id)
    assert (resumed.returncode, _launches(tmp_path)) == (0, 2), resumed.stderr


def test_empty_prompt_file_is_still_a_prompt(tmp_path):
    _fixture(tmp_path, "input_file").write_bytes(b"")
    assert (_run(tmp_path).returncode, _launches(tmp_path)) == (0, 1)


AGENT_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Draft (text String))
  (defworkflow run ((task String)) -> Draft
    (let* ((designer (agent providers.claude :model "planner" :effort "high")))
      (provider-result designer :prompt prompts.one :inputs (task) :returns Draft :timeout-sec 60))))'''


def test_agent_turn_with_a_missing_prompt_file_never_launches(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                        claude_home=tmp_path / "claude",
                        plan={"claude": [{"mode": "success", "result": {"text": "d"}}], "codex": []})
    (tmp_path / "main.orc").write_text(AGENT_SOURCE, encoding="utf-8")
    (tmp_path / "providers.json").write_text(json.dumps({"providers.claude": "claude_unrestricted_workspace"}))
    (tmp_path / "prompts.json").write_text(json.dumps({"prompts.one": {"input_file": "one.md"}}))
    failed = subprocess.run(
        [sys.executable, "-B", "-m", "orchestrator", "run", "main.orc", "--provider-externs-file", "providers.json",
         "--prompt-externs-file", "prompts.json", "--input", "task=t"],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[1]), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, check=False, timeout=120)
    assert ("[input_file_read_failed]" in failed.stderr, (tmp_path / "bin" / ".claude.calls").exists()) == (True, False), \
        failed.stderr
