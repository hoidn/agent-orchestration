"""Helpers for synthetic seed-set packages that must not depend on host disk capacity."""

from unittest.mock import patch


def evaluate_with_fixture_disk_space(build_tasks, *args, **kwargs):
    """Run a positive tiny-fixture evaluation without the host disk gate; refusal tests exercise it separately."""
    with patch.object(build_tasks, "free_ok", return_value=True):
        return build_tasks.evaluate(*args, **kwargs)
