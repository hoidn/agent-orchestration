"""Structured copyable operator commands for dashboard runs, and the Chat tab's reason and commands of one row."""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Mapping, Optional

from orchestrator.dashboard.files import FileReferenceResolver, UnsafePathError
from orchestrator.dashboard.models import RunRecord
from orchestrator.providers._interactive_terminal_lifecycle import trusted_reservation
from orchestrator.workflow.evaluated.interactive_turns import (RECORD_LIMIT, Terminal, recorded_terminal,
                                                               recorded_turn, terminal_state)
from orchestrator.providers.adapters import PI
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal, interactive_continue
from orchestrator.providers.session_transport import create_session_transport_accumulator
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
    "run_target_retired": "This run is available for inspection only.",
    "run_without_chat": "This call cannot be messaged: it was launched with its input closed (--no-chat). Stop the "
                        "run and continue it with `resume RUN_ID`; the calls still to run open their input.",
    "prompt_in_argv": "This call cannot be messaged: its CLI takes the prompt as an argument.",
    "cli_reads_prompt_once": "This call cannot be messaged: its CLI reads the prompt once.",
    "agent_turn": "An agent turn cannot be messaged, and is not continued from here: a conversation continued outside "
                  "the run would block the agent's next turn.",
    "phased": "A phased call cannot be messaged; watch its terminal read-only with the command below.",
    "interactive": "This call's task turn runs in its CLI's own terminal: watch it with the `tmux ... attach -r` "
                   "command below, or type into it with the `tmux ... attach` command without `-r`; while you are "
                   "attached to type, the call waits for you.",
    "no_open_input": "This call cannot be messaged because its input does not stay open.",
    "managed": "Inspect this managed attempt or use the interaction writer in a local terminal.",
    "not_a_provider_call": "This step is not a provider call; there is nothing to message.",
    "input_closed": "This call's input has closed; it accepts no more messages.",
    "call_ended": "This call has ended; continue its conversation in your own terminal with the command below.",
    "no_session_id": "This call has ended and recorded no session id, so its conversation cannot be continued.",
}
# The interactive row's states that show no command (design provider_interactive_calls N10).
INTERACTIVE_SENTENCES = {
    "ended": "This call's task turn in its CLI's terminal has ended and the terminal is closed; the call goes on "
             "headless in the same session, and cannot be messaged.",
    "untrusted": "This call's task turn runs in its CLI's terminal, but its record does not name a terminal this "
                 "dashboard can check, so no command is shown.",
}
_CHAT_CLASSES = ("provider", "provider_phased", "agent_turn")


def chat_state(workspace_root: Path, run_root: Path, payload: Mapping, *, live: bool,
               ) -> tuple[Optional[str], list[CommandModel]]:
    """The Chat tab's reason code and commands for one checked view row.

    One reason, the first that applies: `managed` with the exact join command; `not_a_provider_call`; `agent_turn`;
    for an ended row `call_ended` with its
    continue command, else `no_session_id`; for a live row `phased`, then `interactive` (its watch and type lines
    while its terminal runs), then the reason of its template; None for a live call that accepts messages, which has
    the `orchestrator message` line last. A live row whose readable stream
    exists has the follow command first (A3).
    """
    try:
        refuse_retired_run_target(run_root)
    except RunTargetRetiredError:
        return "run_target_retired", _follow(run_root, payload) if live and not payload.get("managed") else []
    if payload.get("managed"):
        return "managed", _join(workspace_root, run_root, payload.get("selection"))
    commands = _follow(run_root, payload) if live else []
    kind = payload["effect_class"]
    if kind not in _CHAT_CLASSES:
        return "not_a_provider_call", commands
    if kind == "agent_turn":
        return "agent_turn", commands
    if not live:
        continued = _continue(workspace_root, run_root, payload) if kind == "provider" else None
        return ("call_ended", [continued]) if continued else ("no_session_id", [])
    attempt = Path(payload["result_path"]).parent
    if kind == "provider_phased":
        return "phased", commands + _attach(workspace_root, run_root, attempt)
    if _interactive_attempt(run_root, attempt):
        terminal = interactive_terminal(workspace_root, run_root, payload)
        live = terminal is not None and interactive_state(workspace_root, run_root, payload) != "ended"
        return "interactive", commands + ([_tmux_command(terminal.watch), _tmux_command(terminal.type)] if live else [])
    reason = _live_reason(payload.get("call", {}), Path(run_root) / attempt)
    return reason, commands + ([_message(workspace_root, run_root, payload)] if reason is None else [])


