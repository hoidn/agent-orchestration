"""Markdown rendering of the evaluated `report` snapshot (`report_snapshot` in evaluated/views.py)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Mapping

from orchestrator.providers.observation import terminal_safe_json
from orchestrator.providers.usage import HISTORY_NOTE, usage_bound
from orchestrator.workflow.evaluated.views import (
    effect_label, in_flight, last_output_text, map_groups, map_summary, row_time,
)


def _render_kv_lines(items: Iterable[tuple[str, Any]]) -> str:
    return "\n".join(f"- {key}: `{value}`" for key, value in items if value is not None)



def _render_json_fence(value: Any) -> str:
    payload = terminal_safe_json(value, indent=2)
    fence = "```"
    while fence in payload:
        fence += "`"
    return f"{fence}json\n{payload}\n{fence}"



_TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write")


def _usage_text(usage: Mapping[str, Any]) -> str:
    """Tokens and cost, `unknown` when no attempt reported (never 0), marked by `usage.usage_bound`, with
    `usage.HISTORY_NOTE` when some attempt's figures include a session's earlier history."""
    unknown = usage["unknown_attempts"]
    attempts = f"attempts {usage['attempts']}" + (f", {unknown} unknown" if unknown else "")
    if usage["tokens"] is None:
        return f"unknown; {attempts}"
    bound = usage_bound(usage)
    tokens = ", ".join(f"{key} {usage['tokens'][key]}" for key in _TOKEN_FIELDS)
    cost = "unknown" if usage["cost_usd"] is None else f"{bound}{usage['cost_usd']:.6g}"
    history = f"; {HISTORY_NOTE}" if usage.get("upper_bound") else ""
    return f"{bound}{tokens}; cost_usd {cost}; {attempts}{history}"


def _model_text(usage: Mapping[str, Any]) -> str | None:
    """`X (requested Y)` when the served model ids differ from the requested ones, `X` when they agree, None when
    neither is known (design M2)."""
    served, requested = usage["models"]["served"], usage["models"]["requested"]
    if not served and not requested:
        return None
    shown = ", ".join(served) or "unknown"
    return shown if set(requested) <= set(served) else f"{shown} (requested {', '.join(requested)})"


def _render_run_usage(usage: Mapping[str, Any] | None) -> list[str]:
    if usage is None:       # no provider-class step
        return []
    table = usage["price_table"]
    return ["## Usage", _render_kv_lines([("total", _usage_text(usage)), ("model", _model_text(usage)),
                                          ("price_table", f"{table['source']} ({table['date']})")]), ""]


def _render_step_usage(step: Mapping[str, Any]) -> list[str]:
    if "usage" not in step:
        return []
    return [_render_kv_lines([("usage", _usage_text(step["usage"])), ("model", _model_text(step["usage"]))])]



def _render_step_messages(step: Mapping[str, Any]) -> list[str]:
    """O6: `operator messages: 2 offered, 1 offer_failed (attempt 1)` per attempt with message files (`recorded`
    added when some have no outcome yet); nothing for a step without one."""
    return [_render_kv_lines([("operator messages", f"{entry['offered']} offered, {entry['offer_failed']} offer_failed"
                                + (f", {entry['recorded']} recorded" if entry["recorded"] else "")
                                + f" (attempt {entry['attempt']})")])
            for entry in step.get("operator_messages", ())]


def _render_programs(programs) -> list[str]:
    """A run with several programs (a `rebased` record): one line per program, index as the rows name it."""
    if not programs:
        return []
    return ["## Programs", *(f"- {index}: `{item['digest']}` since `{item['time']}`"
                             + ("" if item["cut"] is None else f", cut at byte `{item['cut']}`")
                             for index, item in enumerate(programs)), ""]


def render_status_markdown(snapshot: Dict[str, Any], now: datetime | None = None) -> str:
    """Render an evaluated run's report snapshot without invented audit data; `now` (default: the clock)
    measures the elapsed time of steps in flight."""
    return _render_evaluated_status_markdown(snapshot, now)



def _render_evaluated_status_markdown(snapshot: Dict[str, Any], now: datetime | None = None) -> str:
    now = datetime.now(timezone.utc) if now is None else now
    run = snapshot["run"]
    lines = ["# Workflow Status", "", "## Run", _render_kv_lines(
        (key, run.get(key)) for key in ("run_id", "status", "workflow_file", "started_at",
                                       "updated_at", "memo_offset", "next_effect")), ""]
    if run.get("bound_inputs"):
        lines.extend(["## Inputs", _render_json_fence(run["bound_inputs"]), ""])
    pending_input = run.get("pending_host_input")
    if isinstance(pending_input, Mapping):
        lines.extend([
            "## Pending Host Input",
            _render_json_fence({key: pending_input.get(key) for key in (
                "request_id", "question", "answer_contract", "deadline", "deadline_elapsed", "show"
            )}),
            "",
        ])
    if run["status"] == "completed":
        lines.extend(["## Outputs", "```json", json.dumps(run["workflow_outputs"], indent=2), "```", ""])
    if run.get('observations'):
        lines.extend(['## Observations', _render_json_fence(run['observations']), ''])
    if run.get("error"):
        lines.extend(["## Run Error", _render_kv_lines(run["error"].items()), ""])
    if run.get('run_ref_cleanup'):
        lines.extend(['## Run-ref Cleanup', ''])
        for pending in run['run_ref_cleanup']:
            lines.append(_render_kv_lines(pending.items()))
            lines.append('')
    lines.extend(_render_programs(run.get("programs")))
    lines.extend(_render_run_usage(run.get("usage")))
    lines.extend(["## Progress", _render_kv_lines(snapshot["progress"].items()), ""])
    lines.extend(_render_in_flight(snapshot["steps"], now))
    lines.extend(_render_steps(snapshot["steps"], now))
    return "\n".join(lines) + "\n"


def _render_in_flight(steps, now) -> list[str]:
    """R3: every step running, settling or suspended, in start order, numbered as in `## Steps`, with its last output
    (L1) when it is running, the path of its readable stream (V3) to follow with `tail -f`, and, for a task turn in a
    terminal, the command that attaches to type into it (design provider_interactive_calls N10)."""
    numbers = {step["identity"]: number for number, step in enumerate(steps, 1)}
    flying = in_flight(steps)
    if not flying:
        return []
    return ["## In Flight", *(f"- {numbers[step['identity']]}. {effect_label(step)}: {row_time(step, now)}, "
                              f"attempt {step['attempt']}"
                              + (f", {last_output_text(step, now)}" if "last_output_at" in step else "")
                              + (f", stream `{step['stream']}`" if "stream" in step else "")
                              + (f", terminal `{step['terminal']}`" if "terminal" in step else "")
                              for step in flying), ""]


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _render_steps(steps, now) -> list[str]:
    """R4: one count line per parallel map, one table row per effect, then each effect's details."""
    lines = ["## Steps"]
    groups = map_groups(steps, lambda step: step["identity"])
    lines.extend(f"- {map_summary(group, [step['status'] for step in rows])}" for group, rows in groups.items())
    lines.extend(["", "| # | step | status | time | produced |", "| --- | --- | --- | --- | --- |"])
    for number, step in enumerate(steps, 1):
        produced = ", ".join(step.get("call", {}).get("files", []))
        lines.append(f"| {number} | {_cell(effect_label(step))} | {_status_cell(step)} | {row_time(step, now)} "
                     f"| {_cell(produced)} |")
    lines.append("")
    for number, step in enumerate(steps, 1):
        lines.extend(_render_step_details(number, step))
    return lines


