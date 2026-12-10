"""The leak scanner of TB reviewers P1 (docs/plans/2026-12-09-tb-reviewers-p1-plan.md, section 5).

`scan(root, ids, task_text, task_name)` walks one call directory and returns its hits, sorted dicts
`{"path", "rule", "found"}`; any hit refuses the launch (and, at freeze, makes the end state ineligible). It reads every
entry's name, type, mode and modification time, and every regular file's bytes, text or binary alike: ids and ASCII
patterns are matched in the raw bytes, case-insensitively. Rules:

- names: harness or verifier output (`HARNESS_NAME`), a hidden entry of a vendor's CLI (`HIDDEN_VENDOR`);
- names and contents: the given ids (the trials' Hub ids, the row ids), verifier-result strings (`VERIFIER`), the
  harness's trial-name form `<task>__<suffix>`, the bare task name unless the task text holds it, and vendor, CLI and model names (`VENDOR`) unless the same pattern
  occurs in the task text, where it tells nothing about the candidate;
- entries: a symlink, a special file, a mode other than 0444 (files) or 0555 (directories), a modification time other
  than `MTIME`.

`scan_text(text, ...)` applies the content rules to one text (a rendered prompt). Standard library only.
"""

import os
import re
import stat
from pathlib import Path

MTIME = 1767225600  # 2026-01-01T00:00:00Z: every entry of a call directory
MTIME_NS = MTIME * 10**9
FILE_MODE, DIR_MODE = 0o444, 0o555
HARNESS_NAME = re.compile(
    r"verifier|reward.*|ctrf.*|test-stdout.*|result\.json|trial\.log|trajectory.*|.*\.trajectory\.jsonl|"
    r"manifest\.json|lock\.json|config\.json|members_index\.json|claude-code\.txt|codex\.txt|antigravity-.*|"
    r"copilot-.*|gemini-cli.*|agent\.log|agent-.*\.log", re.I)
HIDDEN_VENDOR = (".claude", ".codex", ".gemini", ".antigravity", ".copilot", ".openai", ".anthropic", ".agents")
VERIFIER = (b'"reward"', b"reward.txt", b"verifier_result", b"ctrf", b"rewardfilenotfounderror",
            b"verifiertimeouterror", b"regrade__")
VENDOR = (rb"claude", rb"anthropic", rb"codex", rb"openai", rb"chatgpt", rb"gpt-", rb"gemini", rb"antigravity",
          rb"copilot", rb"opus[\s_-]*5", rb"sonnet[\s_-]*5", rb"haiku[\s_-]*5", rb"fable[\s_-]*5",
          rb"astra[\s_-]*6|6(?:\.2)?[\s_-]*astra", rb"luna[\s_-]*6|6[\s_-]*luna")


def content_rules(ids, task_text, task_name):
    """[(rule, compiled bytes pattern)] matched against lowercased bytes; a vendor pattern the task text matches is
    dropped."""
    told = task_text.lower().encode()
    vendor = [pattern for pattern in VENDOR if not re.search(pattern, told)]
    rules = [("verifier string", re.compile(b"|".join(map(re.escape, VERIFIER)))),
             ("trial name", re.compile(re.escape(task_name.lower().encode()) + rb"__[0-9a-z]"))]
    if task_name.lower() not in task_text.lower():
        rules.append(("task name", re.compile(re.escape(task_name.lower().encode()))))
    if ids:
        rules.append(("id", re.compile(b"|".join(re.escape(i.lower().encode()) for i in sorted(ids)))))
    if vendor:
        rules.append(("vendor word", re.compile(b"|".join(vendor))))
    return rules


def content_hits(data, rules, path):
    lowered = data.lower()
    return [{"path": path, "rule": rule, "found": found.group(0).decode(errors="replace")}
            for rule, pattern in rules if (found := pattern.search(lowered))]


def scan_text(text, ids, task_text, task_name):
    return content_hits(text.encode(), content_rules(ids, task_text, task_name), "<text>")


def entry_hits(path, rel, st):
    """The type, mode and modification-time rules of one entry (lstat result `st`)."""
    if stat.S_ISLNK(st.st_mode):
        return [{"path": rel, "rule": "symlink", "found": os.readlink(path)}]
    if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
        return [{"path": rel, "rule": "special file", "found": oct(st.st_mode)}]
    hits, want = [], DIR_MODE if stat.S_ISDIR(st.st_mode) else FILE_MODE
    if stat.S_IMODE(st.st_mode) != want:
        hits.append({"path": rel, "rule": "mode", "found": oct(stat.S_IMODE(st.st_mode))})
    if st.st_mtime_ns != MTIME_NS:
        hits.append({"path": rel, "rule": "mtime", "found": str(st.st_mtime)})
    return hits


def name_hits(name, rel, rules):
    hits = []
    if HARNESS_NAME.fullmatch(name):
        hits.append({"path": rel, "rule": "harness name", "found": name})
    if name.lower().startswith(HIDDEN_VENDOR):
        hits.append({"path": rel, "rule": "hidden vendor entry", "found": name})
    return hits + [dict(hit, rule=f"name {hit['rule']}") for hit in content_hits(rel.encode(), rules, rel)]


def scan(root, ids, task_text, task_name):
    """The hits of every entry under `root` (itself included, as "."); symlinks are reported, never followed."""
    root, rules, hits = Path(root), content_rules(ids, task_text, task_name), []
    hits += entry_hits(root, ".", os.lstat(root))
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(dirnames + filenames):
            path = Path(dirpath, name)
            rel, st = path.relative_to(root).as_posix(), os.lstat(path)
            hits += name_hits(name, rel, rules) + entry_hits(path, rel, st)
            if stat.S_ISREG(st.st_mode):
                hits += content_hits(path.read_bytes(), rules, rel)
    return sorted(hits, key=lambda hit: (hit["path"], hit["rule"]))
