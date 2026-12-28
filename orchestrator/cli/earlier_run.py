"""The notice `run` prints when the workspace holds a stopped run of the same workflow that it could resume.

The same workflow is the same `workflow_file` and requested entry in the run header. Among the newest ten such runs,
newest `started_at` first, the notice names the first that failed or was interrupted with at least one committed
step, however long ago it stopped; a completed run ends the search, since it supersedes the runs before it. The runs
are read with the readers of `report` and the dashboard (`load_run_header`, `load_evaluated_view`): a header first,
the view only for a run of the same workflow. A run that cannot be read is skipped. specs/cli.md ("Terminal lines of
`run` and `resume`") owns the lines.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.cli.recovery import in_workspace, state_dir_flag
from orchestrator.workflow.evaluated.authority import load_run_header, refuse_retired_run_target
from orchestrator.workflow.evaluated.views import duration_text, load_evaluated_view

_STOPPED = ("failed", "interrupted")
_UNREADABLE = (OSError, ValueError, RecursionError)
# ponytail: each view re-checks its run's closed program (about 15 ms for the tutorial's, more for a larger program),
# so only the newest runs of the workflow are read; a stopped run behind more newer ones is not named. Upgrade path:
# a reader of a journal's outcome and commit count that does not check the program.
_MAX_VIEWS = 10


def earlier_run_lines(runs_root: Path, *, run_id: str, workflow_file: str, entry_workflow: str | None,
                      program_digest: str, workspace: str, state_dir: str | None, launcher: str) -> list[str]:
    """The notice for the stopped run `run_id` (the new run) could continue instead, or no line."""
    found = _stopped_run(_same_workflow(runs_root, run_id, workflow_file, entry_workflow))
    if found is None:
        return []
    header, view, committed = found
    how = "failed [{}]".format(view["error"]["code"]) if view["status"] == "failed" else view["status"]
    when = datetime.fromisoformat(view["updated_at"]).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    steps = f"{len(committed)} committed step" + ("" if len(committed) == 1 else "s")
    spent = duration_text(sum(row["duration_ms"] for row in committed) / 1000)
    in_force = view["programs"][-1]["digest"] if "programs" in view else header["program_digest"]
    if "source_revision" in header:
        reason = "resume continues the saved program in force and may start work immediately."
    elif in_force == program_digest:
        reason = "the program is unchanged; to continue that run instead of starting over:"
    else:
        reason = "the program was edited since; resume prints a plan of the steps it keeps and cancels:"
    command = f"{in_workspace(workspace)}{launcher} resume {header['run_id']}{state_dir_flag(state_dir)}"
    return [f"stopped {header['run_id']}  {how}  {when}  {steps}  {spent} of step time",
            f"        {reason}", f"        {command}"]


def _same_workflow(runs_root: Path, run_id: str, workflow_file: str, entry_workflow: str | None):
    """(run root, header) of every other resumable run of this workflow, newest first."""
    try:
        roots = [root for root in runs_root.iterdir() if root.name != run_id]
    except OSError:
        return []
    found = []
    for root in roots:
        try:
            header = load_run_header(root)
        except _UNREADABLE:     # not an evaluated run, or an unreadable one: never a reason to stop this run
            continue
        recipe = header.get("resume_request")
        if recipe is not None and header["workflow_file"] == workflow_file and recipe["entry_workflow"] == entry_workflow:
            found.append((root, header))
    return sorted(found, key=lambda pair: pair[1]["started_at"], reverse=True)


def _stopped_run(candidates) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]] | None:
    for root, header in candidates[:_MAX_VIEWS]:
        try:
            view = load_evaluated_view(root)
        except _UNREADABLE:
            continue
        if view["status"] == "completed":
            return None
        try:
            refuse_retired_run_target(root)
        except _UNREADABLE:
            continue
        committed = [row for row in view["steps"].values() if row["status"] == "completed"]
        if view["status"] in _STOPPED and committed:
            return header, view, committed
    return None
