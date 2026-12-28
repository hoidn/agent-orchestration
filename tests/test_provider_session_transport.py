"""Contract tests for incremental provider-session transport parsing."""

from __future__ import annotations

import importlib
import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import orchestrator.providers as provider_api
from orchestrator.providers import (
    InputMode,
    ProviderExecutor,
    ProviderParams,
    ProviderRegistry,
    ProviderSessionMetadataMode,
    ProviderSessionMode,
    ProviderSessionRequest,
)
from orchestrator.providers.executor import ProviderExecutionResult
from orchestrator.providers.types import OpenInput, ProviderInvocation, ProviderTemplate
from tests.agent_session_shims import closed_path


def _session_transport_module() -> ModuleType:
    try:
        return importlib.import_module("orchestrator.providers.session_transport")
    except ModuleNotFoundError as exc:
        if exc.name != "orchestrator.providers.session_transport":
            raise
        pytest.fail("provider session transport codec is not implemented")


def _new_accumulator(**kwargs: Any) -> Any:
    module = _session_transport_module()
    return module.CodexExecJsonlAccumulator(**kwargs)


def _jsonl_event(**event: Any) -> bytes:
    return json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _verified_final_text(execution: ProviderExecutionResult) -> str:
    from orchestrator.providers.executor import verified_final_text

    return verified_final_text(execution)


@pytest.mark.parametrize("terminal", ("", ' "yes"\r\n', "雪", "true"))
def test_final_text_preserves_terminal_payload(terminal: str) -> None:
    execution = ProviderExecutionResult(exit_code=0, stdout=b"activity", stderr=b"", duration_ms=1,
                                        final_text=terminal)

    assert _verified_final_text(execution) == terminal


@pytest.mark.parametrize(
    "failure",
    (
        "missing", "failed-process", "transport-error", "failed-classification",
    ),
)
def test_final_text_requires_unique_success(failure: str) -> None:
    if failure == "missing":
        execution = ProviderExecutionResult(exit_code=0, stdout=b"", stderr=b"", duration_ms=1)
    elif failure == "failed-process":
        execution = ProviderExecutionResult(exit_code=1, stdout=b"", stderr=b"failed", duration_ms=1,
                                            final_text="stale")
    elif failure == "transport-error":
        execution = ProviderExecutionResult(exit_code=0, stdout=b"", stderr=b"", duration_ms=1,
                                            error={"type": "provider_session_transport_error", "message": "invalid"},
                                            final_text="stale")
    else:
        execution = ProviderExecutionResult(exit_code=0, stdout=b"", stderr=b"", duration_ms=1,
                                            classification="failed", final_text="stale")

    with pytest.raises(ValueError):
        _verified_final_text(execution)


def _execute_codex_transport(
    tmp_path: Path, raw: bytes, *, expected_session_id: str | None = None, require_final_text: bool = True,
):
    invocation = ProviderInvocation(
        command=[sys.executable, "-c", f"import sys; sys.stdout.buffer.write(bytes.fromhex({raw.hex()!r}))"],
        input_mode=InputMode.STDIN,
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=(ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id=expected_session_id)
                         if expected_session_id is not None
                         else ProviderSessionRequest(mode=ProviderSessionMode.FRESH)),
        require_final_text=require_final_text,
    )
    return ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation)


@pytest.mark.parametrize("terminal", ("", ' "yes"\r\n', "雪", "true"))
def test_codex_final_text_comes_from_successful_terminal_after_activity(tmp_path: Path, terminal: str) -> None:
    rows = (
        _jsonl_event(type="thread.started", thread_id="thread-final"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "progress",
                                                    "phase": "commentary", "text": "not final"}),
        _jsonl_event(type="item.started", item={"type": "reasoning", "id": "reason"}),
        _jsonl_event(type="item.completed", item={"type": "reasoning", "id": "reason", "text": "hidden"}),
        _jsonl_event(type="item.started", item={"type": "command_execution", "id": "tool", "command": "inspect"}),
        _jsonl_event(type="item.completed", item={"type": "command_execution", "id": "tool", "exit_code": 0,
                                                   "aggregated_output": "tool result"}),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "final",
                                                    "phase": "final_answer", "text": terminal}),
        _jsonl_event(type="turn.completed"),
    )
    raw = b"\n".join(rows) + b"\n"

    execution = _execute_codex_transport(tmp_path, raw)

    assert execution.is_promotable
    assert execution.stdout == "not final".encode() + terminal.encode()
    assert _verified_final_text(execution) == terminal


def test_codex_final_text_survives_split_unicode_chunks() -> None:
    accumulator = _new_accumulator()
    raw = b"\n".join((
        _jsonl_event(type="thread.started", thread_id="thread-snow"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "雪"}),
        _jsonl_event(type="turn.completed"),
    )) + b"\n"
    snow = raw.index("雪".encode())
    for chunk in (raw[:snow + 1], raw[snow + 1:snow + 2], raw[snow + 2:]):
        accumulator.feed(chunk)

    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert _session_transport_module().terminal_assistant_text(accumulator, metadata) == "雪"


@pytest.mark.parametrize(
    "rows, expected",
    (
        (({"type": "thread.started", "thread_id": "thread-final"}, {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "only"}},
          {"type": "turn.completed"}), "only"),
        (({"type": "thread.started", "thread_id": "thread-final"}, {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "first",
                                                   "phase": "final_answer", "text": "first"}},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "second",
                                                   "phase": "final_answer", "text": "second"}},
          {"type": "turn.completed"}), None),
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "no start"}},
          {"type": "turn.completed"}), None),
        (({"type": "thread.started", "thread_id": "thread-final"}, {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "reply"}},
          {"type": "turn.completed"}, {"type": "response.completed"}), None),
        (({"type": "thread.started", "thread_id": "thread-final"}, {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "reply"}},
          {"type": "turn.completed", "role": "assistant", "text": "another reply"}), None),
    ),
    ids=("unique", "ambiguous-final-messages", "missing-turn-start", "two-terminal-markers",
         "completion-with-assistant-payload"),
)
def test_codex_final_text_requires_one_final_candidate_in_one_started_turn(rows, expected) -> None:
    accumulator = _new_accumulator()
    accumulator.feed(b"\n".join(_jsonl_event(**row) for row in rows) + b"\n")
    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert _session_transport_module().terminal_assistant_text(accumulator, metadata) == expected


@pytest.mark.parametrize("extra, expected", [
    ({"turnId": "A"}, ""),
    ({"turn_id": "A", "turn": {"id": "A"}}, ""),
    ({"turn_id": "B"}, None),
    ({"turnId": "B"}, None),
    ({"turn": {"id": "B"}}, None),
    ({"turn_id": ""}, None),
    ({"turnId": None}, None),
    ({"turn_id": "A", "turnId": "B"}, None),
    ({"threadId": "thread-final"}, ""),
    ({"threadId": "foreign"}, None),
    ({"thread_id": "thread-final", "threadId": "foreign"}, None),
    ({"session_id": "foreign"}, None),
    ({"turn": {"id": "A", "thread_id": "foreign"}}, None),
    ({"status": "completed", "error": None, "success": True}, ""),
    ({"success": False}, None),
    ({"status": "failed"}, None),
    ({"error": {"message": "failure"}}, None),
])
def test_codex_final_text_requires_consistent_nested_evidence(extra, expected):
    accumulator = _new_accumulator()
    item = {"type": "agent_message", "id": "final", "text": "", "phase": "final_answer", **extra}
    rows = [
        {"type": "thread.started", "thread_id": "thread-final"},
        {"type": "turn.started", "turn": {"id": "A"}},
        {"type": "item.completed", "turnId": "A", "item": item},
        {"type": "turn.completed", "turn": {"id": "A", "status": "completed", "error": None}},
    ]
    accumulator.feed(b"\n".join(_jsonl_event(**row) for row in rows) + b"\n")
    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)
    assert error is None and metadata["turns_completed"] == 1
    assert accumulator.final_text == expected


def test_codex_duplicate_text_disqualifies_reply_without_changing_checked_activity():
    accumulator = _new_accumulator()
    accumulator.feed(
        b'{"type":"thread.started","thread_id":"thread-final"}\n'
        b'{"type":"turn.started"}\n'
        b'{"type":"item.completed","item":{"type":"agent_message","id":"final",'
        b'"phase":"final_answer","text":"first","text":"second"}}\n'
        b'{"type":"turn.completed"}\n'
    )
    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)
    assert error is None and metadata["normalized_stdout"] == "second"
    assert accumulator.final_text is None


