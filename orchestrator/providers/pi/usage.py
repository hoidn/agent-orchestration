"""Usage and completeness of a Pi JSON or RPC launch."""

from __future__ import annotations

import json
from typing import Any

from ..pricing import number
from ..usage import _Malformed, _events, _is_int, _reported, known_model
from .transport import PiJsonAccumulator, parse_pi_event


def _pi_tokens(usage: Any) -> dict:
    fields = {"input": "input", "output": "output", "cache_read": "cacheRead", "cache_write": "cacheWrite"}
    if not isinstance(usage, dict) or not all(_is_int(usage.get(key)) for key in fields.values()):
        raise _Malformed
    return {key: usage[native] for key, native in fields.items()}


def _pi_source(event: dict):
    if event.get("type") == "message_end":
        return event.get("message")
    if event.get("type") == "compaction_end":
        return event.get("result")
    return None


def _pi_entry(event: dict) -> tuple | None:
    entry = _pi_source(event)
    if not isinstance(entry, dict):
        return None
    assistant = event.get("type") == "message_end" and entry.get("role") == "assistant"
    if not assistant and "usage" not in entry:
        return None
    usage = entry.get("usage")
    tokens = _pi_tokens(usage)
    name = entry.get("responseModel") if entry.get("responseModel") is not None else entry.get("model")
    name = name if assistant and known_model(name) else None
    cost = usage.get("cost")
    total = cost.get("total") if isinstance(cost, dict) else None
    if total is not None and not number(total):
        raise _Malformed
    return name, tokens, total


def _pi(events: list[dict], model: str | None, continued: bool = False, baseline: bytes | None = None) -> dict | None:
    """Only terminal messages spend once; neither deltas nor agent_end's replay charge history."""
    totals, costs = {}, []
    complete = True
    codec = PiJsonAccumulator()
    for event in events:
        codec.feed((json.dumps(event) + "\n").encode())
        if codec.snapshot().status == "invalid":
            complete = False
            continue
        entry = _pi_entry(event)
        if entry is None:
            continue
        name, tokens, cost = entry
        complete = complete and name is not None
        into = totals.setdefault(name, dict.fromkeys(tokens, 0))
        for key, value in tokens.items():
            into[key] += value
        costs.append(cost)
    if not totals:
        return None
    reported_cost = sum(costs) if all(cost is not None for cost in costs) else None
    if reported_cost is not None and not number(reported_cost):
        raise _Malformed
    return _reported("message_end.usage", [{"model": name, "tokens": tokens} for name, tokens in totals.items()],
                     reported_cost, complete=complete)


def read_usage(metadata_mode, raw_stdout, model, continued, baseline):
    usage = _pi(_events(raw_stdout, parser=parse_pi_event), model, continued, baseline)
    if usage is not None:
        codec = PiJsonAccumulator()
        codec.feed(raw_stdout)
        _, error = codec.finalize(expected_session_id=None, require_terminal=True)
        usage["complete"] = usage["complete"] and error is None
    return usage
