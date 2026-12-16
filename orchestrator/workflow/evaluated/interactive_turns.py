"""The task turn of a two-turn call in the CLI's own TUI under `run --chat` (design provider_interactive_calls N1 to
N8, plan T1.5).

`task_turn` decides whether the call's task turn runs interactive (N1) and, when it does, runs it: it pins a fresh
session id for a row that takes one (Claude's), writes `interactive.json`, starts the built-in's interactive launch
row (N3) with the task as its first prompt (N4) in a private tmux server through the adapter, and polls the CLI's
store every half second until the end rule holds (N5) and no read-write tmux client is attached. For Claude: an end
marker after the task's prompt row, and the registry naming the pinned session and reading `idle` for the quiet
window. For Codex, which pins no id: the rollout the client's session holds open is claimed (N6), and the task's turn
has its end with every thread of the session at rest for the quiet window. For `agy` (design AG1 to AG9), which pins
no id either: the conversation whose presence lock the CLI's own process holds is claimed, and the turn has ended when
the status the CLI writes to its terminal (piped into a filter) says done, with the transcript and the conversation
index as witnesses, for the quiet window; its trust dialog is never answered: the reader reports it (`refused`), and
the turn ends as not taken through the shared hang-up. It then hangs the client up (N7) and
returns the session's id, which two-turn's contract and correction launches resume. Pi pins a UUID and reads its
packaged extension's start/agent_settled evidence plus the checked native transcript; the same quiet and hold rule
bounds its TUI. Its lifecycle artifact survives hang-up for the final task-uptake check. A call that cannot run
interactive gets a reason code and runs its task launch as before; so does a client that did not take the task (no
store file within the start grace, or an exit before one), which is ended first. The deadline is the call's (N8): it
bounds the whole turn, a hold included. Every read of the CLI's store goes through the reader of the launch row's
first word (`_READERS`); a reader also answers what `agy` needs beyond the reads (AG11): reasons of its own to run
headless (`headless_reason`), variables for the client's environment (`tui_env`), words added to its launch row
(`tui_command`: `agy`'s session-only trust of the launch directory), the started pane (`started`), a
dialog that ends the turn as not taken at once (`refused`) and the sentence of a fallback's line
(`not_taken_detail`), which Claude's and Codex's answer with nothing.

While the turn runs, the client's process group and its tmux server are in the run's live calls (N11 P1): a run's
first signal ends the turn and hangs the client up, its third SIGKILLs both. `attempt_terminal` gives the commands
that reach a client a killed run left behind, for `resume`'s refusal (N11 P2).

A client that moves to another session (`/clear`, `/resume`) fails the attempt once no read-write client holds it
(N6, N10). Once the client has ended, however the turn ended, the attempt keeps a copy of the transcript and a record
of the turn (N9).
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
import json
import logging
import os
from pathlib import Path
import shlex
import stat
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable, Mapping
import uuid

import orchestrator
from orchestrator.providers._interactive_terminal_lifecycle import trusted_reservation
from orchestrator.providers.agy_fork import (BOUNDS as AGY_FORK_BOUNDS, TRUST, _UUID, _names, _rows, _version,
                                             agy_trust_settings)
from orchestrator.providers.control import live_invocation
from orchestrator.providers.interactive_terminal import InteractiveTerminalError, InteractiveTerminalTurnQueueAdapter
from orchestrator.providers.native_store import (NativeStoreError, claude_transcript, claude_turn_facts,
                                                 codex_held_rollouts, codex_rollouts_created_since,
                                                 codex_thread_facts, read_claude_registry, read_complete_lines)
from orchestrator.providers.native_store_agy import (AgyIndex, AgyIndexRow, agy_held_conversations, agy_home,
                                                     agy_index_supported, agy_new_taken, agy_session_source,
                                                     agy_transcript, agy_turn_facts, last_not_idle, read_agy_statuses,
                                                     read_agy_transcript)
from orchestrator.providers.registry import AGY_INTERACTIVE_ENV, AGY_INTERACTIVE_VERIFIED
from orchestrator.providers.native_store_pi import PiNativeStore, pi_session_root, _submitted_text

logger = logging.getLogger(__name__)

# Constants, not options (design N4, N5, N7); a test may set shorter ones on the module.
QUIET_SEC = 3.0             # the registry reads `idle` this long, in a row, before the turn has ended
START_GRACE_SEC = 60.0      # a client with no transcript after this long did not take the task
POLL_SEC = 0.5
HANG_UP_GRACE_SEC = 5.0     # for the client's process group to empty after `kill-pane`
ADAPTER_BOUND_SEC = 20.0    # the adapter's own start and cleanup operations
TMUX_COMMAND_LIMIT = 16_000     # bytes of the pane command tmux is sent
PANE_WORDS_ALLOWANCE = 1_536    # the adapter's helper and wrapper words beside the CLI's argv (design N4: about 1 KB)
TRANSPORT_ROOT = Path("/tmp")   # the private socket directories, as phased delivery's
NOTICE_SEC = 30.0           # a stalled `agy` rule's condition stands this long before its notice (design AG3)
WINDOW = "provider-interactive"

REASONS = {
    "interactive": "the task turn runs in the CLI's own terminal",
    "interactive_unsupported_template": "the template has no interactive client",
    "interactive_capped_run": "the run has a spend cap",
    "interactive_task_leading_dash": "the task begins with '-', which the CLI could read as an option",
    "interactive_task_one_word": "the task is one word, which the CLI could read as one of its commands",
    "interactive_tmux_unavailable": "tmux is not installed, or its private server's directory cannot be set up",
    "interactive_task_too_long": f"the tmux command would be {TMUX_COMMAND_LIMIT} bytes or more",
    "interactive_task_not_taken": "the client did not take the task (a dialog, or it exited first)",
    "interactive_store_unsupported": "the CLI's conversation index is missing, lacks the columns the turn reads, "
                                     "or could not be read within a second",
    "interactive_fork_session": "the call forks a session, whose task turn is not run in a terminal",
    "interactive_no_timeout": "the call has no :timeout-sec, which bounds a turn whose end the CLI may never report",
}


class InteractiveTurnError(RuntimeError):
    """The interactive task turn failed after the client took the task; `code` is the attempt's failure code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class TaskTurn:
    """`session_id`: the pinned session the contract launches resume, or None when the task launch runs instead;
    `code`: `interactive`, or the reason the call is not; `detail`: the console line's sentence when the reader has
    one of its own (a dialog refused, a sign-in), else the code's."""

    session_id: str | None
    code: str
    detail: str = ""


def console_line(how: str, code: str, detail: str = "") -> str:
    """N1's one line per call: how its task turn runs, its reason code, and a sentence (or the attach line)."""
    return f"two-turn task turn: {how} [{code}] {detail or REASONS[code]}"


def attach_lines(socket: Path, session: str) -> tuple[str, str]:
    """N10's watch and type commands."""
    target = f"{session}:{WINDOW}"
    return f"tmux -S {socket} attach -r -t {target}", f"tmux -S {socket} attach -t {target}"


RECORD_LIMIT = 64 * 1024


@dataclass(frozen=True)
class Terminal:
    """The commands that reach an attempt's terminal (N10, N11 P2)."""

    watch: str
    type: str
    stop: str


HELD_NOTE = "Interactive task turn: held by an attached terminal until it detaches"
RELEASED_NOTE = "Interactive task turn: the attached terminal detached"
HOLD_UNKNOWN_NOTE = ("[interactive_hold_unknown] Interactive task turn: tmux did not list the attached terminals, so "
                     "the turn is held until it does, the client exits or the call's timeout")