def test_codex_final_text_stays_invalid_after_failed_turn_and_replayed_prefix() -> None:
    accumulator = _new_accumulator()
    rows = (
        _jsonl_event(type="thread.started", thread_id="thread-final"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="turn.failed", error={"message": "failed"}),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "replayed",
                                                   "phase": "final_answer", "text": "stale"}),
        _jsonl_event(type="turn.completed"),
    )

    accumulator.feed(b"\n".join(rows) + b"\n")
    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert metadata is None and error is not None
    assert accumulator.final_text is None


def test_codex_final_text_rejects_multiple_turn_attempts() -> None:
    accumulator = _new_accumulator()
    rows = (
        _jsonl_event(type="thread.started", thread_id="thread-final"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "first",
                                                   "phase": "final_answer", "text": "first"}),
        _jsonl_event(type="turn.completed"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "second",
                                                   "phase": "final_answer", "text": "second"}),
        _jsonl_event(type="turn.completed"),
    )
    accumulator.feed(b"\n".join(rows) + b"\n")
    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert _session_transport_module().terminal_assistant_text(accumulator, metadata) is None


@pytest.mark.parametrize(
    "rows, expected_session_id",
    (
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "turn.started"}, {"type": "turn.completed"}), None),
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final", "text": "one"}},
          {"type": "turn.completed"}, {"type": "turn.started"}, {"type": "turn.completed"}), None),
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final", "text": "partial"}}), None),
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "failed"}}), None),
        (({"type": "thread.started", "thread_id": "thread-final"},
          {"type": "turn.started"}, {"type": "item.completed", "item": {"type": "agent_message", "id": "bad",
                                                                                   "text": []}},
          {"type": "turn.completed"}), None),
        (({"type": "thread.started", "thread_id": "foreign"},
          {"type": "turn.started"},
          {"type": "item.completed", "item": {"type": "agent_message", "id": "final", "text": "wrong"}},
          {"type": "turn.completed"}), "expected"),
    ),
    ids=("missing", "conflicting", "truncated", "failed", "malformed", "foreign"),
)
def test_codex_final_text_requires_one_successful_completion(
    tmp_path: Path, rows: tuple[dict[str, Any], ...], expected_session_id: str | None,
) -> None:
    raw = b"\n".join(_jsonl_event(**row) for row in rows) + b"\n"
    execution = _execute_codex_transport(tmp_path, raw, expected_session_id=expected_session_id)

    assert not execution.is_promotable
    with pytest.raises(ValueError):
        _verified_final_text(execution)


def test_unrequested_codex_text_is_not_exposed(tmp_path: Path) -> None:
    raw = b"\n".join((
        _jsonl_event(type="thread.started", thread_id="thread-ordinary"),
        _jsonl_event(type="turn.started"),
        _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "final",
                                                   "phase": "final_answer", "text": "private"}),
        _jsonl_event(type="turn.completed"),
    )) + b"\n"

    execution = _execute_codex_transport(tmp_path, raw, require_final_text=False)

    assert execution.is_promotable
    assert execution.final_text is None


def test_pi_thought_only_settlement_is_not_text() -> None:
    module = _session_transport_module()
    acc = module.create_session_transport_accumulator("pi_json_stdout")
    assert acc is not None
    stream = b"\n".join((
        b'{"type":"session","version":3,"id":"00000000-0000-4000-8000-000000000001"}',
        b'{"type":"agent_start"}',
        b'{"type":"message_start","message":{"role":"assistant"}}',
        b'{"type":"message_end","message":{"role":"assistant","content":[{"type":"thinking","thinking":"hidden"}],"stopReason":"stop"}}',
        b'{"type":"agent_end"}',
        b'{"type":"agent_settled"}',
    )) + b"\n"
    acc.feed(stream)
    metadata, error = acc.finalize(expected_session_id=None, require_terminal=True)

    assert error is None and metadata is not None
    assert module.terminal_assistant_text(acc, metadata) is None


def test_final_text_capability_allows_codex_plain_fresh_and_continuation(tmp_path: Path) -> None:
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    prompt = 'Keep this quoted slash line as data:\n"/review"\n'

    plain, plain_error = executor.prepare_invocation(
        "codex", ProviderParams(), {}, prompt_content=prompt,
        on_progress=lambda _kind, _text: None, require_final_text=True,
    )
    fresh, fresh_error = executor.prepare_invocation(
        "codex", ProviderParams(), {}, prompt_content=prompt,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH), require_final_text=True,
    )
    continued, continuation_error = executor.prepare_invocation(
        "codex", ProviderParams(), {}, prompt_content=prompt,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id="thread-1"),
        require_final_text=True,
    )

    assert (plain_error, fresh_error, continuation_error) == (None, None, None)
    assert plain is not None and fresh is not None and continued is not None
    assert plain.prompt == fresh.prompt == continued.prompt == prompt
    assert plain.command[:3] == ["codex", "exec", "--json"]
    assert fresh.command[:3] == ["codex", "exec", "--json"]
    assert continued.command[:4] == ["codex", "exec", "resume", "thread-1"]
    assert plain.require_final_text and fresh.require_final_text and continued.require_final_text


def test_keyed_codex_fresh_request_is_prepared_without_launch(tmp_path: Path) -> None:
    request_key = "e20f67b5-90b6-483d-9c52-18290603d5a7"
    invocation, error = ProviderExecutor(tmp_path, ProviderRegistry()).prepare_invocation(
        "codex",
        ProviderParams(),
        {},
        prompt_content="review this change",
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH, request_key=request_key),
        provider_call_policy={"model": "keyed-test-model", "effort": "low"},
    )

    assert error is None
    assert invocation is not None
    assert invocation.command_variant == "fresh_command"
    assert invocation.require_final_text
    assert invocation.prepared_provider_policy is not None
    assert invocation.prepared_provider_policy.model == "keyed-test-model"
    assert invocation.prepared_provider_policy.effort == "low"
    assert request_key in invocation.command
    assert {
        "ORCHESTRATOR_OUTPUT_BUNDLE_PATH",
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
    } <= set(invocation.env_unset)


def test_keyed_codex_fresh_request_refuses_an_invalid_key_without_launch(tmp_path: Path) -> None:
    invocation, error = ProviderExecutor(tmp_path, ProviderRegistry()).prepare_invocation(
        "codex",
        ProviderParams(),
        {},
        prompt_content="review this change",
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH, request_key="invalid-key"),
        provider_call_policy={"model": "keyed-test-model", "effort": "low"},
    )

    assert invocation is None
    assert error is not None and error["type"] == "provider_keyed_turn_unsupported"
    assert error["context"] == {"provider": "codex", "mode": "fresh_command"}


@pytest.mark.parametrize(
    "provider, kwargs, expected_adapter, expected_mode, missing_fragment",
    (
        ("codex", {"fork_session": "session-1"}, "codex", "fork", "fork"),
        ("codex", {"open_input": OpenInput(frame=lambda text, _id: text.encode())},
         "codex", "open_input", "open_input"),
        ("claude", {}, "claude", "plain", "Codex exec JSONL"),
        ("codex", {"slash_command": "/review"}, "codex", "plain", "explicit provider slash dispatch"),
    ),
    ids=("fork-withheld", "open-input-withheld", "unproven-adapter", "command-dispatch-withheld"),
)
def test_final_text_capability_refuses_unproven_modes_before_launch(
    tmp_path: Path, provider: str, kwargs: dict[str, Any], expected_adapter: str,
    expected_mode: str, missing_fragment: str,
) -> None:
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    prompt = "/review" if "slash_command" in kwargs else "ordinary prompt"

    invocation, error = executor.prepare_invocation(
        provider, ProviderParams(), {}, prompt_content=prompt, require_final_text=True, **kwargs,
    )

    assert invocation is None
    assert error is not None and error["type"] == "provider_final_text_unsupported"
    assert error["context"]["adapter"] == expected_adapter
    assert error["context"]["mode"] == expected_mode
    assert missing_fragment in error["context"]["missing_capability"]


