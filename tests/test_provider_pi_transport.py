"""Synthetic Pi 0.84.2 JSON stdout events; no provider process is invoked."""
import json

import pytest

from orchestrator.providers.session_transport import create_session_transport_accumulator, transport_error_fails_call
from orchestrator.providers.usage import merged_usage, usage_from_stdout

MODE = "pi_json_stdout"
SID = "00000000-0000-4000-8000-000000000001"
HEADER = {"type": "session", "version": 3, "id": SID, "cwd": "/synthetic"}
USAGE = {"input": 10, "output": 3, "cacheRead": 5, "cacheWrite": 2, "cost": {"total": 0.02}}


def assistant(text="hello", stop="stop", model="requested", **extra):
    return {"role": "assistant", "content": [{"type": "thinking", "thinking": "private"},
            {"type": "text", "text": text}], "model": model, "usage": dict(USAGE), "stopReason": stop, **extra}


def turn(message=None):
    message = assistant() if message is None else message
    return [{"type": "agent_start"}, {"type": "message_start", "message": {"role": "assistant"}},
            {"type": "message_update", "usage": USAGE, "assistantMessageEvent": {"type": "text_delta", "delta": "hello"}},
            {"type": "message_end", "message": message}, {"type": "agent_end", "messages": [message]}]


def raw(events):
    return ("\n".join(json.dumps(event) for event in events) + "\n").encode()


def decode(events, expected=SID):
    acc = create_session_transport_accumulator(MODE)
    assert acc is not None
    acc.feed(raw(events))
    return acc.finalize(expected_session_id=expected, require_terminal=True)


def test_fragmented_stream_one_text_no_private_content_and_settlement():
    text, notices = [], []
    acc = create_session_transport_accumulator(MODE, assistant_text_callback=text.append, tool_activity_callback=notices.append)
    assert acc is not None
    data = raw([HEADER, *turn(assistant("héllo")), {"type": "agent_settled"}])
    for byte in data:
        acc.feed(bytes([byte]))
    metadata, error = acc.finalize(expected_session_id=SID, require_terminal=True)
    assert error is None
    assert metadata["session_id"] == SID
    assert metadata["normalized_stdout"] == "héllo"
    assert metadata["turns_completed"] == 1
    assert text == ["héllo"]
    assert notices == []
    assert acc.snapshot().terminal_seen
    assert not acc.snapshot().resume_boundary_seen


@pytest.mark.parametrize("events", [
    [*turn(), {"type": "agent_settled"}],
    [HEADER, HEADER, *turn(), {"type": "agent_settled"}],
    [HEADER, {**HEADER, "id": "00000000-0000-4000-8000-000000000002"}, *turn(), {"type": "agent_settled"}],
    [{**HEADER, "version": 2}, *turn(), {"type": "agent_settled"}],
    [HEADER, *turn()],
    [HEADER, {"type": "agent_settled"}],
    [HEADER, *turn(), {"type": "agent_settled"}, {"type": "agent_start"}],
    [HEADER, {"type": "agent_start"}, {"type": "message_end", "message": assistant()}, {"type": "agent_settled"}],
])
def test_invalid_or_incomplete_lifecycle_fails(events):
    metadata, error = decode(events)
    assert metadata is None
    assert error["type"] == "provider_session_transport_error"


@pytest.mark.parametrize("reason", ["error", "aborted", "length", "toolUse", "pending", "deferred"])
def test_settled_unsuccessful_final_assistant_is_failure(reason):
    metadata, error = decode([HEADER, *turn(assistant(stop=reason, errorMessage="failure")), {"type": "agent_settled"}])
    assert metadata is None and error is not None
    assert transport_error_fails_call(MODE, None)


def test_retry_error_then_success_waits_until_settled_and_counts_spend_once():
    events = [HEADER, *turn(assistant(stop="error")), {"type": "auto_retry_start"}, *turn(),
              {"type": "auto_retry_end", "success": True}, {"type": "agent_settled"}]
    metadata, error = decode(events)
    assert error is None and metadata["turns_completed"] == 2
    usage = usage_from_stdout(MODE, raw(events), model="requested")
    assert usage["complete"] is True
    assert usage["rows"] == [{"model": "requested", "tokens": {"input": 20, "output": 6, "cache_read": 10, "cache_write": 4}}]
    assert usage["reported_cost_usd"] == 0.04


def test_tool_notices_never_include_arguments_results_or_thinking():
    notices = []
    acc = create_session_transport_accumulator(MODE, tool_activity_callback=notices.append)
    assert acc is not None
    acc.feed(raw([HEADER, *turn(assistant(stop="toolUse"))[:-1],
        {"type": "tool_execution_start", "toolCallId": "tool-1", "toolName": "bash", "args": {"command": "secret"}},
        {"type": "tool_execution_end", "toolCallId": "tool-1", "toolName": "bash", "isError": True, "result": "secret"},
        *turn()[1:], {"type": "agent_settled"}]))
    assert acc.finalize(expected_session_id=SID, require_terminal=True)[1] is None
    assert notices == ["→ bash", "✗ bash failed"]


def test_expected_identity_mismatch_and_duplicate_json_keys_fail():
    assert decode([HEADER, *turn(), {"type": "agent_settled"}], expected="other")[1] is not None
    for data in [b'{"type":"session","type":"session"}\n', b'{"type":"x","n":NaN}\n', b'\xff\n']:
        acc = create_session_transport_accumulator(MODE)
        assert acc is not None
        acc.feed(data)
        assert acc.finalize(expected_session_id=None, require_terminal=True)[1] is not None


