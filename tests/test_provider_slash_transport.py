import json
import sys
import tomllib

import pytest

from orchestrator.providers import ProviderExecutor, ProviderParams, ProviderRegistry, ProviderTemplate
from orchestrator.providers.registry import ProviderSessionRefusal
from orchestrator.providers.types import InputMode, OpenInput, ProviderSessionMode, ProviderSessionRequest
from tests.agent_session_shims import closed_path


@pytest.fixture
def executor(tmp_path):
    return ProviderExecutor(tmp_path, ProviderRegistry())


def prepare(executor, provider, slash, prompt, **kwargs):
    return executor.prepare_invocation(
        provider, ProviderParams(), {}, prompt, slash_command=slash, **kwargs
    )


@pytest.mark.parametrize(("provider", "slash", "suggestion"), [
    ("codex", "/plugins", "/review"),
    ("codex", "/skill:triage.md", "/skill:<name>"),
    ("codex", "/skill:HOME", "/skill:<name>"),
    ("pi", "/skill:triage:later", "/skill:<name>"),
    ("claude", "/help later", "built-in"),
    ("omp", "/help", "built-in"),
    ("claude_plain", "/help", "built-in"),
    ("codex_plain", "/review", "built-in"),
    ("agy_plain", "/help", "built-in"),
    ("pi_plain", "/help", "built-in"),
    ("gemini", "/help", "built-in"),
    ("unknown", "/help", "built-in"),
])
def test_preflight_refuses_unsupported_command_and_provider(executor, provider, slash, suggestion):
    with pytest.raises(ProviderSessionRefusal) as refusal:
        executor.registry.slash_preflight(provider, slash)
    assert refusal.value.code == "provider_slash_unsupported"
    assert provider in str(refusal.value) and slash in str(refusal.value)
    assert suggestion in str(refusal.value)


@pytest.mark.parametrize("name", ["codex", "codex_mimic"])
def test_preflight_distrusts_a_registered_copy_of_the_builtin(executor, name):
    builtin = executor.registry.plain_call("codex")
    executor.registry.register(ProviderTemplate(name=name, command=builtin.command,
        defaults=builtin.defaults, input_mode=builtin.input_mode,
        command_metadata_mode=builtin.command_metadata_mode))
    invocation, error = prepare(executor, name, "/review", "/review")
    assert invocation is None
    assert error["type"] == "provider_slash_unsupported"


@pytest.mark.parametrize("kwargs", [
    {"reviewer": True},
    {"session_request": ProviderSessionRequest(mode=ProviderSessionMode.FRESH)},
    {"fork_session": ""},
    {"open_input": OpenInput(frame=lambda *_: b"")},
    {"provider_session_dir": "/some/session"},
    {"provider_session_identity": (1, 2)},
])
def test_prepare_refuses_slash_in_other_invocation_modes(executor, kwargs):
    invocation, error = prepare(executor, "codex", "/review", "/review", **kwargs)
    assert invocation is None
    assert error["type"] == "provider_slash_unsupported"


@pytest.mark.parametrize("prompt", [None, "/review ", "/review\tdata", "/reviews", "context\n/review"])
def test_prepare_refuses_noncanonical_prompt(executor, prompt):
    invocation, error = prepare(executor, "codex", "/review", prompt)
    assert invocation is None
    assert error["type"] == "provider_slash_unsupported"


@pytest.mark.parametrize(("provider", "input_mode"), [
    ("agy", InputMode.ARGV),
    ("agy_metered", InputMode.ARGV),
    ("claude", InputMode.ARGV),
    ("claude_metered", InputMode.ARGV),
    ("claude_sonnet_summary", InputMode.ARGV),
    ("claude_sonnet_summary_metered", InputMode.ARGV),
    ("claude_haiku_summary", InputMode.ARGV),
    ("claude_haiku_summary_metered", InputMode.ARGV),
    ("claude_unrestricted_workspace", InputMode.STDIN),
    ("claude_unrestricted_workspace_metered", InputMode.STDIN),
])
def test_print_metered_slash_preserves_its_literal_prompt_channel(executor, provider, input_mode):
    slash = "/plugin:skill"
    prompt = slash + "  --flag ${PROMPT}\nsecond line \x01{literal}"
    invocation, error = prepare(executor, provider, slash, prompt,
        provider_call_policy={"model": "my-model", "effort": "low"})
    assert error is None
    assert invocation.input_mode == input_mode
    if input_mode == InputMode.STDIN:
        assert prompt not in invocation.command
        assert invocation.prompt == prompt
    else:
        assert invocation.command.count(prompt) == 1
        assert invocation.prompt is None
    assert "--flag" not in invocation.command
    assert invocation.command[invocation.command.index("--output-format") + 1] == "stream-json"
    assert invocation.prepared_prompt == prompt


