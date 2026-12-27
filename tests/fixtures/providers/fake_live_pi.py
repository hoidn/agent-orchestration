"""Closed-PATH Pi print JSON stand-in for scoped lead tests."""

import json
import os
from pathlib import Path
import socket
import sys
from time import monotonic, sleep
from uuid import uuid4


PLAN_FILE = ".orc-live-pi.json"
TOOL = "orc_steer"
READY = '{"type":"orc.pi_scoped_lead","version":1}\n'
RESULT = {"content": [{"type": "text", "text": "Steering proposal recorded for validation."}],
          "details": {"status": "proposed"}}


def emit(row):
    print(json.dumps(row), flush=True)


def prompt_data(prompt):
    for line in prompt.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and "questions" in value:
            return value
    return {}


class Session:
    def __init__(self, argv, targets, *, write_native, questions):
        root = Path(argv[argv.index("--session-dir") + 1])
        if "--session" in argv:
            self.path = Path(argv[argv.index("--session") + 1])
            self.rows = [json.loads(row) for row in self.path.read_text().splitlines()]
        else:
            locator = str(uuid4())
            self.path = root / ("stand-in_" + locator + ".jsonl")
            self.rows = [{"type": "session", "version": 3, "id": locator}]
        root.mkdir(parents=True, exist_ok=True)
        with Path(os.environ["ORC_LIVE_PI_LOG"]).open("a") as handle:
            handle.write(json.dumps({"argv": argv, "path": str(self.path), "steering_targets": targets, "questions": questions}) + "\n")
        self.messages = []
        self.write_native = write_native

    def native(self, kind, **fields):
        parent = None if len(self.rows) == 1 else self.rows[-1]["id"]
        self.rows.append(dict(type=kind, id=uuid4().hex[:8], parentId=parent, **fields))
        if self.write_native:
            self.path.write_text("".join(json.dumps(row) + "\n" for row in self.rows))

    def message(self, message, native=None):
        emit({"type": "message_start", "message": message})
        self.native("message", message=message if native is None else native)
        self.messages.append(message)
        emit({"type": "message_end", "message": message})

    def tool(self, plan, selection):
        case = plan.get("case")
        calls = [{"type": "toolCall", "id": f"proposal-{i}", "name": TOOL,
                  "arguments": {"selection": selection, "text": plan.get("text", "use option yes")}}
                 for i in range(plan.get("count", 1))]
        self.message(assistant(calls, stop="toolUse"))
        for call in calls:
            key = call["id"]
            emit({"type": "tool_execution_start", "toolCallId": key, "toolName": TOOL, "args": call["arguments"]})
            if case != "missing-execution":
                emit({"type": "tool_execution_end", "toolCallId": key, "toolName": TOOL,
                      "result": RESULT, "isError": False})
            result = {"role": "toolResult", "toolCallId": key, "toolName": TOOL, "isError": False, **RESULT}
            native = {**result, "toolCallId": "crossed"} if case == "crossed-native" else result
            self.message(result, native)

    def finish(self, plan, *, responder):
        default = {"variant": "Answer", "answers": [{"id": "pick", "value": "yes"}]} if responder else "lead result"
        terminal = plan.get("terminal", default)
        tail = assistant([{"type": "text", "text": json.dumps(terminal)}])
        self.message(tail)
        self.native("custom", customType="stand-in-close", data={})
        emit({"type": "agent_end", "messages": self.messages})
        emit({"type": "agent_settled", "aborted": plan.get("case") == "aborted"})


def assistant(content, *, stop="stop"):
    return {"role": "assistant", "content": content, "stopReason": stop, "model": "gpt-6-luna",
            "provider": "openai-codex", "usage": {"input": 3, "output": 1, "cacheRead": 2, "cacheWrite": 0}}


def pause(plan):
    if "wait_for" not in plan:
        return
    Path(plan.get("ready", "pi-ready")).touch()
    deadline = monotonic() + plan.get("hold_timeout", 8)
    while not Path(plan["wait_for"]).is_file():
        if monotonic() >= deadline:
            raise TimeoutError("stand-in release did not arrive")
        sleep(0.01)


def main():
    argv = sys.argv[1:]
    assert argv[:3] == ["-p", "--mode", "json"]
    flags = {"--no-mcp", "--no-themes", "--offline", "--no-context-files", "--no-extensions", "--no-approve"}
    assert flags <= set(argv)
    assert not {"ORCHESTRATOR_OUTPUT_BUNDLE_PATH", "OPENAI_API_KEY", "CODEX_API_KEY"} & os.environ.keys()
    scoped = "--tools" in argv
    if scoped:
        assert argv[argv.index("--tools") + 1] == TOOL and "--no-tools" not in argv and argv.count("-e") == 1
        extension = Path(argv[argv.index("-e") + 1])
        assert extension.is_absolute() and extension.is_file() and extension.name == "pi_steer_extension.mjs"
    else:
        assert "--no-tools" in argv and "-e" not in argv
    config = Path(PLAN_FILE)
    plan = json.loads(config.read_text()) if config.is_file() else {}
    if "probe_socket" in plan:
        with socket.socket(socket.AF_UNIX) as client:
            try:
                client.connect("\0" + plan["probe_socket"])
            except PermissionError:
                pass
            else:
                raise AssertionError("stand-in reached the owner socket")
    prompt = sys.stdin.read()
    data = prompt_data(prompt)
    targets = data.get("steering_targets", {})
    resumed = "--session" in argv
    if data:
        # Each responder receives the plan for its current question and session position.
        question = data["questions"][0]["id"]
        steps = plan.get("responders", {}).get(question, {})
        plan.update(steps.get("continued" if resumed else "fresh", {}))
    wire_only = resumed and "wire_only_exit" in plan
    session = Session(argv, targets, write_native=not wire_only, questions=data.get("questions", []))
    emit(session.rows[0])
    if scoped and plan.get("case") != "extension-unloaded":
        startup = {"duplicate-ready": READY * 2, "truncated-ready": READY[:-1],
                   "foreign-ready": READY + "Unexpected output\n"}.get(plan.get("case"), READY)
        sys.stderr.write(startup)
        sys.stderr.flush()
    if resumed and plan.get("stop_after_header"):
        return 1
    emit({"type": "agent_start"})
    if scoped and not resumed and plan.get("case") != "extension-unloaded":
        name = "foreign" if plan.get("case") == "foreign-declaration" else TOOL
        session.message({"role": "system", "content": "", "timestamp": 0,
                         "sections": {"model": "gpt-6-luna"},
                         "toolsAdded": [{"name": name, "description": "Fixture tool", "parameters": {"type": "object"}}]})
    session.message({"role": "user", "content": [{"type": "text", "text": prompt}]})
    if scoped and (data or plan.get("program_tool")) and plan.get("case") != "extension-unloaded" and plan.get("count", 1):
        branch = plan.get("target_branch", "")
        choice = next((key for key, path in targets.items() if branch in path), "no-grant")
        selection = plan.get("selection", choice)
        session.tool(plan, selection)
    pause(plan)
    session.finish(plan, responder=bool(data))
    if wire_only:
        return plan["wire_only_exit"]
    return 1 if plan.get("case") == "interrupted" else 0


if __name__ == "__main__":
    sys.exit(main())
