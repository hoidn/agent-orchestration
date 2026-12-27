"""Elapsed deadlines for checked control sites. Only the writer reads the clock."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
import time

from .memo_reducer import MemoError, _DYNAMIC_INDEX

LAST_MS = (1 << 63) - 1


def clock() -> tuple[str, int]:
    try:
        boot = Path('/proc/sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
        now = time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1_000_000
    except (AttributeError, OSError, UnicodeError) as exc:
        raise MemoError('timing_clock_unavailable', 'elapsed deadlines require a Linux boot identity') from exc
    if not boot:
        raise MemoError('timing_clock_unavailable', 'missing boot identity')
    return boot, now


def resume_clock(boot: str, last_ms: int) -> int:
    current, now = clock()
    if current != boot or now < last_ms:
        raise MemoError('timing_clock_changed', 'cannot prove continuity of pending elapsed deadlines')
    return now


def future_slot(anchor: int, interval: int, now: int) -> int:
    if any(type(n) is not int for n in (anchor, interval, now)) or interval <= 0 or not 0 <= anchor <= now:
        raise ValueError('invalid elapsed interval or anchor')
    slot = (now - anchor) // interval + 1
    if anchor + slot * interval > LAST_MS:
        raise ValueError('elapsed slot overflows the deadline range')
    return slot


@dataclass(frozen=True, slots=True)
class DeadlineSite:
    """Checked negative arm. Both patterns include the final, one-based check index."""

    predecessor: str
    interval_ms: int
    max_checks: int
    snapshot: str | None = None
    agent: str | None = None

    def bind(self, activation: str) -> tuple[str, int]:
        indices = _DYNAMIC_INDEX.findall(activation)
        if not indices or len(indices) != self.predecessor.count('[*]'):
            raise MemoError('memo_inconsistent', 'deadline and predecessor have different activation frames')
        concrete = self.predecessor
        for index in indices:
            concrete = concrete.replace('[*]', index, 1)
        return concrete, int(indices[-1][1:-1])


@dataclass(frozen=True, slots=True)
class TimerSite:
    source: str
    target: str | None
    monitors: tuple[tuple[str, str], ...]
    interval_ms: int
    maximum: int
    command: str | None = None
    checker: str | None = None

    def bind(self, activation, path, ordinal=None):
        indices = _DYNAMIC_INDEX.findall(activation)
        if ordinal is not None:
            indices.append(f'[{ordinal}]')
        for index in indices:
            path = path.replace('[*]', index, 1)
        if '[*]' in path:
            raise MemoError('memo_inconsistent', 'timer lacks a concrete activation')
        return path

    def monitor_turns(self, activation, ordinal):
        return tuple((self.bind(activation, turn, ordinal), self.bind(activation, agent))
                     for turn, agent in self.monitors)


@dataclass(slots=True)
class Period:
    opened: object
    starts: dict = field(default_factory=dict)
    ready: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)
    closed: object = None

    def copy(self):
        return replace(self, starts=self.starts.copy(), ready=self.ready.copy(), results=self.results.copy())

    @property
    def active(self):
        ordinal = len(self.starts)
        return self.starts[ordinal] if ordinal > len(self.results) else None

    @property
    def latest(self):
        return self.starts[len(self.starts)] if self.starts else self.opened

    @property
    def nonce(self):
        return self.active.data['digest']


def monitor(checked, identity):
    site, sep, rest = identity.partition(' / visit[')
    if not sep:
        return None
    timer = checked.timers.get(_DYNAMIC_INDEX.sub('[*]', site))
    if timer is None:
        return None
    index = rest.partition(']')[0]
    if not index.isascii() or not index.isdigit() or not 1 <= int(index) <= timer.maximum:
        raise MemoError('memo_inconsistent', 'monitor is outside its checked visit budget')
    for turn, agent in timer.monitor_turns(site, int(index)):
        if identity == turn:
            return site, int(index), agent
    raise MemoError('memo_inconsistent', 'monitor is outside its checked timer')


def predicate(checked, identity):
    pattern = _DYNAMIC_INDEX.sub('[*]', identity)
    for site, descriptor in checked.timing_sites.items():
        if descriptor.predecessor == pattern:
            indices = _DYNAMIC_INDEX.findall(identity)
            for index in indices:
                site = site.replace('[*]', index, 1)
            if not indices or '[*]' in identity or not 1 <= int(indices[-1][1:-1]) <= descriptor.max_checks:
                raise MemoError('memo_inconsistent', 'predicate is outside its checked activation or budget')
            return site, descriptor, int(indices[-1][1:-1])
    return None


def previous(identity, ordinal):
    prefix, _, suffix = identity.rpartition(f'[{ordinal}]')
    return f'{prefix}[{ordinal - 1}]{suffix}'


@dataclass(slots=True)
class ElapsedWake:
    """A writer-owned callback for one pending check or periodic slot."""

    boot: str
    last_ms: int
    due_ms: int
    callback: Callable[..., None]
    anchor_ms: int = 0
    interval_ms: int = 0

    @classmethod
    def periodic(cls, boot, anchor_ms, interval_ms, last_ms, callback):
        """Resume at the first future slot, retaining the original source anchor."""
        now = resume_clock(boot, last_ms)
        slot = future_slot(anchor_ms, interval_ms, now)
        return cls(boot, now, anchor_ms + slot * interval_ms, callback, anchor_ms, interval_ms)

    def remaining(self):
        self.last_ms = resume_clock(self.boot, self.last_ms)
        if self.interval_ms and self.last_ms >= self.due_ms + self.interval_ms:
            slot = future_slot(self.anchor_ms, self.interval_ms, self.last_ms)
            self.due_ms = self.anchor_ms + slot * self.interval_ms
        return self.due_ms - self.last_ms

    def fire(self):
        if self.interval_ms:
            self.callback((self.due_ms - self.anchor_ms) // self.interval_ms, self.last_ms)
        else:
            self.callback(self.last_ms)


def check_pending(snapshot):
    for period in snapshot.deadlines.timers.values():
        if period.closed is None or period.closed.data['failed']:
            resume_clock(period.opened.data['boot'], period.latest.data['at_ms'])
    for entry in snapshot.deadlines.pending.values():
        resume_clock(entry.data['boot'], entry.data['anchor_ms'])


def deadline(checked, activation):
    site = _DYNAMIC_INDEX.sub('[*]', activation)
    descriptor = checked.timing_sites.get(site)
    if descriptor is None or '[*]' in activation:
        raise MemoError('memo_inconsistent', 'deadline is outside the checked schedule')
    return site, descriptor


def due_ms(row):
    return row['anchor_ms'] + row['interval_ms']


def decision_record(snapshot, identity, checked):
    captured = snapshot.deadlines.captured[identity]
    commit = snapshot.active_commits.get(identity)
    value = None if commit is None else commit.data['value']
    _, descriptor, ordinal = predicate(checked, identity)
    deadline = None
    if value is not True and ordinal < descriptor.max_checks:
        boot, anchor = clock()
        deadline = dict(boot=boot, anchor_ms=anchor, interval_ms=descriptor.interval_ms)
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    return dict(record='timing_decided', run=captured.data['run'], revision=checked.revision,
                site=descriptor.snapshot, activation=identity, capture=captured.offset,
                digest=captured.data['digest'], value=value, commit=None if commit is None else commit.offset,
                receipt=None if commit is None else canonical_sha256(commit.data['proof']), deadline=deadline)
