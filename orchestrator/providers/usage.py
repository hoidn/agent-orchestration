"""Token usage read from one provider call's transport stdout.

`usage_from_stdout(metadata_mode, raw_stdout, *, model)` returns

    {"status": "reported", "source": str, "reported_cost_usd": float | None, "complete": bool, ["reason": str,]
     "rows": [{"model": str | None, "tokens": {"input", "output", "cache_read", "cache_write"}}]}

or `{"status": "unknown", "reason": "no_transport" | "no_usage_event" | "malformed" | "baseline_above_total"}`;
never zero for
usage it could not read, and never raises. Sources:

- Claude `--output-format stream-json`: the last `result` line's `modelUsage`, one row per model, and
  its `total_cost_usd` (an empty `modelUsage` with a cost keeps the cost, with no rows). Without a
  usable `result` line (a killed, timed-out or terminated turn), the `assistant` lines'
  `message.usage`, once per message id (Claude repeats a message's usage on each of its content-block
  lines; the last wins), with `complete: false`: those rows are a lower bound, since stream-json
  assistant lines carry the output count of the first streamed chunk, not of the finished message.
- Codex `exec --json`: the last `turn.completed` line's `usage`; the model is the call's policy model.
  Charged input is input minus cached and cache-write tokens.
- `agy --output-format stream-json`: one row for `init.model` (the call's policy model without an `init`
  line) summing the `step_update` lines that carry `usage`, the last such line per `step_index` (a step's
  usage is taken once, as Claude's repeated message usage is; a fresh call's result total cross-checks
  it); never `result.usage`, which is cumulative over the whole conversation. Each usage must have
  `total_tokens == input_tokens + output_tokens` (thinking inside output, `cache_read_tokens` outside
  input); cache-write is 0. `complete` needs a `SUCCESS` `result` line with well-formed usage which, when
  `num_turns` is 1, equals the step sums; otherwise the rows are a lower bound. Without step usage, only
  the refused shape (no `init`, an empty `conversation_id`, a status other than `SUCCESS`, all-zero
  usage: the CLI refused the call before any request) is reported, with no rows.

- Pi `--mode json`: each assistant `message_end.usage` once, grouped by `responseModel ?? model`.
  Input, output, cache reads and cache writes are disjoint. Deltas and `agent_end.messages` do not add usage.
  Unattributed tool/compaction usage is kept under a null model and makes usage incomplete. A complete figure
  requires a valid stream ending in `agent_settled`; resumed launches report only their own new messages.

A launch with history (`continued`: a fork, an append, an agent turn's resume) reports session totals where a
fresh one reports its own (specs/providers.md, "Launches with history"): Claude's `result.modelUsage` and
`total_cost_usd` are the session's, so the row is `result.usage` (the launch's own) on the one model
`modelUsage` names, with no cost (`source` `result.usage`), else the assistant-message lower bound; Codex's
`turn.completed.usage` is the thread's, so the row is it minus the `baseline` stdout's (`source`
`turn.completed.usage-baseline`). With no own figure (a Codex launch without a baseline, a Claude launch with
neither `result.usage` nor message usage, or one that ran a subagent) the session total is recorded as an upper
bound: `complete: false`, `reason: "includes_session_history"` (`pricing.UPPER_BOUND`), counted by the spend cap.
A Codex total below its baseline is `{"status": "unknown", "reason": "baseline_above_total"}` (unmetered).
agy reads the launch's own steps either way.

A cut final line (a killed writer) is ignored; any other undecodable line makes usage `malformed`.
`usage_from_stdout` reads nothing but its arguments; `spent` and `run_usage` read a run's `usage.json` files.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import stat
from typing import Any, Iterable

from .pricing import FIELDS, UPPER_BOUND, cap_cost, number, priced, valid_tokens
from .types import ProviderSessionMetadataMode

UNAVAILABLE = "unavailable"
CLAUDE_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
CODEX_FIELDS = ("input_tokens", "output_tokens", "cache_write_input_tokens", "cached_input_tokens")
_MODEL_USAGE_FIELDS = dict(zip(("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens"),
                               CLAUDE_FIELDS))
_CLAUDE = ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value
_CODEX = ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
_AGY = ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value
_PI = ProviderSessionMetadataMode.PI_JSON_STDOUT.value


class _Malformed(ValueError):
    pass


def _is_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def known_model(model: Any) -> bool:
    return isinstance(model, str) and bool(model.strip()) and model.lower() not in {
        UNAVAILABLE, "unknown", "default", "auto"}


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


def charge_tokens(provider: str, usage: dict, model: str) -> dict | str:
    """The four charged counts of one native usage row, or "unavailable" for an unknown model or bad counter."""
    fields = CLAUDE_FIELDS if provider == "claude" else CODEX_FIELDS
    required = (*fields, "total_tokens") if provider == "codex" else fields
    if not known_model(model) or not all(_is_int(usage.get(key)) for key in required):
        return UNAVAILABLE
    if any(key.endswith("_tokens") and not _is_int(value) for key, value in usage.items()):
        return UNAVAILABLE
    if provider == "claude":
        return dict(input=usage[fields[0]], output=usage[fields[1]],
                    cache_write=usage[fields[2]], cache_read=usage[fields[3]])
    return codex_charge_tokens(usage)


def codex_charge_tokens(usage: dict) -> dict | str:
    """Charged Codex counts; `total_tokens` decides whether cache-write is inside input.

    `turn.completed` reports no total; it is then taken as input plus output (cache-write inside input).
    """
    input_tokens, cache_read, cache_write = (usage["input_tokens"], usage["cached_input_tokens"],
                                              usage["cache_write_input_tokens"])
    total = usage.get("total_tokens", input_tokens + usage["output_tokens"])
    if total == input_tokens + usage["output_tokens"]:
        charged_input = input_tokens - cache_read - cache_write
    elif total == input_tokens + cache_write + usage["output_tokens"]:
        charged_input = input_tokens - cache_read
    else:
        return UNAVAILABLE
    if charged_input < 0:
        return UNAVAILABLE
    return dict(input=charged_input, output=usage["output_tokens"],
                cache_write=cache_write, cache_read=cache_read)


def _events(raw_stdout: bytes, *, parser=None) -> list[dict]:
    lines = raw_stdout.split(b"\n")
    events = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            event = parser(line) if parser is not None else json.loads(line.decode("utf-8"))
        except RecursionError:
            raise _Malformed from None
        except ValueError:
            if index == len(lines) - 1 and line.startswith(b"{"):     # unterminated JSON: the writer was cut off
                break
            raise _Malformed from None
        if not isinstance(event, dict):
            raise _Malformed
        events.append(event)
    return events


def _row(model, tokens) -> dict:
    if tokens == UNAVAILABLE:
        raise _Malformed
    return {"model": model, "tokens": {key: tokens[key] for key in ("input", "output", "cache_read", "cache_write")}}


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
    if usage is None:
        return None
    if not continued:
        return _reported("turn.completed.usage", [_row(model, codex_charge_tokens(usage))], None)
    try:
        before = None if baseline is None else _codex_total(_events(baseline))
    except _Malformed:
        before = None
    total = _reported("turn.completed.usage", [_row(model, codex_charge_tokens(usage))], None)
    if before is None:
        return _upper_bound(total)
    own = {key: usage[key] - before[key] for key in CODEX_FIELDS}
    if any(value < 0 for value in own.values()):
        return {"status": "unknown", "reason": "baseline_above_total"}
    return _reported("turn.completed.usage-baseline", [_row(model, codex_charge_tokens(own))], None)


def _codex_total(events: list[dict]) -> dict | None:
    """The last `turn.completed` usage, the thread's total since its start (probe T-X2), or None without one."""
    completed = [event for event in events if event.get("type") == "turn.completed" and "usage" in event]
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