@pytest.mark.parametrize(
    "kwargs, expected_adapter, expected_mode, missing_fragment",
    (
        ({"session_request": ProviderSessionRequest(mode=ProviderSessionMode.FRESH), "slash_command": "/review"},
         "codex", "fresh_session", "ordinary prompt data"),
        ({"session_request": ProviderSessionRequest(mode=ProviderSessionMode.FRESH)},
         "workflow provider", "fresh_session", "verified built-in adapter identity"),
    ),
    ids=("fresh-slash-dispatch", "registered-fresh-without-session-support"),
)
def test_text_capability_preflight_precedes_other_fresh_session_refusals(
    tmp_path: Path, kwargs: dict[str, Any], expected_adapter: str, expected_mode: str, missing_fragment: str,
) -> None:
    registry = ProviderRegistry()
    if "slash_command" not in kwargs:
        registry.register(ProviderTemplate(name="registered", command=["python", "-c", "pass"]))
    executor = ProviderExecutor(tmp_path, registry)
    prompt = "/review" if "slash_command" in kwargs else "ordinary"

    invocation, error = executor.prepare_invocation(
        "codex" if "slash_command" in kwargs else "registered", ProviderParams(), {},
        prompt_content=prompt, require_final_text=True, **kwargs,
    )

    assert invocation is None
    assert error is not None and error["type"] == "provider_final_text_unsupported"
    assert error["context"]["mode"] == expected_mode
    assert error["context"]["adapter"] == expected_adapter
    assert missing_fragment in error["context"]["missing_capability"]


@pytest.mark.parametrize("mode", ("plain", "fresh", "continuation"))
def test_prepared_codex_final_text_routes_run_with_closed_path_standin(tmp_path: Path, monkeypatch, mode: str) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prompt = 'Return the value. Quoted slash data: "/review"\n'
    (bin_dir / "codex").write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        f"prompt = sys.stdin.read(); assert prompt == {prompt!r}\n"
        "args = sys.argv[1:]\n"
        "sid = args[2] if args[:2] == ['exec', 'resume'] else 'thread-1'\n"
        "rows = [{'type':'thread.started','thread_id':sid}, {'type':'turn.started'}, "
        "{'type':'item.completed','item':{'type':'agent_message','id':'final','phase':'final_answer','text':'exact final'}}, "
        "{'type':'turn.completed'}]\n"
        "[print(json.dumps(row), flush=True) for row in rows]\n",
        encoding="utf-8",
    )
    (bin_dir / "codex").chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    progress = []
    kwargs = {"on_progress": lambda kind, text: progress.append((kind, text))} if mode == "plain" else {}
    if mode == "fresh":
        kwargs["session_request"] = ProviderSessionRequest(mode=ProviderSessionMode.FRESH)
    elif mode == "continuation":
        kwargs["session_request"] = ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id="thread-1")
    invocation, error = ProviderExecutor(tmp_path, ProviderRegistry()).prepare_invocation(
        "codex", ProviderParams(), {}, prompt_content=prompt, require_final_text=True, **kwargs,
    )
    assert error is None and invocation is not None

    execution = ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation)

    assert execution.is_promotable
    assert _verified_final_text(execution) == "exact final"
    if mode == "plain":
        assert progress[-1] == ("progress", "exact final")


def test_registered_provider_cannot_spoof_builtin_terminal_capability() -> None:
    registry = ProviderRegistry()
    registry.register(ProviderTemplate(
        name="fake-codex", command=["codex", "exec"], input_mode=InputMode.STDIN,
        command_metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
    ))

    error = registry.final_text_capability_error("fake-codex", "plain")

    assert error is not None
    assert error["context"]["adapter"] == "workflow provider"
    assert error["context"]["missing_capability"] == "verified built-in adapter identity"


def test_codex_portable_context_decoder_retains_completed_commands_only() -> None:
    module = _session_transport_module()
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.started",
                item={"type": "command_execution", "id": "cmd-1", "command": "cat marker"},
            ),
            _jsonl_event(
                type="item.updated",
                item={"type": "command_execution", "id": "cmd-1", "aggregated_output": "partial"},
            ),
            _jsonl_event(
                type="item.completed",
                item={
                    "type": "command_execution",
                    "id": "cmd-1",
                    "command": "cat marker",
                    "aggregated_output": "marker-value",
                    "exit_code": 0,
                },
            ),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "id": "msg-1", "text": "marker found"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    context = module.decode_codex_portable_context_v1(
        raw_stdout,
        provider="codex",
        attempt="run/step/1",
        task="inspect marker",
    )

    assert context["events"][1] == {
        "variant": "COMMAND",
        "origin": {"variant": "CAPTURED", "provider": "codex", "attempt": "run/step/1"},
        "call_sequence": 3,
        "result_sequence": 5,
        "item_id": "cmd-1",
        "command": "cat marker",
        "output": "marker-value",
        "exit_code": 0,
    }
    assert context["events"][2]["text"] == "marker found"


def test_codex_portable_context_decoder_retains_file_change_metadata_in_source_order() -> None:
    module = _session_transport_module()
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.started",
                item={
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [{"path": "src/a.py", "kind": "update"}],
                },
            ),
            _jsonl_event(
                type="item.updated",
                item={
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [
                        {"path": "src/a.py", "kind": "update"},
                        {"path": "old.py", "kind": "delete"},
                    ],
                },
            ),
            _jsonl_event(
                type="item.completed",
                item={
                    "type": "file_change",
                    "id": "change-1",
                    "status": "completed",
                    "changes": [
                        {"path": "src/a.py", "kind": "update"},
                        {"path": "old.py", "kind": "delete"},
                    ],
                },
            ),
            _jsonl_event(
                type="item.completed",
                item={
                    "type": "file_change",
                    "id": "change-2",
                    "status": "failed",
                    "changes": [],
                },
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    context = module.decode_codex_portable_context_v1(
        raw_stdout,
        provider="codex",
        attempt="run/step/1",
        task="inspect marker",
    )

    assert context["events"][1] == {
        "variant": "FILE_CHANGE",
        "origin": {"variant": "CAPTURED", "provider": "codex", "attempt": "run/step/1"},
        "sequence": 5,
        "item_id": "change-1",
        "status": "completed",
        "changes": [
            {"path": "src/a.py", "kind": "update"},
            {"path": "old.py", "kind": "delete"},
        ],
    }
    assert context["events"][2] == {
        "variant": "FILE_CHANGE",
        "origin": {"variant": "CAPTURED", "provider": "codex", "attempt": "run/step/1"},
        "sequence": 6,
        "item_id": "change-2",
        "status": "failed",
        "changes": [],
    }
    assert context["coverage"][0]["retained_kinds"] == [
        "TASK",
        "ASSISTANT",
        "COMMAND",
        "FILE_CHANGE",
    ]
    assert context["coverage"][0]["conversions"] == [
        "codex-file-change-metadata-only"
    ]


@pytest.mark.parametrize(
    "items",
    [
        [
            (
                "item.updated",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [],
                },
            )
        ],
        [
            (
                "item.started",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [],
                },
            )
        ],
        [
            (
                "item.started",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "completed",
                    "changes": [],
                },
            )
        ],
        [
            (
                "item.completed",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [],
                },
            )
        ],
        [
            (
                "item.completed",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "completed",
                    "changes": [{"path": "src/a.py", "kind": "rename"}],
                },
            )
        ],
        [
            ("item.completed", {"type": "reasoning", "id": "shared"}),
            (
                "item.completed",
                {
                    "type": "file_change",
                    "id": "shared",
                    "status": "completed",
                    "changes": [],
                },
            ),
        ],
        [
            (
                "item.started",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "in_progress",
                    "changes": [],
                },
            ),
            (
                "item.updated",
                {
                    "type": "agent_message",
                    "id": "change-1",
                },
            ),
        ],
        [
            (
                "item.completed",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "completed",
                    "changes": [],
                },
            ),
            (
                "item.completed",
                {
                    "type": "file_change",
                    "id": "change-1",
                    "status": "completed",
                    "changes": [],
                },
            ),
        ],
    ],
)
def test_codex_portable_context_decoder_rejects_invalid_file_change_lifecycle(items) -> None:
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            *(_jsonl_event(type=event_type, item=item) for event_type, item in items),
            _jsonl_event(type="turn.completed"),
        )
    )

    with pytest.raises(ValueError):
        _session_transport_module().decode_codex_portable_context_v1(
            raw_stdout,
            provider="codex",
            attempt="run/step/1",
            task="inspect marker",
        )


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_codex_portable_context_preserves_unicode_separators_in_text(separator: str) -> None:
    text = f"before{separator}after"
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="unicode-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "id": "message", "text": text},
            ),
            _jsonl_event(type="turn.completed"),
        )
    ) + b"\n"

    context = _session_transport_module().decode_codex_portable_context_v1(
        raw_stdout, provider="codex", attempt="unicode", task=""
    )

    assert context["events"][1]["text"] == text
    assert context["events"][1]["sequence"] == 3


