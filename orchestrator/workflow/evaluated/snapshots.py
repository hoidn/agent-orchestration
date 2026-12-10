"""Workspace snapshots before provider attempts, for `run --snapshots DIR` and `resume --snapshots DIR` (design
run_fork_and_tune, contracts S1 to S5).

With the flag, `snapshot_before` copies the workspace once before the run's first effect and again before the first
attempt of each `provider` effect is reserved, when no other attempt of the run is pending. A copy is a `cp -a` of
the workspace without the state directory that holds the run root, written to `DIR/<run id>/<seq>/`; then one row
(`seq`, `identity`, `journal_bytes`, `journal_sha256`) is appended to `DIR/<run id>/index.jsonl`. A copy without a row
is not a snapshot.

Reads: the run's journal bytes (through the run's retained root) and the workspace. Writes only under `DIR`. The
runtime never reads a snapshot or the index back; `orchestrator fork` does. Caller: `runtime.prepare_effect`.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

INDEX = "index.jsonl"


class SnapshotError(RuntimeError):
    """`snapshot_failed`: the copy failed before the attempt was reserved; `preflight` keeps the run resumable."""

    code = "snapshot_failed"
    preflight = True


class SnapshotRootError(ValueError):
    """`snapshot_root_inside_workspace` (S3)."""

    code = "snapshot_root_inside_workspace"


def snapshot_root(value: str, workspace: Path) -> Path:
    """The absolute `--snapshots DIR`; refused when it lies inside `workspace` (S3). Warns on stderr when the
    workspace's git repository lies outside it, which a fork refuses."""
    root, workspace = Path(os.path.realpath(value)), Path(os.path.realpath(workspace))
    if root == workspace or workspace in root.parents:
        raise SnapshotRootError(f"[{SnapshotRootError.code}] {value} lies inside the workspace {workspace}")
    outside = git_outside(workspace)
    if outside is not None:
        print(f"warning: the workspace's git repository {outside} lies outside it, so a fork of this run is refused "
              "(fork_git_outside_workspace)", file=sys.stderr)
    return root


def git_outside(workspace: Path) -> str | None:
    """The git directory or common directory that git uses in `workspace`, with this process's environment (which
    the steps inherit), when it lies outside `workspace`: a worktree, a workspace inside a clone, `GIT_DIR`, a `.git`
    linked elsewhere. None without git, without a repository, or with the repository inside."""
    try:
        done = subprocess.run(["git", "rev-parse", "--absolute-git-dir", "--git-common-dir"], cwd=workspace,
                              capture_output=True, text=True)
    except FileNotFoundError:
        return None
    if done.returncode:
        return None
    root = Path(os.path.realpath(workspace))
    found = [Path(os.path.realpath(os.path.join(workspace, line))) for line in done.stdout.splitlines()]
    return next((str(path) for path in found if path != root and root not in path.parents), None)


def snapshot_before(authority, journal, node, identity: str, workspace: Path) -> None:
    """S1: copy the workspace before this effect's attempt is reserved when the invocation asked for snapshots."""
    root = authority.snapshot_root
    if root is None or journal.pending_starts:
        return
    if not journal.latest_starts:
        _take(authority, root, workspace, None)
    if node["class"] == "provider" and identity not in journal.latest_starts:
        _take(authority, root, workspace, identity)


def _take(authority, root: Path, workspace: Path, identity: str | None) -> None:
    run_dir = root / authority.header["run_id"]
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        seq = 1 + max((int(entry.name) for entry in run_dir.iterdir() if entry.name.isdigit()), default=-1)
        target = run_dir / str(seq)
        target.mkdir()
        copy_tree(workspace, target, skip=authority.run_root.parent)
        journal = authority.run_files.read(authority.memo_path)
        row = {"seq": seq, "identity": identity, "journal_bytes": len(journal),
               "journal_sha256": hashlib.sha256(journal).hexdigest()}
        with (run_dir / INDEX).open("a", encoding="utf-8") as index:
            index.write(json.dumps(row, sort_keys=True) + "\n")
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SnapshotError(f"[snapshot_failed] the copy of {workspace} into {root} failed: {exc}") from exc


def copy_tree(source: Path, target: Path, *, skip: Path | None = None) -> None:
    """`cp -a --reflink=auto` of the entries of `source` into the existing directory `target`, leaving out `skip`;
    the directories on the way to `skip` are made again with their modes and times."""
    names = sorted(os.listdir(source))
    toward = next((name for name in names if skip is not None and source / name in skip.parents), None)
    plain = [str(source / name) for name in names if source / name != skip and name != toward]
    if plain:
        subprocess.run(["cp", "-a", "--reflink=auto", "--", *plain, str(target)], check=True, capture_output=True)
    if toward is not None:
        (target / toward).mkdir()
        copy_tree(source / toward, target / toward, skip=skip)
    shutil.copystat(source, target, follow_symlinks=False)


def index_rows(root: Path, run_id: str) -> list[dict]:
    """The rows of `DIR/<run id>/index.jsonl`, in order; [] when there is none."""
    path = Path(root) / run_id / INDEX
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
