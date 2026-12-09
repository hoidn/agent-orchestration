"""`orchestrator fork RUN_ID --at SITE --model M --snapshots DIR --into FORK_DIR` (design run_fork_and_tune, F1 to F4).

A fork continues a copy of a finished run from one provider site with one setting changed: `FORK_DIR/workspace` is
the snapshot taken before the site's first effect (`snapshots.py`) plus a copy of the parent's run root, with the
model literal at the site's call form replaced in the copied source. Every process of the continuation runs under
`bwrap` with `FORK_DIR/workspace` bound at the parent workspace's path. Inside that namespace the plan of an edited
program (`rebase.compute_plan`) must cut at the snapshot's effect and keep exactly the commits before it; its token is
then accepted by plain `resume --accept-changes=TOKEN` (rule C10 unchanged).

Reads the parent's run root, its journal and the snapshot index; never writes the parent's workspace, run root or
source. A refusal exits 2 and leaves no `FORK_DIR`; otherwise the exit status is the continued run's.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from orchestrator.workflow.evaluated.snapshots import copy_tree, index_rows

PLAN_MODULE = "orchestrator.cli.commands.fork"


class ForkRefusal(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class Prepared:
    """What the fork copies and edits, read from the parent before anything is written."""

    workspace: Path
    run_root: Path
    site: str
    identity: str           # the first effect of SITE the parent started
    snapshot: Path          # DIR/<run id>/<seq>
    journal_bytes: int
    source: Path            # the file holding the literal
    line: int               # 1-based position of the literal's opening quote
    column: int
    old: str                # the literal as written
    new: str


def fork_command(args) -> int:
    workspace = Path.cwd()
    into = Path(os.path.abspath(args.into))
    try:
        if os.path.lexists(into):
            raise ForkRefusal("fork_destination_exists", f"{into} exists")
        prepared = prepare(args, workspace)
        require_same_path(workspace)
    except (OSError, ValueError) as exc:
        return _refused(exc)
    try:
        token = make(prepared, into)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        shutil.rmtree(into, ignore_errors=True)
        return _refused(exc)
    return in_namespace(prepared.workspace, into, [sys.executable, "-m", "orchestrator", "resume",
                                                   prepared.run_root.name, f"--accept-changes={token}", "--no-chat"])


def _refused(exc: Exception) -> int:
    print(f"[{getattr(exc, 'code', 'fork_refused')}] {exc}", file=sys.stderr)
    return 2


def prepare(args, workspace: Path) -> Prepared:
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.machine import site_nodes

    run_root = workspace / ".orchestrate" / "runs" / args.run_id
    authority = load_run_authority(run_root)
    journal = authority.memo_path.read_bytes()
    identity = first_start(journal, args.at)
    row = snapshot_row(Path(args.snapshots), args.run_id, identity, journal)
    literal = site_nodes(authority.program)[args.at]["policy"]["model"]
    path, line, column = literal["@"]["span"].rsplit(":", 2)
    return Prepared(workspace, run_root, args.at, identity, Path(args.snapshots) / args.run_id / str(row["seq"]),
                    row["journal_bytes"], Path(path), int(line), int(column), json.dumps(literal["v"]),
                    json.dumps(args.model))


def first_start(journal: bytes, site: str) -> str:
    """The identity of the first `started` row whose site key is `site`."""
    from orchestrator.workflow.evaluated.memo_reducer import _DYNAMIC_INDEX

    for line in journal.splitlines():
        row = json.loads(line)
        if row["record"] == "started" and site in (row["identity"], _DYNAMIC_INDEX.sub("[*]", row["identity"])):
            return row["identity"]
    raise ForkRefusal("fork_site_not_reached", f"the parent started no effect of {site}")


def snapshot_row(root: Path, run_id: str, identity: str, journal: bytes) -> dict:
    """The index row of the snapshot taken before `identity`, checked against the parent's journal now."""
    row = next((row for row in index_rows(root, run_id) if row["identity"] == identity), None)
    if row is None:
        raise ForkRefusal("fork_snapshot_missing", f"{root} holds no snapshot taken before {identity}")
    if hashlib.sha256(journal[:row["journal_bytes"]]).hexdigest() != row["journal_sha256"]:
        raise ForkRefusal("fork_snapshot_stale", f"the parent's journal no longer starts with the bytes snapshot "
                          f"{row['seq']} digests")
    return row


def require_same_path(workspace: Path) -> None:
    probe = ["bwrap", "--dev-bind", "/", "/", "--bind", str(workspace), str(workspace), "true"]
    if shutil.which("bwrap") is None or subprocess.run(probe, capture_output=True).returncode:
        raise ForkRefusal("fork_same_path_unavailable", f"`{' '.join(probe)}` fails here")


