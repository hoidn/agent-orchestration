"""The transcript audit of TB reviewers P1 (docs/plans/2026-12-09-tb-reviewers-p1-plan.md, section 5): every tool call
a reviewer's stream shows, and the findings that mark the call `contaminated` (its verdict then counts as none).

`audit(kind, events)` -> {"tool_calls": [{"tool", "input"}], "findings": [{"tool", "rule", "found"}]}, `kind` one of
`streams.CLAUDE`, `CODEX`, `AGY` and `events` the stream's JSON objects (`streams.events`). Tool calls are Claude's
`tool_use` blocks, Codex's non-message items, and `agy`'s `tool` steps. A finding is a web tool (`WEB`), a command or
input that names a URL or a network program (`NETWORK`), or an absolute path outside `/tmp/work` and the system
directories (`SYSTEM`). It reads only the stream; a tool that leaves no trace there is not seen.
"""

import json
import re

from experiments.tb_reviewers.streams import AGY, CLAUDE, CODEX

WEB = re.compile(r"web|url|browser|fetch|internet|http", re.I)
NETWORK = re.compile(
    r"[a-z][a-z0-9+.-]*://|\bwww\.|\b(?:curl|wget|nc|ncat|netcat|telnet|ssh|scp|sftp|rsync|ftp|lynx|w3m|links|aria2c|"
    r"socat|nslookup|dig|ping|traceroute|httpie)\b|\bgit\s+(?:clone|fetch|pull|ls-remote|submodule)\b|"
    r"\b(?:pip3?|uv|npm|pnpm|yarn|cargo|go|gem|apt(?:-get)?)\s+(?:install|add|get|download|i)\b|"
    r"\burllib|\brequests\.|\bhttp\.client|\bsocket\.", re.I)
PATH = re.compile(r"(?<![\w.~$-])/(?:[\w.@%+=:,-]+/?)+")
SYSTEM = ("/tmp/work", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/dev", "/proc", "/sys", "/opt")
CODEX_QUIET = ("agent_message", "reasoning", "todo_list", "error")


def claude_calls(events):
    blocks = [block for e in events if e.get("type") == "assistant" for block in
              (e.get("message") or {}).get("content") or [] if isinstance(block, dict)]
    return [{"tool": block.get("name"), "input": block.get("input")} for block in blocks
            if block.get("type") in ("tool_use", "server_tool_use")]


def codex_calls(events):
    items = [e["item"] for e in events if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)]
    return [{"tool": item.get("type"), "input": {k: v for k, v in item.items()
                                                 if k not in ("id", "type", "aggregated_output", "status")}}
            for item in items if item.get("type") not in CODEX_QUIET]


def agy_calls(events):
    steps = [e["step_update"] for e in events if e.get("event") == "step_update" and isinstance(e.get("step_update"), dict)]
    return [{"tool": s.get("tool_name"), "input": (s.get("tool_info") or {}).get("parameters")} for s in steps
            if s.get("step_type") == "tool" and s.get("state") == "DONE"]


def tool_calls(kind, events):
    """[{"tool", "input"}] in stream order."""
    return {CLAUDE: claude_calls, CODEX: codex_calls, AGY: agy_calls}[kind](events)


def strings(value):
    """Every string inside a tool input."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for item in value.values() for s in strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in strings(item)]
    return []


def findings(call):
    tool, found = str(call["tool"]), []
    if WEB.search(tool):
        found.append({"tool": tool, "rule": "web tool", "found": tool})
    for text in strings(call["input"]):
        if hit := NETWORK.search(text):
            found.append({"tool": tool, "rule": "url or network program", "found": hit.group(0)})
        found += [{"tool": tool, "rule": "path outside /tmp/work", "found": path} for path in PATH.findall(text)
                  if not any(path == root or path.startswith(root + "/") for root in SYSTEM)]
    return found


def audit(kind, events):
    calls = tool_calls(kind, events)
    return {"tool_calls": [{"tool": c["tool"], "input": json.dumps(c["input"])[:2000]} for c in calls],
            "findings": [finding for call in calls for finding in findings(call)]}