def test_codex_portable_context_decoder_rejects_unknown_items() -> None:
    module = _session_transport_module()
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(type="item.completed", item={"type": "image", "id": "image-1"}),
            _jsonl_event(type="turn.completed"),
        )
    )

    with pytest.raises(ValueError, match="unsupported"):
        module.decode_codex_portable_context_v1(
            raw_stdout,
            provider="codex",
            attempt="run/step/1",
            task="inspect marker",
        )


def test_codex_portable_context_decoder_rejects_unsettled_command() -> None:
    module = _session_transport_module()
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.started",
                item={"type": "command_execution", "id": "cmd-1", "command": "cat marker"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    with pytest.raises(ValueError, match="incomplete"):
        module.decode_codex_portable_context_v1(
            raw_stdout,
            provider="codex",
            attempt="run/step/1",
            task="inspect marker",
        )


@pytest.mark.parametrize(
    "items",
    [
        [
            ("item.started", {"type": "agent_message", "id": "message-1"}),
            ("item.started", {"type": "agent_message", "id": "message-1"}),
        ],
        [
            ("item.started", {"type": "agent_message", "id": "message-1"}),
        ],
        [
            ("item.started", {"type": "agent_message", "id": "shared"}),
            (
                "item.started",
                {"type": "command_execution", "id": "shared", "command": "pwd"},
            ),
        ],
        [
            (
                "item.started",
                {"type": "command_execution", "id": "command-1", "command": "pwd"},
            ),
            (
                "item.completed",
                {
                    "type": "command_execution",
                    "id": "command-1",
                    "command": "whoami",
                    "aggregated_output": "ollie",
                    "exit_code": 0,
                },
            ),
        ],
        [
            (
                "item.started",
                {"type": "command_execution", "id": "command-1", "command": "pwd"},
            ),
            (
                "item.completed",
                {
                    "type": "command_execution",
                    "id": "command-1",
                    "command": "pwd",
                    "aggregated_output": "/tmp",
                    "exit_code": 0,
                },
            ),
            (
                "item.completed",
                {
                    "type": "command_execution",
                    "id": "command-1",
                    "command": "pwd",
                    "aggregated_output": "/tmp",
                    "exit_code": 0,
                },
            ),
        ],
        [("item.updated", {"type": "reasoning", "id": "reason-1"})],
    ],
)
def test_codex_portable_context_decoder_rejects_invalid_item_lifecycles(items) -> None:
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            *(_jsonl_event(type=event_type, item=item) for event_type, item in items),
            _jsonl_event(type="turn.completed"),
        )
    )

    with pytest.raises(ValueError):
        _session_transport_module().decode_codex_portable_context_v1(
            raw_stdout,
            provider="codex",
            attempt="run/step/1",
            task="inspect marker",
        )


def test_codex_portable_context_decoder_allows_empty_task_and_preserves_text() -> None:
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "id": "message-1", "text": "\u03bb\nraw"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    context = _session_transport_module().decode_codex_portable_context_v1(
        raw_stdout,
        provider="codex",
        attempt="run/step/1",
        task="",
    )

    assert context["events"][0]["text"] == ""
    assert context["events"][1]["text"] == "\u03bb\nraw"


def test_codex_portable_context_decoder_omits_completed_reasoning_without_start() -> None:
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.completed",
                item={"type": "reasoning", "id": "reason-1", "text": "hidden"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    context = _session_transport_module().decode_codex_portable_context_v1(
        raw_stdout,
        provider="codex",
        attempt="run/step/1",
        task="inspect marker",
    )

    assert context["events"] == [
        {
            "variant": "TASK",
            "origin": {
                "variant": "CAPTURED",
                "provider": "codex",
                "attempt": "run/step/1",
            },
            "sequence": 0,
            "text": "inspect marker",
        }
    ]
    assert context["coverage"][0]["omitted_kinds"] == ["REASONING"]


def test_codex_portable_context_decoder_retains_interleaved_source_positions() -> None:
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-context"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.started",
                item={"type": "command_execution", "id": "command-1", "command": "pwd"},
            ),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "id": "message-1", "text": "working"},
            ),
            _jsonl_event(
                type="item.completed",
                item={
                    "type": "command_execution",
                    "id": "command-1",
                    "command": "pwd",
                    "aggregated_output": "/tmp",
                    "exit_code": 0,
                },
            ),
            _jsonl_event(type="turn.completed"),
        )
    )

    events = _session_transport_module().decode_codex_portable_context_v1(
        raw_stdout,
        provider="codex",
        attempt="run/step/1",
        task="inspect marker",
    )["events"]

    assert events[1]["sequence"] == 4
    assert events[2]["call_sequence"] == 3
    assert events[2]["result_sequence"] == 5


@pytest.mark.parametrize(
    "raw_stdout",
    [
        b"\n".join(
            (
                _jsonl_event(type="turn.started"),
                _jsonl_event(type="thread.started", thread_id="thread-context"),
            )
        ),
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="thread-context"),
                _jsonl_event(type="turn.started"),
                _jsonl_event(type="turn.completed"),
                _jsonl_event(type="item.completed", item={"type": "agent_message", "id": "late", "text": "late"}),
            )
        ),
    ],
)
def test_codex_portable_context_decoder_rejects_invalid_settlement_order(raw_stdout) -> None:
    with pytest.raises(ValueError):
        _session_transport_module().decode_codex_portable_context_v1(
            raw_stdout,
            provider="codex",
            attempt="run/step/1",
            task="inspect marker",
        )


def test_codex_jsonl_accumulator_handles_split_coalesced_chunks_and_one_eof_tail():
    accumulator = _new_accumulator()
    payload = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-\N{SNOWMAN}"),
            _jsonl_event(
                type="assistant.message",
                role="assistant",
                text="first ",
            ),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "text": "second"},
            ),
            _jsonl_event(type="turn.completed", thread_id="thread-\N{SNOWMAN}"),
        )
    )
    snowman_offset = payload.index("\N{SNOWMAN}".encode("utf-8"))
    chunks = (
        payload[: snowman_offset + 1],
        payload[snowman_offset + 1 : snowman_offset + 2],
        payload[snowman_offset + 2 : payload.index(b"\n") + 1],
        payload[payload.index(b"\n") + 1 : -7],
        payload[-7:],
    )

    for chunk in chunks:
        accumulator.feed(chunk)

    before_eof = accumulator.snapshot()
    assert before_eof.status == "unique"
    assert before_eof.session_ids == ("thread-\N{SNOWMAN}",)
    assert before_eof.terminal_seen is False

    first_result = accumulator.finalize(
        expected_session_id=None,
        require_terminal=True,
    )
    second_result = accumulator.finalize(
        expected_session_id=None,
        require_terminal=True,
    )

    assert first_result == second_result
    metadata, error = first_result
    assert error is None
    assert metadata == {
        "session_id": "thread-\N{SNOWMAN}",
        "normalized_stdout": "first second",
        "event_count": 4,
        "turns_completed": 1,
    }


def test_codex_jsonl_snapshot_exposes_real_thread_id_before_terminal():
    accumulator = _new_accumulator()

    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-real") + b"\n"
    )

    assert accumulator.snapshot() == _session_transport_module().SessionIdentitySnapshot(
        status="unique",
        session_ids=("thread-real",),
        terminal_seen=False,
        error=None,
    )

    accumulator.feed(
        _jsonl_event(
            type="item.completed",
            item={"type": "agent_message", "text": "working"},
        )
        + b"\n"
    )
    assert accumulator.snapshot().terminal_seen is False

    accumulator.feed(_jsonl_event(type="turn.completed") + b"\n")
    assert accumulator.snapshot().terminal_seen is True


def test_session_identity_snapshot_resume_boundary_defaults_false_and_is_immutable():
    snapshot = _session_transport_module().SessionIdentitySnapshot(
        status="missing",
        session_ids=(),
        terminal_seen=False,
    )

    assert snapshot.resume_boundary_seen is False
    with pytest.raises(FrozenInstanceError):
        snapshot.resume_boundary_seen = True