def terminal_state(turn_record: bytes | None, activity: bytes | None) -> str:
    """N10's state of an attempt's terminal, from its files (a reader runs no tmux): `ended` once the turn's record
    (`interactive-turn.json`) exists, `held` when the last hold notice the runtime wrote in `activity.txt` starts a
    hold, else `running`."""
    if turn_record is not None:
        return "ended"
    notices = [line for line in (activity or b"").decode("utf-8", "replace").splitlines()
               if line in (HELD_NOTE, RELEASED_NOTE)]
    return "held" if notices and notices[-1] == HELD_NOTE else "running"


def turn_ended(attempt: Path) -> bool:
    """Whether the attempt directory's interactive task turn has its record (`interactive-turn.json`) yet."""
    return _read_record(attempt / "interactive-turn.json") is not None


def recorded_terminal(raw: bytes | None) -> Terminal | None:
    """The terminal of an `interactive.json`'s bytes (a file the agent can write), built only from a reservation
    `trusted_reservation` accepts; None otherwise."""
    try:
        reservation = trusted_reservation(TRANSPORT_ROOT, json.loads(raw)["reservation"])
    except (TypeError, ValueError, KeyError, RecursionError):
        return None
    if reservation is None:
        return None
    socket = reservation.path / "tmux.sock"
    return Terminal(*attach_lines(socket, reservation.session), f"tmux -S {socket} kill-server")


def attempt_terminal(attempt: Path) -> Terminal | None:
    """`recorded_terminal` of the attempt directory's `interactive.json`."""
    return recorded_terminal(_read_record(attempt / "interactive.json"))


def _read_record(path: Path) -> bytes | None:
    """At most `RECORD_LIMIT` bytes of a regular file, not followed when it is a symlink; None otherwise."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        return os.read(descriptor, RECORD_LIMIT) if stat.S_ISREG(os.fstat(descriptor).st_mode) else None
    except OSError:
        return None
    finally:
        os.close(descriptor)


class _Live:
    """A process group in the run's live calls (`control.live_invocation`): the run's signal handler latches
    `cancellation_requested` at a first or second signal and SIGKILLs `_pgid` at a third (design N11 P1)."""

    def __init__(self, pgid: int) -> None:
        self._pgid = pgid
        self.cancellation_requested = False

    def request_cancel(self, *, reason: str = "external", grace: float | None = None) -> None:
        self.cancellation_requested = True

    def force_kill(self) -> None:
        self.cancellation_requested = True


def _refusal(executor, node, task: str, capped: bool) -> str | None:
    """The reason the call cannot run interactive, found before anything is prepared (N1)."""
    if executor.registry.interactive_call(node["provider"]) is None:
        return "interactive_unsupported_template"
    if capped:
        return "interactive_capped_run"
    if task.startswith("-"):
        return "interactive_task_leading_dash"
    if len(task.split()) < 2:       # no whitespace inside it (N4): a CLI could read a lone word as its command
        return "interactive_task_one_word"
    if shutil.which("tmux") is None:
        return "interactive_tmux_unavailable"
    return None


def task_turn(node, resolved, task: str, *, executor, attempt_files, cwd: Path, env: Mapping[str, str],
              logical_workspace_root: Path | None, identity: str, deadline: float | None, capped: bool,
              say: Callable[[str], None], note: Callable[[str], None]) -> TaskTurn:
    """The call's task turn in its CLI's TUI, or the reason it runs its task launch instead. `env` is what the
    headless launch adds to the environment (the result locator, the site key); `say` prints the console line and
    `note` appends a line to `activity.txt`. Raises `InteractiveTurnError` once the client has taken the task."""
    code = _refusal(executor, node, task, capped)
    if code is not None:
        return TaskTurn(None, code)
    pinned = "${SESSION_ID}" in executor.registry.interactive_call(node["provider"])     # Claude and Pi pin; Codex does not
    session_id = str(uuid.uuid4()) if pinned else None
    invocation = _invocation(node, resolved, task, executor, cwd, env, logical_workspace_root, identity, session_id)
    make_reader = _READERS[invocation.resolved_command[0]]
    code = make_reader.headless_reason(invocation.env, resolved.policy.get("timeout_sec"))
    if code is not None:
        return TaskTurn(None, code)
    invocation = replace(invocation, resolved_command=make_reader.tui_command(invocation.resolved_command, cwd))
    if sum(len(word.encode("utf-8")) + 1 for word in invocation.resolved_command) + PANE_WORDS_ALLOWANCE \
            >= TMUX_COMMAND_LIMIT:
        return TaskTurn(None, "interactive_task_too_long")
    # Before the reservation: making it reads the store (`agy --version`, a listing), and a run's signal meanwhile
    # leaves nothing to clean. `time.time()` is then a little before the client's start, on the store's clock.
    if invocation.resolved_command[0] == "agy":
        executor.host_provider_warnings.before_launch(node["provider"])
    reader = make_reader(invocation.env, session_id, cwd, time.time())
    transport = _transport(attempt_files.workspace, executor.host_provider_warnings)
    if transport is None:
        return TaskTurn(None, "interactive_tmux_unavailable")
    reservation, adapter = transport
    if hasattr(reader, "prepare"):
        reader.prepare(attempt_files.workspace)
    record = {"schema_version": "interactive_task_turn.v1", "cli": invocation.resolved_command[0],
              "reservation": reservation.to_dict()}
    if session_id is not None:      # only a pinned id is known before the client starts (N9)
        record["session_id"] = session_id
    attempt_files.create("interactive.json", (json.dumps(record, sort_keys=True) + "\n").encode(), exclusive=True)
    watch_line, type_line = attach_lines(reservation.path / "tmux.sock", reservation.session)
    say(console_line("interactive", "interactive", f"attach: {type_line}"))
    note(f"Interactive task turn: watch with `{watch_line}`, type with `{type_line}` (detach: C-b d)")
    try:
        outcome = adapter.start(replace(invocation, env={**invocation.env, **reader.tui_env}),
                                deadline=time.monotonic() + ADAPTER_BOUND_SEC)
    except BaseException as error:  # a run's signal mid-start: nothing is registered yet, so end what the start made
        _abandon_start(adapter, reservation, attempt_files, reader, error)
        raise
    if outcome.status != "started":
        return _failed_start(outcome, reservation, attempt_files, reader, note)
    ended = _started_turn(adapter, outcome.handle, reservation, attempt_files, reader, deadline, note, say)
    note("Interactive task turn ended" if ended == "idle" else "Interactive task turn: the client did not take it")
    return TaskTurn(reader.session_id, "interactive") if ended == "idle" \
        else TaskTurn(None, "interactive_task_not_taken", reader.not_taken_detail())


def _transport(workspace: Path, host_provider_warnings):
    """A tmux reservation and its adapter, or None when either cannot be set up: nothing has launched, so the call
    runs headless (N1), and a reservation already made is removed."""
    try:
        reservation = InteractiveTerminalTurnQueueAdapter.reserve_recoverable(TRANSPORT_ROOT)
    except InteractiveTerminalError as error:
        logger.warning("[interactive_tmux_unavailable] no reservation: %s", error)
        return None
    try:
        return reservation, InteractiveTerminalTurnQueueAdapter(workspace, socket_root=TRANSPORT_ROOT,
            reservation=reservation, host_provider_warnings=host_provider_warnings)
    except InteractiveTerminalError as error:
        logger.warning("[interactive_tmux_unavailable] no adapter: %s", error)
        _remove_reservation(reservation)
        return None


def _abandon_start(adapter, reservation, attempt_files, reader, error: BaseException) -> None:
    """End the server and client of a start cut short (N11 P1), through the reservation's records as the adapter
    ends a failed start; the error in flight stays the attempt's. Once they are gone, a client that had written its
    transcript leaves the turn's records (N9), as every ending does; one that had not leaves none: nothing ran."""
    evidence = adapter.recover_failed(reservation, deadline=time.monotonic() + ADAPTER_BOUND_SEC)
    if not evidence.cleanup_complete:
        logger.warning("[interactive_cleanup_incomplete] a start cut short: %s", evidence)
        return
    _remove_reservation(reservation)
    try:
        taken = reader.taken_after_end()
    except (NativeStoreError, InteractiveTurnError) as unreadable:     # the error in flight stays the attempt's
        logger.warning("[interactive_store_unreadable] a start cut short, taken as taken: %s", unreadable)
        taken = True
    if taken:
        _record(attempt_files, reader, _ending(error), in_flight=True)