@pytest.mark.parametrize("argument", ["", " --commit=abc ${DO_NOT_EXPAND}\nlast line "])
def test_codex_review_preserves_policy_and_passes_only_custom_data_on_stdin(executor, argument):
    slash = "/review"
    prompt = slash + " " + argument if argument else slash
    model = 'model "quoted" \\\u00e9\U0001f34c\x7f'
    invocation, error = prepare(executor, "codex_unrestricted_workspace", slash, prompt,
        provider_call_policy={"model": model, "effort": "low"}, timeout_sec=17)
    assert error is None
    argv = invocation.command
    assert argv[:3] == ["codex", "exec", "review"]
    assert "--json" in argv and "--dangerously-bypass-approvals-and-sandbox" in argv
    assert "--skip-git-repo-check" in argv and "model_reasoning_effort=low" in argv
    assert argv[argv.index("--model") + 1] == model
    review_config = next(value for value in argv if value.startswith("review_model="))
    assert tomllib.loads(review_config) == {"review_model": model}
    assert argv[-1] == ("-" if argument else "--uncommitted")
    assert not any(value.startswith("--commit=") for value in argv)
    assert invocation.prompt == (argument or None)
    assert invocation.prepared_prompt == prompt
    assert invocation.timeout_sec == 17
    assert invocation.prepared_provider_policy.model == model


def test_codex_skill_uses_native_mention_and_preserves_argument(executor):
    slash = "/skill:repo:triage-now_2"
    argument = " x\n--base main "
    invocation, error = prepare(executor, "codex_metered", slash, slash + " " + argument)
    assert error is None
    assert invocation.command[:3] == ["codex", "exec", "--json"]
    assert "--base" not in invocation.command
    assert invocation.prompt == "$repo:triage-now_2  x\n--base main "


@pytest.mark.parametrize(("slash", "removed"), [
    ("/skill:repo-skill.v2", "--no-skills"),
    ("/repo:template.v2", "--no-prompt-templates"),
])
def test_pi_relaxes_only_matching_discovery_flag(executor, slash, removed):
    call_policy = {"model": "pi-model", "effort": "low"}
    ordinary, ordinary_error = executor.prepare_invocation(
        "pi", ProviderParams(), {}, "ordinary", provider_call_policy=call_policy)
    assert ordinary_error is None
    prompt = slash + " ${PROMPT}\n--tools"
    invocation, error = prepare(executor, "pi", slash, prompt, provider_call_policy=call_policy)
    assert error is None
    assert invocation.command == [word for word in ordinary.command if word != removed]
    assert invocation.prompt == prompt


def assistant(text, **fields):
    return {"type": "item.completed", "item": {"type": "agent_message", "text": text, **fields}}


def claude_assistant(text):
    return {"type": "assistant", "session_id": "s", "message": {"content": [{"type": "text", "text": text}]}}


CODEX_TOOL_EVENTS = [
    {"type": "item.started", "item": {"type": "command_execution", "id": "tool-1", "command": "git status"}},
    {"type": "item.completed", "item": {"type": "command_execution", "id": "tool-1", "exit_code": 0}},
]


