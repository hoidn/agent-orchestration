"""Interactive Pi task-turn lifecycle and native-store evidence."""

import os
from pathlib import Path
from typing import Mapping

from orchestrator.workflow.evaluated import interactive_turns as runtime
from orchestrator.workflow.evaluated.interactive_turns import InteractiveTurnError, _PinnedReader

from ..native_store import NativeStoreError, read_complete_lines
from .store import PiNativeStore, _submitted_text, pi_session_root


class _PiReader(_PinnedReader):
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
        return self._ended() and self.idle_since is not None and now - self.idle_since >= runtime.QUIET_SEC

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