@pytest.mark.parametrize(
    (
        "status",
        "session_ids",
        "expected_session_id",
        "expected_eligible",
    ),
    (
        pytest.param("missing", (), None, True, id="missing-unconstrained"),
        pytest.param(
            "missing",
            (),
            "session-expected",
            True,
            id="missing-before-identity",
        ),
        pytest.param(
            "unique",
            ("session-observed",),
            None,
            True,
            id="unique-unconstrained",
        ),
        pytest.param(
            "unique",
            ("session-expected",),
            "session-expected",
            True,
            id="unique-match",
        ),
        pytest.param(
            "unique",
            ("session-other",),
            "session-expected",
            False,
            id="unique-mismatch",
        ),
        pytest.param(
            "ambiguous",
            ("session-expected", "session-other"),
            None,
            False,
            id="ambiguous-unconstrained",
        ),
        pytest.param(
            "ambiguous",
            ("session-expected", "session-other"),
            "session-expected",
            False,
            id="ambiguous-constrained",
        ),
        pytest.param(
            "invalid",
            (),
            None,
            False,
            id="invalid-unconstrained",
        ),
        pytest.param(
            "invalid",
            ("session-expected",),
            "session-expected",
            False,
            id="invalid-constrained",
        ),
    ),
)
def test_session_identity_snapshot_owns_assistant_text_eligibility(
    status: Any,
    session_ids: tuple[str, ...],
    expected_session_id: str | None,
    expected_eligible: bool,
) -> None:
    snapshot = _session_transport_module().SessionIdentitySnapshot(
        status=status,
        session_ids=session_ids,
        terminal_seen=False,
    )

    assert (
        snapshot.assistant_text_is_eligible(
            expected_session_id=expected_session_id,
        )
        is expected_eligible
    )


def test_codex_jsonl_resume_boundary_requires_exact_top_level_turn_started():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-boundary") + b"\n"
    )

    assert accumulator.snapshot().resume_boundary_seen is False

    for lookalike in (
        {"type": "turn.started.suffix"},
        {"type": "item.started", "status": "turn.started"},
        {"type": "item.started", "item": {"type": "turn.started"}},
        {"type": "turn", "status": "started"},
    ):
        accumulator.feed(_jsonl_event(**lookalike) + b"\n")
        assert accumulator.snapshot().resume_boundary_seen is False

    accumulator.feed(_jsonl_event(type="turn.started") + b"\n")

    assert accumulator.snapshot().resume_boundary_seen is True


def test_codex_jsonl_turn_started_can_bind_identity_in_the_same_event():
    accumulator = _new_accumulator()

    accumulator.feed(
        _jsonl_event(
            type="turn.started",
            thread_id="thread-same-event",
        )
        + b"\n"
    )

    snapshot = accumulator.snapshot()
    assert snapshot.status == "unique"
    assert snapshot.session_ids == ("thread-same-event",)
    assert snapshot.terminal_seen is False
    assert snapshot.resume_boundary_seen is True


@pytest.mark.parametrize(
    "event_type,identity_fields,expected_status",
    (
        ("turn.started", {"thread_id": None}, "invalid"),
        (
            "turn.started",
            {"thread_id": "thread-one", "session_id": "thread-two"},
            "ambiguous",
        ),
        ("turn.failed", {"thread_id": None}, "invalid"),
        (
            "turn.failed",
            {"thread_id": "thread-one", "session_id": "thread-two"},
            "ambiguous",
        ),
    ),
)
def test_codex_jsonl_turn_started_and_turn_failed_validate_identity_first(
    event_type: str,
    identity_fields: dict[str, Any],
    expected_status: str,
):
    accumulator = _new_accumulator()

    accumulator.feed(
        _jsonl_event(type=event_type, **identity_fields) + b"\n"
    )

    snapshot = accumulator.snapshot()
    assert snapshot.status == expected_status
    assert snapshot.terminal_seen is False
    assert snapshot.resume_boundary_seen is False


def test_codex_jsonl_turn_started_is_not_retroactive_or_post_terminal():
    early = _new_accumulator()
    early.feed(_jsonl_event(type="turn.started") + b"\n")
    early.feed(
        _jsonl_event(type="thread.started", thread_id="thread-early") + b"\n"
    )

    assert early.snapshot().status == "unique"
    assert early.snapshot().resume_boundary_seen is False

    terminal = _new_accumulator()
    terminal.feed(
        _jsonl_event(type="thread.started", thread_id="thread-terminal") + b"\n"
    )
    terminal.feed(_jsonl_event(type="turn.completed") + b"\n")
    terminal.feed(_jsonl_event(type="turn.started") + b"\n")

    assert terminal.snapshot().terminal_seen is True
    assert terminal.snapshot().resume_boundary_seen is False


def test_codex_jsonl_resume_boundary_handles_split_and_duplicate_turn_started():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-split") + b"\n"
    )
    marker = _jsonl_event(type="turn.started")
    split_at = len(marker) // 2

    accumulator.feed(marker[:split_at])
    assert accumulator.snapshot().resume_boundary_seen is False

    accumulator.feed(marker[split_at:] + b"\n" + marker + b"\n")

    assert accumulator.snapshot().resume_boundary_seen is True


def test_codex_jsonl_resume_boundary_handles_coalesced_turn_started_eof_tail():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-eof")
        + b"\n"
        + _jsonl_event(type="turn.started")
    )

    assert accumulator.snapshot().resume_boundary_seen is False

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert error is None
    assert metadata is not None
    assert accumulator.snapshot().resume_boundary_seen is True


@pytest.mark.parametrize(
    "later_event,expected_status,expected_terminal",
    (
        (
            {"type": "item.started", "thread_id": "thread-other"},
            "ambiguous",
            False,
        ),
        ({"type": "item.started", "thread_id": None}, "invalid", False),
        ({"type": "turn.completed"}, "unique", True),
    ),
)
def test_codex_jsonl_resume_boundary_observation_is_sticky(
    later_event: dict[str, Any],
    expected_status: str,
    expected_terminal: bool,
):
    accumulator = _new_accumulator()
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(
                    type="thread.started",
                    thread_id="thread-sticky",
                ),
                _jsonl_event(type="turn.started"),
            )
        )
        + b"\n"
    )
    assert accumulator.snapshot().resume_boundary_seen is True

    accumulator.feed(_jsonl_event(**later_event) + b"\n")

    snapshot = accumulator.snapshot()
    assert snapshot.status == expected_status
    assert snapshot.terminal_seen is expected_terminal
    assert snapshot.resume_boundary_seen is True


@pytest.mark.parametrize("marker_before_failure", (False, True))
def test_codex_jsonl_turn_failed_is_terminal_and_durably_invalid(
    marker_before_failure: bool,
):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-failed") + b"\n"
    )
    if marker_before_failure:
        accumulator.feed(_jsonl_event(type="turn.started") + b"\n")

    accumulator.feed(_jsonl_event(type="turn.failed") + b"\n")
    failed_snapshot = accumulator.snapshot()
    accumulator.feed(_jsonl_event(type="turn.started") + b"\n")
    accumulator.feed(_jsonl_event(type="turn.completed") + b"\n")
    assert accumulator.snapshot() == failed_snapshot

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert failed_snapshot.status == "invalid"
    assert failed_snapshot.terminal_seen is True
    assert failed_snapshot.resume_boundary_seen is marker_before_failure
    assert metadata is None
    assert error is not None
    assert error["type"] == "provider_session_transport_error"


@pytest.mark.parametrize(
    "lookalike",
    (
        {"type": "turn.failed.suffix"},
        {"type": "item.failed", "status": "turn.failed"},
        {"type": "item.failed", "item": {"type": "turn.failed"}},
        {"type": "turn", "status": "failed"},
    ),
)
def test_codex_jsonl_turn_failed_lookalikes_are_not_terminal(
    lookalike: dict[str, Any],
):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-lookalike")
        + b"\n"
    )
    accumulator.feed(_jsonl_event(**lookalike) + b"\n")

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    snapshot = accumulator.snapshot()
    assert snapshot.status == "unique"
    assert snapshot.terminal_seen is False
    assert snapshot.resume_boundary_seen is False
    assert error is None
    assert metadata is not None


def test_session_transport_resume_boundary_capability_is_structural():
    module = _session_transport_module()

    assert module.supports_resume_boundary_observation(
        ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
    )
    assert not module.supports_resume_boundary_observation("unsupported-mode")
    assert not module.supports_resume_boundary_observation(None)