def _upper_bound(usage: dict) -> dict:
    """`usage`, a session total that includes the session's history from before the launch, as an upper bound."""
    return {**usage, "complete": False, "reason": UPPER_BOUND}


def _reported(source: str, rows: list[dict], cost: float | None, *, complete: bool = True) -> dict:
    return {"status": "reported", "source": source, "reported_cost_usd": cost, "complete": complete, "rows": rows}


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
    from .session_transport_pi import PiJsonAccumulator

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


_READERS = {_CLAUDE: _claude, _CODEX: _codex, _AGY: _agy, _PI: _pi}


def usage_from_stdout(metadata_mode: str | None, raw_stdout: bytes, *, model: str | None, continued: bool = False,
                      baseline: bytes | None = None) -> dict:
    """The usage one launch's transport stdout reports (module docstring); never raises on bad input.

    `continued`: the launch starts from a session that already has history (a fork, an append, an agent turn's
    resume), so a session-total figure is not its own. `baseline`: the transport stdout of the launch that last
    ended that session, when the caller holds it (Codex only).
    """
    reader = _READERS.get(metadata_mode)
    if reader is None:
        return {"status": "unknown", "reason": "no_transport"}
    try:
        if metadata_mode == _PI:
            from .session_transport_pi import parse_pi_event
            events = _events(raw_stdout, parser=parse_pi_event)
        else:
            events = _events(raw_stdout)
        usage = reader(events, model, continued, baseline)
        if metadata_mode == _PI and usage is not None:
            from .session_transport_pi import PiJsonAccumulator
            codec = PiJsonAccumulator()
            codec.feed(raw_stdout)
            _, error = codec.finalize(expected_session_id=None, require_terminal=True)
            usage["complete"] = usage["complete"] and error is None
    except _Malformed:
        return {"status": "unknown", "reason": "malformed"}
    return usage or {"status": "unknown", "reason": "no_usage_event"}