def make(prepared: Prepared, into: Path) -> str:
    """Write FORK_DIR (the snapshot, the run root, the edited source) and return the plan token computed in the
    namespace."""
    target = into / "workspace"
    target.mkdir(parents=True)
    copy_tree(prepared.snapshot, target)
    run_copy = target / prepared.run_root.relative_to(prepared.workspace)
    run_copy.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cp", "-a", "--reflink=auto", "--", str(prepared.run_root), str(run_copy)], check=True,
                   capture_output=True)
    source = target / prepared.source.relative_to(prepared.workspace)
    source.write_text(edited(source.read_text(encoding="utf-8"), prepared), encoding="utf-8")
    planned = subprocess.run(namespace(prepared.workspace, into) + [
        sys.executable, "-m", PLAN_MODULE, "plan", prepared.run_root.name, prepared.site, prepared.identity,
        str(prepared.journal_bytes)], capture_output=True, text=True)
    answer = json.loads(planned.stdout.splitlines()[-1]) if planned.stdout.strip() else {
        "code": "fork_plan_failed", "message": planned.stderr.strip()}
    if planned.returncode:
        raise ForkRefusal(answer["code"], answer["message"])
    return answer["token"]


def edited(text: str, prepared: Prepared) -> str:
    """`text` with the literal at the recorded position replaced (F2)."""
    lines = text.splitlines(keepends=True)
    line, start = lines[prepared.line - 1], prepared.column - 1
    if line[start:start + len(prepared.old)] != prepared.old:
        raise ForkRefusal("fork_setting_not_literal", f"{prepared.source}:{prepared.line}:{prepared.column} does not "
                          f"hold {prepared.old}")
    lines[prepared.line - 1] = line[:start] + prepared.new + line[start + len(prepared.old):]
    return "".join(lines)


def namespace(workspace: Path, into: Path) -> list[str]:
    """The `bwrap` prefix that puts FORK_DIR/workspace at the parent workspace's path (F4)."""
    return ["bwrap", "--dev-bind", "/", "/", "--bind", str(into / "workspace"), str(workspace),
            "--chdir", str(workspace), "--die-with-parent", "--"]


def in_namespace(workspace: Path, into: Path, command: list[str]) -> int:
    return subprocess.run(namespace(workspace, into) + command).returncode


# ---- inside the namespace ----------------------------------------------------------------------------------------

def plan_inside(run_id: str, site: str, identity: str, journal_bytes: int) -> dict:
    """Run in the fork's namespace (cwd = the parent's path): the edited program differs at SITE only, and its plan
    cuts at `identity` keeping exactly the commits before `journal_bytes` (F2, F3)."""
    from orchestrator.workflow.evaluated.rebase import compute_plan
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    workspace = Path.cwd()
    run_root = workspace / ".orchestrate" / "runs" / run_id
    files = WorkspaceFiles(run_root)
    try:
        authority, candidate, inputs, provider_io = _candidate(run_root, workspace, files)
        changed = changed_sites(authority.program, candidate)
        if changed != [site]:
            raise ForkRefusal("fork_no_change" if not changed else "fork_edit_not_local",
                              f"the edited program differs at {changed or 'no site'}, not at {site} only")
        plan = compute_plan(authority, candidate, inputs, workspace=workspace, provider_io=provider_io)
    finally:
        files.close()
    check_cut(plan, identity, journal_bytes)
    return {"token": plan.token, "program_digest": candidate.digest}


def _candidate(run_root: Path, workspace: Path, files):
    """(authority, the edited program, inputs, provider io); the stored program as the candidate when unchanged."""
    from orchestrator.cli.commands.evaluated import candidate_preflight, prepare_evaluated_resume

    try:
        authority, inputs, provider_io = prepare_evaluated_resume(run_root, workspace=workspace, run_files=files)
    except ValueError as exc:
        if getattr(exc, "code", None) != "resume_program_changed" or not hasattr(exc, "fresh_program"):
            raise
        return candidate_preflight(exc, run_root, workspace, files)
    return authority, authority.program, inputs, provider_io


def changed_sites(stored, fresh) -> list[str]:
    """The site keys at which two programs differ (added, removed or changed)."""
    from orchestrator.cli.recovery import _changed_sites

    return [line.strip().split(None, 1)[1] for line in _changed_sites(stored, fresh)]


def check_cut(plan, identity: str, journal_bytes: int) -> None:
    if (plan.runs_first != (identity,) or any(entry.offset >= journal_bytes for entry in plan.kept)
            or any(entry.offset < journal_bytes for entry in plan.cancelled)):
        raise ForkRefusal("fork_cut_moved", f"the plan runs {list(plan.runs_first)} first, not {identity}: "
                          f"{plan.cut_reason}")


if __name__ == "__main__":
    try:
        print(json.dumps(plan_inside(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]))))
    except (OSError, ValueError) as exc:
        print(json.dumps({"code": getattr(exc, "code", "fork_plan_failed"), "message": str(exc)}))
        sys.exit(2)