def test_usage_actual_models_caches_resumed_launch_and_merge():
    events = [HEADER, *turn(assistant(responseModel="served")), *turn(assistant(model="other")), {"type": "agent_settled"}]
    usage = usage_from_stdout(MODE, raw(events), model="ignored", continued=True, baseline=raw(events))
    assert usage["complete"] is True
    assert usage["rows"] == [
        {"model": model, "tokens": {"input": 10, "output": 3, "cache_read": 5, "cache_write": 2}}
        for model in ("served", "other")]
    assert merged_usage([usage, usage], "sum")["reported_cost_usd"] == 0.08


@pytest.mark.parametrize("counter", [True, -1, 1.5, None, float("nan")])
def test_usage_bad_counter_is_unknown(counter):
    message = assistant(usage={**USAGE, "input": counter})
    usage = usage_from_stdout(MODE, raw([HEADER, *turn(message), {"type": "agent_settled"}]), model="ignored")
    assert usage["status"] == "unknown"


@pytest.mark.parametrize("supplement", [
    {"type": "compaction_end", "result": {"usage": USAGE}},
    {"type": "message_end", "message": {"role": "toolResult", "toolCallId": "supplemental", "usage": USAGE}},
])
def test_usage_supplemental_spend_is_unattributed_and_incomplete(supplement):
    prefix = [HEADER, *turn()]
    suffix = [{"type": "agent_settled"}]
    if supplement["type"] == "message_end":
        prefix += [{"type": "agent_start"}, {"type": "message_start", "message": {"role": "toolResult"}}]
        suffix = [{"type": "agent_end", "messages": []}, *suffix]
    usage = usage_from_stdout(MODE, raw([*prefix, supplement, *suffix]), model="ignored")
    assert usage["status"] == "reported" and usage["complete"] is False
    assert usage["rows"][-1]["model"] is None
    assert usage["rows"][-1]["tokens"]["input"] == 10


def test_interrupted_usage_retains_lower_bound():
    usage = usage_from_stdout(MODE, raw([HEADER, *turn()]) + b'{"type":', model="requested")
    assert usage["status"] == "reported" and usage["complete"] is False
    assert usage["rows"][0]["tokens"]["input"] == 10


@pytest.mark.parametrize("tail", [b'{"type":', b'{"type":"bad","type":"bad"}', b'{"type":"bad","n":NaN}'])
def test_settled_stream_with_corrupt_tail_cannot_claim_complete_usage(tail):
    usage = usage_from_stdout(MODE, raw([HEADER, *turn(), {"type": "agent_settled"}]) + tail, model="requested")
    assert usage["status"] == "reported" and usage["complete"] is False


def test_duplicate_terminal_message_does_not_charge_twice():
    message = assistant()
    events = [HEADER, *turn(message), {"type": "message_end", "message": message}, {"type": "agent_settled"}]
    usage = usage_from_stdout(MODE, raw(events), model="requested")
    assert usage["complete"] is False
    assert usage["rows"][0]["tokens"]["input"] == 10


def test_price_and_cap_require_complete_attributed_usage():
    from orchestrator.providers.pricing import cap_cost
    from orchestrator.workflow.evaluated.spend_cap import METERED_TRANSPORTS

    table = {"tokens_per_unit": 1, "models": {"requested": dict(input=1, output=2, cache_read=3, cache_write=4)}}
    usage = usage_from_stdout(MODE, raw([HEADER, *turn(), {"type": "agent_settled"}]), model="requested")
    assert MODE in METERED_TRANSPORTS
    assert cap_cost(usage, table) == 39
    assert cap_cost({**usage, "complete": False}, table) is None
    assert cap_cost(usage, {**table, "models": {}}) is None
    supplemental = {"type": "compaction_end", "result": {"usage": USAGE}}
    partial = usage_from_stdout(MODE, raw([HEADER, *turn(), supplemental, {"type": "agent_settled"}]), model="requested")
    assert cap_cost(partial, table) is None


def test_settlement_refuses_unresolved_assistant_tool_call():
    calling = assistant(stop="toolUse", content=[{"type": "toolCall", "id": "call-1", "name": "bash", "arguments": {}}])
    metadata, error = decode([HEADER, *turn(calling), *turn(), {"type": "agent_settled"}])
    assert metadata is None and error is not None


def test_completed_tool_loop_settles_with_one_visible_final_response():
    calling = assistant(stop="toolUse", content=[{"type": "toolCall", "id": "call-1", "name": "bash", "arguments": {}}])
    events = [HEADER, *turn(calling)[:-1],
              {"type": "tool_execution_start", "toolCallId": "call-1", "toolName": "bash", "args": {}},
              {"type": "tool_execution_end", "toolCallId": "call-1", "toolName": "bash", "isError": False},
              {"type": "message_start", "message": {"role": "toolResult"}},
              {"type": "message_end", "message": {"role": "toolResult", "toolCallId": "call-1"}},
              *turn()[1:], {"type": "agent_settled"}]
    metadata, error = decode(events)
    assert error is None and metadata["normalized_stdout"] == "hello"


def test_malformed_tool_result_identity_fails_closed():
    metadata, error = decode([HEADER, {"type": "agent_start"},
        {"type": "message_start", "message": {"role": "toolResult"}},
        {"type": "message_end", "message": {"role": "toolResult", "toolCallId": []}}])
    assert metadata is None and error["type"] == "provider_session_transport_error"


def test_missing_actual_model_is_unattributed_and_null_response_model_falls_back():
    for message, expected, complete in [(assistant(responseModel=None), "requested", True),
                                        (assistant(model=None), None, False)]:
        usage = usage_from_stdout(MODE, raw([HEADER, *turn(message), {"type": "agent_settled"}]), model="ignored")
        assert usage["rows"][0]["model"] == expected
        assert usage["complete"] is complete
