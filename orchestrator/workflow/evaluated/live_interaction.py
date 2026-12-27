"""Checked identities and journal state shared by live interaction and replay."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .memo_reducer import JournalEntry


@dataclass(frozen=True, slots=True)
class TurnKey:
    run: str
    revision: str
    site: str
    activation: str
    attempt: int
    session_generation: int
    native_turn: str


@dataclass(frozen=True, slots=True)
class Steer:
    nonce: str
    text: str


@dataclass(frozen=True, slots=True)
class Decision:
    nonce: str
    disposition: str


Attempt = tuple[str, int]
RequestKey = tuple[TurnKey, str]


@dataclass(frozen=True, slots=True)
class RequestState:
    opened: JournalEntry
    generation: int = 0
    winner: str | None = None
    cancelled: bool = False

    @property
    def responder(self) -> str | None:
        route = self.opened.data["route"]
        return route[self.generation] if self.generation < len(route) else None


@dataclass(frozen=True, slots=True)
class ActionState:
    proposed: JournalEntry
    disposition: str = "proposed"
    decision: JournalEntry | None = None


@dataclass(slots=True)
class LiveMemo:
    run: str | None = field(default=None, compare=False, repr=False)
    journal_run: str | None = None
    scopes: dict[str, JournalEntry] = field(default_factory=dict)
    scope_closes: dict[str, JournalEntry] = field(default_factory=dict)
    turns: dict[Attempt, JournalEntry] = field(default_factory=dict)
    bindings: dict[Attempt, TurnKey] = field(default_factory=dict)
    routes: dict[Attempt, tuple[str, ...]] = field(default_factory=dict)
    requests: dict[RequestKey, RequestState] = field(default_factory=dict)
    services: dict[tuple[TurnKey, str, int], Attempt] = field(default_factory=dict)
    ordinals: dict[tuple[str, str], int] = field(default_factory=dict)
    actions: dict[str, ActionState] = field(default_factory=dict)
    histories: dict[Attempt, str] = field(default_factory=dict)
    closes: dict[Attempt, JournalEntry] = field(default_factory=dict)
    outcomes: dict[Attempt, JournalEntry] = field(default_factory=dict)

    def copy(self) -> LiveMemo:
        values = ((item.name, getattr(self, item.name)) for item in fields(self))
        return LiveMemo(**{name: value.copy() if isinstance(value, dict) else value for name, value in values})

    def history_digest(self, activation: str, attempt: int) -> str:
        return self.histories[(activation, attempt)]


@dataclass(frozen=True, slots=True)
class SiteAuthority:
    revision: str
    exposed: frozenset[str]
    scope_origins: Mapping[str, tuple[str, ...]]
    managed: frozenset[str] = frozenset()
    scope_allocations: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "scope_origins", MappingProxyType(dict(self.scope_origins)))
        object.__setattr__(self, "scope_allocations", MappingProxyType(dict(self.scope_allocations)))


class LiveSiteClasses(dict[str, str]):
    """The usual site classes plus checked metadata used only by live records."""

    def __init__(self, classes: dict[str, str], authority: SiteAuthority):
        super().__init__(classes)
        self.authority = authority

    def copy(self) -> LiveSiteClasses:
        return LiveSiteClasses(dict(self), self.authority)
