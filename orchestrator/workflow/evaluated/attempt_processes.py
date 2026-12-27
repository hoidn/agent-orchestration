"""Which processes an attempt of this run started are still alive (Linux `/proc`): of any attempt, or of named ones.

Each external attempt carries a locator under `<run root>/effects/` in `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`
or, for inline text and native slash calls, `ORCHESTRATOR_ATTEMPT_PROMPT_PATH`. A descendant inherits it unless it starts
with another environment. The run id makes `/<run id>/effects/` unique to this run. Only same-user processes
with a readable `/proc` entry are looked at.
"""

from __future__ import annotations

import os
from pathlib import Path

_PROC = Path("/proc")
ATTEMPT_PROMPT_PATH_ENV = "ORCHESTRATOR_ATTEMPT_PROMPT_PATH"
_LOCATOR_PREFIXES = (b"ORCHESTRATOR_OUTPUT_BUNDLE_PATH=", f"{ATTEMPT_PROMPT_PATH_ENV}=".encode())


def run_process_alive(run_id: str) -> bool:
    """True when a live process carries an attempt locator of this run, or when this platform cannot tell.

    Any attempt counts, not only the failing one: a writer left by an earlier attempt of the same step, or by
    another step, can change a script after this attempt's rehash. A zombie's environment is unreadable.
    """
    found = attempt_processes(run_id, ["effects"])
    return found is None or bool(found["effects"])


def attempt_processes(run_id: str, attempt_dirs: list[str]) -> dict[str, list[int]] | None:
    """For each run-relative directory (`effects/<sha>/attempt-<n>`), the live pids whose attempt locator lies under
    it, in ascending order; None when this platform cannot read process environments."""
    if not os.access(_PROC / "self" / "environ", os.R_OK):
        return None
    needles = {directory: f"/{run_id}/{directory}/".encode() for directory in attempt_dirs}
    found: dict[str, list[int]] = {directory: [] for directory in attempt_dirs}
    uid = os.getuid()
    # ponytail: one pass over /proc; a process forked during the pass under a recycled lower pid by a parent
    # that exits before the pass reaches it is missed. Scan twice if that window ever matters.
    for entry in os.scandir(_PROC):
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            variables = (_PROC / entry.name / "environ").read_bytes().split(b"\0")
        except OSError:  # exited during the pass, or not readable: outside the check
            continue
        locators = [value for value in variables if value.startswith(_LOCATOR_PREFIXES)]
        for directory, needle in needles.items():
            if any(needle in value for value in locators):
                found[directory].append(int(entry.name))
    return {directory: sorted(pids) for directory, pids in found.items()}
