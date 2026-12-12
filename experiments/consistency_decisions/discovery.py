"""Prepare read-only, committed evidence for consistency discovery ranges."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence


_OID = re.compile(r"[0-9a-f]{40}\Z")


class DiscoveryError(ValueError):
    """The requested history cannot be exported safely."""


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_PAGER": "cat",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
    )
    return env


def _git(repo: Path, *args: str, attr_source: str | None = None) -> bytes:
    env = _git_env()
    command = ["git", "-C", str(repo), "--no-replace-objects"]
    if attr_source is not None:
        command.append(f"--attr-source={attr_source}")
    command.extend(args)
    try:
        result = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError as exc:
        raise DiscoveryError(f"cannot run Git: {exc}") from exc
    if result.returncode:
        detail = os.fsdecode(result.stderr).strip()
        raise DiscoveryError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout


def _validate_revisions(revisions: Sequence[str]) -> list[str]:
    if len(revisions) != 5:
        raise DiscoveryError("a discovery range must contain exactly five revisions")
    ids = list(revisions)
    if any(not isinstance(oid, str) or not _OID.fullmatch(oid) for oid in ids):
        raise DiscoveryError("revisions must be full 40-character lowercase Git object IDs")
    if len(set(ids)) != len(ids):
        raise DiscoveryError("the revision sequence must not repeat a commit")
    return ids


def _commit_parents(repo: Path, oid: str) -> list[str]:
    try:
        kind = _git(repo, "cat-file", "-t", oid).decode("ascii").strip()
        raw = _git(repo, "cat-file", "-p", oid)
    except DiscoveryError as exc:
        raise DiscoveryError(f"commit {oid} is unavailable: {exc}") from exc
    if kind != "commit":
        raise DiscoveryError(f"object {oid} is not a commit")
    headers = raw.partition(b"\n\n")[0].splitlines()
    return [line[7:].decode("ascii") for line in headers if line.startswith(b"parent ")]


def _check_first_parent_chain(repo: Path, ids: Sequence[str]) -> None:
    _commit_parents(repo, ids[0])
    for previous, current in zip(ids, ids[1:]):
        parents = _commit_parents(repo, current)
        if not parents:
            raise DiscoveryError(f"commit {current} has no first parent")
        if parents[0] != previous:
            raise DiscoveryError(f"{previous} is not the first parent of {current}")


def _changed_names(repo: Path, old: str, new: str) -> list[str]:
    raw = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--diff-algorithm=myers",
        "--name-only",
        "-z",
        old,
        new,
        "--",
    )
    return [os.fsdecode(name) for name in raw.split(b"\0") if name]


def _tree_entries(repo: Path, oid: str) -> list[tuple[bytes, str, str]]:
    raw = _git(repo, "ls-tree", "-r", "-z", "--full-tree", oid)
    entries = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        metadata, separator, name = record.partition(b"\t")
        fields = metadata.split()
        if not separator or len(fields) != 3:
            raise DiscoveryError(f"malformed tree entry in {oid}")
        mode, kind, blob = fields
        if name.startswith(b"/") or any(part in (b"", b".", b"..") for part in name.split(b"/")):
            raise DiscoveryError(f"unsafe path in committed tree {oid}")
        if any(part.lower() == b".git" for part in name.split(b"/")):
            raise DiscoveryError(f".git path component in committed tree {oid}")
        if kind != b"blob" or mode not in (b"100644", b"100755", b"120000"):
            raise DiscoveryError(f"unsupported tree entry at {os.fsdecode(name)!r}")
        entries.append((name, mode.decode("ascii"), blob.decode("ascii")))
    return entries


def _resolve_link(name: bytes, target: bytes, symlinks: dict[tuple[bytes, ...], bytes]) -> None:
    if not target or target.startswith(b"/"):
        raise DiscoveryError(f"symlink {os.fsdecode(name)!r} is empty or absolute")
    resolved = list(name.split(b"/")[:-1])
    pending = target.split(b"/")
    visited: set[tuple[bytes, ...]] = set()
    while pending:
        part = pending.pop(0)
        if part in (b"", b"."):
            continue
        if part == b"..":
            if not resolved:
                raise DiscoveryError(f"symlink {os.fsdecode(name)!r} escapes its snapshot")
            resolved.pop()
            continue
        candidate = (*resolved, part)
        linked_target = symlinks.get(candidate)
        if linked_target is None:
            resolved.append(part)
            continue
        if candidate in visited:
            raise DiscoveryError(f"symlink loop reachable from {os.fsdecode(name)!r}")
        visited.add(candidate)
        if linked_target.startswith(b"/"):
            raise DiscoveryError(f"symlink {os.fsdecode(name)!r} reaches an absolute link")
        pending = linked_target.split(b"/") + pending


def _copy_blob(stdout, size: int, path: Path, mode: str, oid: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        remaining = size
        while remaining:
            chunk = stdout.read(min(1 << 20, remaining))
            if not chunk:
                raise DiscoveryError(f"blob {oid} is truncated")
            stream.write(chunk)
            remaining -= len(chunk)
    path.chmod(0o755 if mode == "100755" else 0o644)


def _read_batch_blob(stdout, name: bytes, mode: str, oid: str, destination: Path) -> bytes | None:
    header = stdout.readline().split()
    if len(header) != 3 or header[0].decode("ascii", "replace") != oid or header[1] != b"blob":
        raise DiscoveryError(f"blob {oid} is unavailable or malformed")
    try:
        size = int(header[2])
    except ValueError as exc:
        raise DiscoveryError(f"blob {oid} has an invalid size") from exc
    if mode == "120000":
        content = stdout.read(size)
        if len(content) != size:
            raise DiscoveryError(f"blob {oid} is truncated")
    else:
        path = destination.joinpath(*(os.fsdecode(part) for part in name.split(b"/")))
        _copy_blob(stdout, size, path, mode, oid)
        content = None
    if stdout.read(1) != b"\n":
        raise DiscoveryError(f"blob {oid} has malformed batch framing")
    return content


def _write_tree_files(
    repo: Path, entries: list[tuple[bytes, str, str]], destination: Path
) -> dict[tuple[bytes, ...], bytes]:
    symlinks: dict[tuple[bytes, ...], bytes] = {}
    with tempfile.TemporaryFile() as requests, tempfile.TemporaryFile() as errors:
        for _, _, blob_oid in entries:
            requests.write(f"{blob_oid}\n".encode("ascii"))
        requests.seek(0)
        try:
            process = subprocess.Popen(
                ["git", "-C", str(repo), "--no-replace-objects", "cat-file", "--batch"],
                stdin=requests,
                stdout=subprocess.PIPE,
                stderr=errors,
                env=_git_env(),
            )
        except OSError as exc:
            raise DiscoveryError(f"cannot run Git: {exc}") from exc
        assert process.stdout is not None
        with process:
            try:
                for name, mode, blob_oid in entries:
                    content = _read_batch_blob(process.stdout, name, mode, blob_oid, destination)
                    if content is not None:
                        symlinks[tuple(name.split(b"/"))] = content
                return_code = process.wait()
            except BaseException:
                process.kill()
                raise
        if return_code:
            errors.seek(0)
            detail = os.fsdecode(errors.read()).strip()
            raise DiscoveryError(f"git cat-file --batch failed: {detail}")
    return symlinks


def _materialize_tree(repo: Path, oid: str, destination: Path) -> None:
    symlinks = _write_tree_files(repo, _tree_entries(repo, oid), destination)
    for name, target in symlinks.items():
        _resolve_link(b"/".join(name), target, symlinks)
    for name, target in symlinks.items():
        path = destination.joinpath(*(os.fsdecode(part) for part in name))
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(os.fsdecode(target), path)


def _checkout_root(repo: Path) -> Path:
    resolved_repo = repo.resolve(strict=True)
    try:
        root = _git(resolved_repo, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    except DiscoveryError as exc:
        raise DiscoveryError(f"{repo} is not a Git checkout: {exc}") from exc
    return Path(root).resolve(strict=True)


def _ensure_output(repo_root: Path, out: Path) -> tuple[Path, Path]:
    expanded = out.expanduser()
    target = expanded.resolve(strict=False)
    try:
        target.relative_to(repo_root)
    except ValueError:
        pass
    else:
        raise DiscoveryError("output must be outside the checkout")
    if os.path.lexists(expanded):
        raise DiscoveryError("output destination must be new")
    parent = target.parent
    if not parent.is_dir():
        raise DiscoveryError("output parent must already be a directory")
    return target, parent


def prepare_range(repo: Path, revisions: list[str], out: Path) -> None:
    """Export two committed snapshots, four full diffs, and a path summary."""
    ids = _validate_revisions(revisions)
    repo_root = _checkout_root(repo)
    target, parent = _ensure_output(repo_root, out)
    _check_first_parent_chain(repo_root, ids)

    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=parent))
    try:
        (stage / "before").mkdir()
        (stage / "after").mkdir()
        _materialize_tree(repo_root, ids[0], stage / "before")
        _materialize_tree(repo_root, ids[-1], stage / "after")
        steps = []
        for index, (old, new) in enumerate(zip(ids, ids[1:]), start=1):
            patch = _git(
                repo_root,
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--diff-algorithm=myers",
                "--binary",
                "--full-index",
                "--no-color",
                old,
                new,
                "--",
                attr_source=new,
            )
            (stage / f"{index:02d}.patch").write_bytes(patch)
            steps.append({"from": old, "to": new, "changed_names": _changed_names(repo_root, old, new)})
        summary = {
            "revisions": ids,
            "before": ids[0],
            "after": ids[-1],
            "steps": steps,
            "net_names": _changed_names(repo_root, ids[0], ids[-1]),
        }
        (stage / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
        )
        if os.path.lexists(target):
            raise DiscoveryError("output destination appeared while preparing evidence")
        os.rename(stage, target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _load_range(name: str) -> list[str]:
    settings = Path(__file__).with_name("difficulty.json")
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
        revisions = data["ranges"][name]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise DiscoveryError(f"range {name!r} is not available in difficulty.json") from exc
    if not isinstance(revisions, list):
        raise DiscoveryError(f"range {name!r} is malformed in difficulty.json")
    return revisions


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--range", dest="range_name", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        prepare_range(args.repo, _load_range(args.range_name), args.output)
    except DiscoveryError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
