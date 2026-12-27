"""Retry inside a run (design run_retry, RT1 to RT9): whether, and when, a failed attempt's effect is tried again.

The policy is the invocation's (`RunAuthority.max_retries`, `retry_delay_ms`; `--max-retries`, `--retry-delay`) and is
never stored. A retry is the effect's next attempt, made by the rule `resume` uses (`runtime.prepare_effect`); this
module only decides and waits. Callers: `runtime._start_and_perform_effect` (a serial effect) and
`parallel.ParallelCoordinator._finish` (a map item, on the coordinator's thread), each before the attempt's `failed`
row is written; the loops in `runtime._execute_effect` and `parallel._Worker.__call__` wait and prepare the next
attempt.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
import os
from pathlib import Path
import time

from orchestrator._common.retry_policy import MAX_DELAY_MS, MAX_RETRIES

from .attempt_processes import attempt_processes
from .memo import read_memo
from .operator_messages import numbers, open_messages
from .spend_cap import SpendCapRefusal, check_spend_cap

# The failures of a launch itself (RT3): the CLI's process ended non-zero, its stream ended in an error marker or
# failed its transport check, or it ran past `:timeout-sec`. Every other code is never retried (RT4).
TRANSIENT = frozenset({"provider_exit_nonzero", "provider_timeout"})
# The error type of a launch whose processes the runtime could not show ended (specs/providers.md, Timeouts).
CLEANUP_FAILED = "provider_process_cleanup_failed"
CEILING_MS = 600_000

logger = logging.getLogger(__name__)


def delay_ms(base_ms: int, k: int) -> int:
    """The wait before retry `k` (1, 2, ...): `base_ms` doubled `k - 1` times, at most ten minutes unless the base
    itself is longer (RT8)."""
    return min(base_ms * 2 ** (k - 1), max(base_ms, CEILING_MS))


def retry_time(attempt, error: Exception, used: int) -> float | None:
    """The Unix time after which the failed `attempt`'s effect is tried again, or None when it is not: `used` is
    how many retries of this effect the invocation already started."""
    authority = attempt.authority
    if not _transient(attempt.node, error) or not used < min(authority.max_retries, MAX_RETRIES) or _must_stand(attempt):
        return None
    base = min(authority.retry_delay_ms, MAX_DELAY_MS)     # a library caller's value is held to the parser's bounds
    return time.time() + max(0, delay_ms(base, used + 1)) / 1000


def _transient(node: Mapping, error: Exception) -> bool:
    """A plain provider call that may run twice, whose launch failed and whose processes were shown ended (RT3, RT4)."""
    exit_error = (getattr(error, "exit_info", None) or {}).get("error")
    return (node["class"] == "provider" and node.get("repeat") != "never"
            and getattr(error, "code", None) in TRANSIENT
            and not (isinstance(exit_error, Mapping) and exit_error.get("type") == CLEANUP_FAILED))


def _must_stand(attempt) -> bool:
    """Whether the failure stands although it is transient: a person took part (RT6), a process of the attempt may
    be alive (RT7), or the spend cap would refuse the next attempt (RT9)."""
    directory = Path(attempt.result_path).parent
    return attended(attempt.attempt_files, attempt.authority.run_root, directory) \
        or _managed_attended(attempt) or _process_may_live(attempt.authority.run_root.name, directory.as_posix()) or _capped_out(attempt)


def _managed_attended(attempt) -> bool:
    from dataclasses import asdict

    if attempt.managed is None or attempt.managed.key is None:
        return False
    target = asdict(attempt.managed.key)
    snapshot = read_memo(attempt.authority.memo_path, attempt.site_classes, run_files=attempt.authority.run_files)
    return any(action.disposition == "acknowledged" and action.proposed.data["scope"] is None
               and "timer" not in action.proposed.data
               and action.proposed.data["turn"] == target for action in snapshot.live.actions.values())


def attended(attempt_files, run_root: Path, directory: Path) -> bool:
    """The attempt's task turn ran in its CLI's terminal (`interactive.json`), or its `messages/` holds a message.
    A `messages/` that cannot be opened or listed counts as holding one."""
    if attempt_files.exists("interactive.json"):
        return True
    messages = open_messages(run_root, directory)
    if messages is None:
        return os.path.lexists(run_root / directory / "messages")
    try:
        return bool(numbers(messages))
    except OSError:
        return True
    finally:
        messages.close()


def _process_may_live(run_id: str, directory: str) -> bool:
    """A live process carries the attempt's result locator, or this platform cannot tell (run visibility P2)."""
    found = attempt_processes(run_id, [directory])
    return found is None or bool(found[directory])


def _capped_out(attempt) -> bool:
    """The cap's check, made now with the failed attempt counted, refuses (`spend_cap_*`). An attempt that left no
    `usage.json` is still in flight here, so the check at the next `started` catches it instead."""
    authority = attempt.authority
    if authority.spend_cap_usd is None:
        return False
    snapshot = read_memo(authority.memo_path, attempt.site_classes, run_files=authority.run_files)
    try:
        check_spend_cap(authority, snapshot, attempt.node, executor=attempt.provider_executor,
                        policy=getattr(attempt.resolved, "policy", None))
    except SpendCapRefusal:
        return True
    return False


def decide(attempt, error: Exception, used: int) -> float | None:
    """`retry_time`, also written on `error` as `retry_at` for the loop that waits (the exception reaches it). A
    decision that cannot be made (an attempt directory or memo that cannot be read, a policy value of the wrong type)
    is no retry: the provider failure stands and is recorded as it is without retry, and one warning names why."""
    try:
        when = retry_time(attempt, error, used)
    except (OSError, ValueError, OverflowError, TypeError) as exc:
        logger.warning("[retry_undecided] %s attempt=%s: %s", attempt.identity, attempt.ordinal, exc)
        return None
    if when is not None:
        error.retry_at = when
    return when


def wait_until(when: float, stop=None) -> bool:
    """Wait until `when`; True when `stop` (a `threading.Event`) was set first. Without `stop` the wait is a sleep,
    which a run's signal ends on the main thread by raising `RunSignal`."""
    remaining = max(0.0, when - time.time())
    if stop is None:
        time.sleep(remaining)
        return False
    return stop.wait(remaining)
