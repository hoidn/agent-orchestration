"""Structured copyable operator commands for dashboard runs, and the Chat tab's reason and commands of one row."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Mapping, Optional

from orchestrator.dashboard.models import RunRecord
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.types import InputMode
from orchestrator.workflow.evaluated.authority import RunTargetRetiredError, refuse_retired_run_target
from orchestrator.workflow.evaluated.views import readable_stream


@dataclass(frozen=True)
class CommandModel:
    """One inert operator command rendered by the dashboard."""

    cwd: Path
    argv: list[str]
    shell_text: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CommandSet:
    """Copyable commands available for one run."""

    report: Optional[CommandModel]
    resume: Optional[CommandModel]
    warnings: list[str] = field(default_factory=list)


class CommandBuilder:
    """Build inert command text only from scanned workspace/run metadata."""

    def build(self, run: RunRecord) -> CommandSet:
        warnings = list(run.warnings)
        if run.read_error is not None:
            warnings.append("commands unavailable because state could not be read safely")
            return CommandSet(report=None, resume=None, warnings=warnings)

        mismatch = bool(run.state_run_id and run.state_run_id != run.run_dir_id)
        if mismatch:
            warnings.append(
                f"state.run_id mismatch: using scanned run directory {run.run_dir_id!r}"
            )

        runs_root = run.run_root.parent
        default_runs_root = run.workspace.root / ".orchestrate" / "runs"
        runs_root_arg = self._runs_root_arg(runs_root, default_runs_root, run.workspace.root)

        report_argv = ["orchestrator", "report", "--run-id", run.run_dir_id]
        resume_argv = ["orchestrator", "resume", run.run_dir_id]
        if runs_root_arg is not None:
            report_argv.extend(["--runs-root", runs_root_arg])
            resume_argv.extend(["--state-dir", runs_root_arg])

        report = self._command(run.workspace.root, report_argv, warnings=[])
        resume = None if mismatch else self._command(run.workspace.root, resume_argv, warnings=[])
        try:
            refuse_retired_run_target(run.run_root)
        except RunTargetRetiredError as exc:  # a run at a 2.35-2.39 label: `report` reads it, nothing continues it
            resume = None
            warnings.append(f"[{exc.code}] {exc}")
        return CommandSet(report=report, resume=resume, warnings=warnings)

    def _runs_root_arg(
        self,
        runs_root: Path,
        default_runs_root: Path,
        workspace_root: Path,
    ) -> Optional[str]:
        if runs_root.resolve(strict=False) == default_runs_root.resolve(strict=False):
            return None
        try:
            return runs_root.resolve(strict=False).relative_to(workspace_root).as_posix()
        except ValueError:
            return str(runs_root.resolve(strict=False))

    def _command(self, cwd: Path, argv: list[str], *, warnings: list[str]) -> CommandModel:
        shell_text = (
            f"cd {shlex.quote(str(cwd))} && "
            + " ".join(shlex.quote(token) for token in argv)
        )
        return CommandModel(cwd=cwd, argv=argv, shell_text=shell_text, warnings=warnings)


# The Chat tab's state line (design A2): a row that cannot be messaged shows one reason, as one sentence.
CHAT_REASONS = {
    "run_without_chat": "This call cannot be messaged: its run was not started with calls that keep their input open.",
    "prompt_in_argv": "This call cannot be messaged: its CLI takes the prompt as an argument.",
    "cli_reads_prompt_once": "This call cannot be messaged: its CLI reads the prompt once.",
    "agent_turn": "An agent turn cannot be messaged, and is not continued from here: a conversation continued outside "
                  "the run would block the agent's next turn.",
    "phased": "A phased call cannot be messaged; watch its terminal read-only with the command below.",
    "no_open_input": "This call cannot be messaged: its provider has no input that stays open.",
    "not_a_provider_call": "This step is not a provider call; there is nothing to message.",
    "input_closed": "This call's input has closed; it accepts no more messages.",
    "call_ended": "This call has ended; continue its conversation in your own terminal with the command below.",
    "no_session_id": "This call has ended and recorded no session id, so its conversation cannot be continued.",
}
_CHAT_CLASSES = ("provider", "provider_phased", "agent_turn")


def chat_state(workspace_root: Path, run_root: Path, payload: Mapping, *, live: bool,
               ) -> tuple[Optional[str], list[CommandModel]]:
    """The Chat tab's reason code and commands for one view row (`effect_class`, `result_path`, `call`, `status`).

    One reason, the first that applies: `not_a_provider_call`; `agent_turn`; for an ended row `call_ended` with its
    continue command, else `no_session_id`; for a live row `phased`, then the reason of its template; None for a live
    call that accepts messages. A live row whose readable stream exists has the follow command first (A3).
    """
    commands = _follow(run_root, payload) if live else []
    kind = payload["effect_class"]
    if kind not in _CHAT_CLASSES:
        return "not_a_provider_call", commands
    if kind == "agent_turn":
        return "agent_turn", commands
    if not live:
        return "no_session_id", []
    attempt = Path(run_root) / Path(payload["result_path"]).parent
    return _live_reason(payload.get("call", {}).get("provider"), attempt), commands


def _follow(run_root: Path, payload: Mapping) -> list[CommandModel]:
    """`tail -f` of the path `report` prints for a row in flight (`readable_stream`), when that file exists."""
    stream = readable_stream(run_root, payload).get("stream")
    if stream is None or not Path(stream).is_file():
        return []
    argv = ["tail", "-f", stream]
    return [CommandModel(cwd=Path(stream).parent, argv=argv, shell_text=shlex.join(argv))]


@cache
def _builtins() -> ProviderRegistry:
    return ProviderRegistry()


def _live_reason(template_name, attempt: Path) -> Optional[str]:
    """A live plain call's reason, by its built-in template's CLI and input mode and its attempt's `messages/`."""
    template = _builtins().get(template_name) if isinstance(template_name, str) else None
    cli = template.command[0] if template is not None else None
    if cli not in ("claude", "codex", "agy"):
        return "no_open_input"
    if template.input_mode == InputMode.ARGV:
        return "prompt_in_argv"
    if cli == "codex":
        return "cli_reads_prompt_once"
    if cli != "claude":
        return "no_open_input"
    if not (attempt / "messages").is_dir():
        return "run_without_chat"
    return "input_closed" if (attempt / "messages" / "closed").exists() else None