def _join(workspace_root: Path, run_root: Path, selection: str | None) -> list[CommandModel]:
    if not selection or not re.fullmatch(r"sel-[0-9a-f]{64}", selection):
        return []
    builder = CommandBuilder()
    runs = builder._runs_root_arg(run_root.parent, workspace_root / ".orchestrate/runs", workspace_root)
    argv = ["orchestrator", "join", run_root.name]
    if runs is not None:
        argv.extend(["--state-dir", runs])
    argv.extend(["--select", selection])
    return [builder._command(workspace_root, argv, warnings=[])]


def _interactive_attempt(run_root: Path, attempt: Path) -> bool:
    """An attempt whose task turn runs (or ran) in its CLI's terminal: an `interactive.json`, no `messages/` (a
    client that did not take the task falls back to open input, design provider_interactive_calls N1), and no turn
    record that reads `not_taken` (a Codex call's fallback opens no input, so only its record tells it apart)."""
    directory = Path(run_root) / attempt
    return (os.path.lexists(directory / "interactive.json") and not os.path.lexists(directory / "messages")
            and (recorded_turn(directory) or {}).get("ended") != "not_taken")


def interactive_terminal(workspace_root: Path, run_root: Path, payload: Mapping) -> Optional[Terminal]:
    """N10: the terminal of a live row's interactive attempt, read through `_head` from its `interactive.json`."""
    attempt = Path(payload["result_path"]).parent
    return recorded_terminal(_head(workspace_root, run_root, attempt / "interactive.json", RECORD_LIMIT))


def interactive_state(workspace_root: Path, run_root: Path, payload: Mapping) -> str:
    """N10: running, held or ended, from the attempt's `interactive-turn.json` and `activity.txt` (`terminal_state`)."""
    attempt = Path(payload["result_path"]).parent
    return terminal_state(_head(workspace_root, run_root, attempt / "interactive-turn.json", RECORD_LIMIT),
                          _head(workspace_root, run_root, attempt / "activity.txt", RECORD_LIMIT))


def _tmux_command(text: str) -> CommandModel:
    argv = shlex.split(text)
    return CommandModel(cwd=Path(argv[2]).parent, argv=argv, shell_text=text)


def _message(workspace_root: Path, run_root: Path, payload: Mapping) -> CommandModel:
    """A3: the `orchestrator message` line of a row that accepts messages, its run and step filled in and a
    placeholder for the text, from the workspace root (`--state-dir` when the runs root is not the default)."""
    builder, workspace_root, run_root = CommandBuilder(), Path(workspace_root), Path(run_root)
    argv = ["orchestrator", "message", run_root.name, "--step", payload["identity"]]
    state_dir = builder._runs_root_arg(run_root.parent, workspace_root / ".orchestrate" / "runs", workspace_root)
    argv += [] if state_dir is None else ["--state-dir", state_dir]
    return builder._command(workspace_root, [*argv, "<your message>"], warnings=[])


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


def _template(name):
    """The built-in template `name` names; None for another value or a template the registry does not know."""
    return _builtins().get(name) if isinstance(name, str) else None


def _live_reason(call: Mapping, attempt: Path) -> Optional[str]:
    """A live plain or two-turn call's reason, by whether the registry opens its built-in template's input with
    open input (`ProviderRegistry.opens_input`), else by the template's CLI and input mode, then by its attempt's
    `messages/`. A native slash command never opens its input, nor does a call from a session
    (`:fork-session`, `:continue-session`) or a two-turn call of a template that does not (design dashboard_chat I1).
    A workflow template registered under a built-in's name is judged as the built-in: the row does not say which."""
    if "slash_command" in call:
        return "no_open_input"
    template = _template(call.get("provider"))
    cli = template.command[0] if template is not None else None
    policy = call.get("policy", {})
    if interactive_continue(cli) is None or _from_session(policy):
        return "no_open_input"
    if not _builtins().opens_input(call.get("provider")):
        return _closed_reason(template, policy)
    if not (attempt / "messages").is_dir():
        return "run_without_chat"
    return "input_closed" if os.path.lexists(attempt / "messages" / "closed") else None     # as the runtime reads it


