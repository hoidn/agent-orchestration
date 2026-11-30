"""The route of an evaluated effect's page, shared by the run page and the effect page."""

from __future__ import annotations

from urllib.parse import quote


def step_href(row, step) -> str:
    """Route of one effect page under its run."""
    return f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/steps/{quote(step.ref)}"
