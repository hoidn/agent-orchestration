"""Offline, tool-free RPC clone peer. The only external writes are test observations."""

import json
import os
from pathlib import Path
import sys
from uuid import uuid4


def emit(row):
    print(json.dumps(row), flush=True)


def record(log, row):
    with log.open("a") as stream:
        stream.write(json.dumps(row) + "\n")


def main():
    argv = sys.argv[1:]
    root = Path(sys.argv[0]).resolve().parents[1]
    log = root / "fork-log.jsonl"
    record(log, {"type": "launch", "argv": argv, "cwd": str(Path.cwd()), "pid": os.getpid()})
    assert {"--no-tools", "--no-extensions", "--no-mcp", "--no-themes", "--offline", "--no-context-files",
            "--no-skills", "--no-prompt-templates", "--no-approve"} <= set(argv)
    assert "--tools" not in argv and "-e" not in argv
    assert not any(name.startswith(("ORC_", "ORCHESTRATOR_", "OPENAI_", "CODEX_")) for name in os.environ)
    assert Path.cwd() != root and not Path.cwd().is_relative_to(root)
    plan = root / "fault"
    fault = plan.read_text() if plan.exists() else ""
    copy = Path(argv[argv.index("--fork") + 1])
    sessions = Path(argv[argv.index("--session-dir") + 1])
    assert sessions == Path(os.environ["PI_CODING_AGENT_SESSION_DIR"])
    assert copy.is_relative_to(Path.cwd().parent) and copy.stat().st_mode & 0o077 == 0
    original = copy.read_bytes()
    header, *entries = map(json.loads, original.splitlines())
    sid = header["id"] if fault == "same-id" else str(uuid4())
    path = sessions / f"test_{sid}.jsonl"
    clone = dict(header, id=sid, parentSession=str(copy), cwd=str(Path.cwd()))
    if fault == "cwd":
        clone["cwd"] = str(root)
    if fault == "parent":
        clone["parentSession"] = "elsewhere"
    if fault == "bytes":
        original = original.replace(b"amethyst", b"emeralds")
    if fault == "symlink":
        path.symlink_to(copy)
    else:
        path.write_bytes(json.dumps(clone).encode() + b"\n" + original.partition(b"\n")[2])
    messages = [row["message"] for row in entries if row["type"] == "message"]
    for line in sys.stdin:
        rpc = json.loads(line)
        record(log, rpc)
        command = rpc["type"]
        if command == "get_state" and len(messages) > 2 and fault == "identity":
            sid = str(uuid4())
        data = response(command, fault, sid, path, entries, messages)
        emit(dict(type="response", id=rpc["id"], command=command, success=True, data=data))
        if command == "prompt":
            respond(path, entries, messages, rpc["message"], fault)


def response(command, fault, sid, path, entries, messages):
    if command == "get_state":
        return dict(sessionId=sid, sessionFile=str(path), model={"provider": "openai-codex", "id": "gpt-6-luna"},
                    thinkingLevel="low", isStreaming=fault == "busy", isCompacting=False,
                    messageCount=len(messages), pendingMessageCount=int(fault == "pending"))
    if command == "get_entries":
        return dict(entries=entries[:-1] if fault == "ancestry" else entries, leafId=entries[-1]["id"])
    if command == "get_messages":
        return dict(messages=messages[:-1] if fault == "messages" else messages)
    if command == "get_commands":
        return dict(commands=["bad"] if fault == "commands" else [])
    assert command == "prompt"
    return {}


def turn_messages(text, answer, fault):
    user = {"role": "user", "content": text}
    if not fault.startswith("patch"):
        return [user, answer]
    patch = {"role": "system", "content": "", "timestamp": 1798290000000,
             "sections": {"cwd": f"<cwd>\n{Path.cwd()}\n</cwd>"}}
    if fault == "patch-extra":
        patch["sections"]["instructions"] = "unexpected"
    if fault == "patch-dir":
        patch["sections"]["cwd"] = f"<cwd>\n{Path.cwd().parent}\n</cwd>"
    if fault == "patch-time":
        patch["timestamp"] = True
    if fault == "patch-late":
        return [user, patch, answer]
    if fault == "patch-twice":
        return [patch, patch, user, answer]
    return [patch, user, answer]


def respond(path, entries, messages, text, fault):
    answer = {"role": "assistant", "stopReason": "stop", "provider": "openai-codex", "model": "gpt-6-luna",
              "content": [{"type": "text", "text": "amethyst reply"}],
              "usage": {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}}
    if fault == "broken-block":
        answer["content"] = ["broken"]
    if fault == "usage":
        del answer["usage"]
    emit({"type": "agent_start"})
    if fault == "tool":
        emit({"type": "tool_execution_start", "toolName": "write", "toolCallId": "unexpected"})
    emit({"type": "turn_start"})
    turn = turn_messages(text, answer, fault)
    for message in turn:
        started = dict(message, timestamp=0) if fault == "patch-start" and message["role"] == "system" else message
        emit(dict(type="message_start", message=started))
        native = message
        if fault == "unbound" and message["role"] == "user":
            native = dict(message, content="changed")
        if fault == "patch-native" and message["role"] == "system":
            native = dict(message, timestamp=0)
        if fault == "patch-user" and message["role"] == "user":
            native = dict(message, timestamp=0)
        entry = dict(type="message", id=uuid4().hex[:8], parentId=entries[-1]["id"], message=native)
        entries.append(entry)
        messages.append(message)
        with path.open("a") as stream:
            stream.write(json.dumps(entry) + "\n")
        emit(dict(type="message_end", message=message))
    emit(dict(type="turn_end", message=answer))
    emit(dict(type="agent_end", messages=turn))
    emit(dict(type="agent_settled", aborted=fault == "aborted"))


if __name__ == "__main__":
    main()
