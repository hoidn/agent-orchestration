"""Prepare candidate-safe, commit-pinned source packets for the replay."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile


_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_EVENT_ID = re.compile(r"[A-Za-z0-9._-]+\Z")
_CITATION = re.compile(r"(.+):(\d+)-(\d+)\Z")


def _argv(repo: Path, *args: str) -> list[str]:
    return ["git", "--no-replace-objects", "-C", str(repo), *args]


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(_argv(repo, *args), capture_output=True, check=False,
                          env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})


def _text(proc: subprocess.CompletedProcess[bytes]) -> str:
    return proc.stdout.decode("utf-8", errors="replace").strip()


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _path(value: object) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ValueError(f"invalid Git source path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts) or path.as_posix() != value:
        raise ValueError(f"source path must stay inside the repository: {value!r}")
    return value


def _refs(case: dict, source_paths: list[str]) -> list[str]:
    refs = case.get("citation_refs", [])
    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs) or len(set(refs)) != len(refs):
        raise ValueError("citation_refs must be unique path:line-line strings")
    for ref in refs:
        match = _CITATION.fullmatch(ref)
        if not match or match.group(1) not in source_paths or int(match.group(2)) < 1 or int(match.group(3)) < int(match.group(2)):
            raise ValueError(f"invalid or undeclared citation reference: {ref!r}")
    _scripted_citations(case, refs)
    return refs


def _scripted_citations(case: dict, refs: list[str]) -> None:
    for answer in (case.get("assessor"), case.get("reader")):
        if answer is None:
            continue
        finding = answer.get("finding") if answer.get("variant") == "RESOLVED" else answer
        if isinstance(finding, dict) and any(ref not in refs for ref in finding.get("evidence", [])):
            raise ValueError("scripted finding cites a range not declared in citation_refs")


def _commit_exists(repo: Path, commit: object, checks: list[dict]) -> bool:
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        checks.append({"name": "commit", "commit": commit, "returncode": None, "reason": "Commit must be a full object ID."})
        return False
    args = ("rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}")
    proc = _git(repo, *args)
    checks.append({"name": "commit", "commit": commit, "argv": _argv(repo, *args), "returncode": proc.returncode})
    return proc.returncode == 0 and _text(proc) == commit


def _validate_range(repo: Path, case: dict, checks: list[dict], receipts: list[dict]) -> tuple[str, str]:
    for key in ("base_commit", "head_commit"):
        if not _commit_exists(repo, case.get(key), checks):
            commit = case.get(key)
            receipts.append({"status": "MISSING", "commit": commit, "path": None,
                             "reason": f"Commit object {commit!r} is unavailable or not a full commit ID."})
            return "INCOMPLETE", f"Missing or invalid {key} {commit!r}; restore the object before replay. No fetch was attempted."

    head = case["head_commit"]
    args = ("rev-list", "--parents", "-n", "1", head)
    proc = _git(repo, *args)
    actual_parents = _text(proc).split()[1:] if proc.returncode == 0 else []
    checks.append({"name": "parents", "argv": _argv(repo, *args), "returncode": proc.returncode})
    if proc.returncode or case.get("first_parent") != (actual_parents[0] if actual_parents else None) or case.get("parent_commits") != actual_parents:
        receipts.append({"status": "MISSING", "commit": head, "path": None,
                         "reason": "Recorded parent metadata does not match the pinned commit object."})
        return "INCOMPLETE", "Pinned parent metadata is missing or does not match the commit object."

    args = ("merge-base", "--is-ancestor", case["base_commit"], head)
    proc = _git(repo, *args)
    checks.append({"name": "range", "argv": _argv(repo, *args), "returncode": proc.returncode})
    if proc.returncode == 1:
        reason = f"Base {case['base_commit']} is not an ancestor of head {head}; reconstruct the range before replay."
        receipts.append({"status": "MISSING", "commit": head, "path": None, "reason": reason})
        return "RECONSTRUCTION_REQUIRED", reason
    if proc.returncode:
        return "INCOMPLETE", "Git could not verify the pinned range; restore missing history and retry."
    return "READY", ""


def _line_citations(path: str, content: str, refs: list[str]) -> tuple[list[dict], list[str]]:
    lines = content.splitlines()
    selected, errors = [], []
    for ref in refs:
        match = _CITATION.fullmatch(ref)
        if match.group(1) != path:
            continue
        start, end = int(match.group(2)), int(match.group(3))
        if end > len(lines):
            errors.append(f"Citation {ref} is outside the pinned source file.")
        else:
            selected.append({"ref": ref, "line_start": start, "line_end": end, "text": "\n".join(lines[start - 1:end])})
    return selected, errors


def _source_receipt(repo: Path, head: str, path: str, refs: list[str]) -> tuple[dict, list[str]]:
    lookup_args = ("rev-parse", "--verify", "--end-of-options", f"{head}:{path}")
    lookup = _git(repo, *lookup_args)
    commands = [{"argv": _argv(repo, *lookup_args), "returncode": lookup.returncode}]
    if lookup.returncode:
        return {"status": "MISSING", "commit": head, "path": path,
                "reason": f"Missing source path {path} at {head}.", "commands": commands}, [f"Missing source path {path} at {head}."]

    blob_id = _text(lookup)
    type_args = ("cat-file", "-t", blob_id)
    blob_args = ("cat-file", "blob", blob_id)
    blob_type, blob = _git(repo, *type_args), _git(repo, *blob_args)
    commands.extend({"argv": _argv(repo, *args), "returncode": proc.returncode} for args, proc in ((type_args, blob_type), (blob_args, blob)))
    if blob_type.returncode or _text(blob_type) != "blob" or blob.returncode:
        return {"status": "MISSING", "commit": head, "path": path, "blob_id": blob_id,
                "reason": f"Could not read source blob for {path} at {head}.", "commands": commands}, [f"Could not read source blob for {path} at {head}."]
    try:
        content = blob.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return {"status": "MISSING", "commit": head, "path": path, "blob_id": blob_id,
                "reason": f"Source path {path} at {head} is not UTF-8 text.", "commands": commands}, [f"Source path {path} at {head} is not UTF-8 text."]

    citations, errors = _line_citations(path, content, refs)
    return {"status": "READY", "commit": head, "path": path, "blob_id": blob_id,
            "content": content, "citations": citations, "commands": commands,
            "command": commands[-1]}, errors


def _write_packet(out: Path, event_id: str, data: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{event_id}.json"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=out, prefix=f".{event_id}.", delete=False) as temp:
        json.dump(data, temp, ensure_ascii=False, indent=2)
        temp.write("\n")
        temp_path = Path(temp.name)
    os.replace(temp_path, target)
    return target


def prepare_case(repo: Path, case: dict, out: Path) -> dict:
    """Capture declared source blobs at a pinned head without reading checkout files."""
    repo_path = Path(repo).resolve(strict=True)
    root_result = _git(repo_path, "rev-parse", "--show-toplevel")
    if root_result.returncode:
        raise ValueError(f"not a Git worktree: {repo_path}")
    repo_root = Path(_text(root_result)).resolve(strict=True)
    out_path = Path(out).resolve()
    if _inside(out_path, repo_root):
        raise ValueError(f"output directory must be outside the inspected repository: {out_path}")

    event_id = case.get("event_id")
    if not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id):
        raise ValueError(f"invalid event_id: {event_id!r}")
    source_paths = [_path(path) for path in case.get("source_paths", [])]
    if not source_paths or len(set(source_paths)) != len(source_paths):
        raise ValueError("source_paths must contain unique repository-relative paths")
    refs = _refs(case, source_paths)
    metadata = {key: case[key] for key in (
        "event_id", "base_commit", "first_parent", "parent_commits", "head_commit", "scope", "question_id",
        "question", "governing_choice", "reader_routes", "source_paths", "follow_up",
    ) if key in case}
    packet = {"schema_version": 1, "status": "READY", **metadata, "checks": [], "receipts": [], "evidence": refs}

    def finish(status: str, reason: str = "") -> dict:
        packet["status"], packet["reason"] = status, reason
        path = _write_packet(out_path, event_id, packet)
        return {"status": status, "event_id": event_id, "packet": str(path), "reason": reason}

    status, reason = _validate_range(repo_root, case, packet["checks"], packet["receipts"])
    if status != "READY":
        return finish(status, reason)
    errors = []
    for path in source_paths:
        receipt, failures = _source_receipt(repo_root, case["head_commit"], path, refs)
        packet["receipts"].append(receipt)
        errors.extend(failures)
    if errors:
        return finish("INCOMPLETE", " ".join(errors))
    return finish("READY")
