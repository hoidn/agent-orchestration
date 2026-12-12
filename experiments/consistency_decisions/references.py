"""Find missing Python test examples and prepare verified historical lookups."""

from functools import cache
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


MATRIX = "docs/capability_status_matrix.md"
MODULE = r"tests/(?:[\w.-]+/)*(?:test_[\w.-]+|[\w.-]+_test)\.py"
REFERENCE = re.compile(rf"(?<![\w./-])(?:\.\./)?({MODULE})(?![\w./-])")
ABSENT = re.compile(r"`?\s+(?:no longer exists|does not exist|doesn't exist)\b", re.I)


def split_row(line):
    """Only unescaped pipes outside inline code delimit columns."""
    text = line.strip()[1:-1]
    start = 0
    cells = []
    for token in re.finditer(r"\\.|(`+).*?\1|\|", text):
        if token[0] == "|":
            cells.append(text[start : token.start()].strip())
            start = token.end()
    cells.append(text[start:].strip())
    return cells


def table(lines):
    header = next(i for i, line in enumerate(lines) if line.startswith("| Surface / feature |"))
    if split_row(lines[header])[5] != "Example / reference":
        raise ValueError("unexpected matrix columns")
    for i in range(header + 2, len(lines)):
        if not lines[i].strip():
            break
        cells = split_row(lines[i])
        if len(cells) != 7 or not lines[i].strip().endswith("|"):
            raise ValueError(f"malformed matrix row {i + 1}")
        yield i, cells


def inspect(repo, revision):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=repo, text=True)

    @cache
    def files(commit):
        return set(git("ls-tree", "-r", "--name-only", commit, "--", "tests").splitlines())

    @cache
    def previous(paths):
        # Only propose the parent of the last removal. Older or mixed histories need review.
        last = git("log", "--first-parent", "-1", "--format=%H", revision, "--", *paths).strip()
        if not last:
            return None, []
        parents = git("rev-list", "--parents", "-1", last).split()[1:]
        if not parents or not set(paths) <= files(parents[0]):
            return None, []
        if not git("ls-tree", "--name-only", parents[0], "--", MATRIX):
            return None, []
        short = git("rev-parse", "--short=12", parents[0]).strip()
        rows = table(git("show", f"{short}:{MATRIX}").splitlines())
        return short, [(c[0], c[5]) for _, c in rows]

    def classify(feature, status, cell, missing):
        if status.startswith(("Retired", "Future", "Legacy", "Designed", "Planned")):
            return "inactive", None
        if not missing:
            return "current", None
        if all(ABSENT.match(cell[m.end() :]) for m in missing):
            return "explicit_absence", None
        if not status.startswith(("Implemented", "Partial", "Library")):
            return "unresolved", None
        paths = tuple(m[1] for m in missing)
        bare = "; ".join(f"`{path}`" for path in paths)
        if cell != bare and not cell.startswith("Historical tests via "):
            return "unresolved", None
        short, old = previous(paths)
        if not short or old.count((feature, bare)) != 1:
            return "unresolved", None
        commands = " and ".join(f"`git show {short}:{path}`" for path in paths)
        suggestion = f"Historical tests via {commands}"
        if cell == suggestion:
            return "historical", None
        if cell == bare:
            return "eligible", suggestion
        return "unresolved", None

    if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", revision):
        raise ValueError("expected a full commit ID")
    original = git("show", f"{revision}:{MATRIX}").splitlines(keepends=True)
    changed = original.copy()
    rows = []
    for i, cells in table(original):
        cell = cells[5]
        refs = list(REFERENCE.finditer(cell))
        if not refs:
            continue
        missing = [m for m in refs if m[1] not in files(revision)]
        kind, replacement = classify(cells[0], cells[1], cell, missing)
        rows.append(
            dict(
                feature=cells[0],
                examples=cell,
                disposition=kind,
                paths=[m[1] for m in refs],
                missing=[m[1] for m in missing],
            )
        )
        if replacement:
            if original[i].count(cell) != 1:
                raise ValueError(f"ambiguous example in row {i + 1}")
            changed[i] = original[i].replace(cell, replacement)
    counts = dict(
        test_module_references=sum(len(r["paths"]) for r in rows),
        missing_references=sum(len(r["missing"]) for r in rows),
        eligible_rows=sum(r["disposition"] == "eligible" for r in rows),
        unresolved_rows=sum(r["disposition"] == "unresolved" for r in rows),
    )
    patch = "".join(difflib.unified_diff(original, changed, fromfile=f"a/{MATRIX}", tofile=f"b/{MATRIX}"))
    return dict(revision=revision, counts=counts, rows=rows), patch


def main(operation):
    binding = json.loads(Path("binding.json").read_bytes())
    audit, patch = inspect(binding["repo"], binding["revision"])
    pending = audit["counts"]["unresolved_rows"]
    if operation == "reconcile":
        Path("audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
        action = "REVIEW" if patch or pending else "QUIET"
    elif operation == "follow":
        if json.loads(Path("audit.json").read_bytes()) != audit:
            raise ValueError("the evidence changed during review")
        if patch:
            Path("fix.patch").write_text(patch, encoding="utf-8")
        action = "WAIT" if pending else "REVIEW"
    else:
        raise ValueError("expected reconcile or follow")
    result = json.dumps({"action": action})
    if "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ:
        Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(result, encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main(sys.argv[1])
