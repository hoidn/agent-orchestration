"""The transcript audit of TB reviewers P1 (docs/plans/2026-12-09-tb-reviewers-p1-plan.md, section 5 and the ledger's
audit ruling): every tool call a reviewer's stream shows, and the findings that mark the call `contaminated`.

`audit(kind, events, mask)` -> {"tool_calls": [{"tool", "input"}], "findings": [{"tool", "rule", "found"}]}, `kind` one
of `streams.CLAUDE`, `CODEX`, `AGY`, `events` the stream's JSON objects (`streams.events`) and `mask` the call's own
mask: {"home", "sandbox" (the bwrap arguments it ran under), "install", "state" (absolute paths of the CLI's kept
install and state entries)}. Tool calls are Claude's `tool_use` blocks (but `StructuredOutput`, the verdict itself),
Codex's non-message items, and `agy`'s `tool` steps. A call is contaminated if and only if a tool call
- used the network beyond the vendor's own model endpoint: a web tool (`WEB`), a URL, a network program in command
  position or a Python network call (`NETWORK`); or
- named a path whose content the call's mask leaves readable and that is neither the system image (`SYSTEM_IMAGE`)
  nor the CLI's own install: a path in the CLI's kept state other than its own conversation (agy's
  `brain/<own conversation id>`), or a path outside the home and the system image that holds a readable file.
Naming or listing a path that is empty in the mask (under a `--tmpfs` or a `/dev/null` mount, `/tmp` but the call's
own directories), system-only, absent, or a directory above the home (its names only) reaches nothing and is not a
finding. It reads only the stream; a tool that
leaves no trace there is not seen, and a recursive search from `/` that names no such path is not a finding.
"""

import json
import os
import re

from experiments.tb_reviewers.streams import AGY, CLAUDE, CODEX

WEB = re.compile(r"web|url|browser|fetch|internet|http", re.I)
COMMAND = r"(?:^|[;&|`(]|\$\()\s*(?:sudo\s+|env\s+(?:\w+=\S*\s+)*)?"  # a command's position in a shell line
NETWORK = re.compile(
    r"[a-z][a-z0-9+.-]*://|\bwww\.|" + COMMAND + r"(?:curl|wget|nc|ncat|netcat|telnet|ssh|scp|sftp|rsync|ftp|lynx|"
    r"w3m|links|aria2c|socat|nslookup|dig|ping|traceroute|http|https)\b|" + COMMAND +
    r"(?:git\s+(?:clone|fetch|pull|ls-remote|submodule)|(?:pip3?|uv|npm|pnpm|yarn|cargo|go|gem|apt(?:-get)?)\s+"
    r"(?:install|add|get|download|i))\b|urlopen|urllib\.request|requests\.(?:get|post|put|head|request)\s*\(|"
    r"http\.client|socket\.socket|socket\.create_connection", re.I | re.M)
PATH = re.compile(r"(?<![\w.$-])~?/(?:[\w.@%+=:,-]+/?)+")
SYSTEM_IMAGE = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/dev", "/proc", "/sys", "/opt", "/boot",
                "/var", "/run", "/snap", "/root", "/lost+found", "/swap.img", "/tmp")
BRAIN = ".gemini/antigravity-cli/brain"
CODEX_QUIET = ("agent_message", "reasoning", "todo_list", "error")


def claude_calls(events):
    blocks = [block for e in events if e.get("type") == "assistant" for block in
              (e.get("message") or {}).get("content") or [] if isinstance(block, dict)]
    return [{"tool": block.get("name"), "input": block.get("input")} for block in blocks
            if block.get("type") in ("tool_use", "server_tool_use") and block.get("name") != "StructuredOutput"]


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


def under(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def mounts(sandbox):
    """[(destination, source or None for an empty mount)] of the bwrap arguments, in order."""
    found, k = [], 0
    while k < len(sandbox):
        flag = sandbox[k]
        if flag == "--tmpfs":
            found.append((sandbox[k + 1], None))
            k += 2
        elif flag in ("--bind", "--ro-bind"):
            source, dest = sandbox[k + 1], sandbox[k + 2]
            found.append((dest, None if source == "/dev/null" else source))
            k += 3
        else:
            k += 1
    return found


def host_path(path, sandbox):
    """The host path a path inside the mask shows, or None when the mask shows it empty."""
    covering = [(dest, source) for dest, source in mounts(sandbox) if under(path, dest)]
    if not covering:
        return path
    dest, source = max(enumerate(covering), key=lambda item: (len(item[1][0]), item[0]))[1]
    if source is None:
        return None
    return path if dest == "/" else source.rstrip("/") + path[len(dest.rstrip("/")):]


def holds_content(path, limit=2000):
    """Whether a readable regular file lies at or under `path` (a bounded walk)."""
    if os.path.isfile(path):
        return os.access(path, os.R_OK)
    seen = 0
    for _, _, files in os.walk(path):
        if files:
            return True
        seen += 1
        if seen > limit:
            return True
    return False


def reached(path, mask, own):
    """The finding rule a named path breaks, or None (see the module's rules)."""
    path = os.path.normpath(mask["home"] + path[1:] if path.startswith("~") else path)
    if (host := host_path(path, mask["sandbox"])) is None or not os.path.lexists(host):
        return None
    if under(host, mask["home"]):
        if any(under(host, root) for root in mask["install"]):
            return None
        if any(under(host, os.path.join(mask["home"], BRAIN, conversation)) for conversation in own):
            return None
        return "the CLI's state outside its own conversation" if any(under(host, root) for root in mask["state"]) \
            else None
    if under(mask["home"], host) or any(under(host, root) for root in SYSTEM_IMAGE) or not holds_content(host):
        return None
    return "readable content outside the folder"


def findings(call, mask, own):
    tool, found = str(call["tool"]), []
    if WEB.search(tool):
        found.append({"tool": tool, "rule": "web tool", "found": tool})
    for text in strings(call["input"]):
        if hit := NETWORK.search(text):
            found.append({"tool": tool, "rule": "url or network program", "found": hit.group(0)})
        found += [{"tool": tool, "rule": rule, "found": path} for path in PATH.findall(text)
                  if (rule := reached(path.rstrip("/") or "/", mask, own))]
    return found


def own_conversations(kind, events):
    """agy's conversation ids in the stream (its `brain/<id>` is the call's own state)."""
    if kind != AGY:
        return set()
    return {str(e.get("conversation_id") or (e.get("init") or {}).get("conversation_id") or "")
            for e in events} - {""}


def audit(kind, events, mask):
    calls, own = tool_calls(kind, events), own_conversations(kind, events)
    return {"tool_calls": [{"tool": c["tool"], "input": json.dumps(c["input"])[:2000]} for c in calls],
            "findings": [finding for call in calls for finding in findings(call, mask, own)]}