def test_codex_jsonl_retains_legacy_session_id_and_response_terminal():
    accumulator = _new_accumulator()
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(type="session.started", session_id="sess-legacy"),
                _jsonl_event(type="response.completed", session_id="sess-legacy"),
            )
        )
        + b"\n"
    )

    metadata, error = accumulator.finalize(
        expected_session_id="sess-legacy",
        require_terminal=True,
    )

    assert error is None
    assert metadata is not None
    assert metadata["session_id"] == "sess-legacy"
    assert accumulator.snapshot().terminal_seen is True


def test_codex_jsonl_rejects_cross_key_identity_conflict():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(
            type="thread.started",
            thread_id="thread-one",
            session_id="thread-two",
        )
        + b"\n"
    )

    snapshot = accumulator.snapshot()
    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert snapshot.status == "ambiguous"
    assert snapshot.session_ids == ("thread-one", "thread-two")
    assert snapshot.error is not None
    assert metadata is None
    assert error is not None
    assert error["type"] == "provider_session_transport_error"


def test_codex_jsonl_rejects_identity_that_changes_after_unique_snapshot():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    assert accumulator.snapshot().status == "unique"

    accumulator.feed(
        _jsonl_event(type="turn.started", thread_id="thread-two") + b"\n"
    )
    accumulator.feed(
        _jsonl_event(type="turn.started", thread_id="thread-one") + b"\n"
    )

    snapshot = accumulator.snapshot()
    assert snapshot.status == "ambiguous"
    assert snapshot.session_ids == ("thread-one", "thread-two")
    assert snapshot.error is not None


def test_invalid_session_snapshot_error_rejects_outer_mutation():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id=None) + b"\n"
    )
    snapshot = accumulator.snapshot()
    assert snapshot.status == "invalid"
    assert snapshot.error is not None

    with pytest.raises(TypeError):
        snapshot.error["message"] = "mutated"

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )
    assert metadata is None
    assert isinstance(error, dict)
    json.dumps(error)


def test_invalid_session_snapshot_error_rejects_nested_context_mutation():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id=None) + b"\n"
    )
    snapshot = accumulator.snapshot()
    assert snapshot.error is not None
    context = snapshot.error["context"]

    with pytest.raises(TypeError):
        context["line"] = 999


def test_ambiguous_session_snapshot_error_rejects_outer_mutation():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(
        _jsonl_event(type="turn.started", thread_id="thread-two") + b"\n"
    )
    snapshot = accumulator.snapshot()
    assert snapshot.status == "ambiguous"
    assert snapshot.error is not None

    with pytest.raises(TypeError):
        snapshot.error["message"] = "mutated"

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )
    assert metadata is None
    assert isinstance(error, dict)
    json.dumps(error)


def test_ambiguous_session_snapshot_error_rejects_nested_context_mutation():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(
        _jsonl_event(type="turn.started", thread_id="thread-two") + b"\n"
    )
    snapshot = accumulator.snapshot()
    assert snapshot.error is not None
    context = snapshot.error["context"]

    with pytest.raises(TypeError):
        context["session_ids"] = ("mutated",)


def test_ambiguous_session_snapshot_error_rejects_nested_sequence_mutation():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(
        _jsonl_event(type="turn.started", thread_id="thread-two") + b"\n"
    )
    snapshot = accumulator.snapshot()
    assert snapshot.error is not None
    session_ids = snapshot.error["context"]["session_ids"]

    with pytest.raises((AttributeError, TypeError)):
        session_ids.append("mutated")


@pytest.mark.parametrize("key", ("thread_id", "session_id"))
@pytest.mark.parametrize("value", ("", None, 7))
def test_codex_jsonl_rejects_malformed_recognized_identity(key: str, value: Any):
    accumulator = _new_accumulator()
    accumulator.feed(_jsonl_event(type="thread.started", **{key: value}) + b"\n")

    snapshot = accumulator.snapshot()

    assert snapshot.status == "invalid"
    assert snapshot.error is not None
    assert snapshot.error["type"] == "provider_session_transport_error"


@pytest.mark.parametrize(
    "payload,finalize",
    (
        (b"\xff\n", False),
        (b'{"type":\n', False),
        (b"[]\n", False),
        (b'{"type":', True),
    ),
)
def test_codex_jsonl_rejects_malformed_transport(
    payload: bytes,
    finalize: bool,
):
    accumulator = _new_accumulator()
    accumulator.feed(payload)
    if finalize:
        accumulator.finalize(expected_session_id=None, require_terminal=False)

    snapshot = accumulator.snapshot()

    assert snapshot.status == "invalid"
    assert snapshot.error is not None
    assert snapshot.error["type"] == "provider_session_transport_error"


def test_codex_jsonl_invalid_stream_discards_unterminated_valid_tail():
    emitted: list[str] = []
    accumulator = _new_accumulator(assistant_text_callback=emitted.append)
    valid_tail = _jsonl_event(
        type="item.completed",
        session_id="late-session",
        item={"type": "agent_message", "text": "late text"},
    )
    accumulator.feed(b'{"type":\n' + valid_tail)
    before = accumulator.snapshot()

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )
    after = accumulator.snapshot()

    assert before.status == "invalid"
    assert before.session_ids == ()
    assert before.terminal_seen is False
    assert accumulator.event_count == 1
    assert after == before
    assert emitted == []
    assert metadata is None
    assert error is not None
    assert error["type"] == "provider_session_transport_error"


def test_codex_jsonl_nested_agent_item_contributes_text_without_terminal():
    emitted: list[str] = []
    accumulator = _new_accumulator(assistant_text_callback=emitted.append)
    accumulator.feed(
        _jsonl_event(
            type="item.completed",
            item={"type": "agent_message", "text": "nested text"},
        )
        + b"\n"
    )

    snapshot = accumulator.snapshot()
    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert snapshot.terminal_seen is False
    assert emitted == ["nested text"]
    assert metadata is None
    assert error is not None
    assert "did not expose" in error["message"]


def test_codex_tool_activity_uses_item_kind_and_explicit_completion_status_only():
    activity: list[str] = []
    accumulator = _new_accumulator(tool_activity_callback=activity.append)
    events = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="tool-thread"),
            _jsonl_event(type="turn.started"),
            _jsonl_event(
                type="item.started",
                item={"type": "command_execution", "id": "cmd-1", "command": "PRIVATE COMMAND"},
            ),
            _jsonl_event(
                type="item.updated",
                item={"type": "command_execution", "id": "cmd-1", "aggregated_output": "PRIVATE UPDATE"},
            ),
            _jsonl_event(
                type="item.completed",
                item={"type": "command_execution", "id": "cmd-1", "exit_code": 9, "aggregated_output": "PRIVATE RESULT"},
            ),
            _jsonl_event(
                type="item.started",
                item={"type": "mcp_tool_call", "id": "mcp-1", "name": "private_tool", "arguments": {"secret": "PRIVATE ARGUMENT"}},
            ),
            _jsonl_event(
                type="item.completed",
                item={"type": "mcp_tool_call", "id": "mcp-1"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )
    accumulator.feed(events[:111])
    accumulator.feed(events[111:])

    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert activity == [        # the call's summary, never its update or result body
        "→ command execution PRIVATE COMMAND",
        "✗ command execution failed",
        "→ MCP tool PRIVATE ARGUMENT",       # finished without a status: no line
    ]
    assert metadata["normalized_stdout"] == ""


def test_codex_activity_ignores_unknown_or_malformed_items_and_callback_errors():
    def broken_callback(_notice):
        raise RuntimeError("display failed")

    accumulator = _new_accumulator(tool_activity_callback=broken_callback)
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="tool-thread"),
                _jsonl_event(type="turn.started"),
                _jsonl_event(type="item.started", item={"type": "unknown_tool", "id": "u-1"}),
                _jsonl_event(type="item.started", item={"type": "command_execution"}),
                _jsonl_event(type="item.completed", item={"type": "command_execution", "id": "missing-start"}),
                _jsonl_event(type="item.started", item={"type": "command_execution", "id": "malformed-status"}),
                _jsonl_event(type="item.completed", item={"type": "command_execution", "id": "malformed-status", "status": []}),
                _jsonl_event(type=[], item={"type": "command_execution", "id": "bad-event-type"}),
                _jsonl_event(type="turn.completed"),
            )
        )
    )

    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert metadata["normalized_stdout"] == ""
    assert accumulator.snapshot().status == "unique"


