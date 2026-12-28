"""Deterministic email rendering for workflow monitor events."""

from __future__ import annotations

import os
import re
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Mapping

from orchestrator.cli.recovery import in_workspace
from orchestrator.providers.observation import terminal_safe_json, terminal_safe_text
from orchestrator.workflow.evaluated.authority import PROFILE, RunTargetRetiredError, refuse_retired_run_target
from orchestrator.workflow.evaluated.views import has_evaluated_authority, retired_run_refusal

from .models import MonitorConfig, MonitorEvent, MonitorEventKind

MAX_STREAM_PREVIEW_CHARS = 4096
MAX_TOTAL_LOG_PREVIEW_CHARS = 8192
SECRET_LINE_RE = re.compile(r"(?i)\b(password|secret|token|api[_-]?key)\b\s*[:=]")


def render_event_email(event: MonitorEvent, config: MonitorConfig) -> EmailMessage:
    """Render a deterministic plaintext email for a monitor event."""

    message = EmailMessage()
    message["Subject"] = f"[orchestrator] {event.kind.value} {event.run.workspace.name} {event.run.run_dir_id}"
    message["From"] = config.email.from_address
    message["To"] = ", ".join(config.email.to)
    message.set_content(_render_body(event, config))
    return message


def _render_body(event: MonitorEvent, config: MonitorConfig) -> str:
    state = event.run.state if isinstance(event.run.state, Mapping) else {}
    step_name = event.step or _current_or_failed_step(state)
    lines = [
        f"Event: {event.kind.value}",
        f"Reason: {event.reason}",
        f"Workspace: {event.run.workspace.name}",
        f"Workspace path: {event.run.workspace.path}",
        f"Run: {event.run.run_dir_id}",
        f"Run root: {event.run.run_root}",
        f"Workflow: {state.get('workflow_file', '')}",
        f"Persisted status: {state.get('status', '')}",
        f"Started at: {state.get('started_at', '')}",
        f"Updated at: {state.get('updated_at', '')}",
        *([] if state.get("result_persistence_profile") == PROFILE else [f"Heartbeat at: {_heartbeat_at(state) or ''}"]),
        f"Observed at: {event.observed_at}",
        f"Current/failed step: {step_name or ''}",
    ]
    if event.kind is MonitorEventKind.SUSPENDED:
        request = state.get("pending_host_input")
        if isinstance(request, Mapping):
            lines.extend([
                "",
                "Pending host input:",
                f"Request ID: {request.get('request_id', '')}",
                f"Deadline: {request.get('deadline') if request.get('deadline') is not None else 'none'}",
                "Input commands:",
                f"- {_launch(event)} input get {event.run.run_dir_id}",
            ])
            try:
                refuse_retired_run_target(event.run.run_root)
            except RunTargetRetiredError:
                pass
            else:
                lines.extend([
                    f"- {_launch(event)} input answer {event.run.run_dir_id} {request.get('request_id', '')} --value JSON --by PRINCIPAL",
                    f"- {_launch(event)} input cancel {event.run.run_dir_id} {request.get('request_id', '')} --by PRINCIPAL",
                ])
    lines.extend(_attempt_lines(state, step_name))
    error = _error_summary(state, step_name)
    if error:
        lines.append(f"Error: {error}")
    lines.extend(_workflow_output_lines(state))
    lines.extend(_command_lines(event))
    previews = [] if event.kind is MonitorEventKind.SUSPENDED else _safe_log_previews(
        event.run.run_root, step_name, _secret_values(config), state
    )
    if previews:
        lines.append("")
        lines.append("Log previews:")
        lines.extend(previews)
    return "\n".join(lines).rstrip() + "\n"


def _command_lines(event: MonitorEvent) -> list[str]:
    """`report` and `resume` for an evaluated run; a retired run gets the refusal line both would print, and a run
    at a 2.35-2.39 label gets `report` and the refusal `resume` would print."""
    if not has_evaluated_authority(event.run.run_root):
        return ["", "Suggested commands: none.", retired_run_refusal(event.run.run_dir_id)]
    try:
        refuse_retired_run_target(event.run.run_root)
        resume = f"- {_launch(event)} resume {event.run.run_dir_id}"
    except RunTargetRetiredError as exc:
        resume = f"resume: [{exc.code}] {exc}"
    return [
        "",
        "Suggested commands:",
        f"- {_launch(event)} report --run-id {event.run.run_dir_id}",
        resume,
    ]


def _launch(event: MonitorEvent) -> str:
    """`cd <workspace> && python -m orchestrator`, quoted, so a suggested command runs from any directory."""
    return f"{in_workspace(os.path.abspath(event.run.workspace.path))}python -m orchestrator"


def _workflow_output_lines(state):
    outputs = state.get("workflow_outputs")
    if state.get("result_persistence_profile") == PROFILE:
        if state["status"] != "completed":
            return []
        return ["", "Workflow outputs:", terminal_safe_json(outputs, allow_nan=False)]
    if isinstance(outputs, Mapping) and outputs:
        return ["", "Workflow outputs:", *[f"- {key}: {value}" for key, value in outputs.items()]]
    return []


