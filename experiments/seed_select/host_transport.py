"""Offline receipt parser for explicitly nonsecret Codex app-server evidence.

This module never starts a provider or establishes authorization/settlement. Its
input manifest must describe one already-reserved call and declare its evidence
synthetic or externally supplied and nonsecret. The supported event subset is
bound to the reviewed Codex 0.171.0 public schemas below.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


FORMAT = "seed-select-host-call/v1"
RECEIPT_FORMAT = "seed-select-host-receipt/v1"
REVIEWED_BINARY = (
    "/home/ollie/.local/codex-0.171.0/lib/node_modules/@openai/codex/"
    "node_modules/@openai/codex-linux-x64/vendor/"
    "x86_64-unknown-linux-musl/bin/codex"
)
REVIEWED_BINARY_SHA256 = "b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0"
REVIEWED_BINARY_VERSION = "codex-cli 0.171.0"
_REVIEWED_SCHEMA_BUNDLE_FILES = {
    "ClientRequest.json": "14716811d2cb3b46608654ac1d8b4e4ddde16411b364a533d61fc4014d19f2f9",
    "ServerNotification.json": "eb83d905dba4cf5f75d4c08f08c3aca08f9add08a9b090249cd04579087e4bc3",
    "v2/AccountRateLimitsUpdatedNotification.json": "fb62719b2edf989399a744e06e38b1828bf81bd10afaf6910d91c39b2e48d952",
    "v2/GetAccountParams.json": "30b545275f60975b55bd6fbaafd70f15505801d14168ee82d3931b6e93c78aab",
    "v2/GetAccountRateLimitsResponse.json": "9c0def7f8ab2396122af939dffbf01b34b8d66082fe4129dd20917bfd4313fdc",
    "v2/GetAccountResponse.json": "588bac1dacbcf8d0676f2c31d9d5750e8baaee5c3062ef820ae4e6ee68687418",
    "v2/ItemCompletedNotification.json": "014920e27bd4b0d96bb63b1341251fd90b8f1708d865b3894fe3dfd6f0a83385",
    "v2/ItemStartedNotification.json": "9b10a841b41b8026e594cf982e1562b5909016e0bde8ff6495d220f4e9841a6b",
    "v2/LoginAccountParams.json": "48fb9bea54d7e0890052653ac06737efb3200ba2261515b2c4014027f36bea3d",
    "v2/LoginAccountResponse.json": "72e6d77f49bc5809c3af50f183e2a0862dd8f7836816d4796ff69bb13eae0e89",
    "v2/ModelReroutedNotification.json": "37cd3c1b3a3560b85b01d4061a07d830fc9ed93b80e4663f975f9197cdb501ef",
    "v2/RawResponseCompletedNotification.json": "aba140e87952c900f96e0308a8849d3e313d985de1f1aa2b77f193884a76357c",
    "v2/ThreadStartParams.json": "e9c6d3cc18d049bfbc0249add3808fb8e5a27e1a0b5a423767aafbc3859a9428",
    "v2/ThreadStartResponse.json": "adafd968fc204c6a25395cba283b4acccb4f506c2ccf5c094864fbc0c38a63c7",
    "v2/ThreadTokenUsageUpdatedNotification.json": "aba4f6c7e4a19b2b842c08ee793b57000c07dafd57b922ad0d8e7c76609108c2",
    "v2/TurnCompletedNotification.json": "f454bca363503aa6b56ca6ad673737dd8d86bee49d0c536b14d93c7df9f88005",
    "v2/TurnStartParams.json": "7306e8a95152f1071b0fb8bcc22da20a798ae34c1c57b6d26dfafc2c2b47ee9e",
    "v2/TurnStartedNotification.json": "9f3fe27abe1068ceafaeee017c565ae2943be36e57ab638a572a303495616f6b",
}
REVIEWED_SCHEMA_BUNDLE_SHA256 = "4a1827dc41da822767aaaaf1f97e857c88e4690a91e7be98bb39f88fb6678c9c"
ADAPTER_CONSUMED_PUBLIC_SCHEMAS = (
    "ClientRequest.json",
    "ServerNotification.json",
    "v2/AccountRateLimitsUpdatedNotification.json",
    "v2/ModelReroutedNotification.json",
    "v2/ThreadStartParams.json",
    "v2/ThreadStartResponse.json",
    "v2/ThreadTokenUsageUpdatedNotification.json",
    "v2/TurnCompletedNotification.json",
    "v2/TurnStartedNotification.json",
)
SUPPORTED_UNIT_METHODS = {
    "thread/tokenUsage/updated",
    "turn/started",
    "turn/completed",
    "model/rerouted",
}
SUPPORTED_ACCOUNT_METHODS = {"account/rateLimits/updated"}
SUPPORTED_REQUEST_METHODS = {"thread/start"}
_TOKEN_FIELDS = {
    "cacheWriteInputTokens",
    "cachedInputTokens",
    "inputTokens",
    "outputTokens",
    "reasoningOutputTokens",
    "totalTokens",
}
_TURN_FIELDS = {
    "completedAt",
    "durationMs",
    "error",
    "id",
    "items",
    "itemsView",
    "rootTurnId",
    "startedAt",
    "status",
}
_TURN_STATUSES = {"completed", "interrupted", "failed", "inProgress"}


class ReceiptError(ValueError):
    """The supplied manifest or public event stream is outside the contract."""


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise ReceiptError(message)


def _nonempty_string(value: Any, label: str) -> str:
    _need(type(value) is str and bool(value.strip()), f"{label} must be a nonempty string")
    return value


def _validate_manifest(value: Any) -> dict[str, Any]:
    _need(type(value) is dict, "manifest must be a JSON object")
    allowed = {
        "format",
        "evidence_class",
        "reservation_id",
        "reservation_state",
        "unit_id",
        "call_ordinal",
        "provider",
        "thread_id",
        "turn_id",
        "requested_identity",
    }
    _need(not (set(value) - allowed), "manifest has unsupported fields")
    _need(set(value) == allowed, "manifest is missing required fields")
    _need(value["format"] == FORMAT, f"manifest format must be {FORMAT}")
    _need(type(value["evidence_class"]) is str
          and value["evidence_class"] in {"synthetic", "external_public_nonsecret"},
          "manifest must explicitly declare synthetic or external_public_nonsecret evidence")
    _nonempty_string(value["reservation_id"], "reservation_id")
    _need(value["reservation_state"] == "reserved",
          "manifest must declare an already-reserved call")
    _nonempty_string(value["unit_id"], "unit_id")
    _need(type(value["call_ordinal"]) is int and value["call_ordinal"] > 0,
          "call_ordinal must be a positive integer")
    _need(value["provider"] == "codex", "only the reviewed Codex app-server evidence subset is supported")
    _nonempty_string(value["thread_id"], "thread_id")
    _nonempty_string(value["turn_id"], "turn_id")
    requested = value["requested_identity"]
    _need(type(requested) is dict and set(requested) == {"model", "effort"},
          "requested_identity must contain only model and effort")
    for key in ("model", "effort"):
        _need(requested[key] is None or (type(requested[key]) is str and bool(requested[key].strip())),
              f"requested_identity.{key} must be a nonempty string or null")
    return value


def _read_events(raw: bytes) -> list[tuple[int, bytes, dict[str, Any]]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReceiptError("event JSONL must be UTF-8") from exc
    parsed = []
    for line_number, line in enumerate(text.splitlines(keepends=True), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReceiptError(f"invalid JSON on event line {line_number}") from exc
        _need(type(event) is dict, f"event line {line_number} must be a JSON object")
        parsed.append((line_number, line.encode("utf-8"), event))
    return parsed


def _validate_breakdown(value: Any, label: str) -> dict[str, int]:
    _need(type(value) is dict, f"{label} must be an object")
    required = _TOKEN_FIELDS - {"cacheWriteInputTokens"}
    _need(required <= set(value) and not (set(value) - _TOKEN_FIELDS),
          f"{label} does not match the reviewed token usage schema")
    checked = {}
    for key, count in value.items():
        _need(type(count) is int and 0 <= count <= (2**63 - 1),
              f"{label}.{key} must be a nonnegative int64")
        checked[key] = count
    return checked


def _check_ids(params: dict[str, Any], manifest: dict[str, Any], line_number: int) -> None:
    _need(params.get("threadId") == manifest["thread_id"],
          f"event line {line_number} threadId does not match the call manifest")
    observed_turn = params.get("turnId")
    if observed_turn is None and type(params.get("turn")) is dict:
        observed_turn = params["turn"].get("id")
    _need(observed_turn == manifest["turn_id"],
          f"event line {line_number} turn identity does not match the call manifest")


def _check_turn(turn: Any, method: str, line_number: int) -> str:
    _need(type(turn) is dict, f"event line {line_number} turn must be an object")
    _need({"id", "items", "status"} <= set(turn) and not (set(turn) - _TURN_FIELDS),
          f"event line {line_number} turn does not match the reviewed turn schema")
    _nonempty_string(turn["id"], f"event line {line_number} turn.id")
    _need(type(turn["items"]) is list, f"event line {line_number} turn.items must be an array")
    _need(type(turn["status"]) is str and turn["status"] in _TURN_STATUSES,
          f"event line {line_number} has unknown turn status")
    if "error" in turn:
        _need(turn["error"] is None or type(turn["error"]) is dict,
              f"event line {line_number} turn.error must be an object or null")
    return turn["status"]


def _request_id(value: Any, line_number: int) -> str | int:
    valid = (type(value) is int and value >= 0) or (type(value) is str and bool(value))
    _need(valid, f"event line {line_number} has an invalid JSON-RPC request id")
    return value


def _check_start_reply(method: str, result: Any, manifest: dict[str, Any], line: int) -> None:
    _need(type(result) is dict, f"event line {line} {method} reply result must be an object")
    _need(method == "thread/start", f"event line {line} has an unsupported reply method")
    thread = result.get("thread")
    _need(type(thread) is dict, f"event line {line} thread/start reply lacks public thread metadata")
    _need(thread.get("id") == manifest["thread_id"],
          f"event line {line} thread/start reply id does not match the call manifest")
    _need(thread.get("ephemeral") is True,
          f"event line {line} thread/start reply does not establish an ephemeral fresh thread")


def _counter_regressions(usage_updates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    regressions = []
    for previous, current in zip(usage_updates, usage_updates[1:]):
        for key in set(previous["total"]) & set(current["total"]):
            if current["total"][key] < previous["total"][key]:
                regressions.append({"line": current["line"], "counter": key})
    return regressions


def _event_state() -> dict[str, Any]:
    return {
        "requests": {},
        "responses": {},
        "pending": {},
        "usage_updates": [],
        "turn_start_statuses": [],
        "completion_statuses": [],
        "meter_refs": [],
        "routing_refs": [],
        "unit_event_count": 0,
    }


def _handle_request(event: dict[str, Any], state: dict[str, Any], line: int) -> None:
    _need(not (set(event) - {"jsonrpc", "id", "method", "params"}),
          f"event line {line} is not a supported public request")
    method = event["method"]
    _nonempty_string(method, f"event line {line} method")
    _need(method in SUPPORTED_REQUEST_METHODS,
          f"event line {line} request method {method!r} is outside the supported public subset")
    request_id = _request_id(event["id"], line)
    _need(method not in state["requests"], f"multiple {method} requests make the call ambiguous")
    _need(request_id not in state["pending"], f"event line {line} reuses an outstanding request id")
    params = event.get("params")
    _need(type(params) is dict, f"event line {line} {method} params must be an object")
    _need(params.get("ephemeral") is True,
          f"event line {line} thread/start request must ask for an ephemeral fresh thread")
    state["requests"][method] = request_id
    state["pending"][request_id] = method


def _handle_response(event: dict[str, Any], manifest: dict[str, Any], state: dict[str, Any], line: int) -> None:
    _need(not (set(event) - {"jsonrpc", "id", "result"}) and "result" in event,
          f"event line {line} is not a supported successful public reply")
    request_id = _request_id(event["id"], line)
    _need(request_id in state["pending"], f"event line {line} has an unmatched or duplicate reply")
    method = state["pending"].pop(request_id)
    _check_start_reply(method, event["result"], manifest, line)
    state["responses"][method] = event["result"]


def _handle_notification(
    event: dict[str, Any], raw_line: bytes, manifest: dict[str, Any], state: dict[str, Any], line: int
) -> None:
    _need(not (set(event) - {"jsonrpc", "method", "params", "emittedAtMs"}),
          f"event line {line} is not a supported public notification")
    if "emittedAtMs" in event:
        _need(type(event["emittedAtMs"]) is int and event["emittedAtMs"] >= 0,
              f"event line {line} emittedAtMs must be a nonnegative integer")
    method = event.get("method")
    _nonempty_string(method, f"event line {line} method")
    params = event.get("params")
    _need(type(params) is dict, f"event line {line} params must be an object")
    if method in SUPPORTED_ACCOUNT_METHODS:
        _need(set(params) == {"rateLimits"} and type(params["rateLimits"]) is dict,
              f"event line {line} account meter update does not match its public schema")
        state["meter_refs"].append({
            "ref": f"jsonl-line:{line}:{hashlib.sha256(raw_line).hexdigest()}",
            "scope": "account-wide",
            "attributed_to_call": False,
        })
        return

    _need(method in SUPPORTED_UNIT_METHODS,
          f"event line {line} method {method!r} is outside the supported public subset")
    _need(state["responses"].get("thread/start") is not None,
          f"event line {line} unit event precedes the thread/start reply")
    if method != "turn/started":
        _need(bool(state["turn_start_statuses"]),
              f"event line {line} unit event precedes the public turn/started notification")
    state["unit_event_count"] += 1
    if method == "thread/tokenUsage/updated":
        _need(set(params) == {"threadId", "turnId", "tokenUsage"},
              f"event line {line} usage update does not match its public schema")
        _check_ids(params, manifest, line)
        usage = params["tokenUsage"]
        _need(type(usage) is dict and {"last", "total"} <= set(usage)
              and not (set(usage) - {"last", "total", "modelContextWindow"}),
              f"event line {line} tokenUsage does not match its public schema")
        if "modelContextWindow" in usage:
            context_window = usage["modelContextWindow"]
            _need(context_window is None or type(context_window) is int,
                  f"event line {line} modelContextWindow must be an integer or null")
        state["usage_updates"].append({
            "line": line,
            "last": _validate_breakdown(usage["last"], f"event line {line} tokenUsage.last"),
            "total": _validate_breakdown(usage["total"], f"event line {line} tokenUsage.total"),
        })
    elif method in {"turn/started", "turn/completed"}:
        _need(set(params) == {"threadId", "turn"},
              f"event line {line} turn event does not match its public schema")
        _check_ids(params, manifest, line)
        status = _check_turn(params["turn"], method, line)
        key = "turn_start_statuses" if method == "turn/started" else "completion_statuses"
        state[key].append(status)
    else:  # A routing notice is retained by reference, without inferring answering identity.
        required = {"threadId", "turnId", "fromModel", "toModel", "reason"}
        _need(set(params) == required,
              f"event line {line} model routing notice does not match its public schema")
        _check_ids(params, manifest, line)
        _need(all(type(params[key]) is str and params[key] for key in ("fromModel", "toModel")),
              f"event line {line} model routing notice has invalid model names")
        _need(params["reason"] == "highRiskCyberActivity",
              f"event line {line} has an unreviewed routing reason")
        state["routing_refs"].append({
            "ref": f"jsonl-line:{line}:{hashlib.sha256(raw_line).hexdigest()}",
            "kind": "public_model_routing_notice",
        })


def _process_event(
    line: int, raw_line: bytes, event: dict[str, Any], manifest: dict[str, Any], state: dict[str, Any]
) -> None:
    if "jsonrpc" in event:
        _need(event["jsonrpc"] == "2.0", f"event line {line} has unsupported JSON-RPC version")
    if "method" in event and "id" in event:
        _handle_request(event, state, line)
    elif "id" in event:
        _handle_response(event, manifest, state, line)
    else:
        _need("method" in event, f"event line {line} is not a supported public message")
        _handle_notification(event, raw_line, manifest, state, line)


def _validate_call_join(state: dict[str, Any]) -> None:
    _need("thread/start" in state["requests"],
          "capture lacks the public thread/start request; freshness is unverified")
    _need("thread/start" in state["responses"],
          "truncated capture: thread/start reply is missing")
    _need(not state["pending"], "truncated capture: a supported JSON-RPC request has no reply")
    _need(len(state["turn_start_statuses"]) == 1,
          "capture must contain exactly one public turn/started notification for the fresh thread")
    _need(state["turn_start_statuses"][0] == "inProgress",
          "public turn/started notification does not show the expected active turn")
    _need(len(state["completion_statuses"]) <= 1,
          "multiple turn/completed events make the call terminal status ambiguous")


def parse_receipt(manifest_bytes: bytes, event_bytes: bytes) -> dict[str, Any]:
    """Validate one reserved call's nonsecret manifest and public stdio events."""
    try:
        manifest_raw = json.loads(manifest_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReceiptError("manifest must be UTF-8 JSON") from exc
    manifest = _validate_manifest(manifest_raw)
    events = _read_events(event_bytes)
    state = _event_state()
    for line, raw_line, event in events:
        _process_event(line, raw_line, event, manifest, state)
    _validate_call_join(state)

    usage_updates = state["usage_updates"]
    _need(bool(usage_updates),
          "missing per-turn usage; this evidence cannot support a metered call receipt")
    latest_usage = usage_updates[-1]
    completion_status = state["completion_statuses"][0] if state["completion_statuses"] else None
    if completion_status is None:
        call_status = "completion_unobserved"
    elif completion_status == "inProgress":
        call_status = "in_progress_at_capture_end"
    else:
        call_status = completion_status
    regressions = _counter_regressions(usage_updates)
    if regressions:
        usage_status = "unknown_counter_regression"
    else:
        usage_status = "observed_cumulative_snapshot"

    return {
        "format": RECEIPT_FORMAT,
        "evidence_class": manifest["evidence_class"],
        "reservation": {
            "id": manifest["reservation_id"],
            "state": "reserved",
            "claim_source": "input manifest; not independently verified",
        },
        "unit_id": manifest["unit_id"],
        "call_ordinal": manifest["call_ordinal"],
        "provider": manifest["provider"],
        "thread_id": manifest["thread_id"],
        "turn_id": manifest["turn_id"],
        "identity_validation": "matched_public_start_reply_and_event_ids",
        "requested_identity": manifest["requested_identity"],
        "effective_identity": {
            "status": "unknown",
            "model": None,
            "effort": None,
            "reason": "the reviewed public event subset does not establish answering model or effort",
        },
        "usage": {
            "status": usage_status,
            "basis": "tokenUsage.total on a public thread/start-confirmed fresh thread with one observed turn",
            "call_total": None,
            "thread_total_snapshot": latest_usage["total"],
            "last_request_snapshot": latest_usage["last"],
            "completeness": "unknown; the public completion event has no usage-finality marker",
            "settleable_cost": "not_evaluated",
            "latest_update_line": latest_usage["line"],
            "update_count": len(usage_updates),
            "counter_regressions": regressions,
        },
        "completion": {
            "event_observed": bool(state["completion_statuses"]),
            "status": call_status,
            "turn_started_observed": bool(state["turn_start_statuses"]),
        },
        "account_meter_receipt_refs": state["meter_refs"],
        "routing_notice_refs": state["routing_refs"],
        "raw_evidence": {
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "event_jsonl_sha256": hashlib.sha256(event_bytes).hexdigest(),
            "event_line_count": len(events),
            "unit_event_count": state["unit_event_count"],
        },
        "protocol_binding": {
            "binary_path": REVIEWED_BINARY,
            "binary_version": REVIEWED_BINARY_VERSION,
            "binary_sha256": REVIEWED_BINARY_SHA256,
            "reviewed_schema_bundle_sha256": REVIEWED_SCHEMA_BUNDLE_SHA256,
            "reviewed_schema_bundle_file_count": len(_REVIEWED_SCHEMA_BUNDLE_FILES),
            "adapter_consumed_public_schemas": ADAPTER_CONSUMED_PUBLIC_SCHEMAS,
            "fresh_thread": "validated public thread/start request and ephemeral reply",
            "turn_scope": "exactly one matching public turn/started notification",
            "public_thread_probe": {
                "thread_start_response_id": "unobserved",
                "provider_turns": 0,
                "reason": "thread/start failed at native sandbox setup before issuing a thread id",
            },
        },
        "authority": {"authorization": "not_evaluated", "settlement": "not_performed"},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="explicitly nonsecret call manifest JSON")
    parser.add_argument("events", type=Path,
                        help="unit-scoped public stdio messages: thread/start plus notification JSONL")
    args = parser.parse_args(argv)
    try:
        receipt = parse_receipt(args.manifest.read_bytes(), args.events.read_bytes())
    except (OSError, ReceiptError) as exc:
        print(f"host receipt rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