def _remove_reservation(reservation) -> None:
    """Remove a reservation's directory once the cleanup has proved its server and client gone, so nothing reads
    a terminal there again. Phased delivery keeps its own (its recovery reads them)."""
    try:
        shutil.rmtree(reservation.path)
    except OSError as error:
        logger.warning("[interactive_reservation_not_removed] %s: %s", reservation.path, error)


def _failed_start(outcome, reservation, attempt_files, reader, note) -> TaskTurn:
    """A start that did not reach a running client: not taken unless the client wrote the task's transcript before
    it ended (then the task was taken, and the call fails as after any exit, N5)."""
    if not outcome.provider_zero_survivor_proven:
        raise InteractiveTurnError("interactive_cleanup_incomplete", f"the client's start failed "
                                   f"({outcome.error_code}) and its cleanup is incomplete")
    _remove_reservation(reservation)
    if reader.taken_after_end():
        _record(attempt_files, reader, "client_exited")
        raise InteractiveTurnError("interactive_client_exited", "the client ended after taking the task")
    _record(attempt_files, reader, "not_taken")
    note("Interactive task turn: the client did not take it")
    return TaskTurn(None, "interactive_task_not_taken")


def _started_turn(adapter, handle, reservation, attempt_files, reader, deadline, note, say) -> str:
    """From a started client to its hang-up and the turn's record (N9), with its process group and tmux server in the
    run's live calls through the hang-up (N11 P1): how the turn ended (`_Watch.run`). The reader is told the pane
    once the client is registered (`started`). Any exception, a run's signal included, hangs the client up and writes
    the record first."""
    with ExitStack() as live:
        try:
            registered = [_Live(pgid) for pgid in (adapter.client_process_group(), adapter.server_pid())
                          if pgid is not None]
            for registration in registered:
                live.enter_context(live_invocation(registration))
            reader.started(handle, attempt_files.workspace, note, say)
            watch = _Watch(adapter, handle, reader, deadline, note,
                           cancelled=lambda: any(registration.cancellation_requested for registration in registered))
            ended = watch.run()
        except BaseException as error:
            _hang_up(adapter, handle, reservation, in_flight=True)
            _record(attempt_files, reader, _ending(error), in_flight=True)
            raise
        _hang_up(adapter, handle, reservation)
    if ended == "not_taken" and reader.taken_after_end():
        _record(attempt_files, reader, "client_exited")
        raise InteractiveTurnError("interactive_client_exited", "the client ended after taking the task")
    _record(attempt_files, reader, ended)
    return ended


# How a turn ended, in `interactive-turn.json` (N9), by the failure that ended it.
_ENDINGS = {"provider_timeout": "timeout", "interactive_client_exited": "client_exited",
            "interactive_session_switched": "session_switched", "provider_exit_nonzero": "signal"}


def _ending(error: BaseException) -> str:
    if isinstance(error, InteractiveTurnError):
        return _ENDINGS.get(error.code, error.code)
    return "signal" if isinstance(error, KeyboardInterrupt) else "error"


def _record(attempt_files, reader, ended: str, *, in_flight: bool = False) -> None:
    """N9, once the client has ended: `session.jsonl`, a byte copy of the reader's session file (mode 0600), and
    `interactive-turn.json` with how the turn ended and the reader's facts. The copy comes before anything parses the
    file; when the file cannot be copied or the facts cannot be read from it, the record holds what the reader knows
    without reading (`identity`), and the store's failure follows. A failure to write them while an error is in
    flight is logged; that error stays the attempt's."""
    try:
        unreadable = _copy_session(attempt_files, reader.session_file())
        try:
            facts = reader.facts() if unreadable is None else reader.identity()
        except NativeStoreError as error:
            facts, unreadable = reader.identity(), error
        attempt_files.create("interactive-turn.json", (json.dumps(
            {"schema_version": "interactive_turn.v1", "ended": ended, **facts}, sort_keys=True) + "\n"
        ).encode(), exclusive=True)
        if unreadable is not None:
            raise unreadable
    except (OSError, NativeStoreError) as error:
        if in_flight:
            logger.warning("[interactive_record_incomplete] %s", error)
        elif isinstance(error, NativeStoreError):
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error
        else:
            raise


def _copy_session(attempt_files, path: Path | None) -> NativeStoreError | None:
    """`session.jsonl`, the bytes of the session file at `path` (mode 0600); the store's failure when that file is
    gone or cannot be read, None otherwise. A failure to write the attempt's file raises."""
    if path is None:
        return None
    try:
        data = path.read_bytes()
    except OSError as error:
        return NativeStoreError(f"native store {path} is unreadable: {error}")
    attempt_files.create("session.jsonl", data, exclusive=True, mode=0o600)
    return None


