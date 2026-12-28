"""Usage recorded beside every provider attempt, through `orchestrator run` with stand-in CLIs.

A built-in `claude*`/`codex*` name launches its `<name>_metered` twin, which prints transport JSON whose usage
lands in the attempt's `usage.json` (design M1); `<name>_plain` is the unmetered command. Nothing else in the run changes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from orchestrator.contracts.closed_program.program import ClosedProgram
from tests.agent_session_shims import closed_path
from tests.workflow_evaluated_consumer_sources import PROGRAMS, install
from tests.workflow_lisp_closed_program_helpers import for_240_pin


ROOT = Path(__file__).resolve().parents[1]
SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (provider-result providers.review :prompt prompts.base
      :inputs (message) :model "MODEL" :effort "high" :returns Result)))'''

# One stand-in for `claude`, `codex` and `gemini`: with its CLI's structured-output flags it prints
# transport lines (fixed usage), else it prints the final message like the plain CLI.
STANDIN = r'''import json, os, sys
from pathlib import Path
argv, tool = sys.argv[1:], Path(sys.argv[0]).name
with open("argv.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps({"tool": tool, "argv": argv}) + "\n")
messages = json.loads(os.environ.get("STANDIN_MESSAGES", '["the reply"]'))
mode = os.environ.get("STANDIN_MODE", "ok")
if mode == "fail_bare":         # exits 3 before any output: no usage event
    sys.exit(3)
if mode == "fail_unrecorded":   # as fail_bare, and the attempt directory refuses the usage.json the runtime writes
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).parent.chmod(0o500)
    sys.exit(3)
transport = ("stream-json" in argv) if tool == "claude" else ("--json" in argv) if tool == "codex" else False
def line(row):
    sys.stdout.write(json.dumps(row) + "\n")
if mode == "garbage":
    sys.stdout.write("not a transport line\n")
elif mode == "wrong-shape":
    line({"type": "assistant", "message": "x"})
elif mode == "deep":
    sys.stdout.write("[" * 100000 + "]" * 100000 + "\n")
elif transport and tool == "claude":
    sid = "00000000-0000-4000-8000-000000000001"
    line({"type": "system", "subtype": "init", "session_id": sid})
    for n, text in enumerate(messages):
        line({"type": "assistant", "session_id": sid, "message": {"id": f"msg_{n}", "model": "claude-haiku-5-5",
              "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 11, "output_tokens": 1,
              "cache_read_input_tokens": 5, "cache_creation_input_tokens": 3}}})
    if mode == "hang":
        sys.stdout.flush(); import time; time.sleep(60)
    line({"type": "result", "subtype": "success", "is_error": False, "result": messages[-1], "session_id": sid,
          "total_cost_usd": 0.25, "modelUsage": {"claude-haiku-5-5": {"inputTokens": 11, "outputTokens": 7,
          "cacheReadInputTokens": 5, "cacheCreationInputTokens": 3, "costUSD": 0.25}}})
elif transport:
    line({"type": "thread.started", "thread_id": "00000000-0000-4000-8000-000000000002"})
    line({"type": "turn.started"})
    for n, text in enumerate(messages):
        line({"type": "item.completed", "item": {"id": f"item_{n}", "type": "agent_message", "text": text}})
    line({"type": "turn.completed", "usage": {"input_tokens": 11, "cached_input_tokens": 5,
          "cache_write_input_tokens": 0, "output_tokens": 7, "reasoning_output_tokens": 0}})
else:
    sys.stdout.write(messages[-1] + "\n")
sys.stdout.flush()
if mode == "fail":
    sys.exit(3)
if mode == "squat":         # a file already where the runtime writes usage.json: that write fails
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).with_name("usage.json").write_text("{}")
if mode != "no-result":
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}', encoding="utf-8")
'''

CLAUDE_USAGE = {"status": "reported", "source": "result.modelUsage", "reported_cost_usd": 0.25, "complete": True, "rows": [
    {"model": "claude-haiku-5-5", "tokens": {"input": 11, "output": 7, "cache_read": 5, "cache_write": 3}}]}
CODEX_USAGE = {"status": "reported", "source": "turn.completed.usage", "reported_cost_usd": None, "complete": True, "rows": [
    {"model": "gpt-5.6-terra", "tokens": {"input": 6, "output": 7, "cache_read": 5, "cache_write": 0}}]}
# The built-in plain templates and the argv each passes today (`PROMPT` stands for the argv prompt).
PLAIN_ARGV = {
    **{name: ["-p", "PROMPT", "--model", "claude-haiku-5-5", "--effort", "high"]
       for name in ("claude", "claude_sonnet_summary", "claude_haiku_summary")},
    "claude_unrestricted_workspace": ["-p", "--model", "claude-haiku-5-5", "--effort", "high",
                                      "--permission-mode", "bypassPermissions"],
    **{name: ["exec", "--model", "claude-haiku-5-5", "--config", "model_reasoning_effort=high",
              "--dangerously-bypass-approvals-and-sandbox"] for name in ("codex", "codex_gpt55")},
    **{name: ["exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--model",
              "claude-haiku-5-5", "--config", "model_reasoning_effort=high"]
       for name in ("codex_unrestricted_workspace", "codex_gpt55_unrestricted_workspace")},
}
PLAIN = sorted(PLAIN_ARGV)


def _workspace(root: Path, template: str, model: str = "claude-haiku-5-5") -> Path:
    root.mkdir(parents=True)
    (root / "main.orc").write_text(SOURCE.replace("MODEL", model), encoding="utf-8")
    (root / "prompt.md").write_text("Answer.\n", encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.review": template}), encoding="utf-8")
    (root / "prompts.json").write_text(json.dumps({"prompts.base": {"asset_file": "prompt.md"}}), encoding="utf-8")
    (root / "bin").mkdir()
    for tool in ("claude", "codex", "gemini"):
        (root / "bin" / tool).write_text(f"#!{sys.executable}\n" + STANDIN, encoding="utf-8")
        (root / "bin" / tool).chmod(0o700)
    return root


def _env(root: Path, **standin) -> dict:
    return {**os.environ, "PATH": closed_path(root / "bin"),
            "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            **{f"STANDIN_{key.upper()}": value for key, value in standin.items()}}


def _orchestrator(root: Path, *argv: str, **standin) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=root, env=_env(root, **standin),
                          capture_output=True, text=True, check=False, timeout=120)


def _run(root: Path, *extra: str, **standin) -> subprocess.CompletedProcess[str]:
    return _orchestrator(root, "run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
                         "--prompt-externs-file", "prompts.json", "--input", "message=hi", *extra, **standin)


def _attempts(root: Path) -> list[Path]:
    """Provider-call attempts (those holding a prompt), in path order."""
    return sorted(path.parent for path in root.glob(".orchestrate/runs/*/effects/*/attempt-*/prompt.txt"))


def _usage(attempt: Path) -> dict:
    return json.loads((attempt / "usage.json").read_text(encoding="utf-8"))


def _memo(root: Path) -> list[dict]:
    (memo,) = root.glob(".orchestrate/runs/*/memo.jsonl")
    return [json.loads(line) for line in memo.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("messages", [["the reply"], ["Looking at the file.", "the reply"]], ids=["one", "two"])
@pytest.mark.parametrize("template", PLAIN)
def test_unmetered_templates_keep_plain_stdout_and_terminal_text(tmp_path, template, messages):
    """`<name>_plain`: the CLI prints its final message and a newline; the run then prints the value."""
    root = _workspace(tmp_path / "w", f"{template}_plain")
    result = _run(root, messages=json.dumps(messages))
    attempt = _attempts(root)[0]
    (call,) = [json.loads(line) for line in (root / "argv.jsonl").read_text().splitlines()]
    prompt = (attempt / "prompt.txt").read_text()
    argv = ["PROMPT" if word == prompt else word for word in call["argv"]]
    assert (result.returncode, result.stdout, (attempt / "stdout.txt").read_text(), argv) == (
        0, messages[-1] + "\n" + '{"ok":true}\n', messages[-1] + "\n", PLAIN_ARGV[template]), result.stderr


@pytest.mark.parametrize(("template", "model", "expected"), [
    ("claude_metered", "claude-haiku-5-5", CLAUDE_USAGE), ("codex_metered", "gpt-5.6-terra", CODEX_USAGE)])
def test_provider_step_writes_usage_beside_its_stdout(tmp_path, template, model, expected):
    root = _workspace(tmp_path / "w", template, model)
    result = _run(root)
    assert result.returncode == 0, result.stderr
    (attempt,) = _attempts(root)
    assert (_usage(attempt), (attempt / "stdout.txt").is_file()) == ({**expected, "requested_model": model}, True)


def test_wrapper_call_reports_the_usage_of_the_call_written_in_place(tmp_path):
    """Each attempt's `usage.json` and the run's and steps' usage in `report`, call by call, through a wrapper
    with `Prompt[T]` and `Provider` parameters and written in place (staged-authoring Task P2)."""
    from tests.test_workflow_evaluated_prompt_values import TWO, _committed, _spellings
    from tests.test_workflow_evaluated_prompt_values import _run as run_spelling

    seen = []
    for root in _spellings(tmp_path, TWO).values():
        assert run_spelling(root).returncode == 0
        (run,) = (root / ".orchestrate" / "runs").iterdir()
        report = _orchestrator(root, "report", "--format", "json")
        assert report.returncode == 0, report.stderr
        shown = json.loads(report.stdout)
        seen.append(([_usage((run / row["result_path"]).parent) for row in _committed(root)],
                     shown["run"]["usage"], [step["usage"] for step in shown["steps"]]))

    assert seen[0] == seen[1] and len(seen[0][0]) == 2


@pytest.mark.parametrize(("template", "model", "expected"), [
    ("claude_metered", "claude-haiku-5-5", CLAUDE_USAGE), ("codex_metered", "gpt-5.6-terra", CODEX_USAGE)])
def test_failed_attempt_keeps_the_usage_it_reported(tmp_path, template, model, expected):
    root = _workspace(tmp_path / "w", template, model)
    result = _run(root, mode="fail")
    assert result.returncode == 1, result.stderr
    assert [row["record"] for row in _memo(root)] == ["started", "failed", "terminal"]
    (attempt,) = _attempts(root)
    assert _usage(attempt) == {**expected, "requested_model": model}


@pytest.mark.parametrize("template", ["claude_plain", "codex_plain"])
def test_template_without_transport_records_unknown(tmp_path, template):
    root = _workspace(tmp_path / "w", template)
    assert _run(root).returncode == 0
    (attempt,) = _attempts(root)
    assert _usage(attempt) == {"status": "unknown", "reason": "no_transport", "requested_model": "claude-haiku-5-5"}


@pytest.mark.parametrize("template", PLAIN)
def test_a_plain_builtin_name_records_usage(tmp_path, template):
    """A built-in plain name launches its metered twin (design M1)."""
    model, expected = ("claude-haiku-5-5", CLAUDE_USAGE) if template.startswith("claude") else (
        "gpt-5.6-terra", CODEX_USAGE)
    root = _workspace(tmp_path / "w", template, model)
    assert _run(root).returncode == 0
    (attempt,) = _attempts(root)
    assert _usage(attempt) == {**expected, "requested_model": model}


def test_usage_names_the_requested_model_beside_the_served_one(tmp_path):
    """The stand-in Claude always answers as `claude-haiku-5-5` (design M2)."""
    root = _workspace(tmp_path / "w", "claude", "claude-sonnet-5-5")
    assert _run(root).returncode == 0
    (attempt,) = _attempts(root)
    usage = _usage(attempt)
    assert ([row["model"] for row in usage["rows"]], usage["requested_model"]) == (
        ["claude-haiku-5-5"], "claude-sonnet-5-5")


@pytest.mark.parametrize("template", ["claude_metered", "codex_metered"])
def test_unreadable_transport_never_fails_a_call_that_wrote_its_result(tmp_path, template):
    root = _workspace(tmp_path / "w", template)
    result = _run(root, mode="garbage")
    assert (result.returncode, _memo(root)[-1]) == (0, {"record": "terminal", "outcome": "completed",
                                                        "value": {"ok": True}}), result.stderr
    (attempt,) = _attempts(root)
    assert _usage(attempt) == {"status": "unknown", "reason": "malformed", "requested_model": "claude-haiku-5-5"}


@pytest.mark.parametrize("template", ["claude_metered", "codex_metered"])
def test_terminal_shows_assistant_text_not_transport_lines(tmp_path, template):
    """Metered calls stream every assistant message the decoder sees, never the JSON lines."""
    root = _workspace(tmp_path / "w", template)
    result = _run(root, messages=json.dumps(["Looking at the file.", "the reply"]))
    assert (result.returncode, result.stdout) == (0, 'Looking at the file.the reply\n{"ok":true}\n'), result.stderr


@pytest.mark.parametrize("template", ["claude_metered", "codex_metered"])
def test_missing_result_quotes_the_decoded_reply(tmp_path, template):
    root = _workspace(tmp_path / "w", template)
    assert _run(root, mode="no-result").returncode == 1
    terminal = _memo(root)[-1]
    assert terminal["code"] == "provider_result_missing" and "reply began: the reply" in terminal["message"]


STARTED = {"attempt", "identity", "implementation_files", "input_digest", "input_parts", "record", "result_path", "time"}
COMMITTED = {"attempt", "depends_on", "effect_class", "identity", "implementation_files", "input_digest",
             "input_parts", "record", "result_digest", "result_path", "time", "value"}
PARTS = {"declaration", "delivery", "dependency_rows", "params", "policy", "prompt", "source:asset_file:prompt.md",
         "values"}
# Recorded with `orchestrator compile` before usage.json existed (B1 commit c238e5cf). `reviewed_change` and
# `design_review_execute_agents` were recorded again when their sources moved to target 2.40, and `best_of_n` when the
# tests moved to its 2.40 copy at the one-target cut: the target is a digest input, the program is otherwise the same.
DIGESTS = {"best_of_n": "sha256:c5b1ae6a3a8a8ccdb0e809bb1ba235359dc811dcd74de683a8f3abcd2089a7b0",
           "reviewed_change": "sha256:5596cc62c132c1975d48be065d602d2f5b3094e682d863fa834eb891a92d47ef",
           "design_review_execute_agents":
               "sha256:7eb6378f21b3c533a382c2947dfe66b930e2357f66093a4244d8a2649cd62291"}


def test_memo_rows_and_program_digests_are_unchanged(tmp_path):
    root = _workspace(tmp_path / "w", "claude_metered")
    assert _run(root).returncode == 0
    started, committed, terminal = _memo(root)
    assert ((set(started), set(committed), set(terminal), set(started["input_parts"])) ==
            (STARTED, COMMITTED, {"outcome", "record", "value"}, PARTS))
    digests = {}
    for name in DIGESTS:
        workspace = tmp_path / name
        workspace.mkdir()
        compiled = _orchestrator(workspace, "compile", *install(workspace, PROGRAMS[name], {}))
        assert compiled.returncode == 0, compiled.stderr
        summary = json.loads(compiled.stdout)
        program = ClosedProgram.from_artifact(Path(summary["artifact_paths"]["closed_program"]).read_text())
        assert program.digest == summary["program_digest"]
        digests[name] = for_240_pin(program).digest
    assert digests == DIGESTS


def _tree(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*"))
            if path.is_file() and path.name not in {"run.lock", "workspace.lock", "workspace.guard"}}


def test_run_completed_before_metering_resumes_as_a_no_op(tmp_path):
    root = _workspace(tmp_path / "w", "claude_metered")
    assert _run(root).returncode == 0
    (attempt,) = _attempts(root)
    (attempt / "usage.json").unlink()       # the run as it was recorded before this change
    before, calls = _tree(root / ".orchestrate"), (root / "argv.jsonl").read_bytes()
    (run_id,) = [path.name for path in (root / ".orchestrate" / "runs").iterdir()]
    resumed = _orchestrator(root, "resume", run_id)
    assert (resumed.returncode, _tree(root / ".orchestrate"), (root / "argv.jsonl").read_bytes()) == (
        0, before, calls), resumed.stderr


def test_agent_turn_attempts_write_usage(tmp_path, monkeypatch):
    from tests.agent_session_shims import install_agent_shims
    from tests.test_workflow_evaluated_agent_turns import PLAN, fixture
    from tests.test_workflow_evaluated_invalidate import _cli

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                        claude_home=tmp_path / "claude", plan=PLAN)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    # The shims print transport without usage counters: four attempts, each `unknown`, none zero.
    assert [_usage(attempt)["status"] for attempt in _attempts(tmp_path)] == ["unknown"] * 4


def test_phased_attempt_records_no_transport(tmp_path):
    import tempfile
    import time
    from orchestrator.workflow.evaluated.phased_providers import EvaluatedPhasedBindings
    from tests.workflow_evaluated_phased_helpers import external_attempt

    attempt = external_attempt(tmp_path)
    with tempfile.TemporaryDirectory(prefix="p", dir="/tmp") as transport_root:
        bindings = EvaluatedPhasedBindings(attempt, deadline=time.monotonic() + 20, transport_root=Path(transport_root))
        bindings.preflight_candidates(bindings.compose_attempt(bindings.allocate_attempt(), deadline=bindings.deadline))
        bindings.candidates.close()
    assert json.loads(attempt.attempt_files.read("usage.json")) == {"status": "unknown", "reason": "no_transport"}


def _completed_once_and_resumes_without_a_launch(root: Path, result) -> None:
    assert (result.returncode, _memo(root)[-1]["outcome"]) == (0, "completed"), result.stderr
    (run_id,) = [path.name for path in (root / ".orchestrate" / "runs").iterdir()]
    resumed = _orchestrator(root, "resume", run_id)
    assert (resumed.returncode, len((root / "argv.jsonl").read_text().splitlines())) == (0, 1), resumed.stderr


@pytest.mark.parametrize("mode", ["wrong-shape", "deep"])
def test_wrong_shape_transport_never_fails_a_call_that_wrote_its_result(tmp_path, mode):
    root = _workspace(tmp_path / "w", "claude_metered")
    _completed_once_and_resumes_without_a_launch(root, _run(root, mode=mode))
    assert _usage(_attempts(root)[0]) == {"status": "unknown", "reason": "malformed",
                                          "requested_model": "claude-haiku-5-5"}


def test_a_failed_usage_write_never_fails_a_call_that_wrote_its_result(tmp_path):
    root = _workspace(tmp_path / "w", "claude_metered")
    _completed_once_and_resumes_without_a_launch(root, _run(root, mode="squat"))


def test_a_run_never_resolves_a_provider_cli_outside_its_stand_ins(tmp_path, monkeypatch):
    inherited = tmp_path / "inherited"
    inherited.mkdir()
    for tool in ("claude", "codex"):
        (inherited / tool).write_text(f"#!/bin/sh\ntouch '{inherited}/{tool}.ran'\n", encoding="utf-8")
        (inherited / tool).chmod(0o700)
    monkeypatch.setenv("PATH", str(inherited) + os.pathsep + os.environ["PATH"])
    root = _workspace(tmp_path / "w", "claude_metered")
    for tool in ("claude", "codex", "gemini"):
        (root / "bin" / tool).unlink()
    result = _run(root)
    # The launch fails (the runtime reports a missing executable as `provider_exit_nonzero`); the planted CLI never ran.
    assert (result.returncode, _memo(root)[-1].get("code"), "No such file or directory: 'claude'" in result.stderr,
            sorted(inherited.glob("*.ran"))) == (1, "provider_exit_nonzero", True, []), result.stderr


AGY_STANDIN = r'''import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
keys = sorted(key for key in os.environ if key.startswith(("GEMINI_", "GOOGLE_")))
with open("argv.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps({"tool": "agy", "argv": argv, "keys": keys}) + "\n")
sys.stdout.buffer.write(Path(os.environ["STANDIN_REPLAY"]).read_bytes())
sys.stdout.flush()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}', encoding="utf-8")
'''
AGY_REPLAY = ROOT / "tests" / "fixtures" / "agy" / "model_effort.jsonl"     # `agy` 1.5.16 capture


def test_agy_metered_step_writes_step_usage_and_report_shows_it_unpriced(tmp_path, monkeypatch):
    from orchestrator.providers.registry import AGY_ENV_UNSET

    for key in AGY_ENV_UNSET:
        monkeypatch.setenv(key, "parent-secret")
    root = _workspace(tmp_path / "w", "agy_metered", "gemini-3.8-flash")
    (root / "bin" / "agy").write_text(f"#!{sys.executable}\n" + AGY_STANDIN, encoding="utf-8")
    (root / "bin" / "agy").chmod(0o700)
    result = _run(root, replay=str(AGY_REPLAY))
    assert (result.returncode, result.stdout) == (0, 'a\n{"ok":true}\n'), result.stderr
    (call,) = [json.loads(line) for line in (root / "argv.jsonl").read_text().splitlines()]
    prompt = (_attempts(root)[0] / "prompt.txt").read_text()
    assert (call["argv"][-2:], call["keys"]) == (["-p", prompt], [])
    tokens = {"input": 10508, "output": 1, "cache_read": 0, "cache_write": 0}
    assert _usage(_attempts(root)[0]) == {"status": "reported", "source": "step_update.usage",
                                          "reported_cost_usd": None, "complete": True,
                                          "rows": [{"model": "gemini-3.8-flash", "tokens": tokens}],
                                          "requested_model": "gemini-3.8-flash"}
    report = _orchestrator(root, "report", "--format", "json")
    assert report.returncode == 0, report.stderr
    (step,) = json.loads(report.stdout)["steps"]
    assert step["usage"] == {"tokens": tokens, "cost_usd": None, "attempts": 1, "unknown_attempts": 0,
                             "partial": True,
                             "upper_bound": False,
                             "models": {"served": ["gemini-3.8-flash"], "requested": ["gemini-3.8-flash"]}}


def test_timed_out_turn_records_incomplete_usage(tmp_path):
    root = _workspace(tmp_path / "w", "claude_metered")
    (root / "main.orc").write_text(SOURCE.replace("MODEL", "claude-haiku-5-5").replace(
        ':effort "high"', ':effort "high" :timeout-sec 2'), encoding="utf-8")
    result = _run(root, mode="hang")
    assert (result.returncode, _memo(root)[1]["code"]) == (1, "provider_timeout"), result.stderr
    usage = _usage(_attempts(root)[0])
    assert (usage["source"], usage["complete"]) == ("assistant.message.usage", False)
