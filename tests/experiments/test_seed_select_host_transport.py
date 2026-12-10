from __future__ import annotations

import hashlib
import json

import pytest

from experiments.seed_select import host_transport


def _manifest(**overrides):
    value = {
        "format": host_transport.FORMAT,
        "evidence_class": "synthetic",
        "reservation_id": "reservation-17",
        "reservation_state": "reserved",
        "unit_id": "unit-03",
        "call_ordinal": 2,
        "provider": "codex",
        "thread_id": "thread-a",
        "turn_id": "turn-a",
        "requested_identity": {"model": "gpt-6-luna", "effort": "medium"},
    }
    value.update(overrides)
    return json.dumps(value, sort_keys=True).encode()


def _rpc(method, params):
    return {"jsonrpc": "2.0", "method": method, "params": params}


def _usage(thread_id="thread-a", turn_id="turn-a", *, total=80, last=12):
    def counts(value):
        return {
            "cachedInputTokens": value // 5,
            "inputTokens": value,
            "outputTokens": value // 2,
            "reasoningOutputTokens": value // 4,
            "totalTokens": value * 2,
        }

    return _rpc(
        "thread/tokenUsage/updated",
        {
            "threadId": thread_id,
            "turnId": turn_id,
            "tokenUsage": {"last": counts(last), "total": counts(total)},
        },
    )


def _turn(method, status, thread_id="thread-a", turn_id="turn-a"):
    return _rpc(
        method,
        {
            "threadId": thread_id,
            "turn": {"id": turn_id, "status": status, "items": []},
        },
    )


def _handshake(thread_id="thread-a"):
    return (
        {"jsonrpc": "2.0", "id": "thread-start", "method": "thread/start",
         "params": {"ephemeral": True, "model": "gpt-6-luna"}},
        {"jsonrpc": "2.0", "id": "thread-start",
         "result": {
             "model": "gpt-6-luna",
             "reasoningEffort": "medium",
             "thread": {"id": thread_id, "ephemeral": True},
         }},
    )


def _raw_jsonl(*events):
    return b"".join(
        json.dumps(event, sort_keys=True).encode() + b"\n"
        for event in events
    )


def _jsonl(*events):
    return _raw_jsonl(*_handshake(), _turn("turn/started", "inProgress"), *events)


def test_interleaved_account_meter_and_routing_events_keep_scopes_separate():
    events = _jsonl(
        _usage(total=50, last=8),
        _rpc("account/rateLimits/updated", {"rateLimits": {"primary": {"usedPercent": 31}}}),
        _rpc(
            "model/rerouted",
            {
                "threadId": "thread-a",
                "turnId": "turn-a",
                "fromModel": "gpt-6-luna",
                "toModel": "another-model",
                "reason": "highRiskCyberActivity",
            },
        ),
        _usage(total=140, last=15),
        _turn("turn/completed", "completed"),
    )

    receipt = host_transport.parse_receipt(_manifest(), events)

    assert receipt["usage"]["call_total"] is None
    assert receipt["usage"]["thread_total_snapshot"]["totalTokens"] == 280
    assert receipt["usage"]["last_request_snapshot"]["totalTokens"] == 30
    assert receipt["usage"]["completeness"].startswith("unknown;")
    assert receipt["usage"]["settleable_cost"] == "not_evaluated"
    assert receipt["usage"]["update_count"] == 2
    assert receipt["completion"] == {
        "event_observed": True,
        "status": "completed",
        "turn_started_observed": True,
    }
    assert receipt["account_meter_receipt_refs"][0]["scope"] == "account-wide"
    assert receipt["account_meter_receipt_refs"][0]["attributed_to_call"] is False
    assert len(receipt["routing_notice_refs"]) == 1
    assert receipt["effective_identity"] == {
        "status": "unknown",
        "model": None,
        "effort": None,
        "reason": "the reviewed public event subset does not establish answering model or effort",
    }
    assert receipt["authority"] == {"authorization": "not_evaluated", "settlement": "not_performed"}


def test_interleaved_other_thread_is_rejected_in_unit_scoped_stream():
    events = _jsonl(_usage(), _usage(thread_id="thread-b", turn_id="turn-b"))

    with pytest.raises(host_transport.ReceiptError, match="threadId does not match"):
        host_transport.parse_receipt(_manifest(), events)


def test_unit_events_before_fresh_thread_reply_are_rejected():
    events = b"".join(
        json.dumps(event, sort_keys=True).encode() + b"\n"
        for event in (_usage(), *_handshake())
    )

    with pytest.raises(host_transport.ReceiptError, match="precedes the thread/start reply"):
        host_transport.parse_receipt(_manifest(), events)


@pytest.mark.parametrize(
    ("thread_id", "turn_id", "message"),
    [
        ("thread-other", "turn-a", "threadId does not match"),
        ("thread-a", "turn-other", "turn identity does not match"),
    ],
)
def test_thread_and_turn_ids_must_match_manifest(thread_id, turn_id, message):
    with pytest.raises(host_transport.ReceiptError, match=message):
        host_transport.parse_receipt(_manifest(), _jsonl(_usage(thread_id, turn_id)))