def test_codex_callbacks_keep_transport_order_within_one_chunk():
    emissions: list[tuple[str, str]] = []
    accumulator = _new_accumulator(
        assistant_text_callback=lambda text: emissions.append(("text", text)),
        tool_activity_callback=lambda text: emissions.append(("activity", text)),
    )
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="ordered-thread"),
                _jsonl_event(type="turn.started"),
                _jsonl_event(type="item.completed", item={"type": "agent_message", "text": "before"}),
                _jsonl_event(type="item.started", item={"type": "command_execution", "id": "cmd-1"}),
                _jsonl_event(type="item.completed", item={"type": "agent_message", "text": "after"}),
                _jsonl_event(type="turn.completed"),
            )
        )
    )

    assert emissions == [
        ("text", "before"),
        ("activity", "→ command execution"),
        ("text", "after"),
    ]


def test_codex_explicit_failure_status_and_malformed_completion_correlation():
    activity: list[str] = []
    accumulator = _new_accumulator(tool_activity_callback=activity.append)
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="tool-thread"),
                _jsonl_event(type="turn.started"),
                _jsonl_event(type="item.started", item={"type": "command_execution", "id": "cmd-1"}),
                _jsonl_event(type="item.completed", item={"type": "mcp_tool_call", "id": "cmd-1"}),
                _jsonl_event(type="item.completed", item={"type": "command_execution", "id": "cmd-1", "exit_code": 0}),
                _jsonl_event(type="item.started", item={"type": "web_search", "id": "search-1"}),
                _jsonl_event(type="item.completed", item={"type": "web_search", "id": "search-1", "status": "failed"}),
                _jsonl_event(type="item.started", item={"type": "collab_tool_call", "id": "collab-1"}),
                _jsonl_event(type="item.completed", item={"type": "collab_tool_call", "id": "collab-1", "status": "failed"}),
                _jsonl_event(type="turn.completed"),
            )
        )
    )

    metadata, error = accumulator.finalize(expected_session_id=None, require_terminal=True)

    assert error is None
    assert metadata["normalized_stdout"] == ""
    assert activity == [
        "→ command execution",              # exit code 0: no line
        "→ web search",
        "✗ web search failed",
        "→ collaboration tool",
        "✗ collaboration tool failed",
    ]


def test_codex_jsonl_rejects_lone_surrogate_assistant_text():
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-surrogate")
        + b"\n"
    )
    accumulator.feed(
        b'{"type":"item.completed","item":'
        b'{"type":"agent_message","text":"\\ud800"}}\n'
    )
    accumulator.feed(_jsonl_event(type="turn.completed") + b"\n")

    snapshot = accumulator.snapshot()
    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=True,
    )

    assert snapshot.status == "invalid"
    assert metadata is None
    assert error is not None
    assert error["type"] == "provider_session_transport_error"
    assert "unicode" in error["message"].lower()


@pytest.mark.parametrize("terminal_type", ("turn.completed", "response.completed"))
def test_codex_jsonl_accepts_only_exact_supported_terminal_types(terminal_type: str):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(_jsonl_event(type=terminal_type) + b"\n")

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=True,
    )

    assert error is None
    assert metadata is not None
    assert accumulator.snapshot().terminal_seen is True


@pytest.mark.parametrize(
    "lookalike",
    (
        {"type": "item.completed"},
        {"type": "turn.part.completed"},
        {"type": "completed"},
        {"type": "done"},
        {"type": "response.done"},
        {"type": "turn.started", "status": "completed"},
    ),
)
def test_codex_jsonl_rejects_terminal_suffix_status_and_generic_lookalikes(
    lookalike: dict[str, Any],
):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(_jsonl_event(**lookalike) + b"\n")

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=True,
    )

    assert accumulator.snapshot().terminal_seen is False
    assert metadata is None
    assert error is not None
    assert error["type"] == "provider_session_transport_error"
    assert "terminal" in error["message"].lower()


@pytest.mark.parametrize("non_string_type", ([], {}), ids=("list", "object"))
def test_codex_jsonl_non_string_event_type_is_not_terminal_on_feed(
    non_string_type: Any,
):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )

    accumulator.feed(_jsonl_event(type=non_string_type) + b"\n")
    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert error is None
    assert metadata is not None
    assert accumulator.snapshot().terminal_seen is False


@pytest.mark.parametrize("non_string_type", ([], {}), ids=("list", "object"))
def test_codex_jsonl_non_string_event_type_is_not_terminal_at_eof(
    non_string_type: Any,
):
    accumulator = _new_accumulator()
    accumulator.feed(
        _jsonl_event(type="thread.started", thread_id="thread-one") + b"\n"
    )
    accumulator.feed(_jsonl_event(type=non_string_type))

    metadata, error = accumulator.finalize(
        expected_session_id=None,
        require_terminal=False,
    )

    assert error is None
    assert metadata is not None
    assert accumulator.snapshot().terminal_seen is False


def test_codex_jsonl_rejects_requested_session_identity_mismatch():
    accumulator = _new_accumulator()
    accumulator.feed(
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="thread-observed"),
                _jsonl_event(type="turn.completed"),
            )
        )
        + b"\n"
    )

    metadata, error = accumulator.finalize(
        expected_session_id="thread-requested",
        require_terminal=True,
    )

    assert metadata is None
    assert error is not None
    assert error["context"] == {
        "expected_session_id": "thread-requested",
        "observed_session_id": "thread-observed",
    }


def test_session_transport_factory_selects_codec_by_metadata_mode():
    module = _session_transport_module()

    accumulator = module.create_session_transport_accumulator(
        ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
    )

    assert isinstance(accumulator, module.CodexExecJsonlAccumulator)
    assert module.create_session_transport_accumulator("unsupported-mode") is None


def test_session_transport_codec_is_exported_from_provider_package():
    module = _session_transport_module()

    assert provider_api.SessionIdentitySnapshot is module.SessionIdentitySnapshot
    assert (
        provider_api.CodexExecJsonlAccumulator
        is module.CodexExecJsonlAccumulator
    )


def test_session_callback_feeds_accumulator_when_streaming_is_disabled(
    tmp_path: Path,
):
    accumulator = _new_accumulator()
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    invocation = ProviderInvocation(
        command=["unused"],
        input_mode=InputMode.STDIN,
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH),
    )
    callback = executor._build_session_stdout_callback(
        invocation=invocation,
        stream_output=False,
        session_runtime=None,
        accumulator=accumulator,
    )

    callback(
        _jsonl_event(type="thread.started", thread_id="thread-callback") + b"\n"
    )

    assert accumulator.snapshot().session_ids == ("thread-callback",)


def test_session_spool_failure_does_not_block_authoritative_accumulator(
    tmp_path: Path,
):
    raw_stdout = (
        b"\n".join(
            (
                _jsonl_event(type="thread.started", thread_id="thread-spool"),
                _jsonl_event(
                    type="item.completed",
                    item={"type": "agent_message", "text": "still valid"},
                ),
                _jsonl_event(type="turn.completed"),
            )
        )
        + b"\n"
    )
    broken_spool_path = tmp_path / "spool-is-a-directory"
    broken_spool_path.mkdir()
    invocation = ProviderInvocation(
        command=[
            "python",
            "-c",
            "import os; os.write(1, bytes.fromhex(%r))" % raw_stdout.hex(),
        ],
        input_mode=InputMode.STDIN,
        prompt="Test prompt",
        command_variant="fresh_command",
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH),
    )

    result = ProviderExecutor(tmp_path, ProviderRegistry()).execute(
        invocation,
        stream_output=False,
        session_runtime={"transport_spool_path": broken_spool_path},
    )

    assert result.exit_code == 0
    assert result.raw_stdout == raw_stdout
    assert result.stdout == b"still valid"
    assert result.provider_session == {
        "session_id": "thread-spool",
        "normalized_stdout": "still valid",
        "event_count": 3,
        "turns_completed": 1,
    }


@pytest.mark.parametrize("non_string_type", ([], {}), ids=("list", "object"))
def test_session_executor_preserves_raw_eof_for_non_string_event_type(
    tmp_path: Path,
    non_string_type: Any,
):
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-eof"),
            _jsonl_event(type=non_string_type),
        )
    )
    invocation = ProviderInvocation(
        command=[
            "python",
            "-c",
            "import os; os.write(1, bytes.fromhex(%r))" % raw_stdout.hex(),
        ],
        input_mode=InputMode.STDIN,
        prompt="Test prompt",
        command_variant="fresh_command",
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH),
    )

    result = ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation)

    assert result.exit_code == 2
    assert result.raw_stdout == raw_stdout
    assert result.provider_session is None
    assert result.error is not None
    assert result.error["type"] == "provider_session_transport_error"
    assert "terminal" in result.error["message"].lower()


