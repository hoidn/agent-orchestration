"""The `agy` fork step (design provider_call_fork_session D9): fork a conversation through the TUI's `/fork`.

`agy` forks only in its TUI. The step opens `agy --conversation S` in a private tmux server, types `/fork`, waits
for the TUI to confirm, types `/exit`, and reads the fork's id `F` from the pair the TUI prints as it ends. It
makes no model request. The call then launches as a resume of `F` (`ProviderSessionRequest(RESUME, F)`).

All reading of the screen and all typing happen here: the tmux backend of `interactive_terminal` still never reads
pane text. The step reuses that module's private namespace (`reserve_recoverable`), its server and pane start and
its process status, and the cleanup calls `recover_failed` makes. Only the keys `/fork`, an Enter bound to the
vendor's `/fork` row, `/exit` and an Enter are ever typed, each only under the screen conditions below; every other
path ends the TUI by the cleanup's signals, which discard any text it did not submit.

The step is a sequence of awaited predicates (`_Tui.wait`), each given one screen look (`_Look`) and its bound. The
bounds are `Bounds` fields; the screens are those `agy` 1.5.20 showed by hand (L1), and the step ran unchanged on
`AGY_FORK_VERIFIED`. The store is read by file name only
(`$HOME/.gemini/antigravity-cli/conversations/<id>.db`); no vendor file is opened.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from types import SimpleNamespace
from typing import Any, Callable, Mapping

from . import _interactive_terminal_lifecycle as lifecycle
from .control import ProviderExecutionControl, live_invocation
from .interactive_terminal import (
    InteractiveTerminalError,
    InteractiveTerminalTurnQueueAdapter,
    _TmuxInteractiveTerminalBackend,
)
from .registry import AGY_FORK_TUI, AGY_FORK_VERIFIED

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Bounds:
    """Seconds each part of the step may take (design D9, "Timing"); tuned after a measured fork of a large source."""

    version: float = 5.0
    start: float = 30.0
    ready: float = 60.0
    menu: float = 5.0
    confirm: float = 120.0
    exit: float = 30.0
    pair: float = 2.0
    cleanup: float = 15.0


BOUNDS = Bounds()
POLL_SEC = 0.1
PANE_SIZE = "160x45"
READY_ROWS = 5
TRUST = "Do you trust the contents of this project?"


def agy_trust_settings(directory: Path) -> str:
    """The value of `--settings` that trusts `directory`, as an absolute real path, for the TUI's session only: the
    CLI then shows no trust dialog there and writes nothing to the owner's `settings.json` (the owner's choice,
    design provider_interactive_calls, open decision 1 (b); seen live, E11). JSON, so any name survives."""
    return json.dumps({"trustedWorkspaces": [os.path.realpath(directory)]})
MENU_ROW = "> /fork  Create a branch of the current conversation"
MENU_HINT = "↑/↓ Navigate · enter Select · tab Complete"
FORK_LINE = "> /fork"
EXIT_INPUT = "> /exit"
_EXIT_ROW = re.compile(r"> /exit(\s.*)?")     # a completion row for `/exit` itself, not a command that starts so
CONFIRMED = "Forked conversation."
EXIT_LINE = "Resume with -c (or command below):"
_EXIT_ID = re.compile(r"agy --conversation=(\S+)")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_DEAD_NOTICE = re.compile(r"Pane is dead \(.*\)$")      # tmux's remain-on-exit line, on a row of its own or not
_RULE = re.compile(r"─+")      # the horizontal rules that frame the input line
_SCREEN_REASONS = frozenset({"unexpected_screen", "fork_not_confirmed", "exit_not_seen", "no_fork_id"})


class AgyForkFailed(RuntimeError):
    """The step refused or failed; `reason` is design D9's (`trust_dialog`, `unexpected_screen`, ...). The message
    never quotes the screen, which shows the source's transcript."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(f"agy fork {reason}: {message}")


def agy_home() -> Path:
    """The home `agy` itself uses: `$HOME/.gemini/antigravity-cli`."""
    return Path.home() / ".gemini" / "antigravity-cli"


