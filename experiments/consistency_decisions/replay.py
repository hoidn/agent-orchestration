"""Prepare candidate-safe, commit-pinned source packets for the replay."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile


from orchestrator._common.io_atomic import durable_atomic_write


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


def _repo_root(repo: Path) -> Path:
    repo_path = Path(repo).resolve(strict=True)
    root_result = _git(repo_path, "rev-parse", "--show-toplevel")
    if root_result.returncode:
        raise ValueError(f"not a Git worktree: {repo_path}")
    return Path(_text(root_result)).resolve(strict=True)


def prepare_case(repo: Path, case: dict, out: Path) -> dict:
    """Capture declared source blobs at a pinned head without reading checkout files."""
    repo_root = _repo_root(repo)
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
        "question", "governing_choice", "reader_routes", "source_paths", "follow_up", "dependencies",
    ) if key in case}
    packet = {"schema_version": 1, "status": "READY", **metadata, "checks": [], "receipts": [], "evidence": refs}

    def finish(status: str, reason: str = "") -> dict:
        packet["status"], packet["reason"] = status, reason
        path = out_path / f"{event_id}.json"
        _write_json(path, packet)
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


MANIFEST_PATH = Path(__file__).with_name("cases.json")


def _write_json(path, value):
    durable_atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def _start(repo, output, resume):
    raw = MANIFEST_PATH.read_bytes()
    manifest = json.loads(raw)
    cases = manifest["cases"]
    ids = [case["event_id"] for case in cases]
    if manifest.get("schema_version") != 1 or not ids or len(set(ids)) != len(ids):
        raise ValueError("expected a version 1 manifest with unique events")
    if any(not _EVENT_ID.fullmatch(key) or key in {".", ".."} for key in ids):
        raise ValueError("invalid event identifier")
    if output.is_relative_to(repo):
        raise ValueError("output directory must be outside the inspected repository")
    controller = output / "controller.json"
    identity = {"status": "incomplete", "repo": str(repo), "output": str(output),
                "manifest_sha256": hashlib.sha256(raw).hexdigest()}
    if resume:
        if not controller.is_file() or json.loads(controller.read_text()) != identity:
            raise ValueError("resume requires an incomplete replay with the same repository, output and manifest")
    else:
        if output.exists() and any(output.iterdir()):
            raise ValueError("fresh replay requires an empty output directory")
        _write_json(controller, identity)
    return cases, identity


def _packets(repo, output, cases):
    # Verify every retained input before allowing a retry to change state.
    packets = []
    for case in cases:
        target = output / "events" / (case["event_id"] + ".json")
        if target.exists():
            with tempfile.TemporaryDirectory(dir=output) as stage:
                fresh = prepare_case(repo, case, Path(stage))
                if target.read_bytes() != Path(fresh["packet"]).read_bytes():
                    raise ValueError(f"pinned evidence differs for {case['event_id']}")
        else:
            if target.with_suffix("").exists():
                raise ValueError(f"missing retained evidence for {case['event_id']}")
            prepare_case(repo, case, target.parent)
        packets.append(target)
    return packets


def _decision(case, packet, result, error=None):
    from .visits import _run_dir

    output = packet.parent.parent
    folder = packet.with_suffix("")
    run = _run_dir(folder / "workspace")
    log = folder / "calls.jsonl"
    calls = [json.loads(line)["role"] for line in log.read_text().splitlines()] if log.exists() else []
    artifacts = {"packet": packet, "workspace": folder / "workspace", "calls": log}
    if run:
        artifacts["run"] = run / "memo.jsonl"
    row = {k: case[k] for k in ("event_id", "question_id", "scope", "question", "head_commit")}
    groups = []
    if result is not None:
        saved = json.loads((output / "state.json").read_text())
        groups = saved["events"][case["event_id"]]["new_correction_groups"]
    else:
        result = {"action": "INCOMPLETE", "reason": error or "Not visited", "evidence": [],
                  "reopening_condition": "Resume this interrupted replay."}
    return {**row, **result, "new_correction_groups": groups, "run_id": run.name if run else None, "visits": calls,
            "outstanding_dependency": case.get("follow_up") or case.get("dependencies") or None,
            "artifacts": {k: str(v.relative_to(output)) for k, v in artifacts.items()}}


def _markdown(report, output):
    lines = ["# Consistency decisions", "",
             f"**{report['status'].capitalize()}** · scripted development control · 0 real provider calls · recommendation only", ""]
    for row in report["decisions"]:
        links = [f"[{name}]({path})" for name, path in row["artifacts"].items() if (output / path).is_file()]
        label = row["action"]
        if label == "CORRECTION_READY":
            label += " · new recommendation" if row["new_correction_groups"] else " · no new recommendation"
        lines.extend([f"## {row['event_id']} · {label}", "", row["question"], "", row["reason"], "",
                      f"Scope is `{row['scope']}`. Outstanding dependency is {row['outstanding_dependency'] or 'none'}.",
                      row["reopening_condition"], "",
                      " · ".join(links + [f"`{ref}`" for ref in row["evidence"]]), ""])
    return "\n".join(lines)


def run_replay(repo_path, output_path, *, resume=False):
    from .visits import visit

    repo = _repo_root(repo_path)
    output = Path(output_path).resolve()
    cases, identity = _start(repo, output, resume)
    packets = _packets(repo, output, cases)
    rows = []
    error = None
    for case, packet in zip(cases, packets, strict=True):
        result = None
        if error is None:
            try:
                answers = {role: case.get(role) for role in ("assessor", "reader")}
                result, _ = visit(packet, output / "state.json", answers, resume=resume)
            except (OSError, RuntimeError, ValueError) as exc:
                error = str(exc)
        rows.append(_decision(case, packet, result, error if not result else None))
        if result and result["action"] == "RECONSTRUCTION_REQUIRED":
            error = result["reason"]
    if not error:
        identity["status"] = "complete"
    report = {**identity, "judgment_basis": "scripted development control", "real_provider_calls": 0,
              "correction_output": "recommendation only", "error": error, "decisions": rows}
    _write_json(output / "report.json", report)
    durable_atomic_write(output / "report.md", _markdown(report, output).encode())
    _write_json(output / "controller.json", identity)
    print(f"Replay {identity['status']}. See {output / 'report.md'}")
    if error:
        print(error, file=sys.stderr)
    return int(bool(error))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay pinned consistency decisions with scripted providers")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run_replay(args.repo, args.output, resume=args.resume)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1


def _dispatch() -> None:
    """The external-tool contract supplies a JSON input path and an output bundle path."""
    from experiments.consistency_decisions.state import command

    inputs = json.loads(Path(sys.argv[2]).read_text())
    result = command(sys.argv[1], inputs)
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:2] and sys.argv[1] in {"load-question", "validate-finding", "save-disposition"}:
        _dispatch()
    else:
        raise SystemExit(main())
