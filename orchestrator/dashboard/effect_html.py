"""The routes of an evaluated effect's page and of a step's selection on the run page, shared by the run page, the
effect page and the Source tab."""

from __future__ import annotations

from urllib.parse import quote

from orchestrator.dashboard.file_pages import e

SOURCE_FRAGMENT = "form"        # the id of the selected step's form on the Source tab


def step_href(row, step) -> str:
    """Route of one effect page under its run."""
    return f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/steps/{quote(step.ref)}"


def select_href(row, ref: str, tab: str) -> str:
    """The run page with the step `ref` selected and `tab` shown, escaped for an attribute; the Source tab's link
    ends in the selected form's fragment."""
    fragment = f"#{SOURCE_FRAGMENT}" if tab == "source" else ""
    return e(f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}?step={quote(ref, safe='')}&tab={tab}{fragment}")
