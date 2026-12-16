"""Interactive task-turn evidence for full-only provider integrations."""

from __future__ import annotations

from pathlib import Path
import shlex
import subprocess
import sys
import threading
import time
from typing import Callable, Mapping

import orchestrator
from orchestrator.providers.agy_fork import (BOUNDS as AGY_FORK_BOUNDS, TRUST, _UUID, _names, _rows, _version,
                                             agy_trust_settings)
from orchestrator.providers.native_store import (NativeStoreError, claude_transcript, claude_turn_facts,
                                                 codex_held_rollouts, codex_rollouts_created_since,
                                                 codex_thread_facts, read_claude_registry, read_complete_lines)
from orchestrator.providers.native_store_agy import (AgyIndex, AgyIndexRow, agy_held_conversations, agy_home,
                                                     agy_index_supported, agy_new_taken, agy_session_source,
                                                     agy_transcript, agy_turn_facts, last_not_idle, read_agy_statuses,
                                                     read_agy_transcript)
from orchestrator.providers.registry import AGY_INTERACTIVE_ENV, AGY_INTERACTIVE_VERIFIED

from orchestrator.workflow.evaluated import interactive_turns as runtime
from orchestrator.workflow.evaluated.interactive_turns import InteractiveTurnError, _PinnedReader


class _ClaudeReader(_PinnedReader):
    """What the task turn asks of Claude's store (N5, N6, N9): the pinned session's transcript, read from a byte
    cursor, and the registry file of the client's process. A reader for another CLI answers the same questions with
    the same methods (design, "The Codex Client: What It Shares With Claude's And What Is Its Own")."""

    def __init__(self, env: Mapping[str, str], session_id: str, _cwd: Path | None = None,
                 _since: float | None = None) -> None:
        super().__init__(env, session_id)
        self.last_registry: tuple[str | None, object] = (None, None)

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

    def quiet(self, now: float) -> bool:
        """An end marker after the task's prompt row, and the registry `idle` for the whole quiet window."""
        return claude_turn_facts(self.rows).ended and self.idle_since is not None and now - self.idle_since >= runtime.QUIET_SEC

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
                runtime.logger.warning("[interactive_rollout_ignored] %s is held by the client but is no thread of session %s",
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
        return self.rest_since is not None and now - self.rest_since >= runtime.QUIET_SEC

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
                              timeout=runtime.ADAPTER_BOUND_SEC)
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
        stood = self.changed is not None and now - self.changed >= runtime.NOTICE_SEC
        state, kind = (None, None) if self.last is None else (self.last.state, self.last.kind)
        witnesses = [name for name in objections if name in ("transcript", "index")]
        due = [("interactive_status_unseen", self.last is None and now - self.claimed_at >= runtime.NOTICE_SEC,
                "agy has written no terminal status since the claim; the call waits until its timeout"),
               ("interactive_status_unpiped", not self.piped,
                "the pane is no longer piped to the status filter, so the status is unknown until the timeout"),
               ("interactive_status_blocked", stood and state == "blocked", _blocked(kind)),
               ("interactive_status_unknown", stood and self.last is not None and state not in _AGY_STATES,
                f"agy reports the state {state!r}, which the end rule does not know; the call waits"),
               ("interactive_status_held", self._done() and witnesses and now - self.done_since >= runtime.NOTICE_SEC,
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
        return self.over_since is not None and now - self.over_since >= runtime.QUIET_SEC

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