def test_session_executor_rejects_lone_surrogate_and_preserves_raw_stdout(
    tmp_path: Path,
):
    raw_stdout = b"\n".join(
        (
            _jsonl_event(
                type="thread.started",
                thread_id="thread-surrogate",
            ),
            (
                b'{"type":"item.completed","item":'
                b'{"type":"agent_message","text":"\\ud800"}}'
            ),
            _jsonl_event(type="turn.completed"),
        )
    )
    invocation = ProviderInvocation(
        command=[
            "python",
            "-c",
            "import os; os.write(1, bytes.fromhex(%r))" % raw_stdout.hex(),
        ],
        input_mode=InputMode.STDIN,
        prompt="Test prompt",
        command_variant="fresh_command",
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH),
    )

    result = ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation)

    assert result.exit_code == 2
    assert result.raw_stdout == raw_stdout
    assert result.stdout == b""
    assert result.provider_session is None
    assert result.error is not None
    assert result.error["type"] == "provider_session_transport_error"
    assert "unicode" in result.error["message"].lower()


def test_session_executor_uses_real_codex_shape_and_preserves_raw_stdout(
    tmp_path: Path,
):
    raw_stdout = b"\n".join(
        (
            _jsonl_event(type="thread.started", thread_id="thread-real"),
            _jsonl_event(
                type="item.completed",
                item={"type": "agent_message", "text": "real output"},
            ),
            _jsonl_event(type="turn.completed"),
        )
    )
    invocation = ProviderInvocation(
        command=[
            "python",
            "-c",
            "import os; os.write(1, bytes.fromhex(%r))" % raw_stdout.hex(),
        ],
        input_mode=InputMode.STDIN,
        prompt="Test prompt",
        command_variant="fresh_command",
        metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH),
    )

    result = ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation)

    assert result.exit_code == 0
    assert result.raw_stdout == raw_stdout
    assert result.stdout == b"real output"
    assert result.provider_session == {
        "session_id": "thread-real",
        "normalized_stdout": "real output",
        "event_count": 3,
        "turns_completed": 1,
    }


# ---------------------------------------------------------------------------
# OMP JSON stdout contract: enum, expectation carrier, factory, resume scope
# ---------------------------------------------------------------------------


def test_omp_json_stdout_metadata_mode_value_is_pinned():
    assert (
        ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
        == "omp_json_stdout"
    )
    assert (
        ProviderSessionMetadataMode.OMP_JSON_STDOUT
        != ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT
    )


def test_session_transport_factory_requires_expectation_for_omp_mode():
    module = _session_transport_module()

    with pytest.raises(TypeError):
        module.create_session_transport_accumulator(
            ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
        )

    assert module.create_session_transport_accumulator(
        ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
        expectation=_omp_expectation(),
    ) is not None


def test_session_transport_factory_selects_omp_codec_with_expectation():
    module = _session_transport_module()
    expectation = _omp_expectation()

    accumulator = module.create_session_transport_accumulator(
        ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
        expectation=expectation,
    )

    omp_module = importlib.import_module(
        "orchestrator.providers.omp_transport"
    )
    assert isinstance(accumulator, omp_module.OmpJsonStdoutAccumulator)
    assert module.create_session_transport_accumulator(
        ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
    ) is not None
    assert module.create_session_transport_accumulator("unsupported") is None


def test_omp_mode_never_advertises_resume_boundary_observation():
    module = _session_transport_module()

    assert not module.supports_resume_boundary_observation(
        ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
    )
    assert module.supports_resume_boundary_observation(
        ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
    )


def test_omp_mode_cannot_declare_turn_boundary_resume_capability():
    from orchestrator.providers.types import (
        ProviderSessionSupport,
        validate_turn_boundary_resume_capability,
    )

    support = ProviderSessionSupport(
        metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
        fresh_command=["omp"],
        resume_command=["omp", "--resume", "${SESSION_ID}"],
        turn_boundary_resume=True,
    )

    errors = validate_turn_boundary_resume_capability(support)

    assert errors
    assert any(
        "resume-boundary observation" in error for error in errors
    )


def test_session_transport_accumulator_protocol_is_exported_and_structural():
    module = _session_transport_module()

    protocol = module.SessionTransportAccumulator
    assert hasattr(protocol, "feed")
    assert hasattr(protocol, "snapshot")
    assert hasattr(protocol, "finalize")
    assert hasattr(protocol, "event_count")
    assert hasattr(protocol, "normalized_stdout")

    accumulator = _new_accumulator()
    assert isinstance(accumulator, protocol)
    assert accumulator.normalized_stdout == ""

    omp_module = importlib.import_module(
        "orchestrator.providers.omp_transport"
    )
    omp_accumulator = omp_module.OmpJsonStdoutAccumulator(
        expectation=_omp_expectation()
    )
    assert isinstance(omp_accumulator, protocol)


EXPECTED_BINARY = {
    "platform": "linux",
    "arch": "x86_64",
    "version": "17.3.4",
    "sha256": "f" * 64,
}


def _omp_expectation(**overrides: Any) -> Any:
    from orchestrator.providers.types import OmpTransportExpectation

    base = {
        "lane": "ambient",
        "persistence": "none",
        "binary": EXPECTED_BINARY,
        "stdout_session_id": None,
        "visit_key": None,
        "child_argv": (),
        "conf_manifest_sha256": None,
        "confinement_policy_sha256": None,
        "observed_relpaths": (),
    }
    base.update(overrides)
    return OmpTransportExpectation(**base)


# The tool notice's one-line summary of the call (design V3): at most 80 characters, ending in `…` when cut,
# newlines and control characters escaped, the first string argument under a known key, never the result.
LONG_COMMAND = "set -e\n" + "echo " + "x" * 200 + "\a"
LONG_SUMMARY = ("set -e\\necho " + "x" * 200)[:79] + "…"
SUMMARY_STREAMS = {
    "claude_stream_json_stdout": [
        {"type": "system", "subtype": "init", "session_id": "s-1"},
        {"type": "assistant", "session_id": "s-1", "message": {"content": [
            {"type": "tool_use", "id": "t-1", "name": "Bash",
             "input": {"description": "a description", "command": LONG_COMMAND}}]}},
        {"type": "user", "session_id": "s-1", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t-1", "content": "RESULT BODY"}]}},
    ],
    "codex_exec_jsonl_stdout": [
        {"type": "thread.started", "thread_id": "s-1"},
        {"type": "item.started", "item": {"type": "command_execution", "id": "c-1", "command": LONG_COMMAND}},
        {"type": "item.completed", "item": {"type": "command_execution", "id": "c-1", "exit_code": 0,
                                            "aggregated_output": "RESULT BODY"}},
    ],
    "agy_stream_json_stdout": [
        {"event": "step_update", "conversation_id": "s-1", "step_update": {
            "step_index": 1, "state": "ACTIVE", "step_type": "tool", "tool_name": "run_command",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": LONG_COMMAND}}}},
        {"event": "step_update", "conversation_id": "s-1", "step_update": {
            "step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": "run_command",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": LONG_COMMAND},
                          "output": "RESULT BODY"}}},
    ],
}
SUMMARY_TOOLS = {"claude_stream_json_stdout": "Bash", "codex_exec_jsonl_stdout": "command execution",
                 "agy_stream_json_stdout": "run_command"}


@pytest.mark.parametrize("mode", sorted(SUMMARY_STREAMS))
def test_a_successful_tool_call_prints_one_line_with_a_summary_of_at_most_80_characters(mode: str) -> None:
    activity: list[str] = []
    accumulator = _session_transport_module().create_session_transport_accumulator(
        mode, tool_activity_callback=activity.append)
    accumulator.feed(b"".join(json.dumps(event).encode() + b"\n" for event in SUMMARY_STREAMS[mode]))
    tool = SUMMARY_TOOLS[mode]

    assert (activity, len(LONG_SUMMARY)) == ([f"→ {tool} {LONG_SUMMARY}"], 80)


def test_a_tool_summary_writes_the_home_directory_as_tilde(monkeypatch) -> None:
    monkeypatch.setenv("HOME", "/home/someone")
    summary = _session_transport_module().tool_call_summary(
        {"command": "git -C /home/someone/repo log && ls /home/someone/x.tex"})

    assert summary == "git -C ~/repo log && ls ~/x.tex"
