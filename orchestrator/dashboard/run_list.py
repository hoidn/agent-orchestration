"""Run list HTML (design D1, D4): status filter links with counts, then one row per run, each one link to its page.

Input is the `DashboardRunDetail` of every scanned run (projected without attempt files) and the ones the request's
filters keep. A row shows the status chip, the workflow, the workspace and local start time, what happens now in
words, step counts and elapsed time; no run id and no ISO timestamp. The page reloads every 5 seconds while a listed
run is running or settling. Every value is escaped.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from pathlib import PurePosixPath
from typing import Optional
from urllib.parse import quote

from orchestrator.dashboard.file_pages import chip, e, page, start_time, workflow_name
from orchestrator.dashboard.run_page import LIVE, error_code, warnings_section
from orchestrator.providers.observation import terminal_safe_json, terminal_safe_text
from orchestrator.workflow.evaluated.views import duration_text

STATUS_FILTERS = {"running": ("running", "settling"), "attention": ("failed", "interrupted", "suspended"),
                  "completed": ("completed",)}
_FILTER_LINKS = (("All", None), ("Running", "running"), ("Needs attention", "attention"), ("Completed", "completed"))
_COUNT_ORDER = ("completed", "running", "settling", "suspended", "failed", "interrupted", "invalidated")
_CURSOR_HEADINGS = {"interrupted": "Stopped at", "suspended": "Waiting at"}
SHORT_VALUE = 80
# ponytail: a path is guessed by its shape (`reviews/r1/review.md`, `notes.md`), so an odd string may be shortened to
# its last segment; carry the workflow's return type in the view to name path fields exactly.
_PATH_LIKE = re.compile(r"\S*/\S*|\S+\.[A-Za-z]\w{0,7}")


def run_list(shown, every, *, status: Optional[str], errors: list[str], now: datetime) -> str:
    lines = ['<div class="title"><h1>Runs</h1></div>', *_filters(every, status), *warnings_section(errors),
             '<section class="runs" aria-label="Runs">']
    lines.extend(_run_row(detail, now) for detail in shown)
    if not shown:
        lines.append("<p>No runs matched.</p>")
    lines.append("</section>")
    return page("Runs", lines, refresh=any(detail.row.display_status in LIVE for detail in every))


def _filters(every, status: Optional[str]) -> list[str]:
    links = []
    for text, key in _FILTER_LINKS:
        count = sum(key is None or detail.row.display_status in STATUS_FILTERS[key] for detail in every)
        current = ' aria-current="page"' if key == status else ""
        links.append(f'<a href="{"/runs" if key is None else "/runs?status=" + key}"{current}>{text} {count}</a>')
    return [f'<nav class="filters" aria-label="Filter by status">{"".join(links)}</nav>']


def _run_row(detail, now: datetime) -> str:
    row = detail.row
    heading, text = now_line(detail)
    started = start_time(row.started_at, now)
    fields = [(heading, text), ("Steps", step_counts(detail.steps)),
              ("Elapsed", "unknown" if row.elapsed_seconds is None else duration_text(row.elapsed_seconds))]
    meta = e(row.workspace_label) + (f" · started {e(started)}" if started else "")
    href = f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}"
    return (f'<a class="run" href="{href}"><span class="head">{chip(row.display_status)} '
            f'<strong>{e(workflow_name(row))}</strong></span><span class="meta">{meta}</span><dl>'
            + "".join(f"<div><dt>{e(term)}</dt><dd>{e(value)}</dd></div>" for term, value in fields) + "</dl></a>")


def now_line(detail) -> tuple[str, str]:
    """What the run does now, as (heading, text): the rows in flight or the next effect, the failing row and its error
    code, the result, or a run's refusal line when there is no view."""
    status = detail.row.display_status
    if status == "failed":
        return "Failed at", _failure(detail)
    if status == "completed":
        return "Result", _result(detail.workflow_outputs)
    if detail.cursor is None:       # retired or unreadable
        return "Note", detail.row.failure_summary
    names = [node.name for node in detail.cursor.nodes]
    more = f" +{len(names) - 1} more" if len(names) > 1 else ""
    return _CURSOR_HEADINGS.get(status, "Now"), (names[0] + more if names else "")


def _failure(detail) -> str:
    failed = [step for step in detail.steps if step.status == "failed"]
    if not failed:
        return error_code(detail.error)
    return f"{failed[-1].label or failed[-1].name} — {error_code(failed[-1].error)}"


def _result(value) -> str:
    """A record as `key: value · key: value` (a path-like string by its file name); any other value short."""
    if not isinstance(value, dict):
        return terminal_safe_text(_short(value))
    return terminal_safe_text(_cut(" · ".join(f"{key}: {_field(item)}" for key, item in value.items()),
                                   2 * SHORT_VALUE))


def _field(value) -> str:
    if isinstance(value, str) and _PATH_LIKE.fullmatch(value):
        return PurePosixPath(value).name or value
    return _short(value, SHORT_VALUE // 2)


def _short(value, limit: int = SHORT_VALUE) -> str:
    """A string as itself, any other value as JSON, cut at `limit` characters."""
    return _cut(value if isinstance(value, str) else terminal_safe_json(value), limit)


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def step_counts(steps) -> str:
    """`2 done · 1 running`: rows by status, completed first; `0 done` for a run without rows."""
    counts = Counter(step.status for step in steps)
    order = sorted(counts, key=lambda status: _COUNT_ORDER.index(status) if status in _COUNT_ORDER else len(_COUNT_ORDER))
    return " · ".join(f"{counts[status]} {'done' if status == 'completed' else status}" for status in order) or "0 done"
