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
import stat
import shutil
import subprocess
import time
from typing import Callable, Mapping
import uuid

from orchestrator.providers._interactive_terminal_lifecycle import trusted_reservation
from orchestrator.providers.adapters import BUNDLED, PI, owner_for_cli
from orchestrator.providers.control import live_invocation
from orchestrator.providers.interactive_terminal import InteractiveTerminalError, InteractiveTerminalTurnQueueAdapter
from orchestrator.providers.native_store import NativeStoreError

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

    def __init__(self, pgid: int, *, emergency_kill=None) -> None:
        self._pgid = pgid
        self.cancellation_requested = False
        if emergency_kill is not None:
            self.emergency_kill = emergency_kill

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
    cli = invocation.resolved_command[0]
    make_reader = owner_for_cli(cli).require().interactive_reader(cli)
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


class _PinnedReader:
    """State and default hooks for an interactive turn with a pinned session ID."""

    def __init__(self, env: Mapping[str, str], session_id: str, _cwd: Path | None = None,
                 _since: float | None = None) -> None:
        self.env, self.session_id = env, session_id
        self.path: Path | None = None
        self.rows: list[dict] = []
        self.cursor = 0
        self.idle_since: float | None = None
        self.recorded_path: Path | None = None

    def refused(self) -> bool:
        """Whether the client shows something the runtime never answers: default readers show nothing so."""
        return False

    def restart_quiet(self) -> None:
        """A hold restarts the quiet window's clock."""
        self.idle_since = None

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



def __getattr__(name: str):
    if name == "_READERS":
        return {cli: owner.require().interactive_reader(cli)
                for cli, owner in (("claude", BUNDLED), ("codex", BUNDLED), ("agy", BUNDLED), ("pi", PI))
                if owner.load() is not None}
    if name == "_PiReader":
        return PI.require().interactive_reader("pi")
    if name in {"_ClaudeReader", "_CodexReader", "_AgyReader", "AGY_SIGN_IN"}:
        from orchestrator.providers.bundled import interactive

        return getattr(interactive, name)
    raise AttributeError(name)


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
