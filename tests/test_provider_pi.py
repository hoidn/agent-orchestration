"""The built-in `pi` template: pi's print mode on its ChatGPT subscription login, with nothing discovered from the
working directory added to its system prompt. The launch test runs a stand-in `pi` from a closed PATH; no provider is
called."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from orchestrator.providers import ProviderExecutor, ProviderParams, ProviderRegistry
from orchestrator.providers.types import InputMode
from tests.agent_session_shims import closed_path

BASE = ["pi", "-p", "--provider", "openai-codex", "--model", "gpt-x", "--no-context-files", "--no-skills",
        "--no-prompt-templates", "--no-extensions", "--no-approve"]


def _prepare(policy, cwd=None):
    executor = ProviderExecutor(cwd or Path.cwd(), ProviderRegistry())
    return executor, executor.prepare_invocation("pi", ProviderParams(), {}, prompt_content="write the essay",
                                                 provider_call_policy=policy)


def test_command_names_the_subscription_login_and_the_calls_model():
    _, (invocation, error) = _prepare({"model": "gpt-x"})
    assert (error, invocation.command, invocation.input_mode) == (None, BASE, InputMode.STDIN)


def test_effort_is_the_thinking_level_only_when_the_call_names_one():
    _, (invocation, error) = _prepare({"model": "gpt-x", "effort": "high"})
    assert (error, invocation.command) == (None, [*BASE, "--thinking", "high"])


def test_a_call_without_a_model_is_refused_before_launch():
    _, (invocation, error) = _prepare(None)
    assert (invocation, error["context"]) == (None, {"missing_placeholders": ["model"]})


def test_no_metered_twin_or_session_commands():
    registry = ProviderRegistry()
    assert (registry.plain_call("pi"), registry.get("pi").session_support, registry.exists("pi_metered")) == (
        registry.get("pi"), None, False)


STANDIN = r'''import json, os, sys
with open(os.environ["PI_STANDIN_LOG"], "w", encoding="utf-8") as log:
    json.dump({"argv": sys.argv[1:], "stdin": sys.stdin.read()}, log)
sys.stdout.write("the essay\n")
'''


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
