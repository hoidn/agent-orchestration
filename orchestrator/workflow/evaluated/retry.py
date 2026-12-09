"""Retry inside a run (design run_retry, RT1 to RT9): whether, and when, a failed attempt's effect is tried again.

The policy is the invocation's (`RunAuthority.max_retries`, `retry_delay_ms`; `--max-retries`, `--retry-delay`) and is
never stored. A retry is the effect's next attempt, made by the rule `resume` uses (`runtime.prepare_effect`); this
module only decides and waits. Caller: `runtime._start_and_perform_effect`, before the attempt's `failed` row is
written; the loop in `runtime._execute_effect` waits and prepares the next attempt.
"""

from __future__ import annotations

import time

# The failures of a launch itself (RT3): the CLI's process ended non-zero, its stream ended in an error marker or
# failed its transport check, or it ran past `:timeout-sec`. Every other code is never retried (RT4).
TRANSIENT = frozenset({"provider_exit_nonzero", "provider_timeout"})
CEILING_MS = 600_000


def delay_ms(base_ms: int, k: int) -> int:
    """The wait before retry `k` (1, 2, ...): `base_ms` doubled `k - 1` times, at most ten minutes unless the base
    itself is longer (RT8)."""
    return min(base_ms * 2 ** (k - 1), max(base_ms, CEILING_MS))


def retry_time(attempt, error: Exception, used: int) -> float | None:
    """The Unix time after which the failed `attempt`'s effect is tried again, or None when it is not: `used` is
    how many retries of this effect the invocation already started."""
    authority = attempt.authority
    if (attempt.node["class"] != "provider" or getattr(error, "code", None) not in TRANSIENT
            or used >= authority.max_retries):
        return None
    return time.time() + max(0, delay_ms(authority.retry_delay_ms, used + 1)) / 1000


def decide(attempt, error: Exception, used: int) -> float | None:
    """`retry_time`, also written on `error` as `retry_at` for the loop that waits (the exception reaches it)."""
    when = retry_time(attempt, error, used)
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