def source_stats(store: Path, session_id: str) -> dict[str, Any]:
    """The size and mtime of the conversation's `.db` and `-wal`, each null when absent (evidence, not a gate)."""
    stats: dict[str, Any] = {}
    for key, name in (("db", f"{session_id}.db"), ("wal", f"{session_id}.db-wal")):
        try:
            info = os.stat(store / name)
        except OSError:
            stats[key] = None
            continue
        stats[key] = {"size": info.st_size, "mtime": info.st_mtime}
    return stats


def fork(session_id: str, *, home: Path, cwd: Path, env: Mapping[str, str], transport_root: Path = Path("/tmp"),
         bounds: Bounds = BOUNDS) -> dict[str, Any]:
    """Fork conversation `session_id` (`S`) and return the `session_source.json` record naming the fork.

    `env` is the TUI's whole environment (the executor's launch environment: the template's `env_unset` applied,
    the result locator set); `cwd` the call's launch directory; `transport_root` where the private tmux namespace is
    reserved. Raises `AgyForkFailed`; on the main thread a run-ending signal (`RunSignal`) passes through. The TUI
    and its tmux server are ended on every path.
    """
    store = home / "conversations"
    version = _version(env, cwd, bounds.version)
    names = _names(store)
    before = source_stats(store, session_id)
    tui = _Tui(transport_root, env, bounds)
    try:
        try:
            tui.start(session_id, cwd)
        except BaseException:
            tui.close()         # nothing is registered yet: the control is bound only once the pane has started
            raise
        with live_invocation(tui.control):
            try:
                fork_id = _dialogue(tui, session_id, version, cwd)
            finally:
                _close_registered(tui)
    except (InteractiveTerminalError, subprocess.TimeoutExpired) as exc:
        raise AgyForkFailed("tmux_failed", f"a tmux command failed or timed out ({type(exc).__name__})") from exc
    _verify(fork_id, session_id, names, store, version)
    return {"cli": "agy", "session_id": session_id, "home": str(home), "agy_version": version,
            "source_before": before, "source_after": source_stats(store, session_id), "fork_id": fork_id}


def _close_registered(tui: "_Tui") -> None:
    """The cleanup while the step's control is registered, so a third run-ending signal during it still ends the
    TUI's group at once. A first signal that cuts it short leaves the reservation, and it runs once more; the second
    signal raises nothing, so that run is not cut short."""
    try:
        tui.close()
    finally:
        if tui.reservation is not None:
            tui.close()


