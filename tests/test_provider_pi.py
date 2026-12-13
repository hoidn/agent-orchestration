"""The built-in `pi` template: pi's print mode on its ChatGPT subscription login, with nothing discovered from the
working directory added to its system prompt. The launch test runs a stand-in `pi` from a closed PATH; no provider is
called."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from orchestrator.providers import (
    CallPolicyBinding,
    ProviderExecutor,
    ProviderParams,
    ProviderRegistry,
    ProviderTemplate,
)
from orchestrator.providers.types import InputMode
from tests.agent_session_shims import closed_path

PLAIN = ["pi", "-p", "--provider", "openai-codex", "--model", "gpt-x", "--no-session", "--system-prompt", "",
        "--append-system-prompt", "", "--no-context-files", "--no-skills", "--no-prompt-templates",
        "--no-extensions", "--no-approve"]

BASE = [*PLAIN[:2], "--mode", "json", *PLAIN[2:]]


def _prepare(policy, cwd=None, registry=None, context=None):
    executor = ProviderExecutor(cwd or Path.cwd(), registry if registry is not None else ProviderRegistry())
    return executor, executor.prepare_invocation("pi", ProviderParams(), context or {}, prompt_content="write the essay",
                                                 provider_call_policy=policy)


def test_command_names_the_subscription_login_and_the_calls_model():
    _, (invocation, error) = _prepare({"model": "gpt-x"})
    assert (error, invocation.command, invocation.input_mode) == (None, BASE, InputMode.STDIN)


def test_effort_is_the_thinking_level_only_when_the_call_names_one():
    _, (invocation, error) = _prepare({"model": "gpt-x", "effort": "high"})
    assert (error, invocation.command) == (None, [*BASE, "--thinking", "high"])


def test_unknown_thinking_level_is_refused_for_the_builtin_before_launch():
    _, (invocation, error) = _prepare(
        {"model": "gpt-x", "effort": "${inputs.effort}"}, context={"inputs": {"effort": "ultra"}})

    assert invocation is None
    assert error["type"] == "provider_policy_invalid"


def test_workflow_override_named_pi_keeps_its_own_effort_values():
    registry = ProviderRegistry()
    registry.register(ProviderTemplate(
        name="pi", command=["custom-pi", "--model", "${model}", "--thinking", "${effort}"],
        defaults={}, input_mode=InputMode.STDIN,
        call_policy_bindings={
            "model": CallPolicyBinding(target_param="model"),
            "effort": CallPolicyBinding(target_param="effort"),
        },
    ))

    _, (invocation, error) = _prepare({"model": "gpt-x", "effort": "ultra"}, registry=registry)

    assert (error, invocation.command) == (None, ["custom-pi", "--model", "gpt-x", "--thinking", "ultra"])


def test_a_call_without_a_model_is_refused_before_launch():
    _, (invocation, error) = _prepare(None)
    assert (invocation, error["context"]) == (None, {"missing_placeholders": ["model"]})


def test_metered_default_and_explicit_plain_keep_ephemeral_commands():
    registry = ProviderRegistry()
    assert registry.plain_call("pi") == registry.get("pi_metered")
    for name in ("pi", "pi_metered", "pi_plain"):
        assert "--no-session" in registry.plain_call(name).command
    assert registry.get("pi_plain").command_metadata_mode is None
    assert registry.get("pi_metered").command_metadata_mode == "pi_json_stdout"


@pytest.mark.parametrize("name", ["pi", "pi_metered", "pi_plain"])
def test_every_builtin_pi_variant_validates_effort(name):
    executor = ProviderExecutor(Path.cwd(), ProviderRegistry())
    invocation, error = executor.prepare_invocation(name, ProviderParams(), {}, prompt_content="hi",
                                                   provider_call_policy={"model": "test", "effort": "ultra"})
    assert invocation is None and error["type"] == "provider_policy_invalid"


PI_EVENTS = [
    {"type": "session", "version": 3, "id": "00000000-0000-4000-8000-000000000001", "cwd": "/synthetic"},
    {"type": "agent_start"}, {"type": "message_start", "message": {"role": "assistant"}},
    {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "the essay\n"}],
      "stopReason": "stop", "model": "test-model", "usage": {"input": 10, "output": 3, "cacheRead": 5, "cacheWrite": 2}}},
    {"type": "agent_end", "messages": []}, {"type": "agent_settled"},
]
EMIT_JSON = '\nif "--mode" in sys.argv:\n    for event in ' + repr(PI_EVENTS) + ":\n        print(json.dumps(event))\n"


STANDIN = r'''import json, os, sys
with open(os.environ["PI_STANDIN_LOG"], "w", encoding="utf-8") as log:
    json.dump({"argv": sys.argv[1:], "stdin": sys.stdin.read()}, log)
if "--mode" not in sys.argv:
    sys.stdout.write("the essay\n")
''' + EMIT_JSON


def test_the_prompt_reaches_pi_on_standard_input(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pi").write_text(f"#!{sys.executable}\n" + STANDIN, encoding="utf-8")
    (bin_dir / "pi").chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    monkeypatch.setenv("PI_STANDIN_LOG", str(tmp_path / "call.json"))

    executor, (invocation, error) = _prepare({"model": "gpt-x"}, cwd=tmp_path)
    assert error is None, error
    result = executor.execute(invocation, cwd=tmp_path)

    assert (result.exit_code, result.error, result.stdout) == (0, None, b"the essay\n")
    assert json.loads((tmp_path / "call.json").read_text()) == {"argv": BASE[1:], "stdin": "write the essay"}


TYPED_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (headline String) (word_count Int))
  (defworkflow run ((topic String)) -> Result
    (provider-result providers.review :prompt prompts.base
      :inputs (topic) :model "test-model" :effort "xhigh" :returns Result)))'''


def test_typed_workflow_commits_pi_result_and_completed_resume_does_not_relaunch(tmp_path):
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import read_memo

    source = tmp_path / "main.orc"
    source.write_text(TYPED_SOURCE, encoding="utf-8")
    providers = tmp_path / "providers.json"
    providers.write_text(json.dumps({"providers.review": "pi"}), encoding="utf-8")
    prompts = tmp_path / "prompts.json"
    prompts.write_text(json.dumps({"prompts.base": {"asset_file": "prompt.md"}}), encoding="utf-8")
    (tmp_path / "prompt.md").write_text("Use the supplied topic.", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = r'''import json, os, sys
from pathlib import Path
with Path("requests.jsonl").open("a", encoding="utf-8") as out:
    out.write(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read()}) + "\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(
    json.dumps({"headline": "A measured answer", "word_count": 137}), encoding="utf-8")
''' + EMIT_JSON
    (bin_dir / "pi").write_text(f"#!{sys.executable}\n" + shim, encoding="utf-8")
    (bin_dir / "pi").chmod(0o700)
    env = {**os.environ, "PATH": closed_path(bin_dir), "PYTHONPATH": str(Path(__file__).parents[1]),
           "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-B", "-m", "orchestrator", "run", str(source), "--source-root", str(tmp_path),
               "--provider-externs-file", str(providers), "--prompt-externs-file", str(prompts), "--input",
               "topic=typed topic", "--no-chat"]
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    (request,) = [json.loads(row) for row in (tmp_path / "requests.jsonl").read_text().splitlines()]
    expected_argv = BASE[1:].copy()
    expected_argv[expected_argv.index("gpt-x")] = "test-model"
    assert request["argv"] == [*expected_argv, "--thinking", "xhigh"]
    assert "typed topic" in request["stdin"]

    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    authority = load_run_authority(run_root)
    snapshot = read_memo(authority.memo_path, site_classes(authority.program))
    assert [commit.data["value"] for commit in snapshot.active_commits.values()] == [
        {"headline": "A measured answer", "word_count": 137}
    ]

    (attempt,) = run_root.glob("effects/*/attempt-1")
    usage = json.loads((attempt / "usage.json").read_text())
    assert usage["complete"] is True
    assert usage["rows"] == [{"model": "test-model", "tokens": {
        "input": 10, "output": 3, "cache_read": 5, "cache_write": 2}}]
    assert "the essay" in (attempt / "activity.txt").read_text()
    report = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "report", "--run-id", run_root.name, "--format", "json"],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False)
    assert report.returncode == 0, report.stderr
    assert json.loads(report.stdout)["run"]["usage"]["tokens"]["input"] == 10

    resumed = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "resume", run_root.name, "--no-chat"],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False)
    assert resumed.returncode == 0, resumed.stderr
    assert len((tmp_path / "requests.jsonl").read_text().splitlines()) == 1


@pytest.mark.parametrize("name", ["pi", "pi_metered", "pi_plain"])
def test_plain_opt_out_and_zero_exit_assistant_failure(tmp_path, monkeypatch, name):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    events = json.loads(json.dumps(PI_EVENTS))
    events[3]["message"]["stopReason"] = "error"
    shim = "import json, sys\nsys.stdin.read()\n"
    shim += 'if "--mode" not in sys.argv:\n    print("the essay")\n'
    shim += '\nif "--mode" in sys.argv:\n    for event in ' + repr(events) + ':\n        print(json.dumps(event))\n'
    (bin_dir / "pi").write_text(f"#!{sys.executable}\n" + shim)
    (bin_dir / "pi").chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    invocation, error = executor.prepare_invocation(name, ProviderParams(), {}, prompt_content="hi",
                                                   provider_call_policy={"model": "test"})
    assert error is None
    result = executor.execute(invocation, cwd=tmp_path)
    if name == "pi_plain":
        assert (result.exit_code, result.error, result.stdout) == (0, None, b"the essay\n")
    else:
        assert result.exit_code == 2
        assert result.error["type"] == "provider_session_transport_error"


@pytest.mark.parametrize("supplemental", [False, True])
def test_pi_cap_stops_at_spend_or_unattributed_usage(tmp_path, supplemental):
    from tests.test_workflow_evaluated_spend_cap import TWO_CALLS, _capped, _calls, _run

    source = TWO_CALLS.replace("claude-haiku-5-5", "gpt-5.6-terra")
    root = _capped(tmp_path, template="pi", source=source)
    events = json.loads(json.dumps(PI_EVENTS))
    events[3]["message"]["model"] = "gpt-5.6-terra"
    if supplemental:
        events.insert(-1, {"type": "compaction_end", "result": {"usage": {
            "input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}}})
    shim = '''import json, os, sys
from pathlib import Path
sys.stdin.read()
with open("argv.jsonl", "a") as log:
    log.write(json.dumps(sys.argv) + "\\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"ok": True}))
'''
    shim += "\nfor event in " + repr(events) + ":\n    print(json.dumps(event))\n"
    (root / "bin" / "pi").write_text(f"#!{sys.executable}\n" + shim)
    (root / "bin" / "pi").chmod(0o700)
    result = _run(root, "--no-chat", "--max-cost-usd", "1" if supplemental else "0.0000001")
    assert result.returncode == 1, result.stderr
    assert _calls(root) == 1
    assert ("spend_cap_unmetered" if supplemental else "spend_cap_reached") in result.stderr
