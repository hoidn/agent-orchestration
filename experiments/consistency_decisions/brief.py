"""Build a bounded review brief from committed Git objects."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from typing import Mapping
from urllib.parse import unquote, urlsplit

from .discovery import _git


MAX_BRIEF_CHARS = 90_000
_SOURCE_CHARS = 6_000
_DIFF_CHARS = 34_000
_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^\s)>]+)>?(?:\s+[^)]*)?\)")


def _path(value: object) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ValueError("unsafe repository path")
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value or any(p in ("", ".", "..", ".git") for p in path.parts):
        raise ValueError("unsafe repository path")
    return value


def _read(repo: Path, head: str, path: str) -> tuple[str | None, str | None]:
    try:
        path = _path(path)
    except ValueError as exc:
        return None, f"Excluded unsafe source {path!r}: {exc}."
    try:
        entries = [row for row in _git(repo, "--literal-pathspecs", "ls-tree", "-z", "--full-tree", head, "--", path).split(b"\0") if row]
    except ValueError as exc:
        return None, f"Could not inspect source at head {head}: {path}: {exc}."
    rows = [row.partition(b"\t") for row in entries]
    hit = next((meta.split() for meta, sep, name in rows if sep and name.decode("utf-8", "replace") == path), None)
    if not hit:
        return None, f"Missing source at head {head}: {path}."
    mode, kind, oid = hit
    if kind != b"blob" or mode not in (b"100644", b"100755"):
        return None, f"Excluded symlink or non-regular source at head {head}: {path}."
    oid = oid.decode("ascii")
    try:
        if int(_git(repo, "cat-file", "-s", oid).decode()) > 5 * 1024 * 1024:
            return None, f"Excluded oversized source at head {head}: {path}."
        return _git(repo, "cat-file", "blob", oid).decode("utf-8"), None
    except UnicodeDecodeError:
        return None, f"Excluded non-UTF-8 source at head {head}: {path}."
    except ValueError as exc:
        return None, f"Could not read source blob at head {head}: {path}: {exc}."


def _links(source: str, content: str) -> list[str]:
    found = []
    for match in _LINK.finditer(content):
        url = urlsplit(unquote(match.group(1)))
        if url.scheme or url.netloc or not url.path.lower().endswith(".md"):
            continue
        target = posixpath.normpath(url.path.lstrip("/") if url.path.startswith("/") else posixpath.join(posixpath.dirname(source), url.path))
        if target not in (".", "..") and not target.startswith("../") and target not in found:
            found.append(target)
    return found


def _excerpt(text: str, limit: int, anchor: str = "") -> tuple[str, int]:
    if len(text) <= limit:
        return text, 0
    position = text.find(anchor) if anchor and len(anchor) <= limit else -1
    start = max(0, min(position - (limit - len(anchor)) // 2, len(text) - limit)) if position >= 0 else 0
    end = start + limit if position >= 0 else text.rfind("\n", 0, limit) + 1
    if end <= start:
        end = min(len(text), start + limit)
    return text[start:end], start


def _steps(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    chain = _git(repo, "rev-list", "--first-parent", head).decode().split()
    if base not in chain:
        raise ValueError(f"base {base} is not on head {head}'s first-parent history")
    commits = list(reversed(chain[:chain.index(base)]))
    parents = [base, *commits[:-1]]
    return list(zip(parents[:len(commits)], commits, strict=True))


def _changes(repo: Path, steps: list[tuple[str, str]], omitted: list[str]) -> tuple[list[str], str]:
    changed, patches, used = [], [], 0
    for index, (parent, commit) in enumerate(steps, 1):
        names = _git(repo, "diff", "--name-only", "--no-renames", "-z", parent, commit, "--").split(b"\0")
        for raw in names:
            if not raw:
                continue
            try:
                path = raw.decode("utf-8")
            except UnicodeDecodeError:
                omitted.append(f"Excluded non-UTF-8 changed path in {commit} (Git bytes {raw.hex()}).")
                continue
            if path not in changed:
                changed.append(path)
            patch = _git(repo, "--literal-pathspecs", "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--unified=1", parent, commit, "--", path, attr_source=commit).decode("utf-8", "replace")
            if len(patch) > 2_000:
                patch = patch[:1_900].rsplit("\n", 1)[0] + "\n[per-file diff truncated]"
                omitted.append(f"Truncated diff for {path} in {commit}.")
            part = f"### {index}. {parent} -> {commit}\n{patch}"
            if used + len(part) > _DIFF_CHARS:
                omitted.append(f"Excluded remaining first-parent changes from {parent} -> {commit} by the diff limit.")
                return changed, "\n".join(patches)
            patches.append(part)
            used += len(part)
    return changed, "\n".join(patches)


def _primary(opened: dict, changed: list[str], omitted: list[str]) -> tuple[list[str], dict[str, str]]:
    pending, first_issue_quotes = [], {}
    first_issue = next(iter(opened.values()), {})
    for issue in opened.values():
        for field in ("guide_path", "rule_path"):
            try:
                path = _path(issue[field])
            except (ValueError, KeyError):
                omitted.append(f"Excluded invalid pending {field}: {issue.get(field)!r}.")
                continue
            if path not in pending:
                pending.append(path)
            if issue is first_issue:
                quote_field = "guide_quote" if field == "guide_path" else "rule_quote"
                first_issue_quotes[path] = issue.get(quote_field, "")
    docs = [p for p in changed if p.lower().endswith(".md") and p != "docs/index.md"]
    def rank(path: str) -> tuple[int, str]:
        if path.startswith("docs/") and path.count("/") == 1 and path != "docs/capability_status_matrix.md":
            return 0, path
        if path.startswith("specs/"):
            return 1, path
        if path.startswith("docs/") and path.count("/") > 1:
            return 2, path
        return 3, path
    docs.sort(key=rank)
    ordered = [path for path in dict.fromkeys([*pending, *docs]) if path != "docs/index.md"]
    primary = ordered[:6]
    omitted.extend(f"Excluded primary source by limit: {path}." for path in ordered[6:])
    primary.append("docs/index.md")
    return primary, first_issue_quotes


def _patch_sources(repo: Path, head: str, primary: list[str], omitted: list[str]) -> tuple[dict[str, str], list[str]]:
    current, linked = {}, []
    for path in primary:
        content, reason = _read(repo, head, path)
        if reason:
            omitted.append(reason)
        elif content is not None:
            current[path] = content
    for source in primary:
        if source == "docs/index.md" or source not in current:
            continue
        for path in _links(source, current[source]):
            if path not in primary and path not in linked:
                linked.append(path)
    return current, linked


def _fit(brief: dict) -> dict:
    while len(json.dumps(brief, ensure_ascii=False)) > MAX_BRIEF_CHARS:
        excess = len(json.dumps(brief, ensure_ascii=False)) - MAX_BRIEF_CHARS
        if brief["sources"]:
            path = next(reversed(brief["sources"]))
            value = brief["sources"][path]
            if len(value) > 256:
                brief["sources"][path] = _excerpt(value, max(0, len(value) - excess - 128))[0]
                note = f"Truncated source to satisfy packet limit: {path}."
            else:
                brief["sources"].pop(path)
                note = f"Excluded source to satisfy packet limit: {path}."
        elif brief["changes"]:
            brief["changes"] = brief["changes"][:max(0, len(brief["changes"]) - excess - 128)]
            note = "Truncated chronological changes to satisfy packet limit."
        else:
            raise ValueError("prior and omission metadata exceed the brief limit")
        if note not in brief["omitted"]:
            brief["omitted"].append(note)
    return brief


def _prior_copy(prior: Mapping[str, object]) -> dict:
    if not isinstance(prior, Mapping):
        raise ValueError("prior must be a mapping of open issue IDs")
    opened = json.loads(json.dumps(dict(prior), ensure_ascii=False, allow_nan=False))
    if any(not isinstance(key, str) or not isinstance(item, dict) or any(not isinstance(item.get(k), str) for k in ("guide_path", "rule_path", "reason")) for key, item in opened.items()):
        raise ValueError("prior must map issue IDs to guide_path, rule_path and reason strings")
    if any(any(field in item and not isinstance(item[field], str) for field in ("guide_quote", "rule_quote")) for item in opened.values()):
        raise ValueError("prior guide_quote and rule_quote values must be strings")
    if len(json.dumps(opened, ensure_ascii=False)) > MAX_BRIEF_CHARS // 2:
        raise ValueError("prior open issues exceed the brief limit")
    return opened


def build_brief(repo: Path, base: str, head: str, prior: Mapping[str, object]) -> dict:
    """Return full IDs, exact head excerpts, first-parent diffs and open issues."""
    root = Path(_git(Path(repo).resolve(strict=True), "rev-parse", "--show-toplevel").decode().strip()).resolve(strict=True)

    def resolve(ref: str) -> str:
        return _git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()

    base_id, head_id = resolve(base), resolve(head)
    opened = _prior_copy(prior)
    steps = _steps(root, base_id, head_id)
    omitted = []
    changed, changes = _changes(root, steps, omitted)
    primary, priority = _primary(opened, changed, omitted)
    current, secondary = _patch_sources(root, head_id, primary, omitted)
    fixed = {"base": base_id, "head": head_id, "sources": {}, "omitted": omitted, "changes": changes, "open": opened}
    remaining = max(0, MAX_BRIEF_CHARS - 3_000 - len(json.dumps({k: v for k, v in fixed.items() if k != "sources"}, ensure_ascii=False)))
    sources = {}
    for path, content in current.items():
        limit = 12_000 if path in priority else _SOURCE_CHARS
        anchor = priority.get(path, "")
        excerpt, start = _excerpt(content, min(limit, remaining), anchor)
        sources[path] = excerpt
        remaining -= len(excerpt)
        if len(excerpt) < len(content):
            omitted.append(f"Truncated source at head {head_id}: {path}, characters {start}-{start + len(excerpt)} of {len(content)}.")
    for path in secondary:
        if len([key for key in sources if key not in primary]) >= 2 or remaining < _SOURCE_CHARS:
            omitted.append(f"Excluded linked source by remaining brief limit: {path}.")
            continue
        content, reason = _read(root, head_id, path)
        if reason:
            omitted.append(reason)
        elif content is not None:
            excerpt, start = _excerpt(content, min(_SOURCE_CHARS, remaining))
            sources[path] = excerpt
            remaining -= len(excerpt)
            if len(excerpt) < len(content):
                omitted.append(f"Truncated source at head {head_id}: {path}, characters {start}-{start + len(excerpt)} of {len(content)}.")
    return _fit({**fixed, "sources": sources})
