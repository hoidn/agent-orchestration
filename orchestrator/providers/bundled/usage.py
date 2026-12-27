"""Usage decoders for the metered CLIs in the full install."""

from __future__ import annotations

from typing import Any, Iterable

from ..usage import (
    CLAUDE_FIELDS, CODEX_FIELDS, UNAVAILABLE, _AGY, _CLAUDE, _CODEX, _Malformed, _events, _is_int, _reported,
    _row, _upper_bound, charge_tokens, codex_charge_tokens,
)

_MODEL_USAGE_FIELDS = dict(zip(("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens"),
                               CLAUDE_FIELDS))

def claude_message_rows(entries: Iterable[dict]) -> list[dict]:
    """One row per assistant message (`model` plus CLAUDE_FIELDS); a missing field is "unavailable".

    Claude Code writes one line per content block, repeating the message id and usage, so rows are keyed by
    `message.id` and the last line of a message wins.
    """
    rows: dict[Any, dict] = {}
    for n, entry in enumerate(entries):
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
        key = message.get("id", n)
        rows[key if isinstance(key, (str, int)) else n] = {"model": message.get("model", UNAVAILABLE),
                                      **{k: usage[k] if _is_int(usage.get(k)) else UNAVAILABLE
                                         for k in CLAUDE_FIELDS}}
    return list(rows.values())


def _claude(events: list[dict], model: str | None, continued: bool = False, baseline: bytes | None = None) -> dict | None:
    results = [event for event in events if event.get("type") == "result" and "modelUsage" in event]
    usage = _claude_final(results[-1], continued, events) if results else None
    if usage is not None:
        return usage
    messages = claude_message_rows(events)
    if not messages:
        return _upper_bound(_claude_result(results[-1])) if continued and results else None
    totals: dict[str, dict] = {}
    for message in messages:
        row = _row(message["model"], charge_tokens("claude", message, message["model"]))
        into = totals.setdefault(row["model"], dict.fromkeys(row["tokens"], 0))
        for key, value in row["tokens"].items():
            into[key] += value
    return _reported("assistant.message.usage", [{"model": name, "tokens": tokens}
                                                 for name, tokens in totals.items()], None, complete=False)


def _claude_result(result: dict) -> dict:
    per_model = result["modelUsage"]
    if not isinstance(per_model, dict) or not all(isinstance(counts, dict) for counts in per_model.values()):
        raise _Malformed
    rows = []
    for name, counts in per_model.items():
        native = {field: counts.get(key) for key, field in _MODEL_USAGE_FIELDS.items()}
        rows.append(_row(name, charge_tokens("claude", native, name)))
    return _reported("result.modelUsage", rows, _cost(result))


def _claude_final(result: dict, continued: bool, events: list[dict]) -> dict | None:
    """The usage the last `result` line gives, or None when it gives none (the messages are then read)."""
    if continued:
        return _claude_own(result, events)
    if result["modelUsage"] or _cost(result) is not None:
        return _claude_result(result)
    return None


def _claude_own(result: dict, events: list[dict]) -> dict | None:
    """A launch with history: `result.usage` is its own (`modelUsage` and the cost are the session's), on the one
    model that answered: the one `modelUsage` names, or else the one every assistant message of the launch names.
    None (the messages are then read) without one such model or a dict `result.usage`. A launch that ran a subagent
    (an event with a `parent_tool_use_id`) records the session total as an upper bound instead: whether
    `result.usage` covers a subagent's requests is not measured."""
    if any(event.get("parent_tool_use_id") is not None for event in events):
        return _upper_bound(_claude_result(result))
    per_model, usage = result["modelUsage"], result.get("usage")
    if not isinstance(per_model, dict) or not isinstance(usage, dict):
        return None
    names = set(per_model) if len(per_model) == 1 else {row["model"] for row in claude_message_rows(events)}
    if len(names) != 1 or not names <= set(per_model):
        return None
    (name,) = names
    return _reported("result.usage", [_row(name, charge_tokens("claude", usage, name))], None)


def _cost(result: dict) -> float | None:
    cost = result.get("total_cost_usd")
    return cost if type(cost) in (int, float) else None