def _evaluated_step_identity(state):
    current = state["current_step"]
    if current is not None:
        return current["identity"]
    return state["next_effect"] or next((identity for identity, row in reversed(state["steps"].items())
        if row["status"] != "invalidated"), None)


def _attempt_lines(state, step_name):
    if state.get("result_persistence_profile") == PROFILE and step_name in state["steps"] and state["steps"][step_name]["status"] != "invalidated":
        return [f"Attempt: {state['steps'][step_name]['attempt']}"]
    return []


def _stream_paths(run_root, step_name, state):
    if state.get("result_persistence_profile") == PROFILE:
        row = state["steps"].get(step_name)
        if row is None or row["status"] == "invalidated":
            return ()
        directory = run_root / Path(row["result_path"]).parent
        return tuple(directory / f"{suffix}.txt" for suffix in ("stdout", "stderr"))
    directory = (run_root / "logs").resolve(strict=False)
    return tuple(directory / f"{step_name}.{suffix}" for suffix in ("stdout", "stderr"))


def _current_or_failed_step(state: Mapping[str, Any]) -> str | None:
    if state.get("result_persistence_profile") == PROFILE:
        return _evaluated_step_identity(state)
    current_step = state.get("current_step")
    if isinstance(current_step, Mapping):
        name = current_step.get("name") or current_step.get("step_id")
        if isinstance(name, str) and name:
            return name
    steps = state.get("steps")
    if isinstance(steps, Mapping):
        for name, payload in reversed(list(steps.items())):
            if isinstance(payload, Mapping) and payload.get("status") == "failed":
                return str(name)
    return None


def _error_summary(state: Mapping[str, Any], step_name: str | None) -> str:
    if state.get("result_persistence_profile") == PROFILE:
        return _evaluated_error_summary(state, step_name)
    error = state.get("error")
    if isinstance(error, Mapping):
        return _format_error(error)
    steps = state.get("steps")
    if isinstance(steps, Mapping) and step_name and isinstance(steps.get(step_name), Mapping):
        step_error = steps[step_name].get("error")
        if isinstance(step_error, Mapping):
            return _format_error(step_error)
    if isinstance(steps, Mapping):
        for payload in reversed(list(steps.values())):
            if isinstance(payload, Mapping) and isinstance(payload.get("error"), Mapping):
                return _format_error(payload["error"])
    return ""


def _evaluated_error_summary(state, step_name):
    row = state["steps"].get(step_name, {})
    row_error = None if row.get("status") == "invalidated" else row.get("error")
    error = state["error"] or row_error
    return _format_error(error) if isinstance(error, Mapping) else ""


def _format_error(error: Mapping[str, Any]) -> str:
    error_type = error.get("type")
    message = error.get("message")
    if error_type and message:
        return f"{error_type}: {message}"
    if message:
        return str(message)
    return str(error)


def _heartbeat_at(state: Mapping[str, Any]) -> str | None:
    current_step = state.get("current_step")
    if not isinstance(current_step, Mapping):
        return None
    heartbeat = current_step.get("last_heartbeat_at") or current_step.get("started_at")
    return heartbeat if isinstance(heartbeat, str) else None


def _safe_log_previews(run_root: Path, step_name: str | None, secrets: tuple[str, ...], state: Mapping[str, Any]) -> list[str]:
    if not step_name:
        return []
    previews: list[str] = []
    total = 0
    for path in _stream_paths(run_root, step_name, state):
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(run_root.resolve(strict=False))
            if not resolved.is_file():
                continue
        except (OSError, ValueError):
            continue
        if resolved.name == "prompt.txt" or resolved.name.endswith(".prompt.txt") or "provider_sessions" in resolved.parts:
            continue
        try:
            text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = terminal_safe_text(_redact(text[:MAX_STREAM_PREVIEW_CHARS], secrets))[:MAX_STREAM_PREVIEW_CHARS]
        remaining = MAX_TOTAL_LOG_PREVIEW_CHARS - total
        if remaining <= 0:
            break
        text = text[:remaining]
        total += len(text)
        previews.append(f"--- {resolved.relative_to(run_root)} ---")
        previews.append(text.rstrip())
    return previews


def _secret_values(config: MonitorConfig) -> tuple[str, ...]:
    values: list[str] = []
    for env_name in (config.email.username_env, config.email.password_env):
        if not env_name:
            continue
        value = os.environ.get(env_name)
        if value:
            values.append(value)
    return tuple(values)


def _redact(text: str, secrets: tuple[str, ...]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    lines = []
    for line in redacted.splitlines():
        if SECRET_LINE_RE.search(line):
            lines.append("[REDACTED]")
        else:
            lines.append(line)
    return "\n".join(lines)