# How the launches of one attempt (a two-turn call's resumed launches) merge, per codec: `sum` when a resumed
# launch reports its own usage, `last` when it reports the session's total (docs/design/
# provider_two_turn_contract_delivery.md, D6). Claude: `last`, since a resumed launch's `modelUsage` and
# `total_cost_usd` are the session's totals (the plan's probe T-C, Claude Code 2.1.332). Codex: `last`, since a
# resumed launch's `turn.completed.usage` is the thread's total (probe T-X2, codex-cli 0.172.0). agy: `sum`,
# since the reader sums the launch's own steps (probe T-G). `last` is right only because the attempt's first launch
# started the session; a launch whose session has earlier history is read with `continued` instead.
MERGE_RULES = {_CLAUDE: "last", _CODEX: "last", _AGY: "sum", _PI: "sum"}


def merged_usage(usages: list[dict], rule: str) -> dict:
    """One attempt's usage from its launches' usages, in launch order (`rule` is `sum` or `last`).

    A single launch's usage is returned as it is. Otherwise: `unknown` (the first launch's) only when no launch
    reported; else the rows of every reporting launch (`sum`) or of the last one (`last`), `complete` only when
    every launch reported complete usage, and `reported_cost_usd` the chosen launches' sum when every launch
    reported and each of them gives one.
    """
    reported = [usage for usage in usages if usage.get("status") == "reported"]
    if len(usages) == 1 or not reported:
        return usages[0]
    chosen = reported if rule == "sum" else reported[-1:]
    every = len(reported) == len(usages)
    return _reported("+".join(dict.fromkeys(usage["source"] for usage in chosen)),
                     [row for usage in chosen for row in usage["rows"]], _merged_cost(chosen, every),
                     complete=every and all(usage["complete"] is True for usage in reported))


def _merged_cost(chosen: list[dict], every: bool) -> float | None:
    costs = [usage.get("reported_cost_usd") for usage in chosen]
    return sum(costs) if every and all(type(cost) in (int, float) for cost in costs) else None


def spent(run_root: Path, table: dict, *, in_flight: frozenset[str] = frozenset()) -> tuple[float, list[str]]:
    """The cap's figure for the run's provider attempts (`pricing.cap_cost`), and the attempts whose spend is unknown.

    A provider attempt is an `effects/<sha>/attempt-<n>/` directory holding a regular `prompt.txt`.
    Every attempt with a regular `usage.json` is counted; one whose usage is unknown, incomplete or
    unpriced is listed, never counted as zero. An attempt without `usage.json` is skipped only when it
    is in `in_flight` (run-relative directories still running), else listed. A `usage.json` that is not
    a regular file reads as unknown. Symbolic links are never followed.
    """
    total, unmetered = 0.0, []
    for attempt in _attempt_dirs(Path(run_root)):
        relative = attempt.relative_to(run_root).as_posix()
        usage = _regular_json(attempt / "usage.json")
        if usage is _ABSENT and relative in in_flight:
            continue
        cost = None if usage is _ABSENT else cap_cost(usage, table)
        if cost is None:
            unmetered.append(relative)
        else:
            total += cost
    return total, unmetered


_ABSENT = object()


def run_usage(run_root: Path, steps: Iterable[dict], table: dict) -> tuple[dict[str, dict], dict]:
    """`report`'s usage: one summary per step (keyed by `identity`) and one over all their attempts.

    A step is a report row with `identity`, `attempt` and its run-relative `result_path`
    (`effects/<sha>/attempt-<n>/result.json`); its attempts are `attempt-1` to `attempt-<attempt>` beside it, or
    the ordinals its `metered_attempts` lists (a row whose identity changed class across a `rebased` record).
    Reads each attempt's `usage.json` as `spent` does; writes nothing (`summed_usage` gives the shape).
    """
    per_step, every = {}, []
    for step in steps:
        effect = (Path(run_root) / step["result_path"]).parent.parent
        attempts = step.get("metered_attempts", range(1, step["attempt"] + 1))     # a step that changed class (C10)
        usages = [_regular_json(effect / f"attempt-{n}" / "usage.json") for n in attempts]
        per_step[step["identity"]] = summed_usage(usages, table)
        every.extend(usages)
    return per_step, summed_usage(every, table)