def _codex(events: list[dict], model: str | None, continued: bool = False, baseline: bytes | None = None) -> dict | None:
    usage = _codex_total(events)
    complete = usage is not None
    source = "turn.completed.usage" if complete else "orc.usage"
    if not complete:
        usage = _codex_total(events, event_type=source)
    if usage is None:
        return None
    total = _reported(source, [_row(model, codex_charge_tokens(usage))], None, complete=complete)
    if not continued:
        return total
    try:
        before = None if baseline is None else _codex_total(_events(baseline))
    except _Malformed:
        before = None
    if before is None:
        return _upper_bound(total)
    own = {key: usage[key] - before[key] for key in CODEX_FIELDS}
    if any(value < 0 for value in own.values()):
        return {"status": "unknown", "reason": "baseline_above_total"}
    return _reported(source + "-baseline", [_row(model, codex_charge_tokens(own))], None, complete=complete)


def _codex_total(events: list[dict], *, event_type: str = "turn.completed") -> dict | None:
    """The last `turn.completed` usage, the thread's total since its start (probe T-X2), or None without one."""
    completed = [event for event in events if event.get("type") == event_type and "usage" in event]
    if not completed:
        return None
    usage = completed[-1]["usage"]
    if not isinstance(usage, dict) or not all(_is_int(usage.get(key)) for key in CODEX_FIELDS):
        raise _Malformed
    return usage


def _agy(events: list[dict], model: str | None, continued: bool = False, baseline: bytes | None = None) -> dict | None:
    init = next((event.get("init") for event in events if event.get("event") == "init"), None)
    if isinstance(init, dict) and isinstance(init.get("model"), str):
        model = init["model"]
    per_step = _agy_step_usages(events)
    results = [event.get("result") for event in events if event.get("event") == "result"]
    result = results[-1] if results and isinstance(results[-1], dict) else None
    if not per_step:
        return _agy_refused(result, init_seen=any(event.get("event") == "init" for event in events))
    tokens = dict.fromkeys(("input", "output", "cache_read", "cache_write"), 0)
    for usage in per_step.values():
        for key, value in _agy_tokens(usage).items():
            tokens[key] += value
    return _reported("step_update.usage", [{"model": model, "tokens": tokens}], None,
                     complete=_agy_complete(result, tokens))


def _agy_refused(result: dict | None, *, init_seen: bool) -> dict | None:
    """No rows, complete, for the refused shape only: no `init`, an empty `conversation_id`, a status that is
    not `SUCCESS` and all-zero usage; else None. A malformed `result.usage` raises `_Malformed`."""
    if result is None or "usage" not in result:
        return None
    zero = not any(_agy_tokens(result["usage"]).values())
    if zero and not init_seen and result.get("conversation_id") == "" and result.get("status") != "SUCCESS":
        return _reported("result.usage", [], None)
    return None


def _agy_complete(result: dict | None, tokens: dict) -> bool:
    """Whether the step sums are the whole call: a `SUCCESS` result whose usage is well formed and, for a fresh
    conversation (`num_turns` 1), equal to the step sums; a resumed call's `result.usage` is cumulative."""
    if result is None or result.get("status") != "SUCCESS":
        return False
    try:
        total = _agy_tokens(result.get("usage"))
    except _Malformed:
        return False
    if type(result.get("num_turns")) is not int or result["num_turns"] != 1:
        return True
    return all(total[key] == tokens[key] for key in ("input", "output", "cache_read"))


def _agy_step_usages(events: list[dict]) -> dict[int, Any]:
    """The `usage` of each `step_update` that carries one, the last per `step_index`."""
    per_step: dict[int, Any] = {}
    for event in events:
        step = event.get("step_update") if event.get("event") == "step_update" else None
        if isinstance(step, dict) and "usage" in step:
            if type(step.get("step_index")) is not int:
                raise _Malformed
            per_step[step["step_index"]] = step["usage"]
    return per_step


def _agy_tokens(usage: Any) -> dict:
    """The four charged counts of one `agy` usage object; `_Malformed` unless its counters and total agree."""
    required = ("input_tokens", "output_tokens", "cache_read_tokens", "total_tokens")
    if not isinstance(usage, dict) or not all(_is_int(usage.get(key)) for key in required):
        raise _Malformed
    if any(key.endswith("_tokens") and not _is_int(value) for key, value in usage.items()):
        raise _Malformed
    if usage["total_tokens"] != usage["input_tokens"] + usage["output_tokens"]:
        raise _Malformed
    return {"input": usage["input_tokens"], "output": usage["output_tokens"],
            "cache_read": usage["cache_read_tokens"], "cache_write": 0}


_READERS = {_CLAUDE: _claude, _CODEX: _codex, _AGY: _agy}


def read_usage(metadata_mode, raw_stdout, model, continued, baseline):
    return _READERS[metadata_mode](_events(raw_stdout), model, continued, baseline)