def _version(env: Mapping[str, str], cwd: Path, bound: float) -> str | None:
    """`agy --version`'s output (no model request), or None when it fails or prints nothing usable."""
    try:
        done = subprocess.run(["agy", "--version"], cwd=cwd, env=dict(env), capture_output=True, timeout=bound,
                              check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = done.stdout.decode("utf-8", errors="replace").strip()
    return text if done.returncode == 0 and text and len(text) <= 200 and text.isprintable() else None


def _names(store: Path) -> frozenset[str]:
    try:
        return frozenset(os.listdir(store))
    except OSError:
        return frozenset()


def _dialogue(tui: "_Tui", session_id: str, version: str | None, cwd: Path) -> str:
    """Steps 3 to 7 of design D9: ready, `/fork`, its row and hint, Enter, the confirmation, `/exit`, the pair."""
    screen = _Screen(session_id, version, cwd)
    tui.wait(screen.ready, tui.bounds.ready, screen.refuse("unexpected_screen", "the TUI was not ready"))
    tui.type_literal("/fork")
    tui.wait(screen.menu, tui.bounds.menu,
             screen.refuse("unexpected_screen", "no completion row and hint for the vendor's /fork"))
    tui.press_enter()
    tui.wait(screen.confirmed, tui.bounds.confirm,
             screen.refuse("fork_not_confirmed", "the TUI did not confirm the fork"))
    tui.type_literal("/exit")
    tui.wait(screen.exit_typed, tui.bounds.menu,
             screen.refuse("unexpected_screen", "the screen after /exit is not one that Enter may exit"))
    tui.press_enter()
    tui.wait(screen.exited, tui.bounds.exit, screen.refuse("exit_not_seen", "the TUI did not exit"))
    return tui.wait(screen.pair, tui.bounds.pair,
                    screen.refuse("no_fork_id", "the TUI's last lines are not an exit line naming a conversation"))


def _below_last(rows: list[str], line: str) -> list[str] | None:
    """The rows below the last row that is exactly `line` (the input line), or None when there is none."""
    index = max((i for i, row in enumerate(rows) if row == line), default=None)
    return None if index is None else rows[index + 1:]


def _rows(captured: str) -> list[str]:
    """The rows of a capture as the predicates read them: tmux's dead-pane notice removed, surrounding spaces
    stripped, blank rows and rule rows (only `─`) dropped, so "directly below" is always about content rows."""
    rows = (_DEAD_NOTICE.sub("", row).strip() for row in captured.splitlines())
    return [row for row in rows if row and not _RULE.fullmatch(row)]


@dataclass(frozen=True)
class _Look:
    """One read of the pane: its rows (`capture-pane -p -J`, as `_rows` reads them) and
    its process state (`running`, `exited_pending`, `exited`, `missing`) with the TUI's status once exited."""

    rows: list[str]
    state: str
    status: int | None


class _Screen:
    """The screen conditions of design D9 as predicates of one look: None to keep waiting, a value when met; a
    refusal raises `AgyForkFailed`."""

    def __init__(self, session_id: str, version: str | None, cwd: Path) -> None:
        self.session_id, self.version, self.cwd = session_id, version, cwd
        self.previous: list[str] | None = None

    def refuse(self, reason: str, what: str) -> AgyForkFailed:
        if reason in _SCREEN_REASONS:
            what += (f" (agy {self.version or 'version unknown'}; the step was last verified against agy "
                     f"{AGY_FORK_VERIFIED}: run the live check again)")
        return AgyForkFailed(reason, what)

    def guard(self, look: _Look, reason: str, what: str) -> None:
        """Every predicate's first check: the trust dialog refuses on sight; then the TUI must still be running."""
        if any(TRUST in row for row in look.rows):
            raise AgyForkFailed("trust_dialog", f"agy asks whether to trust {self.cwd}: open `agy` once in that "
                                "directory and answer it there, then resume the run")
        if look.state != "running":
            raise self.refuse(reason, what)

    def ready(self, look: _Look) -> bool | None:
        """Step 3: within the last rows, an empty input line and the status line."""
        self.guard(look, "unexpected_screen", "the TUI ended before it was ready")
        tail = look.rows[-READY_ROWS:]
        return True if ">" in tail and any(row.startswith("? for shortcuts") for row in tail) else None

    def menu(self, look: _Look) -> bool | None:
        """Step 4: directly below the input line (the last row that is exactly `> /fork`), the vendor's completion
        row, selected, and its hint after it; no other selected row (`>`-led, the empty input line included) below
        the input line, so a menu quoted in the transcript never counts."""
        self.guard(look, "unexpected_screen", "the TUI ended while /fork was typed")
        below = _below_last(look.rows, FORK_LINE)
        if below is None or [row for row in below if row.startswith(">")] != below[:1]:
            return None
        return True if below[0].startswith(MENU_ROW) and MENU_HINT in below[1:] else None

    def confirmed(self, look: _Look) -> bool | None:
        """Step 5: the two rows directly below the last line that is exactly `> /fork` are the confirmation naming
        the source, and the first `>`-led row after them is the emptied input line `>`. A block from the transcript
        that a later turn follows never counts; one that ends the source's last screen does (see `specs/providers.md`,
        agy fork step 5)."""
        self.guard(look, "fork_not_confirmed", "the TUI ended before it confirmed the fork")
        below = _below_last(look.rows, FORK_LINE)
        if below is None:
            return None
        block = [row.removeprefix("⎿").strip() for row in below[:2]]
        later = [row for row in below[2:] if row.startswith(">")]
        return True if block == [CONFIRMED, f"To go back, use: /resume {self.session_id}"] and later[:1] == [">"] \
            else None

    def exit_typed(self, look: _Look) -> bool | None:
        """Before the Enter of step 6: the input line (the last row exactly `> /exit`) with either no selected row
        below it, or one selected row directly below it that is a completion row for `/exit` itself (the vendor
        shows `> /exit  Exit the CLI`). The screen must hold still across two looks, so a menu still being drawn is
        not pressed."""
        self.guard(look, "unexpected_screen", "the TUI ended while /exit was typed")
        below = _below_last(look.rows, EXIT_INPUT)
        settled, self.previous = look.rows == self.previous, look.rows
        if below is None or not settled:
            return None
        selected = [row for row in below if row.startswith(">")]
        return True if not selected or (selected == below[:1] and _EXIT_ROW.fullmatch(below[0])) else None

    def exited(self, look: _Look) -> bool | None:
        """Step 6: the TUI exited with status 0."""
        if any(TRUST in row for row in look.rows):
            self.guard(look, "exit_not_seen", "")
        if look.state == "exited":
            if look.status != 0:
                raise self.refuse("exit_not_seen", f"the TUI exited with status {look.status}")
            return True
        if look.state == "missing":
            raise self.refuse("exit_not_seen", "the pane is gone")
        return None

    def pair(self, look: _Look) -> str | None:
        """Step 7: the dead pane's last two rows (tmux's notice removed) are exactly the exit line and
        `agy --conversation=<id>`; returns the id."""
        if any(TRUST in row for row in look.rows):
            self.guard(look, "no_fork_id", "")
        match = _EXIT_ID.fullmatch(look.rows[-1]) if look.rows[-2:-1] == [EXIT_LINE] else None
        return None if match is None else match.group(1)


def _verify(fork_id: str, session_id: str, names: frozenset[str], store: Path, version: str | None) -> None:
    """The cross-checks of design D9 before any launch: a canonical UUID, not the source, a new `<F>.db`."""
    if not _UUID.fullmatch(fork_id):
        raise AgyForkFailed("no_fork_id", f"the exit line names {fork_id!r}, which is not a conversation id "
                            f"(agy {version or 'version unknown'})")
    if fork_id == session_id:
        raise AgyForkFailed("fork_is_source", f"the exit line names the source {session_id}, not a fork")
    if f"{fork_id}.db" in names or not (store / f"{fork_id}.db").exists():
        raise AgyForkFailed("fork_not_new", f"the exit line names {fork_id}, which is not a new conversation")


class _Tui:
    """The TUI in its private tmux server: start, look, type, and the cleanup by `recover_failed`'s calls."""

    def __init__(self, transport_root: Path, env: Mapping[str, str], bounds: Bounds) -> None:
        self.transport_root, self.env, self.bounds = Path(transport_root), dict(env), bounds
        self.control = ProviderExecutionControl()
        self.reservation = None
        self._cleanup_proved = False
        self.backend = _TmuxInteractiveTerminalBackend()
        self.target: str | None = None

    @property
    def socket(self) -> Path:
        return self.reservation.path / "tmux.sock"

    def start(self, session_id: str, cwd: Path) -> None:
        """Step 2: the namespace, the server with the launch's environment, one pane running exactly the TUI's
        argv; then the control bound to the pane's process-group leader (registered only after, by the caller)."""
        if shutil.which("tmux", path=self.env.get("PATH")) is None:
            raise AgyForkFailed("tmux_failed", "tmux is not on the PATH")
        self.reservation = InteractiveTerminalTurnQueueAdapter.reserve_recoverable(self.transport_root)
        deadline = time.monotonic() + self.bounds.start
        self.backend.bind_recoverable(self.reservation, deadline)
        # tmux gives a pane started from a detached client that client's `PATH`, not the server's environment, so
        # `env` sets the launch's own `PATH` before `agy` is looked up; the TUI's argv is then exactly the template's.
        argv = ["env", "PATH=" + self.env.get("PATH", os.defpath),
                *(session_id if word == "${SESSION_ID}" else word for word in AGY_FORK_TUI),
                "--settings", agy_trust_settings(cwd)]
        try:
            self.backend.start_server(self.socket, self.reservation.session, env=self.env,
                                      timeout_sec=deadline - time.monotonic())
            self._tmux("set-option", "-g", "default-size", PANE_SIZE)
            self.target = self.backend.start_pane(
                self.socket, self.reservation.session, argv, cwd=cwd,
                exit_status_path=self.reservation.path / "provider.exit-status",
                timeout_sec=deadline - time.monotonic())
            with lifecycle.opened(self.reservation) as files:
                client = lifecycle.record(self.reservation, files, "client.json")
        except Exception as exc:
            raise AgyForkFailed("tmux_failed", f"the TUI's tmux server or pane did not start ({exc})") from exc
        self.control.bind(SimpleNamespace(pid=client["leader_pid"]), client["pgid"])

    def _tmux(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        done = subprocess.run(["tmux", "-S", str(self.socket), *args], capture_output=True, check=False,
                              timeout=self.bounds.start)
        if done.returncode != 0:
            raise AgyForkFailed("tmux_failed", f"tmux {args[0]} exited {done.returncode}")
        return done

    def look(self) -> _Look:
        status = self.backend.pane_process_status(self.socket, self.target, timeout_sec=self.bounds.start)
        captured = self._tmux("capture-pane", "-p", "-J", "-t", self.target).stdout.decode("utf-8", "replace")
        return _Look(_rows(captured), status.state, status.return_code)

    def wait(self, predicate: Callable[[_Look], Any], bound: float, timeout: AgyForkFailed) -> Any:
        """Poll `predicate` on a fresh look until it returns a value, raises, or `bound` seconds pass. A
        cancellation latched on the control (a run-ending signal on a worker thread) ends the wait."""
        deadline = time.monotonic() + bound
        while True:
            if self.control.cancellation_requested:
                raise AgyForkFailed("interrupted", "the run is ending")
            value = predicate(self.look())
            if value is not None:
                return value
            if time.monotonic() >= deadline:
                raise timeout
            time.sleep(POLL_SEC)

    def type_literal(self, text: str) -> None:
        self._tmux("send-keys", "-t", self.target, "-l", text)

    def press_enter(self) -> None:
        self.backend.offer_keys(self.socket, self.target, ("ENTER",), timeout_sec=self.bounds.start)

    def close(self) -> None:
        """Step 8: SIGTERM to the TUI's group, SIGKILL after a short grace, the guarded kill of the server, and the
        proof that both are gone (`recover_failed`); then the namespace is removed. A signal during removal retries
        only that proved retirement, without probing a partially removed namespace."""
        if self.reservation is None:
            return
        reservation = self.reservation
        if not self._cleanup_proved:
            adapter = InteractiveTerminalTurnQueueAdapter(self.transport_root, socket_root=self.transport_root,
                                                          reservation=reservation, backend=self.backend)
            evidence = adapter.recover_failed(reservation, deadline=time.monotonic() + self.bounds.cleanup)
            if not evidence.cleanup_complete:
                self.reservation = None
                logger.warning("[agy_fork_cleanup_unproved] %s: %s", reservation.path, evidence.error_code)
                return
            self._cleanup_proved = True
        try:
            shutil.rmtree(reservation.path)
        except FileNotFoundError as exc:
            try:
                os.lstat(reservation.path)
            except FileNotFoundError:
                pass  # a prior interrupted removal already retired the namespace
            except OSError as stat_exc:
                logger.warning("[agy_fork_namespace_kept] %s: %s", reservation.path, stat_exc)
            else:
                logger.warning("[agy_fork_namespace_kept] %s: %s", reservation.path, exc)
        except OSError as exc:
            logger.warning("[agy_fork_namespace_kept] %s: %s", reservation.path, exc)
        self.reservation = None
        self._cleanup_proved = False