@pytest.mark.parametrize(("provider", "rows", "expected", "exit_code"), [
    ("codex", [{"type": "thread.started", "thread_id": "s"}, {"type": "turn.started"}, assistant("preliminary"),
               {"type": "assistant.delta", "delta": "partial"},
               assistant("exact\nfinal ", phase="final_answer"), {"type": "turn.completed"}], "exact\nfinal ", 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant(""),
               {"type": "turn.completed"}], "", 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("never final")], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("preliminary"),
               {"type": "response.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("old"), {"type": "turn.completed"},
               {"type": "turn.started"}, {"type": "turn.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("old"), {"type": "turn.completed"},
               {"type": "turn.started"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("old"), {"type": "turn.completed"},
               {"type": "assistant.delta", "delta": "unfinished"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("old"), {"type": "turn.completed"},
               {"type": "item.started", "item": {"id": "t", "type": "command_execution"}}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("first"), {"type": "turn.completed"},
               {"type": "turn.started"}, assistant("second"), {"type": "turn.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("reply"), {"type": "turn.completed"},
               {"type": "response.completed"}], "reply", 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("still preliminary", phase="commentary"),
               {"type": "turn.completed"}], None, 0),
    pytest.param("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("early"),
                          *CODEX_TOOL_EVENTS, {"type": "turn.completed"}], None, 0,
                 id="codex-tool-invalidates-earlier-message"),
    pytest.param("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("early"),
                          {"type": "assistant.delta", "delta": "unfinished"}, {"type": "turn.completed"}], None, 0,
                 id="codex-assistant-delta-invalidates-earlier-message"),
    pytest.param("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("early"),
                          {"type": "item.started", "item": {"type": "agent_message", "id": "pending"}},
                          {"type": "turn.completed"}], None, 0, id="codex-open-message-invalidates-earlier-message"),
    pytest.param("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("early"),
                          *CODEX_TOOL_EVENTS, assistant("final"), {"type": "turn.completed"}], "final", 0,
                 id="codex-completed-message-after-tool-is-final"),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("earlier interim"),
               assistant("latest interim", phase="commentary"), {"type": "turn.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("never final"),
               {"type": "turn.completed"}], None, 7),
    ("codex", [{"type": "thread.started", "thread_id": "s"},
               {"type": "assistant.delta", "delta": "partial"}, {"type": "turn.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"},
               {"type": "item.completed", "item": {"type": "command_execution"},
                "role": "assistant", "delta": "partial"}, {"type": "turn.completed"}], None, 0),
    ("codex", [{"type": "thread.started", "thread_id": "s"}, assistant("preliminary"),
               {"type": "turn.completed"}, '{"type":"item.'], None, 0),
    ("claude", [claude_assistant("preliminary"),
                {"type": "result", "session_id": "s", "result": "exact\nfinal ", "is_error": False}],
     "exact\nfinal ", 0),
    ("claude", [claude_assistant("preliminary"), {"type": "result", "session_id": "s", "subtype": "success"}], None, 0),
    ("claude", [claude_assistant("preliminary"), {"type": "result", "session_id": "s", "subtype": "error_max_turns"}], None, 0),
    ("claude", [{"type": "result", "session_id": "s", "subtype": "error_max_turns", "result": "failed"}], None, 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "unconfirmed"}], None, 0),
    ("claude", [claude_assistant("\ud800"), {"type": "result", "session_id": "s", "result": "valid terminal"}], None, 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "local text", "is_error": False}],
     "local text", 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "local text", "is_error": False},
                claude_assistant("late")], None, 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "local text", "is_error": False},
                {"type": "system", "subtype": "hook_response", "session_id": "s"}], "local text", 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "\ud800", "is_error": False}], None, 0),
    ("claude", [{"type": "result", "session_id": "s", "result": "failed text", "is_error": True}], None, 0),
    ("claude", [{"type": "system", "subtype": "init", "session_id": "s", "slash_commands": ["local"]},
                {"type": "result", "session_id": "s", "result": "local text", "is_error": False}], "local text", 0),
    ("claude", [{"type": "system", "subtype": "init", "session_id": "s", "slash_commands": ["other"]},
                {"type": "result", "session_id": "s", "result": "ordinary model answer", "is_error": False}], None, 0),
    ("claude", [{"type": "system", "subtype": "init", "session_id": "s", "slash_commands": ["other"]}], None, 7),
    ("agy", [{"event": "step_update", "conversation_id": "s",
              "step_update": {"step_type": "agent_response", "text_delta": "exact\n"}},
             {"event": "step_update", "conversation_id": "s",
              "step_update": {"step_type": "agent_response", "text_delta": "final "}},
             {"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS"}}], None, 0),
    ("agy", [{"event": "step_update", "conversation_id": "s",
              "step_update": {"step_type": "agent_response", "text_delta": ""}},
             {"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS"}}], None, 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS"}}], None, 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "FAILURE"}}], None, 0),
    ("agy", [{"event": "step_update", "conversation_id": "s",
              "step_update": {"step_type": "agent_response", "text_delta": "progress"}},
             {"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": "final"}}], "final", 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": ""}}], "", 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": "final"}},
             {"event": "step_update", "conversation_id": "s",
              "step_update": {"step_type": "agent_response", "text_delta": "late"}}], None, 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": "final"}},
             {"event": "step_update", "conversation_id": "s", "step_update": {"step_type": "user_input"}}], None, 0),
    ("agy", [{"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": "final"}},
             {"event": "step_update", "conversation_id": "s", "step_update": {"step_type": "system_message"}}], "final", 0),
])
def test_slash_execution_exposes_only_successful_final_text(
    executor, tmp_path, monkeypatch, provider, rows, expected, exit_code,
):
    shim = tmp_path / provider
    stream = "".join(row if isinstance(row, str) else json.dumps(row) + "\n" for row in rows)
    slash = "/review" if provider == "codex" else "/local"
    argument = " --base=main\nliteral ${MODEL} "
    prompt = slash + " " + argument
    expected_input = (f"assert sys.stdin.buffer.read() == {argument.encode()!r}\n" if provider == "codex"
                      else f"assert sys.argv.count({prompt!r}) == 1\n")
    shim.write_text(f"#!{sys.executable}\nimport os, sys\n"
        "assert 'ORCHESTRATOR_OUTPUT_BUNDLE_PATH' not in os.environ\n"
        f"{expected_input}"
        f"sys.stdout.write({stream!r})\nsys.exit({exit_code})\n", encoding="utf-8")
    shim.chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(tmp_path))
    monkeypatch.setenv("ORCHESTRATOR_OUTPUT_BUNDLE_PATH", "ambient")
    invocation, error = prepare(executor, provider, slash, prompt,
        env={"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": "overlay"})
    assert error is None
    assert "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in invocation.env_unset
    result = executor.execute(invocation, stream_output="\\ud800" in stream,
        execution_env_overlay={"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": "late overlay"})
    assert result.raw_stdout == stream.encode()
    if expected is None:
        assert not result.is_promotable
        assert "last_assistant_text" not in (result.provider_session or {})
        if rows[0].get("slash_commands") == ["other"]:
            assert result.error["type"] == "provider_slash_unsupported"
            assert result.error["context"]["slash_command"] == "/local"
        elif exit_code == 0:
            assert result.error["type"] == "provider_session_transport_error"
    else:
        assert result.is_promotable
        assert result.provider_session["last_assistant_text"] == expected
