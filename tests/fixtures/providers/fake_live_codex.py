"""Closed-PATH Codex stand-in for managed transport and ordinary exec."""

from hashlib import sha256
import json
import os
import socket
import subprocess
from pathlib import Path
import sys
from time import monotonic, sleep
from uuid import uuid4


QUESTION = {"questions": [{"id": "pick", "prompt": "Choose.", "options": ["yes", "no"], "free_text": False}]}
PLAN_FILE = ".orc-live-codex.json"


def emit(row):
    print(json.dumps(row), flush=True)


def read():
    line = sys.stdin.readline()
    if not line:
        raise EOFError
    return json.loads(line)


def reply(req, result):
    emit({"id": req["id"], "result": result})


def request_log(row):
    with Path("requests.jsonl").open("a") as file:
        file.write(json.dumps(row) + "\n")


class AppServer:
    def __init__(self, plan):
        self.plan = plan
        self.calls = {}
        self.pending = set()
        self.steers = 0
        self.steer_reply = None
        self.checker = False

    def open(self):
        initialize = read()
        assert initialize["method"] == "initialize"
        reply(initialize, {})
        assert read()["method"] == "initialized"
        req = read()
        config = self.plan.get("ambient_config", {})
        if req["method"] == "config/read":
            assert req["params"] == {"cwd": str(Path.cwd()), "includeLayers": False, "excludeOrigins": True}
            reply(req, {"config": config, "origins": {}})
            req = read()
            if req["method"] == "skills/extraRoots/set":
                self.checker = True
                req = self.register_skill(req)
            assert req["params"]["config"] == {"model_reasoning_effort": "low",
                "mcp_servers": {name: {"enabled": False} for name in config.get("mcp_servers", {})}}
        else:
            assert "ambient_config" not in self.plan
        settings = req["params"]
        assert settings["sandbox"] == "read-only" and settings["approvalPolicy"] == "never"
        assert settings["modelProvider"] == "openai" and settings["cwd"] == str(Path.cwd())
        self.thread = settings.get("threadId") or str(uuid4())
        self.history = Path(os.environ["CODEX_HOME"]) / "sessions" / f"rollout-{self.thread}.jsonl"
        self.history.parent.mkdir(parents=True, exist_ok=True)
        self.resumed = req["method"] == "thread/resume"
        if req["method"] == "thread/start":
            assert settings["ephemeral"] is False and settings["allowProviderModelFallback"] is False
            assert [tool["name"] for tool in settings["dynamicTools"]] == ([] if self.checker else ["orc_ask"])
            if "ambient_config" in self.plan:
                assert settings["selectedCapabilityRoots"] == [] and settings["environments"] == []
            self.native("session_meta", id=self.thread)
        else:
            assert req["method"] == "thread/resume" and self.history.is_file()
        request_log({"method": req["method"], "thread": self.thread, "skill_thread": self.checker})
        reply(req, {**settings, "thread": {"id": self.thread},
                    "sandbox": {"type": "readOnly", "networkAccess": False}})

    def register_skill(self, req):
        roots = req["params"]["extraRoots"]
        assert roots == [str(Path.cwd() / ".agents/skills")]
        assert all(flag in sys.argv for flag in ("hooks", "plugins", "shell_tool", "unified_exec"))
        reply(req, {})
        req = read()
        assert req["method"] == "skills/list" and req["params"] == {"cwds": [str(Path.cwd())], "forceReload": True}
        self.skill, = Path(roots[0]).glob("*/SKILL.md")
        fault = self.plan.get("skill_fault")
        selected = {"name": self.skill.parent.name, "path": str(self.skill), "enabled": fault != "disabled"}
        if fault == "substitute":
            selected["path"] = str(self.skill.parent / "other.md")
        if fault == "plugin":
            selected["pluginId"] = "untrusted"
        if fault == "tools":
            selected["dependencies"] = {"tools": [{"type": "shell"}]}
        request_log({"method": "skills/list"})
        reply(req, {"data": [{"cwd": str(Path.cwd()), "errors": [],
                              "skills": [selected] * (2 if fault == "duplicate" else 1)}]})
        return read()

    def native(self, kind, **payload):
        with self.history.open("a") as file:
            file.write(json.dumps({"type": kind, "payload": payload}) + "\n")

    def event(self, kind, **payload):
        self.native("event_msg", type=kind, thread_id=self.thread, turn_id=self.turn, **payload)

    def notice(self, method, **params):
        if method == "item/started":
            params["startedAtMs"] = 1800000000000
        if method == "item/completed":
            params["completedAtMs"] = 1800000000001
        emit({"method": method, "params": {"threadId": self.thread, "turnId": self.turn, **params}})

    def item(self, live, native):
        self.event("item_completed", item=native)
        self.notice("item/completed", item=live)

    def user(self, message_key, prompt, wire_shape=None, *, start=None):
        item_id = str(uuid4())
        content = [{"type": "text", "text": prompt, "text_elements": []}]
        item = {"type": "userMessage", "id": item_id, "clientId": message_key, "content": content}
        if start:
            self.start_user_item(item, start)
        if start == "unfinished":
            return
        self.event("item_completed", item={"type": "UserMessage", "id": item_id,
                                            "client_id": message_key, "content": content})
        if wire_shape == "extra-elements":
            content[0]["text_elements"] = {}
        self.notice("item/completed", item=item)

    def start_user_item(self, item, scenario):
        mismatches = {"wrong-id": {"id": str(uuid4())}, "wrong-key": {"clientId": str(uuid4())},
                      "unkeyed": {"clientId": None}, "wrong-text": {"content": [
                          {"type": "text", "text": "different input", "text_elements": []}]}}
        self.notice("item/started", item={**item, **mismatches.get(scenario, {})})
        if scenario == "duplicate":
            self.notice("item/started", item=item)

    def start(self):
        req = read()
        assert req["method"] == "turn/start"
        start = req["params"]
        self.turn = str(uuid4())
        assert start["threadId"] == self.thread and start["clientUserMessageId"]
        assert start["model"] == self.plan.get("model", "gpt-6-luna") and start["effort"] == "low"
        if "ambient_config" in self.plan:
            assert start["environments"] == []
        prompt = start["input"][0]["text"]
        log = {"method": req["method"], "turn": self.turn, "key": start["clientUserMessageId"]}
        if self.checker:
            assert start["environments"] == [] and len(start["input"]) == 1
            name, _, argument = prompt.partition(" ")
            assert name == "$" + self.skill.parent.name
            log["skill"] = ["/skill:" + name[1:], argument]
        request_log(log)
        self.open_turn(req, start["clientUserMessageId"], prompt)
        if self.checker and self.plan.get("skill_fault") != "missing":
            body = self.skill.read_text()
            if self.plan.get("skill_fault") == "changed":
                body += "changed"
            content = f"<skill>\n<name>{self.skill.parent.name}</name>\n<path>{self.skill}</path>\n{body}\n</skill>"
            self.native("response_item", type="message", id=str(uuid4()), role="user",
                        content=[{"type": "input_text", "text": content}],
                        internal_chat_message_metadata_passthrough={"turn_id": self.turn})
        for index, method in enumerate(self.plan.get("requests", []), start=1):
            self.ask(index, method)
        if self.plan.get("response_order") == "after-callback":
            reply(req, self.start_response)

    def open_turn(self, req, key, prompt):
        self.event("task_started")
        scenario = self.plan.get("failure")
        turn = {"id": self.turn, "status": "inProgress", "items": [], "rootTurnId": self.turn, "clientTurnId": None}
        conflicting = {"items": [self.final_item("contradictory embedded reply")]}
        started = {**turn, **(conflicting if scenario == "start-response-items" else {})}
        if scenario == "start-response-missing-items":
            del started["items"]
        overrides = self.plan.get("turn_overrides", {})
        response = {"turn": {**started, **overrides.get("response", {})}, **overrides.get("result", {})}
        order = self.plan.get("response_order")
        self.start_response = response
        if not order:
            reply(req, response)
        emit({"method": "turn/started", "params": {"threadId": self.thread,
              "turn": {**turn, **(conflicting if scenario == "started-items" else {}), **overrides.get("started", {})}}})
        self.user(str(uuid4()) if scenario == "wrong-key" else key, prompt, start=self.plan.get("user_start"))
        if scenario == "duplicate-user":
            self.user(key, prompt)
        if late := self.plan.get("late_user_start"):
            self.notice("item/started", item={"type": "userMessage", "id": str(uuid4()),
                "clientId": key if late == "reused-key" else str(uuid4()),
                "content": [{"type": "text", "text": prompt, "text_elements": []}]})
        if order == "after-input":
            reply(req, response)

    def progress(self):
        self.notice("item/completed", item={"type": "reasoning", "id": str(uuid4()),
                                             "summary": ["private reasoning marker"]})
        self.notice("item/started", item={"type": "commandExecution", "id": str(uuid4()),
                                           "command": "private command marker", "status": "inProgress"})
        for text in ("x" * 9000, "public progress marker"):
            self.notice("item/completed", item={"type": "agentMessage", "id": str(uuid4()),
                                                 "text": text, "phase": "commentary"})

    def ask(self, request_id, method):
        call = f"call-{request_id}" if not self.resumed else f"{self.turn}:call-{request_id}"
        args = self.plan.get("arguments", QUESTION)
        tool = "orc_ask" if method != "other-tool" else "untrusted"
        params = {"threadId": self.thread, "turnId": self.turn, "callId": call, "tool": tool,
                  "arguments": args, "namespace": None}
        if method in {"ask", "cleanup", "cleanup-before", "wrong", "disconnect"}:
            self.calls[request_id] = (method, params)
        self.pending.add(request_id)
        emit({"id": request_id, "method": "item/tool/call" if method in {
            "ask", "cleanup", "cleanup-before", "wrong", "disconnect", "other-tool"} else method, "params": params})
        if method == "cleanup-before":
            self.pending.remove(request_id)
            self.notice("serverRequest/resolved", requestId=request_id)

    def on_reply(self, msg):
        request_log({"method": "reply", **msg})
        self.pending.remove(msg["id"])
        info = self.calls.pop(msg["id"], None)
        if info is None:
            assert "error" in msg
            return
        method, params = info
        if "error" in msg:
            return
        if method == "cleanup-before":
            raise AssertionError("sent input after cleanup")
        pause({"pause": self.plan.get("pause_reply")})
        if method == "disconnect":
            self.usage()
            raise EOFError
        if self.plan.get("cleanup_turn") == "absent":
            emit({"method": "serverRequest/resolved", "params": {"threadId": self.thread, "requestId": msg["id"]}})
        elif self.plan.get("cleanup_turn") == "foreign":
            self.notice("serverRequest/resolved", requestId=msg["id"], turnId="foreign")
        else:
            self.notice("serverRequest/resolved", requestId=msg["id"])
        if method == "cleanup":
            return
        result = msg["result"]
        if method == "wrong":
            result["contentItems"] = [{"type": "inputText", "text": "crossed reply"}]
        item = {"type": "dynamicToolCall", "id": params["callId"],
                "tool": params["tool"], "namespace": None, "arguments": params["arguments"],
                "contentItems": result["contentItems"], "success": True, "status": "completed"}
        self.item(item, {"type": "DynamicToolCall", "id": params["callId"], "tool": params["tool"],
                         "arguments": params["arguments"], "status": "completed", "success": True,
                         "content_items": result["contentItems"]})

    def on_steer(self, msg):
        params = msg["params"]
        request_log({"method": "turn/steer", **params})
        assert msg["method"] == "turn/steer" and params["threadId"] == self.thread
        assert params["expectedTurnId"] == self.turn
        self.steers += 1
        pause(self.plan, "pause_steer")
        response = self.plan.get("steer_response")
        if self.plan.get("collide_receipts"):
            self.ask(msg["id"], "item/tool/requestUserInput")
            self.ask(str(msg["id"]), "item/commandExecution/requestApproval")
        if "steer_frame" in self.plan:
            self.steer_reply = {"id": msg["id"], **self.plan["steer_frame"]}
            if self.steer_reply["id"] is None:
                self.steer_reply.pop("id")
            if isinstance(self.steer_reply.get("result"), dict):
                self.steer_reply["result"] = {**self.steer_reply["result"], "turnId": self.turn}
        elif response == "error":
            self.steer_reply = {"id": msg["id"], "error": {"code": -32600, "message": "the turn was refused"}}
        elif response == "malformed":
            self.steer_reply = {"id": msg["id"]}
        elif response != "missing":
            reply(msg, {"turnId": self.turn})
        self.user(params["clientUserMessageId"], params["input"][0]["text"], self.plan.get("wire_steer_shape"),
                  start=self.plan.get("steer_start"))

    def usage(self):
        factor = 2 if self.resumed else 1
        self.notice("thread/tokenUsage/updated", tokenUsage={"total": {
            "inputTokens": 12 * factor, "cachedInputTokens": 2 * factor, "outputTokens": 3 * factor}})

    def final_item(self, text):
        return {"type": "agentMessage", "id": str(uuid4()), "text": text, "phase": "final_answer"}

    def complete(self):
        text = "checked" if self.checker else json.dumps(self.plan.get("result", "done"))
        final = self.final_item(self.plan.get("live_text", text))
        self.item(final,
                  {"type": "AgentMessage", "id": final["id"], "content": [{"type": "Text", "text": text}],
                   "phase": "final_answer"})
        pause(self.plan, "pause_terminal")
        self.usage()
        self.event("task_complete")
        if self.steer_reply is not None:
            emit(self.steer_reply)
        if self.plan.get("cut") == "eof":
            raise EOFError
        terminal = str(uuid4()) if self.plan.get("crossed_terminal") else self.turn
        self.notice("turn/completed", turn={"id": terminal, "status": "completed", "error": None})
        if self.plan.get("cut") == "nonzero":
            raise EOFError

    def fail(self, scenario):
        pause(self.plan, "pause_terminal")
        self.usage()
        if scenario == "mixed-final":
            self.notice("item/completed", item=self.final_item("contradictory final reply"))
        if scenario == "crossed-progress":
            self.notice("turn/diff/updated", turnId=str(uuid4()), diff="")
        if scenario == "crossed-cleanup":
            self.notice("serverRequest/resolved", turnId="foreign", requestId=99)
        error = {"message": "private overload detail", "codexErrorInfo":
                 "rateLimitExceeded" if scenario == "limit" else "serverOverloaded"}
        notice = {"threadId": self.thread, "turnId": self.turn, "error": error, "willRetry": False}
        if scenario == "crossed-error":
            notice["turnId"] = str(uuid4())
        if scenario in {"retrying", "null-retry"}:
            notice["willRetry"] = True if scenario == "retrying" else None
        if scenario != "missing":
            emit({"method": "error", "params": notice})
        if scenario == "duplicate-error":
            emit({"method": "error", "params": notice})
        self.fail_terminal(scenario, error)
        if scenario == "late":
            self.usage()
        if scenario == "torn":
            print('{"method":', end="", flush=True)
        if scenario == "hang":
            wait_for(Path("release-exit"))
        if scenario == "live-descendant":
            subprocess.Popen([sys.executable, "-c", "from time import sleep; sleep(4)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return int(scenario == "nonzero-exit")

    def fail_terminal(self, scenario, error):
        terminal = {"threadId": self.thread, "turn": {"id": self.turn, "status": "failed",
                    "items": [], "itemsView": "notLoaded", "error": error,
                    "rootTurnId": self.turn, "clientTurnId": None}}
        if scenario == "crossed-terminal":
            terminal["turn"]["id"] = str(uuid4())
        if scenario == "crossed-outer":
            terminal["turnId"] = str(uuid4())
        if scenario == "mismatched-error":
            terminal["turn"]["error"] = {**error, "message": "other overload detail"}
        if scenario in {"interrupted", "completed"}:
            terminal["turn"]["status"] = scenario
        if scenario == "embedded-item":
            terminal["turn"]["items"] = [self.final_item("contradictory final reply")]
        if scenario == "missing-items-view":
            del terminal["turn"]["itemsView"]
        if scenario in {"full", "summary", "null-view"}:
            terminal["turn"]["itemsView"] = None if scenario == "null-view" else scenario
        terminal["turn"].update(self.plan.get("turn_overrides", {}).get("failed", {}))
        emit({"method": "turn/completed", "params": terminal})


def pause(plan, phase="pause"):
    if not (hold := plan.get(phase)):
        return
    prefix = f"{hold}-" if isinstance(hold, str) else ""
    Path(prefix + "ready").touch()
    wait_for(Path(prefix + "release"), plan.get("hold_timeout", 8))


def wait_for(path, timeout=8):
    deadline = monotonic() + timeout
    while not path.is_file():
        if monotonic() >= deadline:
            raise TimeoutError("stand-in release did not arrive")
        sleep(0.01)


def check_socket_scope(name):
    address = "\0" + name
    with socket.socket(socket.AF_UNIX) as sock:
        try:
            sock.connect(address)
        except PermissionError:
            pass
        else:
            raise AssertionError("stand-in crossed the owner socket scope")
    descendant = subprocess.run([sys.executable, "-c",
        "import socket,sys; s=socket.socket(socket.AF_UNIX); s.connect(chr(0)+sys.argv[1])", name],
        check=False, capture_output=True, timeout=5)
    assert descendant.returncode == 1 and b"PermissionError" in descendant.stderr


def ordinary_exec(plan):
    assert len({"exec_result", "exec_text"} & plan.keys()) == 1
    assert "--json" in sys.argv and "resume" not in sys.argv
    content = sys.stdin.buffer.read()
    output_bundle = os.environ.get("ORCHESTRATOR_OUTPUT_BUNDLE_PATH")
    request_log({"method": "exec", "sent": "sha256:" + sha256(content).hexdigest(),
                 "has_bundle": output_bundle is not None})
    if "exec_text" in plan:
        assert output_bundle is None
        result_text = plan["exec_text"]
    else:
        assert output_bundle is not None
        result = plan["exec_result"]
        Path(output_bundle).write_text(json.dumps(result))
        result_text = "Ordinary checked delivery"
    emit({"type": "thread.started", "thread_id": str(uuid4())})
    emit({"type": "turn.started"})
    emit({"type": "item.completed", "item": {"id": "final", "type": "agent_message",
                                                "phase": "final_answer", "text": result_text}})
    emit({"type": "turn.completed", "usage": {
        "input_tokens": 12, "cached_input_tokens": 2, "cache_write_input_tokens": 0, "output_tokens": 3}})
    return 0


def main():
    plan = json.loads(Path(PLAN_FILE).read_text()) if Path(PLAN_FILE).is_file() else {}
    if "exec" in sys.argv:
        return ordinary_exec(plan)
    assert "app-server" in sys.argv and "chatgpt" in sys.argv and "stdio://" in sys.argv
    assert not any(name.startswith("OPENAI_") for name in os.environ)
    assert "CODEX_API_KEY" not in os.environ
    assert "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in os.environ
    if plan.get("check_hooks"):
        assert any(left == "--disable" and right == "hooks" for left, right in zip(sys.argv, sys.argv[1:]))
    if "wait_for" in plan:
        wait_for(Path(plan["wait_for"]), plan.get("hold_timeout", 8))
    if plan.get("probe_socket"):
        check_socket_scope(plan["probe_socket"])
    if "probe_file" in plan:
        check_socket_scope(Path(plan["probe_file"]).read_text())
        request_log({"method": "probe", "accepted": False})
    server = AppServer(plan)
    try:
        server.open()
        server.start()
        if not server.checker:
            if plan.get("progress"):
                server.progress()
            pause(plan)
        failure = plan.get("failure")
        while failure != "unanswered" and (server.pending or server.steers < plan.get("steers", 0)):
            message = read()
            (server.on_steer if "method" in message else server.on_reply)(message)
        if failure:
            return server.fail(failure)
        server.complete()
        while sys.stdin.readline():
            raise AssertionError("unexpected input after completion")
    except EOFError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