def summed_usage(usages: list, table: dict) -> dict:
    """`{"tokens", "cost_usd", "attempts", "unknown_attempts", "partial", "upper_bound", "models"}` summed over
    attempts' `usage.json`.

    An attempt without readable `reported` usage (absent: killed, still running, or recorded before
    metering) is unknown, never zero. `tokens` is None when no attempt reported. `cost_usd` sums the
    attempts that can be priced (`_attempt_price`) and is None when none can, or when the sum leaves the
    float range. `partial` (the figures are a lower bound) is true when an attempt is unknown, unpriced,
    `complete: false` (not an upper bound), or priced from the CLI's cost alone. `upper_bound` (the figures include
    a session's earlier history, so they overstate) is true when an attempt's `reason` is `pricing.UPPER_BOUND`.
    `models` (`_models`) lists the model ids served and requested.
    """
    tokens, cost, unknown, partial, upper = None, None, 0, False, False
    for usage in usages:
        rows = _reported_rows(usage)
        if rows is None:
            unknown += 1
            continue
        tokens = _added(tokens, rows)
        price, exact = _attempt_price(usage, rows, table)
        cost = cost if price is None else (cost or 0.0) + price
        bound = usage.get("reason") == UPPER_BOUND
        upper = upper or bound
        partial = partial or not exact or (usage.get("complete") is not True and not bound)
    if cost is not None and not math.isfinite(cost):
        cost, partial = None, True
    return {"tokens": tokens, "cost_usd": cost, "attempts": len(usages), "unknown_attempts": unknown,
            "partial": partial or unknown > 0, "upper_bound": upper, "models": _models(usages)}


def _models(usages: list) -> dict:
    """`{"served", "requested"}`: sorted model ids the reported rows name (a Codex row names the requested one) and
    the attempts' `requested_model` (design M2)."""
    served = {row.get("model") for usage in usages for row in _reported_rows(usage) or ()}
    requested = {usage.get("requested_model") for usage in usages if isinstance(usage, dict)}
    return {"served": sorted(model for model in served if isinstance(model, str)),
            "requested": sorted(model for model in requested if isinstance(model, str))}


HISTORY_NOTE = "includes a forked or resumed session's earlier history"


def usage_bound(usage: dict) -> str:
    """The mark a `summed_usage` figure is shown with: `≥ ` a lower bound, `≤ ` an upper bound (`HISTORY_NOTE`),
    `~ ` both (some attempts under, some over), `` exact. `report`, the dashboard and the edit plan use it."""
    return {(False, False): "", (True, False): "≥ ", (False, True): "≤ ", (True, True): "~ "}[
        (bool(usage["partial"]), bool(usage.get("upper_bound")))]


def _added(tokens: dict | None, rows: list[dict]) -> dict:
    """`tokens` (zeros when None) plus every row's token counts."""
    return {key: (tokens or {}).get(key, 0) + sum(row["tokens"][key] for row in rows) for key in FIELDS}


def _attempt_price(usage: dict, rows: list[dict], table: dict) -> tuple[float | None, bool]:
    """(cost, exact) of one reported attempt at the table's ordinary rates (`pricing.priced`).

    Rows a model has no rates for give (None, False). Without rows, a positive `reported_cost_usd` (Claude's
    `result` line with an empty `modelUsage`) is the cost, inexact as the spend cap also counts it; else 0.
    """
    if rows:
        price = priced(rows, table)
        return price, price is not None
    reported = usage.get("reported_cost_usd")
    return (reported, False) if number(reported, positive=True) else (0.0, True)


def _reported_rows(usage: Any) -> list[dict] | None:
    """The rows of well-formed `reported` usage, else None."""
    rows = usage.get("rows") if isinstance(usage, dict) and usage.get("status") == "reported" else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) and isinstance(row.get("tokens"), dict)
                                             and valid_tokens(row["tokens"]) for row in rows):
        return None
    return rows


def _attempt_dirs(run_root: Path) -> list[Path]:
    attempts = []
    for effect in _real_dirs(run_root / "effects"):
        attempts.extend(path for path in _real_dirs(effect)
                        if path.name.startswith("attempt-") and _is_regular(path / "prompt.txt"))
    return sorted(attempts)


def _real_dirs(path: Path) -> list[Path]:
    try:
        with os.scandir(path) as entries:
            return [Path(entry.path) for entry in entries if entry.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def _is_regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _regular_json(path: Path) -> Any:
    """The parsed file, `_ABSENT` when there is none, or None when it is not a readable regular JSON file."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return _ABSENT
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):      # checked before `fdopen`, which raises on a directory
        os.close(descriptor)
        return None
    with os.fdopen(descriptor, "rb") as stream:
        try:
            return json.loads(stream.read().decode("utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