def test_missing_per_turn_usage_is_rejected_instead_of_filled_with_zero():
    events = _jsonl(_turn("turn/completed", "completed"))

    with pytest.raises(host_transport.ReceiptError, match="missing per-turn usage"):
        host_transport.parse_receipt(_manifest(), events)


def test_meter_only_stream_is_not_misread_as_call_usage():
    events = _raw_jsonl(_rpc("account/rateLimits/updated", {"rateLimits": {}}))

    with pytest.raises(host_transport.ReceiptError, match="lacks the public thread/start request"):
        host_transport.parse_receipt(_manifest(), events)


def test_missing_completion_is_reported_as_unobserved_with_usage_preserved():
    receipt = host_transport.parse_receipt(_manifest(), _jsonl(_usage(total=40)))

    assert receipt["completion"]["event_observed"] is False
    assert receipt["completion"]["status"] == "completion_unobserved"
    assert receipt["usage"]["call_total"] is None
    assert receipt["usage"]["thread_total_snapshot"]["totalTokens"] == 80
    assert receipt["usage"]["status"] == "observed_cumulative_snapshot"


@pytest.mark.parametrize("terminal_status", ["interrupted", "failed"])
def test_interrupted_or_failed_turn_keeps_snapshot_without_claiming_final_usage(terminal_status):
    events = _jsonl(_usage(total=32), _turn("turn/completed", terminal_status))

    receipt = host_transport.parse_receipt(_manifest(), events)

    assert receipt["completion"]["status"] == terminal_status
    assert receipt["usage"]["call_total"] is None
    assert receipt["usage"]["thread_total_snapshot"]["totalTokens"] == 64
    assert receipt["usage"]["completeness"].startswith("unknown;")


def test_cumulative_counter_regression_makes_call_total_unknown():
    receipt = host_transport.parse_receipt(
        _manifest(),
        _jsonl(_usage(total=100, last=40), _usage(total=1, last=1), _turn("turn/completed", "completed")),
    )

    assert receipt["usage"]["status"] == "unknown_counter_regression"
    assert receipt["usage"]["call_total"] is None
    assert receipt["usage"]["thread_total_snapshot"]["totalTokens"] == 2
    assert receipt["usage"]["counter_regressions"]


def test_truncated_thread_start_exchange_is_rejected():
    events = _raw_jsonl(_handshake()[0])

    with pytest.raises(host_transport.ReceiptError, match="truncated capture: thread/start reply is missing"):
        host_transport.parse_receipt(_manifest(), events)


def test_truncated_jsonl_record_is_rejected():
    events = _raw_jsonl(*_handshake(), _turn("turn/started", "inProgress")) + b'{"method":'

    with pytest.raises(host_transport.ReceiptError, match="invalid JSON on event line"):
        host_transport.parse_receipt(_manifest(), events)


def test_manifest_rejects_unrecognized_or_secret_bearing_fields():
    manifest = json.loads(_manifest())
    manifest["access_token"] = "must-not-be-accepted"

    with pytest.raises(host_transport.ReceiptError, match="unsupported fields"):
        host_transport.parse_receipt(json.dumps(manifest).encode(), _jsonl(_usage()))


def test_receipt_digests_raw_manifest_and_exact_jsonl_bytes():
    manifest = _manifest()
    events = _jsonl(_usage())

    receipt = host_transport.parse_receipt(manifest, events)

    assert receipt["raw_evidence"]["manifest_sha256"] == hashlib.sha256(manifest).hexdigest()
    assert receipt["raw_evidence"]["event_jsonl_sha256"] == hashlib.sha256(events).hexdigest()


def test_reviewed_schema_digest_binds_pinned_subset():
    canonical = json.dumps(
        host_transport._REVIEWED_SCHEMA_BUNDLE_FILES, sort_keys=True, separators=(",", ":")
    ).encode()

    assert hashlib.sha256(canonical).hexdigest() == host_transport.REVIEWED_SCHEMA_BUNDLE_SHA256
    assert host_transport.REVIEWED_BINARY_VERSION == "codex-cli 0.171.0"
    assert host_transport.REVIEWED_BINARY_SHA256 == (
        "b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0"
    )
    assert set(host_transport.ADAPTER_CONSUMED_PUBLIC_SCHEMAS) <= set(
        host_transport._REVIEWED_SCHEMA_BUNDLE_FILES
    )
    assert "v2/RawResponseCompletedNotification.json" not in host_transport.ADAPTER_CONSUMED_PUBLIC_SCHEMAS


def test_cli_reads_supplied_files_and_prints_receipt(tmp_path, capsys):
    manifest_path = tmp_path / "manifest.json"
    events_path = tmp_path / "events.jsonl"
    manifest_path.write_bytes(_manifest())
    events_path.write_bytes(_jsonl(_usage(), _turn("turn/completed", "completed")))

    assert host_transport.main([str(manifest_path), str(events_path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["format"] == host_transport.RECEIPT_FORMAT
    assert output["provider"] == "codex"