def _closed_reason(template, policy: Mapping) -> str:
    """Why a call of a template that never opens its input cannot be messaged."""
    if policy.get("delivery") == "two-turn":
        return "no_open_input"
    if template.input_mode == InputMode.ARGV:
        return "prompt_in_argv"
    return "cli_reads_prompt_once" if template.command[0] == "codex" else "no_open_input"


def _from_session(policy: Mapping) -> bool:
    return policy.get("fork_session") is not None or policy.get("continue_session") is not None


_STREAM_HEAD = 64 * 1024
_APPENDS = ("This continues the call's own conversation, and what you send is appended to it: type `/fork` first to "
            "leave it as it was.")


def _continue(workspace_root: Path, run_root: Path, payload: Mapping) -> Optional[CommandModel]:
    """A4: `cd <launch directory> && <command>`, the command from the CLI's row of `INTERACTIVE_CONTINUE`, with the
    session id its codec reads from the whole lines of the first 64 KiB of the attempt's `stdout.txt` (a file the
    agent can write), shown only when the id has its CLI's shape. None otherwise; `agy`'s carries a note."""
    call = payload.get("call", {})
    template = _template(call.get("provider"))
    entry = interactive_continue(template.command[0]) if template is not None else None
    if entry is None:
        return None
    mode, shape, command = entry
    stdout = _head(workspace_root, run_root, Path(payload["result_path"]).parent / "stdout.txt", _STREAM_HEAD)
    session = _session_id(stdout, mode)
    if session is None or re.fullmatch(shape, session) is None:
        return None
    cwd = Path(workspace_root) / call.get("workspace", ".")
    try:
        argv = (PI.require().continue_argv(command, session) if command[0] == "pi"
                else [session if word == "${SESSION_ID}" else word for word in command])
    except ProviderSessionRefusal:
        return None
    return CommandModel(cwd=cwd, argv=argv, shell_text=f"cd {shlex.quote(str(cwd))} && {shlex.join(argv)}",
                        warnings=[_APPENDS] if command[0] == "agy" else [])


def _head(workspace_root: Path, run_root: Path, relative: Path, limit: int) -> Optional[bytes]:
    """At most `limit` bytes of a run file that is a regular file under the run root, the file itself not followed
    when it is a symlink (as the attempt-file link policy never follows one); else None."""
    try:
        FileReferenceResolver(workspace_root, run_root).run_ref(relative)      # refuses a path that leaves the root
        with open(Path(run_root) / relative, "rb", opener=_no_follow) as stream:
            return stream.read(limit) if stat.S_ISREG(os.fstat(stream.fileno()).st_mode) else None
    except (OSError, UnsafePathError):
        return None


def _no_follow(path, flags: int) -> int:
    """Open without following a final symlink, and without blocking on a FIFO (which `_head` then refuses)."""
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


def _session_id(head: Optional[bytes], mode: str) -> Optional[str]:
    """The one session id the transport codec reads from the whole lines of `head`; None for none or several, and for
    a line the codec's JSON reader raises on (nested too deeply, an integer of more than 4,300 digits)."""
    if not head:
        return None
    try:
        complete = head[:head.rfind(b"\n") + 1]
        if mode == "pi_json_stdout":
            return PI.require().joined_session_id(complete)
        codec = create_session_transport_accumulator(mode)
        codec.feed(complete)
    except (RecursionError, ValueError):
        return None
    snapshot = codec.snapshot()
    return snapshot.session_ids[0] if snapshot.status == "unique" else None


_PHASED_TRANSPORT_ROOT = Path("/tmp")      # where a phased attempt reserves its tmux namespace (effect_inputs.py)


def _attach(workspace_root: Path, run_root: Path, attempt: Path) -> list[CommandModel]:
    """A3: the read-only `tmux attach` of a live phased attempt's pane, built only from a reservation in its
    `phased-attempt.json` (a file the agent can write) that `InteractiveTerminalReservation.from_dict` accepts and
    whose namespace directory is this user's private directory with the recorded device and inode."""
    head = _head(workspace_root, run_root, attempt / "phased-attempt.json", 1024 * 1024)
    try:
        reservation = trusted_reservation(_PHASED_TRANSPORT_ROOT, json.loads(head)["transport"])
    except (TypeError, ValueError, KeyError, RecursionError):
        return []
    if reservation is None:
        return []
    argv = ["tmux", "-S", str(reservation.path / "tmux.sock"), "attach", "-r",
            "-t", f"{reservation.session}:provider-interactive"]
    return [CommandModel(cwd=reservation.path, argv=argv, shell_text=shlex.join(argv))]