def recorded_turn(attempt: Path) -> dict | None:
    """The attempt directory's `interactive-turn.json` (a file the agent can write) as an object, when it is one."""
    try:
        record = json.loads(_read_record(attempt / "interactive-turn.json"))
    except (TypeError, ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def _invocation(node, resolved, task, executor, cwd, env, logical_workspace_root, identity, session_id):
    """The interactive launch row resolved for the call (N3) with the headless launch's environment (N11)."""
    invocation, error = executor.prepare_interactive_invocation(
        provider_name=node["provider"], params={}, context={}, prompt_content=task, invocation_id=identity,
        member_id="task", attempt_scope_key=identity, attempt_ordinal=0, cwd=cwd, env=dict(env), secrets=None,
        timeout_sec=resolved.policy.get("timeout_sec"),
        provider_call_policy={key: resolved.policy[key] for key in ("model", "effort") if key in resolved.policy},
        session_id=session_id, task_turn=True)
    if error is not None or invocation is None:
        raise InteractiveTurnError("provider_preparation_failed", str(error or "interactive invocation missing"))
    child = {name: value for name, value in invocation.env.items() if name != "ORCHESTRATOR_WORKSPACE_ROOT"}
    if logical_workspace_root is not None:      # as the headless launch's environment sets it
        child["ORCHESTRATOR_WORKSPACE_ROOT"] = str(logical_workspace_root)
    return replace(invocation, env=child)


def _hang_up(adapter, handle, reservation, *, in_flight: bool = False) -> None:
    """N7; a cleanup that cannot prove the client and its server gone fails the attempt (P1), unless an error is
    already in flight, which stays the attempt's."""
    try:
        proof = adapter.hang_up(handle, HANG_UP_GRACE_SEC, time.monotonic() + ADAPTER_BOUND_SEC)
    except InteractiveTerminalError as error:   # `kill-pane` failed (its server already gone); the cleanup has run
        logger.info("[interactive_hang_up_failed] %s; the cleanup's proof decides", error)
        proof = adapter.abort(handle, time.monotonic() + ADAPTER_BOUND_SEC)
    if proof.cleanup_complete:
        _remove_reservation(reservation)
        return
    if in_flight:
        logger.warning("[interactive_cleanup_incomplete] %s", proof)
        return
    raise InteractiveTurnError("interactive_cleanup_incomplete", f"the client's cleanup is incomplete: {proof}")


class _ClaudeReader:
    """What the task turn asks of Claude's store (N5, N6, N9): the pinned session's transcript, read from a byte
    cursor, and the registry file of the client's process. A reader for another CLI answers the same questions with
    the same methods (design, "The Codex Client: What It Shares With Claude's And What Is Its Own")."""

    def __init__(self, env: Mapping[str, str], session_id: str, _cwd: Path | None = None,
                 _since: float | None = None) -> None:
        self.env, self.session_id = env, session_id
        self.path: Path | None = None
        self.rows: list[dict] = []
        self.cursor = 0
        self.idle_since: float | None = None
        self.last_registry: tuple[str | None, object] = (None, None)
        self.recorded_path: Path | None = None

    def read(self, group: int) -> None:
        """Read what is new in the transcript, whether or not the client lives. The pinned id names the transcript,
        so Claude's read needs no `group` (the client's process group); a reader that claims its session from the
        client's processes does."""
        try:
            self.path = self.path or claude_transcript(self.env, self.session_id)
            if self.path is not None:
                rows, self.cursor = read_complete_lines(self.path, self.cursor)
                self.rows += rows
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def read_live(self, group: int, now: float) -> None:
        """Read only while the client lives: the CLI removes the file when it ends (N6)."""
        registry = read_claude_registry(self.env, group)
        if registry.state == "present":
            self.last_registry = (registry.session_id, registry.status)
        if self.last_registry == (self.session_id, "idle") and registry.state == "present":
            self.idle_since = self.idle_since if self.idle_since is not None else now
        else:
            self.idle_since = None

    def taken(self) -> bool:
        """Whether the client has taken the task, by the reads so far while it lives."""
        return self.path is not None

    def refused(self) -> bool:
        """Whether the client shows something the runtime never answers: Claude's client shows nothing so."""
        return False

    def taken_after_end(self) -> bool:
        """Whether the client took the task, looked up in the store once it has ended; a store it cannot look in
        raises `InteractiveTurnError` (`interactive_store_unreadable`)."""
        try:
            return claude_transcript(self.env, self.session_id) is not None
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def switched(self) -> bool:
        """Whether the client has left the pinned session (`/clear`, `/resume`)."""
        return self.last_registry[0] not in (None, self.session_id)

    def restart_quiet(self) -> None:
        """A hold restarts the quiet window's clock."""
        self.idle_since = None

    def quiet(self, now: float) -> bool:
        """An end marker after the task's prompt row, and the registry `idle` for the whole quiet window."""
        return claude_turn_facts(self.rows).ended and self.idle_since is not None and now - self.idle_since >= QUIET_SEC

    def ended_before_exit(self) -> bool:
        """Whether a client that exited had ended its turn, by the rule's last reads."""
        return claude_turn_facts(self.rows).ended and self.last_registry == (self.session_id, "idle")

    def typed_lines(self) -> tuple[str, ...]:
        """The texts of the lines a person submitted after the task's prompt row, by the reads so far (N9)."""
        return claude_turn_facts(self.rows).typed_lines

    def session_file(self) -> Path | None:
        """The file `session.jsonl` copies, None when there is none; `facts` reads it after the copy."""
        self.recorded_path = claude_transcript(self.env, self.session_id)
        return self.recorded_path

    def identity(self) -> dict:
        """The record's facts that need no read of the transcript: the session id and the last registry `sessionId`
        and `status` the poll saw."""
        return {"session_id": self.session_id,
                "registry": {"session_id": self.last_registry[0], "status": self.last_registry[1]}}

    def facts(self) -> dict:
        """The record's facts (N9), asked after the copy: `identity`, and the typed and peer counts and the models of
        the complete lines of the file `session_file` named; raises `NativeStoreError`."""
        facts = claude_turn_facts([] if self.recorded_path is None else read_complete_lines(self.recorded_path)[0])
        return {**self.identity(), "typed": facts.typed, "peer": facts.peer, "models": list(facts.models)}

    # What `agy`'s client needs beyond the seven questions (design AG11), answered with nothing.
    tui_env: Mapping[str, str] = {}

    @staticmethod
    def tui_command(command: tuple[str, ...], _cwd: Path) -> tuple[str, ...]:
        """The launch row as resolved: nothing is added for this client."""
        return command

    @staticmethod
    def headless_reason(env: Mapping[str, str], timeout_sec) -> str | None:
        """A reason of its own to run headless, asked before the reservation: none."""
        return None

    def started(self, pane, attempt: Path, note: Callable[[str], None], say: Callable[[str], None]) -> None:
        """Told the started pane: nothing to do with it."""

    def not_taken_detail(self) -> str:
        """The console line's sentence when the task was not taken: the code's own."""
        return ""


# The Codex session ids this run's readers have claimed (N5's check before a headless run leaves them out); a
# parallel map's items add to it from their own threads.
_CLAIMED: set[str] = set()
_CLAIMED_LOCK = threading.Lock()


class _CodexReader:
    """What the task turn asks of Codex's store (N5, N6, N9). No id is pinned: the reader claims the one root rollout
    that the processes of the client's session hold open, pins those processes, and from then on reads the rollouts
    they hold, each from a byte cursor of its own. The session's threads are the held rollouts whose `session_id` is
    the claimed id, and every thread a `SubAgentActivity` item names. `cwd` is the launch directory and `since` the
    wall-clock time just before the client's start, for the check once the client has ended."""

    def __init__(self, env: Mapping[str, str], session_id: str | None, cwd: Path, since: float) -> None:
        self.env, self.cwd, self.since = env, cwd, since
        self.session_id: str | None = None      # the claimed rollout's id
        self.path: Path | None = None           # the claimed rollout
        self.pids: frozenset[int] = frozenset()
        self.held: frozenset[Path] = frozenset()
        self.rows: dict[Path, list[dict]] = {}
        self.cursors: dict[Path, int] = {}
        self.threads: dict[Path, object] = {}   # each rollout read: its `CodexThreadFacts`, None before a full line
        self.new: set[Path] = set()             # the rollouts that had new lines in the last read
        self.left = False
        self.held_any = False                   # whether the session was ever seen holding a rollout
        self.logged: set[Path] = set()
        self.rest_since: float | None = None

    def read(self, group: int) -> None:
        """Read what is new in the rollouts the client's session holds: before the claim, those of every process of
        session `group` (the pane leader's pid), after it those of the pinned processes only. The claimed session's
        rollouts are read again also once nobody holds them, so an end written just before the client went is seen;
        another rollout is read only while it is held."""
        try:
            holders = codex_held_rollouts(self.env, group)
            if self.path is not None:
                holders = {pid: paths for pid, paths in holders.items() if pid in self.pids}
            self.held = frozenset(path for paths in holders.values() for path in paths)
            self.held_any = self.held_any or bool(self.held)
            session = {path for path in self.threads if self._of_session(path)}
            self.new = {path for path in self.held | session if self._read_lines(path)}
            if self.path is None:
                self._claim(holders)
            else:
                self._check_held()
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def _read_lines(self, path: Path) -> bool:
        rows, self.cursors[path] = read_complete_lines(path, self.cursors.get(path, 0))
        if rows or path not in self.threads:
            self.rows[path] = self.rows.get(path, []) + rows
            self.threads[path] = codex_thread_facts(path, self.rows[path])
        return bool(rows)

    def _claim(self, holders: Mapping[int, frozenset[Path]]) -> None:
        """N6: exactly one root rollout held by the session is the claim; two have left it before any claim."""
        roots = [path for path in self.held if self.threads[path] is not None and self.threads[path].root]
        if len(roots) > 1:
            self.left = True
        elif roots:
            self.path, self.session_id = roots[0], self.threads[roots[0]].id
            self.pids = frozenset(pid for pid, paths in holders.items() if self.path in paths)
            self.held = frozenset(path for pid in self.pids for path in holders[pid])
            with _CLAIMED_LOCK:
                _CLAIMED.add(self.session_id)

    def _check_held(self) -> None:
        """A pinned process holding a root of another id has left the session (`/new`, a resume, a fork); a rollout
        that is neither of the session nor a root is logged once and otherwise left alone."""
        for path in self.held:
            facts = self.threads[path]
            if facts is None or facts.session_id == self.session_id:
                continue
            if facts.root:
                self.left = True
            elif path not in self.logged:
                self.logged.add(path)
                logger.warning("[interactive_rollout_ignored] %s is held by the client but is no thread of session %s",
                               path, self.session_id)

    def _rests(self, live: bool) -> bool:
        """N5's first two conditions: the task's turn has an end, and every thread of the session is at rest: the
        claimed rollout and the session's other rollouts (those the pinned processes hold when `live`, else every
        one read), with each thread a `SubAgentActivity` item names among them."""
        if self.path is None:
            return False
        session = {path: facts for path, facts in self.threads.items()
                   if facts is not None and facts.session_id == self.session_id}
        named = {thread for facts in session.values() for thread in facts.named_threads}
        resting = {facts.id: facts.at_rest for path, facts in session.items() if not live or path in self.held}
        return (session[self.path].task_ended and self.session_id in resting and all(resting.values())
                and named <= resting.keys())

    def read_live(self, group: int, now: float) -> None:
        """The quiet window's clock: it runs while the session is at rest, and a new line of the session starts it
        again."""
        if not self._rests(live=True):
            self.rest_since = None
        elif self.rest_since is None or any(self._of_session(path) for path in self.new):
            self.rest_since = now

    def _of_session(self, path: Path) -> bool:
        facts = self.threads.get(path)
        return facts is not None and facts.session_id == self.session_id

    def taken(self) -> bool:
        """Whether the client has taken the task: a rollout is claimed, or two roots were held before a claim."""
        return self.path is not None or self.left

    def refused(self) -> bool:
        """Whether the client shows something the runtime never answers: the Codex client shows nothing so."""
        return False

    def taken_after_end(self) -> bool:
        """Whether the client may have taken the task, once it has ended (N5, the check before a headless run): a
        claim, a rollout the client's session was seen holding, or a root TUI rollout of the launch directory created
        since the client's start that no live process with a terminal holds and this run has not claimed; a store it
        cannot look in raises `InteractiveTurnError` (`interactive_store_unreadable`)."""
        if self.path is not None or self.held_any:      # a held rollout with no complete line may be the task's
            return True
        with _CLAIMED_LOCK:
            claimed = set(_CLAIMED)
        try:
            return bool(codex_rollouts_created_since(self.env, self.cwd, self.since, claimed))
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def switched(self) -> bool:
        """Whether the client has left the claimed session."""
        return self.left

    def restart_quiet(self) -> None:
        """A hold restarts the quiet window's clock."""
        self.rest_since = None

    def quiet(self, now: float) -> bool:
        """The task's turn ended and every thread at rest for the whole quiet window, with no new line in it."""
        return self.rest_since is not None and now - self.rest_since >= QUIET_SEC

    def ended_before_exit(self) -> bool:
        """Whether a client that exited had ended its turn, by every rollout of the session read."""
        return self._rests(live=False)

    def typed_lines(self) -> tuple[str, ...]:
        """The texts of the claimed rollout's `UserMessage` items after the task's, by the reads so far (N9)."""
        facts = self.threads.get(self.path) if self.path is not None else None
        return facts.typed_lines if facts is not None else ()

    def session_file(self) -> Path | None:
        """The claimed rollout, None when nothing was claimed; `facts` reads it after the copy."""
        return self.path

    def identity(self) -> dict:
        """The record's facts that need no read of the rollout: the claimed id."""
        return {"session_id": self.session_id}

    def facts(self) -> dict:
        """The record's facts (N9), asked after the copy: the claimed id, the `UserMessage` items after the task's
        (`typed`), no peer and the models of the `turn_context` lines, over the claimed rollout's complete lines;
        raises `NativeStoreError`."""
        facts = codex_thread_facts(self.path, read_complete_lines(self.path)[0]) if self.path is not None else None
        return {**self.identity(), "typed": len(facts.typed_lines) if facts else 0, "peer": 0,
                "models": list(facts.models) if facts else []}

    # What `agy`'s client needs beyond the seven questions (design AG11), answered with nothing.
    tui_env: Mapping[str, str] = {}

    @staticmethod
    def tui_command(command: tuple[str, ...], _cwd: Path) -> tuple[str, ...]:
        """The launch row as resolved: nothing is added for this client."""
        return command

    @staticmethod
    def headless_reason(env: Mapping[str, str], timeout_sec) -> str | None:
        """A reason of its own to run headless, asked before the reservation: none."""
        return None

    def started(self, pane, attempt: Path, note: Callable[[str], None], say: Callable[[str], None]) -> None:
        """Told the started pane: nothing to do with it."""

    def not_taken_detail(self) -> str:
        """The console line's sentence when the task was not taken: the code's own."""
        return ""


# The `agy` status filter's package root, put on its `PYTHONPATH` so it runs the same orchestrator as the turn.
_ROOT = Path(orchestrator.__file__).resolve().parent.parent
_STATUS_FILTER = "orchestrator.providers.native_store_agy"
AGY_SIGN_IN = "agy waits for a sign-in: run `agy` once in a terminal and sign in, then resume the run"
_AGY_STATES = frozenset({"working", "idle", "done", "blocked"})


def _tmux_on(socket: Path, *args: str) -> subprocess.CompletedProcess | None:
    """A tmux command on a private server; None when it times out or cannot run."""
    try:
        return subprocess.run(["tmux", "-S", str(socket), *args], capture_output=True, text=True,
                              timeout=ADAPTER_BOUND_SEC)
    except (subprocess.TimeoutExpired, OSError):
        return None


class _AgyReader:
    """What the task turn asks of an `agy` client (design AG1 to AG9, AG11). No id is pinned: before the start the
    reader lists `conversations/` and records `agy --version` (`AGY_FORK_BOUNDS.version` seconds at most); the claim is
    the one conversation, a canonical UUID new since that listing, whose presence lock the pane wrapper's one child
    holds (AG2). Told the pane (`started`), it pipes the pane's output into the status filter
    (`interactive-status.jsonl` in the attempt directory) and, until the claim, looks at the pane for the trust
    dialog: on sight it answers `refused`, and the loop ends the turn as not taken through the shared hang-up; nothing
    is ever typed.

    The end rule (AG3): the last status that is not `idle` reads `done` while the pane is still piped, the claimed
    transcript ends on a reply, `C`'s index row reads idle and fully idle, and the client still holds `C`'s lock (and
    no other), at every poll for the quiet window. A stalled condition writes its notice once a turn, to `activity.txt`
    and the console. The index is read over one read-only connection, opened at the claim and closed when the session
    file is asked for (the client has ended by then)."""

    tui_env: Mapping[str, str] = AGY_INTERACTIVE_ENV

    @staticmethod
    def tui_command(command: tuple[str, ...], cwd: Path) -> tuple[str, ...]:
        """The row with the launch directory trusted for the TUI's session only (`--settings`, AG1), before `-i`:
        the task stays the last word, and nothing is written to the owner's settings."""
        return (*command[:-2], "--settings", agy_trust_settings(cwd), *command[-2:])

    def __init__(self, env: Mapping[str, str], _session_id: str | None, cwd: Path, _since: float) -> None:
        self.env, self.cwd, self.home = env, cwd, agy_home(env)
        self.listing = _names(self.home / "conversations")
        self.version = _version(env, cwd, AGY_FORK_BOUNDS.version)
        self.session_id: str | None = None
        self.index: AgyIndex | None = None
        self.rows: list[dict] = []
        self.position = None
        self.turn = agy_turn_facts([])
        self.inputs_seen = False                # a user input was read, before any rewrite of the transcript
        self.row = AgyIndexRow("missing")
        self.held: frozenset[str] = frozenset()
        self.left = self.dialog = False
        self.pane = self.status_path = self.recorded = None
        self.note = self.say = None
        self.cursor = 0
        self.last = self.done = None        # the last status, and the last whose state is not `idle`
        self.changed = self.done_since = self.claimed_at = self.over_since = None      # monotonic times
        self.piped = True
        self.noticed: set[str] = set()

    @staticmethod
    def headless_reason(env: Mapping[str, str], timeout_sec) -> str | None:
        """Asked before the reservation: no `:timeout-sec` (a rule that stalls would hold the call for ever), or a
        conversation index that is missing, lacks the columns the turn reads, or is still unreadable after about a
        second (`agy_index_supported`, AG4)."""
        if timeout_sec is None:
            return "interactive_no_timeout"
        try:
            supported = agy_index_supported(agy_home(env))
        except NativeStoreError:
            supported = False
        return None if supported else "interactive_store_unsupported"

    def started(self, pane, attempt: Path, note: Callable[[str], None], say: Callable[[str], None]) -> None:
        """Pipe the started pane's output into the status filter; a pipe that fails reads as not piped. The job runs
        in the tmux server's start directory, so the interpreter is started with `-P` (Python 3.11 or later) and finds
        the filter only on `PYTHONPATH`; each `#` is doubled, as tmux expands it in the command."""
        self.pane, self.note, self.say = pane, note, say
        self.status_path = attempt / "interactive-status.jsonl"
        command = f"PYTHONPATH={shlex.quote(str(_ROOT))} " + shlex.join(      # `-P`: not the job's directory first
            [sys.executable, "-P", "-m", _STATUS_FILTER, str(self.status_path)])
        _tmux_on(pane.socket_path, "pipe-pane", "-O", "-t", pane.target, command.replace("#", "##"))

    def read(self, group: int) -> None:
        """The lock the wrapper's one child holds (`group` is the wrapper's pid), the claim or the switch, the claimed
        transcript's new lines, its index row and the new statuses, whether or not the client lives."""
        try:
            held = agy_held_conversations(self.home, group)
            if self.session_id is None:
                self._claim(held)
            else:
                self.held, self.left = held, self.left or bool(held - {self.session_id})
            if self.session_id is not None:
                self.rows, self.position = read_agy_transcript(agy_transcript(self.home, self.session_id), self.rows,
                                                               self.position)
                self.turn, self.row = agy_turn_facts(self.rows), self.index.row(self.session_id)
                self.inputs_seen = self.inputs_seen or self.turn.taken
            self._read_statuses()
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def _claim(self, held: frozenset[str]) -> None:
        new = sorted(held_id for held_id in held if _UUID.fullmatch(held_id) and f"{held_id}.db" not in self.listing
                     and (self.home / "conversations" / f"{held_id}.db").exists())
        if len(new) > 1:
            raise InteractiveTurnError("interactive_session_ambiguous", f"evaluated provider failed: the client holds "
                                       f"the locks of {len(new)} new conversations")
        if new:
            self.session_id, self.held, self.claimed_at = new[0], held, time.monotonic()
            self.index = AgyIndex(self.home)
        elif not self.dialog and self._dialog_shown():     # refused, never answered: the loop hangs the client up
            self.dialog = True

    def _dialog_shown(self) -> bool:
        captured = _tmux_on(self.pane.socket_path, "capture-pane", "-p", "-J", "-t", self.pane.target)
        return captured is not None and captured.returncode == 0 and any(TRUST in row for row in _rows(captured.stdout))

    def _read_statuses(self) -> None:
        statuses, self.cursor = read_agy_statuses(self.status_path, self.cursor)
        if not statuses:
            return
        now, was_done = time.monotonic(), self._done()
        if statuses[-1] != self.last:
            self.changed = now
        self.last, self.done = statuses[-1], last_not_idle([self.done, *statuses])
        if self._done() and not was_done:
            self.done_since = now

    def _done(self) -> bool:
        """The last status whose state is not `idle` reads `done`: an `idle` after a done leaves it so."""
        return self.done is not None and self.done.state == "done"

    def read_live(self, group: int, now: float) -> None:
        """Whether the pane is still piped (else the status is unknown), the quiet window's clock, and the notices."""
        piped = _tmux_on(self.pane.socket_path, "display-message", "-p", "-t", self.pane.target, "#{pane_pipe}")
        self.piped = piped is not None and piped.returncode == 0 and piped.stdout.strip() == "1"
        objections = self._objections()
        if objections:
            self.over_since = None
        elif self.over_since is None:
            self.over_since = now
        for code, sentence in self._stalled(now, objections):
            if code not in self.noticed:
                self.noticed.add(code)
                line = (f"[{code}] Interactive task turn: {sentence} (agy {self.version or 'version unknown'}; the "
                        f"turn was last checked against agy {AGY_INTERACTIVE_VERIFIED})")
                self.note(line)
                self.say(line)

    def _objections(self) -> tuple[str, ...]:
        """The conditions of the end rule that do not hold now, by name."""
        return tuple(name for name, holds in (
            ("status", self.piped and self._done()), ("transcript", self._transcript_ends()),
            ("index", self.row.idle and self.row.fully_idle),
            ("lock", self.session_id in self.held and not self.left)) if not holds)

    def _transcript_ends(self) -> bool:
        """Condition 2: the transcript ends on a reply, or, compacted after the task's input was seen, it ends so
        after its first `CHECKPOINT` row."""
        return self.turn.ends_on_reply or (self.inputs_seen and self.turn.ends_after_checkpoint)

    def _stalled(self, now: float, objections: tuple[str, ...]) -> list[tuple[str, str]]:
        """The notices of a stalled rule due now (AG3), each with its sentence."""
        stood = self.changed is not None and now - self.changed >= NOTICE_SEC
        state, kind = (None, None) if self.last is None else (self.last.state, self.last.kind)
        witnesses = [name for name in objections if name in ("transcript", "index")]
        due = [("interactive_status_unseen", self.last is None and now - self.claimed_at >= NOTICE_SEC,
                "agy has written no terminal status since the claim; the call waits until its timeout"),
               ("interactive_status_unpiped", not self.piped,
                "the pane is no longer piped to the status filter, so the status is unknown until the timeout"),
               ("interactive_status_blocked", stood and state == "blocked", _blocked(kind)),
               ("interactive_status_unknown", stood and self.last is not None and state not in _AGY_STATES,
                f"agy reports the state {state!r}, which the end rule does not know; the call waits"),
               ("interactive_status_held", self._done() and witnesses and now - self.done_since >= NOTICE_SEC,
                f"agy reports done, and the {' and the '.join(witnesses)} still objects")]
        return [(code, sentence) for code, now_due, sentence in due if now_due]

    def taken(self) -> bool:
        """Whether the client has taken the task: a claimed conversation whose transcript has held a user input
        (once taken, a transcript the CLI rewrites shorter does not make it untaken)."""
        return self.session_id is not None and self.inputs_seen

    def refused(self) -> bool:
        """Whether the client shows the trust dialog, which the runtime never answers: the turn ends now, not taken,
        through the shared hang-up."""
        return self.dialog

    def taken_after_end(self) -> bool:
        """Whether the client may have taken the task, once it has ended (AG2, the check before a headless run): a
        claimed conversation (the lock comes before the prompt is stored, and its rows land late), or a conversation
        new since the listing whose transcript holds a user input and whose index row names the launch directory; a
        store it cannot look in raises `InteractiveTurnError`."""
        if self.session_id is not None or self.taken():
            return True
        index = self.index or AgyIndex(self.home)
        try:
            return bool(agy_new_taken(self.home, self.listing, self.cwd, index))
        except NativeStoreError as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error
        finally:
            if index is not self.index:
                index.close()

    def switched(self) -> bool:
        """Whether the client's process has held another conversation's lock since the claim (AG7)."""
        return self.left

    def restart_quiet(self) -> None:
        """A hold restarts the quiet window's clock."""
        self.over_since = None

    def quiet(self, now: float) -> bool:
        """Every condition of the end rule held at every poll for the whole quiet window."""
        return self.over_since is not None and now - self.over_since >= QUIET_SEC

    def ended_before_exit(self) -> bool:
        """Whether a client that exited had ended its turn, by the rule's conditions at the last reads: all but the
        lock, which no ended client holds, and no switch."""
        return not self.left and set(self._objections()) <= {"lock"}

    @staticmethod
    def typed_lines() -> tuple[str, ...]:
        """No texts: a typed `USER_INPUT` row's `content` is the line inside text the CLI adds, whose end is not
        established, so no line is shown (the record still counts them, N9)."""
        return ()

    def session_file(self) -> Path | None:
        """`transcript_full.jsonl`, else `transcript.jsonl`, of the claimed conversation (AG9); None when there is
        none. The client has ended: the index's connection is closed."""
        if self.index is not None:
            self.index.close()
        self.recorded = None if self.session_id is None else agy_session_source(self.home, self.session_id)
        return self.recorded

    def identity(self) -> dict:
        """The record's facts that need no read of the transcript: the claimed id, the `state` and `kind` of the last
        status, the last index row the poll saw, and the version."""
        return {"session_id": self.session_id,
                "status": None if self.last is None else {"state": self.last.state, "kind": self.last.kind},
                "index": {"status": self.row.status, "not_fully_idle": self.row.not_fully_idle},
                "agy_version": self.version}

    def facts(self) -> dict:
        """The record's facts (AG9), asked after the copy: `identity`, the typed lines after the task's, no peer and
        the models, over the copied file's complete lines; raises `NativeStoreError`."""
        facts = agy_turn_facts(read_agy_transcript(self.recorded)[0] if self.recorded is not None else [])
        return {**self.identity(), "typed": facts.typed, "peer": 0, "models": list(facts.models)}

    def not_taken_detail(self) -> str:
        """The console line's sentence when the task was not taken: the trust dialog refused, or a sign-in."""
        if self.dialog:
            return (f"agy asks whether to trust {self.cwd}: open `agy` once in that directory and answer it there, "
                    "so later runs can use its terminal")
        if self.last is not None and (self.last.state, self.last.kind) == ("blocked", "auth"):
            return AGY_SIGN_IN
        return ""


def _blocked(kind: str | None) -> str:
    if kind == "question":
        return "agy asks a question (kind question): answer it in the terminal (the attach line above), or the call " \
               "waits until its timeout"
    if kind == "auth":
        return "agy wants a sign-in (kind auth); the call waits until its timeout"
    return f"agy is blocked (kind {kind}); the call waits until its timeout"


class _PiReader(_ClaudeReader):
    """Pinned Pi TUI: explicit lifecycle settlement plus a checked native session head.

    The 0600 lifecycle artifact survives hang-up so the last start cannot be lost before fallback's uptake check.
    No terminal text, reasoning, tool arguments or tool results establish readiness.
    """

    def __init__(self, env: Mapping[str, str], session_id: str, _cwd: Path, _since: float) -> None:
        super().__init__(env, session_id)
        self.store = PiNativeStore()
        self.events: Path | None = None
        self.event_cursor = 0
        self.started_task = self.settled = self.left = False
        self.native_complete = False
        self.tui_env = {}

    def prepare(self, attempt: Path) -> None:
        self.events = attempt / "interactive-events.jsonl"
        descriptor = os.open(self.events, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)
        self.tui_env = {"ORCHESTRATOR_PI_INTERACTIVE_EVENTS": str(self.events)}

    @staticmethod
    def tui_command(command: tuple[str, ...], _cwd: Path) -> tuple[str, ...]:
        return (*command, "--session-dir", str(pi_session_root()))

    @staticmethod
    def headless_reason(env: Mapping[str, str], timeout_sec) -> str | None:
        return "interactive_no_timeout" if timeout_sec is None else None

    def _events(self) -> None:
        rows, self.event_cursor = read_complete_lines(self.events, self.event_cursor)
        for row in rows:
            if row.get("version") != 1 or row.get("kind") not in {
                    "session_start", "start", "busy", "settled", "session_shutdown", "session_tree"}:
                raise NativeStoreError("Pi interactive lifecycle version or event is unsupported")
            self.left = self.left or row.get("session_id") != self.session_id or row["kind"] == "session_tree"
            if row["kind"] in {"session_start", "session_shutdown"}:
                self.left = self.left or row.get("reason") in {"new", "resume", "fork"}
            if row["kind"] in {"start", "busy"}:
                self.started_task = self.started_task or row["kind"] == "start"
                self.settled = False
                self.idle_since = None
            elif row["kind"] == "settled":
                self.settled = row.get("idle") is True and row.get("pending") is False
            self._check_event_path(row)

    def _check_event_path(self, row: dict) -> None:
        if row.get("file") is not None and not self.left:
            located = self.store.locate(self.session_id)
            if located.path is not None and Path(row["file"]).absolute() != located.path.absolute():
                raise NativeStoreError("Pi interactive lifecycle and native session paths differ")

    def read(self, group: int) -> None:
        try:
            self._events()
            located = self.store.locate(self.session_id)
            if located.ambiguous:
                raise NativeStoreError("Pi interactive session UUID is ambiguous")
            if located.path is not None:
                if self.path is not None and self.path != located.path:
                    raise NativeStoreError("Pi interactive session path changed")
                self.path = located.path
                rows, self.cursor = read_complete_lines(self.path, self.cursor)
                self.rows += rows
                if rows:
                    self.idle_since = None
            self.native_complete = False
            if self.path is not None and self.settled and self.path.stat().st_size == self.cursor:
                head = self.store.head(self.path)
                if head.locator != self.session_id:
                    raise NativeStoreError("Pi interactive native session identity differs")
                self.native_complete = head.position is not None and not head.open_turn
        except (NativeStoreError, OSError, TypeError, ValueError) as error:
            raise InteractiveTurnError("interactive_store_unreadable", str(error)) from error

    def read_live(self, group: int, now: float) -> None:
        if self._ended():
            self.idle_since = now if self.idle_since is None else self.idle_since
        else:
            self.idle_since = None

    def _ended(self) -> bool:
        return self.started_task and self.settled and self.native_complete and not self.left

    def taken(self) -> bool:
        return self.started_task

    def taken_after_end(self) -> bool:
        self.read(0)
        return self.started_task or self.path is not None

    def switched(self) -> bool:
        return self.left

    def quiet(self, now: float) -> bool:
        return self._ended() and self.idle_since is not None and now - self.idle_since >= QUIET_SEC

    def ended_before_exit(self) -> bool:
        return self._ended()

    def typed_lines(self) -> tuple[str, ...]:
        return tuple(_submitted_text(row) for row in self.rows if row.get("type") == "message"
                     and isinstance(row.get("message"), dict) and row["message"].get("role") == "user")[1:]

    def session_file(self) -> Path | None:
        located = self.store.locate(self.session_id)
        if located.ambiguous:
            raise NativeStoreError("Pi interactive session UUID is ambiguous")
        self.path = located.path
        if self.path is not None:
            self.rows, self.cursor = read_complete_lines(self.path)
        return self.path

    def identity(self) -> dict:
        return {"session_id": self.session_id, "settled": self.settled}

    def facts(self) -> dict:
        models = dict.fromkeys(row["message"]["model"] for row in self.rows if row.get("type") == "message"
                               and isinstance(row.get("message"), dict) and row["message"].get("role") == "assistant"
                               and isinstance(row["message"].get("model"), str))
        return {**self.identity(), "typed": len(self.typed_lines()), "peer": 0, "models": list(models)}


# The reader of each interactive launch row, by the row's first word, made with the client's environment, the
# pinned id (None for a row that pins none), the launch directory and the wall-clock time just before the start.
_READERS = {"claude": _ClaudeReader, "codex": _CodexReader, "agy": _AgyReader, "pi": _PiReader}


class _Watch:
    """The end rule's poll (N5): the reader's store and the hold, never the pane's text."""

    def __init__(self, adapter, handle, reader, deadline, note, cancelled) -> None:
        self.adapter, self.handle, self.reader = adapter, handle, reader
        self.deadline, self.note, self.cancelled = deadline, note, cancelled
        self.group = adapter.client_process_group()
        self.grace_from = time.monotonic()      # the start grace counts from here: the start, or a hold's release
        self.held = False
        self.hold_unknown = False
        self.shown = 0          # the typed lines already appended to `activity.txt`

    @property
    def session_id(self) -> str | None:
        """The reader's session id."""
        return self.reader.session_id

    def run(self) -> str:
        """`idle` once the turn has ended, `not_taken` when the client did not take the task."""
        while (ended := self.poll()) is None:
            time.sleep(POLL_SEC)
        return ended

    def poll(self) -> str | None:
        now = time.monotonic()
        if self.cancelled():        # the run's signal, latched for a call off the main thread (N11 P1)
            raise InteractiveTurnError("provider_exit_nonzero", "evaluated provider failed: the run was interrupted "
                                       "during the interactive task turn")
        if self.deadline is not None and now >= self.deadline:
            raise InteractiveTurnError("provider_timeout", "evaluated provider failed: the interactive task turn "
                                       "reached the call's timeout")
        self.reader.read(self.group)
        self._show_typed()
        if not self._client_alive():
            return self._exited()
        if not self.reader.taken():
            return self._before_taken(now)
        self.reader.read_live(self.group, now)
        held = self._held()
        if held:        # the quiet window starts again once the hold is released: a line typed just before a
            self.reader.restart_quiet()     # detach may reach the session after the detach
        if self.reader.switched() and not held:
            raise InteractiveTurnError("interactive_session_switched", "evaluated provider failed: the client moved "
                                       "to another session (/clear or /resume), so its task turn is not resumed")
        return "idle" if self.reader.quiet(now) and not held else None

    def _show_typed(self) -> None:
        """N9: each line a person submitted, once and in order, as `Operator (terminal): <text>` in `activity.txt`
        (`note` makes it one terminal-safe line, as an operator message's); a line with no text it can read (an image
        alone) is passed over, though `typed` still counts it."""
        lines = self.reader.typed_lines()
        for text in lines[self.shown:]:
            if text:
                self.note(f"Operator (terminal): {text}")
        self.shown = max(self.shown, len(lines))

    def _before_taken(self, now: float) -> str | None:
        """The start grace (N5): a dialog the reader refuses ends the turn at once, attached or not; a read-write
        client holds the grace, which starts again when it is released, as the quiet window does."""
        if self.reader.refused():
            return "not_taken"
        if self._held():
            self.grace_from = now
            return None
        return "not_taken" if now - self.grace_from >= START_GRACE_SEC else None

    def _client_alive(self) -> bool:
        try:
            status = self.adapter.probe_process_status(self.handle, deadline=time.monotonic() + ADAPTER_BOUND_SEC)
        except InteractiveTerminalError:
            return False
        return status.state == "running"

    def _exited(self) -> str:
        """The client ended by itself: not taken without a transcript, on to the contract once the turn had ended
        by the rule's last reads, else `interactive_client_exited` (N5)."""
        if not self.reader.taken():
            return "not_taken"
        if self.reader.ended_before_exit():
            return "idle"
        raise InteractiveTurnError("interactive_client_exited", "the client ended before its task turn did")

    def _held(self) -> bool:
        """Whether a read-write tmux client is attached to the private server (tmux state, not pane text; the server
        has one session, so a person who renames it still holds the turn); a notice when a hold starts and when it
        ends. A listing that fails or times out reads as held, noted once a turn."""
        listed = self._tmux("list-clients", "-F", "#{client_readonly} #{client_name}")
        if listed is None or listed.returncode != 0:    # unknown: held, never "nobody holds it"; the client's
            if not self.hold_unknown:                   # exit and the deadline still end the turn
                self.hold_unknown = True
                logger.warning("[interactive_hold_unknown] %s", None if listed is None else listed.stderr.strip())
                self.note(HOLD_UNKNOWN_NOTE)
            return True
        writers = [line.split(" ", 1)[1] for line in listed.stdout.splitlines() if line.startswith("0 ")]
        if writers and not self.held:
            for client in writers:      # a courtesy: whether it shows is not the turn's outcome
                self._tmux("display-message", "-c", client, "orc: the call goes on once you detach (C-b d)")
            self.note(HELD_NOTE)
        elif self.held and not writers:
            self.note(RELEASED_NOTE)
        self.held = bool(writers)
        return self.held

    def _tmux(self, *args: str) -> subprocess.CompletedProcess | None:
        """A tmux command on the private server; None when it times out or cannot run."""
        try:
            return subprocess.run(["tmux", "-S", str(self.handle.socket_path), *args], capture_output=True,
                                  text=True, timeout=ADAPTER_BOUND_SEC)
        except (subprocess.TimeoutExpired, OSError):
            return None