def _status_cell(step: Mapping[str, Any]) -> str:
    """The step's status; `failed, retry at <YYYY-MM-DD HH:MM:SS UTC>` while its next attempt waits to start (RT16)."""
    if "retry_at" not in step:
        return step["status"]
    when = datetime.fromisoformat(step["retry_at"]).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"{step['status']}, retry at {when}"


def _render_step_details(number: int, step: Mapping[str, Any]) -> list[str]:
    lines = [f"### {number}. {effect_label(step)} ({step['status']})", _render_kv_lines(
        [("identity", step["identity"]), ("source", step.get("call", {}).get("source")),
         *((key, step.get(key)) for key in ("kind", "attempt", "result_path", "started_at", "completed_at",
                                            "agent", "predecessor", "continuation", "locator_present", "program"))])]
    lines.extend(_render_step_usage(step))
    lines.extend(_render_step_messages(step))
    lines.extend(_render_kv_lines([("typed in the terminal", f"{entry['typed']} (attempt {entry['attempt']})")])
                 for entry in step.get("typed_in_terminal", ()) if entry["typed"] > 0)
    if "value" in step:
        lines.append(_render_json_fence(step["value"]))
    if isinstance(step.get("host_settlement"), Mapping):
        lines.extend([
            "Host settlement:",
            _render_json_fence(step["host_settlement"]),
        ])
    if step.get("error"):
        lines.append(_render_kv_lines(step["error"].items()))
    lines.append("")
    return lines
