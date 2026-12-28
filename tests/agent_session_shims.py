"""Fake `codex` and `claude` CLIs that keep a native store and speak each provider's stdout protocol.

Modes (per plan step): success, interrupted, nonzero, nonzero-before-append, timeout, complete-then-hang, linger
(forks a grandchild after completing), orphan (forks a grandchild at startup with stdio on /dev/null and its pid in
`<bin>/.<tool>.orphan`, completes the turn, writes `<bin>/.<tool>.done`, then waits for its parent to die so a test
driver can kill the orchestrator mid-call), overlap, lose-locator, invalid-result, missing-result (completes the native
turn and writes no result file). A call beyond the plan exits 97 with `shim plan exhausted: <tool> call #N` on stderr.
Launched with input flags (open input, the default of `run`), a fake reads its prompt from the first stream-input line
and never waits for the end of its input.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

COMMON = r'''import fcntl, hashlib, json, os, sys, time, uuid
from pathlib import Path
app_server = sys.argv[1:2] == ["app-server"]
if app_server:
    prompt = None
elif "--input-format" in sys.argv:     # an open-input launch: the prompt is the first stream-input line
    first = sys.stdin.buffer.readline()
    prompt = json.loads(first)["message"]["content"] if first.strip() else ""
else:
    prompt = sys.stdin.buffer.read().decode("utf-8")
tool = Path(sys.argv[0]).name
argv = sys.argv[1:]
log = Path("requests.jsonl")
plan = json.loads(os.environ["AGENT_SHIM_PLAN"])
# Steps are consumed per call, including calls that exit before logging a request; the counter lives
# beside the shim so it never touches the workspace or the native homes.
with (Path(sys.argv[0]).parent / f".{tool}.calls").open("a+", encoding="utf-8") as counter:
    fcntl.flock(counter, fcntl.LOCK_EX)
    counter.seek(0); index = len(counter.read()); counter.write("."); counter.flush()
if index >= len(plan.get(tool, [])):
    sys.stderr.write(f"shim plan exhausted: {tool} call #{index + 1}\n"); sys.exit(97)
step = plan[tool][index]
mode = step.get("mode", "success")
here = Path(sys.argv[0]).parent
if mode == "orphan" and os.fork() == 0:     # same process group, detached stdio: survives a dead orchestrator
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    (here / f".{tool}.orphan").write_text(str(os.getpid()))
    time.sleep(120); os._exit(0)
def log_request(session, **extra):
    with log.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"tool": tool, "argv": argv, "session": session, "mode": mode, "cwd": os.getcwd(),
                              "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), **extra}) + "\n")
def write_result():
    for name, text in step.get("files", {}).items():
        Path(name).parent.mkdir(parents=True, exist_ok=True); Path(name).write_text(text, encoding="utf-8")
    if mode == "missing-result":
        return
    target = Path(argv[argv.index("--output-last-message") + 1] if "--output-last-message" in argv
                  else os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
    payload = {"ok": "not-bool"} if mode == "invalid-result" else step["result"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload), encoding="utf-8")
def emit(event):
    sys.stdout.write(json.dumps(event) + "\n"); sys.stdout.flush()
def finish():
    if mode == "complete-then-hang":
        time.sleep(30)
    if mode == "linger" and os.fork() == 0:
        time.sleep(30); os._exit(0)
    if mode == "orphan":
        parent = os.getppid()
        (here / f".{tool}.done").write_text("")
        deadline = time.monotonic() + 120
        while os.getppid() == parent and time.monotonic() < deadline:
            time.sleep(0.05)
if mode == "timeout":
    time.sleep(30)                      # before any store write: the adapter can prove no advance
if mode == "nonzero-before-append":
    sys.exit(9)                         # before any store write
'''

FAKE_CODEX = COMMON + r'''
def read(method):
    request = json.loads(sys.stdin.buffer.readline())
    assert request["method"] == method, request["method"]
    return request
def reply(request, **result):
    frame = {"id": request["id"], "result": result}
    if request["method"] == step.get("setup_contradiction"):
        emit({**frame, "error": {"code": -32000, "message": "Setup failure"}})
        assert sys.stdin.buffer.read() == b""
        sys.exit(0)
    emit(frame)
def notice(method, **fields):
    emit({"method": method, "params": fields})
if app_server:
    assert argv == ["app-server", "--forced-login-method", "chatgpt", "--listen", "stdio://"]
    initialize = read("initialize")
    assert initialize["params"]["capabilities"]["experimentalApi"]
    reply(initialize, userAgent="stand-in", codexHome=os.environ["CODEX_HOME"], platformFamily="unix", platformOs="linux")
    read("initialized")
    opening = json.loads(sys.stdin.buffer.readline())
    assert opening["method"] in {"thread/start", "thread/resume"}
    settings = opening["params"]
    resume = opening["method"] == "thread/resume"
    assert settings["approvalPolicy"] == "never" and settings["cwd"] == os.getcwd()
    assert settings["sandbox"] in {"read-only", "danger-full-access"}
    if resume:
        assert settings["excludeTurns"] is True
    else:
        assert settings["ephemeral"] is False and settings["allowProviderModelFallback"] is False
    session = settings["threadId"] if resume else str(uuid.uuid4())
    sandbox_type = "readOnly" if settings["sandbox"] == "read-only" else "dangerFullAccess"
    reply(opening, thread={"id": session}, model=step.get("effective_model", settings["model"]),
          modelProvider="openai", cwd=settings["cwd"], approvalPolicy=settings["approvalPolicy"],
          approvalsReviewer="user", sandbox={"type": step.get("effective_sandbox", sandbox_type), "networkAccess": False})
    line = sys.stdin.buffer.readline()
    if not line:
        sys.exit(0)
    request = json.loads(line)
    assert request["method"] == "turn/start"
    turn_params = request["params"]
    assert turn_params["threadId"] == session and turn_params["model"] == settings["model"] and turn_params["effort"]
    request_key = turn_params["clientUserMessageId"]
    assert str(uuid.UUID(request_key)) == request_key
    contents, = turn_params["input"]
    assert contents["type"] == "text" and "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in os.environ
    prompt = contents["text"]
    assert request_key not in prompt
else:
    resume = "resume" in argv
    session = argv[argv.index("resume") + 1] if resume else str(uuid.uuid4())
    request_key = None
store = Path(os.environ["CODEX_HOME"]) / "sessions"
files = [p for p in store.rglob("rollout-*.jsonl") if session in p.name] if store.exists() else []
if resume and (mode == "lose-locator" or not files):
    log_request(session)
    sys.stderr.write(f"no rollout found for thread id {session}\n"); sys.exit(1)
path = files[0] if resume else store / "2026" / f"rollout-{session}.jsonl"
path.parent.mkdir(parents=True, exist_ok=True)
rows = [] if not resume else [json.loads(l) for l in path.read_text().splitlines()]
if not resume:
    rows.append({"type": "session_meta", "payload": {"id": session}})
def turn(turn_id, text, complete, result_text="{}", request_key=None):
    rows.append({"type": "event_msg", "payload": {"type": "task_started", "turn_id": turn_id}})
    rows.append({"type": "event_msg", "payload": {"type": "item_completed", "turn_id": turn_id, "thread_id": session,
                 "item": {"id": "u-" + turn_id, "type": "UserMessage", "content": [{"text_elements": [text]}],
                          **({"client_id": request_key} if request_key is not None else {})}}})
    if complete:
        rows.append({"type": "event_msg", "payload": {"type": "item_completed", "turn_id": turn_id, "thread_id": session,
                     "item": {"id": "a-" + turn_id, "type": "AgentMessage", "phase": "final_answer", "content": [{"type": "Text", "text": result_text}]}}})
        rows.append({"type": "event_msg", "payload": {"type": "task_complete", "turn_id": turn_id, "last_agent_message": result_text}})
if mode == "overlap":
    turn("foreign-" + str(uuid.uuid4())[:8], "external operator turn", True)
prior_turn = next((row["payload"]["turn_id"] for row in reversed(rows)
                   if row["type"] == "event_msg" and row["payload"]["type"] == "task_complete"), None)
turn_id = str(uuid.uuid4())
result_text = json.dumps({"ok": "not-bool"} if mode == "invalid-result" else step.get("result", {})) \
    if "--output-last-message" in argv else "{}"
if app_server:
    result_text = step.get("native_text", step["text"])
turn(step.get("native_turn_id", turn_id), prompt, mode not in {"interrupted", "nonzero"}, result_text=result_text,
     request_key=step.get("native_request_key", request_key))
path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
if app_server:
    log_request(session, request_key=request_key, sandbox=settings["sandbox"])
    turn_fields = {"threadId": session, "turn": {"id": turn_id, "status": "inProgress", "items": [], "error": None}}
    item_fields = {"threadId": session, "turnId": turn_id}
    contradiction = step.get("contradiction")
    cut = step.get("cut_before_completion")
    if cut in {"response-only", "response-first"}:
        reply(request, turn=turn_fields["turn"])
        if cut == "response-only":
            sys.exit(1)
    # Real apps may publish resumed counters, turn/started and the user item before the RPC response.
    if step.get("prior_usage") is not None:
        totals = step["prior_usage"]
        notice("thread/tokenUsage/updated", threadId=session, turnId=prior_turn,
               tokenUsage={"total": totals, "last": totals, "modelContextWindow": 10000})
    if contradiction == "start-turn":
        turn_fields["turnId"] = "foreign"
    notice("turn/started", **turn_fields)
    if cut == "notice-only":
        sys.exit(1)
    if contradiction == "duplicate-start":
        notice("turn/started", **turn_fields)
    user = {"type": "userMessage", "id": "u-" + turn_id, "content": [contents], "clientId": request_key}
    if step.get("initial_user_start") or contradiction in {"started-user-key", "started-user-id", "started-user-text",
                                                            "duplicate-user-start"}:
        started = dict(user)
        if contradiction == "started-user-key":
            started["clientId"] = "foreign"
        if contradiction == "started-user-id":
            started["id"] = "other"
        if contradiction == "started-user-text":
            started["content"] = [{**contents, "text": "other"}]
        notice("item/started", **item_fields, item=started)
        if contradiction == "duplicate-user-start":
            notice("item/started", **item_fields, item=started)
    if cut == "user-start-only":
        sys.exit(1)
    user["clientId"] = step.get("live_request_key", request_key)
    if contradiction == "completed-user-text":
        user["content"] = [{**contents, "text": "other"}]
    notice("item/completed", **item_fields, item=user)
    if contradiction in {"late-user-key", "late-user-repeat"}:
        notice("item/started", **item_fields, item={"type": "userMessage", "id": "other",
               "content": [contents], "clientId": request_key if contradiction == "late-user-repeat" else "foreign"})
    if contradiction == "duplicate-input":
        notice("item/completed", **item_fields, item={"type": "userMessage", "id": "other",
               "content": [contents], "clientId": request_key})
    if contradiction == "rpc":
        emit({"id": request["id"], "result": {"turn": turn_fields["turn"]},
              "error": {"code": -32000, "message": "RPC failure"}})
    elif contradiction == "rpc-error":
        emit({"id": request["id"], "error": {"code": -32000, "message": "RPC failure"}})
    elif cut == "missing-response":
        if contradiction == "wrong-end":
            notice("turn/completed", threadId=session, turn={"id": "foreign", "status": "completed"})
        if contradiction == "item-thread":
            notice("turn/started", threadId="foreign", turn=turn_fields["turn"])
        if contradiction == "error":
            notice("error", **item_fields, error={"message": "failed"})
        sys.exit(1)
    elif contradiction == "response-id":
        reply(request, turn={**turn_fields["turn"], "id": "foreign"})
    elif contradiction == "response-turn":
        reply(request, turn=turn_fields["turn"], turnId="foreign")
    elif contradiction == "rpc-id":
        emit({"id": 99, "result": {"turn": turn_fields["turn"]}})
    elif cut != "response-first":
        reply(request, turn=turn_fields["turn"])
    if contradiction in {"post-response-user-key", "post-response-user-repeat"}:
        notice("item/started", **item_fields, item={"type": "userMessage", "id": "other",
               "content": [contents], "clientId": request_key if contradiction == "post-response-user-repeat" else "foreign"})
    if mode in {"interrupted", "nonzero"}:
        sys.exit(1)
    notice("item/completed", **item_fields, item={"type": "agentMessage", "id": "progress", "text": "progress",
           "phase": "commentary"})
    notice("item/started", **item_fields, item={"type": "commandExecution", "id": "tool", "status": "inProgress"})
    notice("item/completed", **item_fields, item={"type": "commandExecution", "id": "tool", "status": "completed"})
    final = {"type": "agentMessage", "id": "a-" + turn_id, "text": step["text"], "phase": "final_answer"}
    if contradiction == "item-turn":
        item_fields["turnId"] = "foreign"
    if contradiction == "item-thread":
        item_fields["threadId"] = "foreign"
    if contradiction == "nested-turn":
        final["turn_id"] = "foreign"
    if contradiction == "nested-thread":
        final["thread_id"] = "foreign"
    if contradiction == "item-error":
        final["error"] = {"message": "failed"}
    if contradiction == "item-status":
        final["status"] = "failed"
    if contradiction == "outer-final-error":
        item_fields["error"] = {"message": "failed"}
    notice("item/completed", **item_fields, item=final)
    if contradiction == "duplicate-final":
        notice("item/completed", **item_fields, item={**final, "id": "other"})
    if cut in {"eof", "torn"}:
        if cut == "torn":
            sys.stdout.write('{"method":"turn/completed","params":')
            sys.stdout.flush()
        sys.exit(1)
    if step.get("usage") is not None:
        totals = step["usage"]
        notice("thread/tokenUsage/updated", **item_fields, tokenUsage={"total": totals, "last": totals, "modelContextWindow": 10000})
    completed = {**turn_fields["turn"], "status": "completed"}
    if contradiction == "turn":
        completed["error"] = {"message": "Turn failure", "codexErrorInfo": None, "additionalDetails": None}
    if contradiction == "failed-status":
        completed["status"] = "failed"
    if contradiction == "wrong-end":
        completed["id"] = "foreign"
    if contradiction == "wrong-end-alias":
        completed["turn_id"] = "foreign"
    if contradiction == "wrong-end-thread":
        completed["threadId"] = "foreign"
    if contradiction == "duplicate-end":
        notice("turn/completed", threadId=session, turn=completed)
    if contradiction == "error":
        notice("error", **item_fields, error={"message": "failed"})
    end = {"threadId": session, "turn": completed}
    if contradiction == "outer-status":
        end["status"] = "failed"
    if contradiction == "outer-error":
        end["error"] = {"message": "failed"}
    if contradiction == "duplicate-json":
        line = json.dumps({"method": "turn/completed", "params": end})
        print(line.replace('"status": "completed"', '"status": "failed", "status": "completed"'), flush=True)
    else:
        notice("turn/completed", **end)
    if cut == "nonzero":
        sys.exit(1)
    finish()
    assert sys.stdin.buffer.read() == b""
    sys.exit(0)
if "exec_text" in step:
    log_request(session, pid=os.getpid(), attempt_prompt=os.environ.get("ORCHESTRATOR_ATTEMPT_PROMPT_PATH"),
                has_bundle="ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ,
                workspace=os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT"))
else:
    log_request(session)
emit({"type": "thread.started", "thread_id": session})
if "exec_frames" in step:
    for frame in step["exec_frames"]:
        if isinstance(frame, str):
            print(frame, flush=True)
        else:
            emit(frame)
    sys.exit(0)
emit({"type": "turn.started"})
if step.get("tool_activity"):
    if "exec_text" in step:
        emit({"type": "item.completed", "item": {"type": "agent_message", "id": "progress",
                                                  "phase": "commentary", "text": "progress"}})
    emit({"type": "item.started", "item": {"type": "command_execution", "id": "shim-command", "command": "PRIVATE SHIM COMMAND"}})
    emit({"type": "item.completed", "item": {"type": "command_execution", "id": "shim-command", "exit_code": 0, "aggregated_output": "PRIVATE SHIM RESULT"}})
if mode == "interrupted":
    os._exit(137)
if mode == "nonzero":
    sys.exit(9)
if "exec_text" in step:
    if "result" in step and "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ:
        write_result()
    if step.get("stray_bundle"):
        Path(os.environ["ORCHESTRATOR_ATTEMPT_PROMPT_PATH"]).with_name("result.json").write_text('"stray"')
    if not step.get("omit_final"):
        emit({"type": "item.completed", "item": {"type": "agent_message", "id": "final",
                                                  "phase": "final_answer", "text": step["exec_text"]}})
else:
    write_result()
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": result_text if "--output-last-message" in argv else "done"}})
usage = step.get("usage")
usage_names = {"inputTokens": "input_tokens", "outputTokens": "output_tokens", "cachedInputTokens": "cached_input_tokens"}
emit({"type": "turn.completed", **({"usage": {**{target: usage[key] for key, target in usage_names.items()},
                                                 "cache_write_input_tokens": 0}} if usage is not None else {})})
finish()
'''

FAKE_CLAUDE = COMMON + r'''
resume = "--resume" in argv
session = argv[argv.index("--resume") + 1] if resume else str(uuid.uuid4())
store = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "ws"
path = store / f"{session}.jsonl"
if resume and (mode == "lose-locator" or not path.exists()):
    log_request(session)
    sys.stderr.write(f"No conversation found with session ID: {session}\n"); sys.exit(1)
store.mkdir(parents=True, exist_ok=True)
rows = [json.loads(l) for l in path.read_text().splitlines()] if resume else []
parent = next((r["uuid"] for r in reversed(rows) if r["type"] == "assistant"), None)
def turn(prompt_id, text, complete):
    global parent
    user_id = str(uuid.uuid4())
    rows.append({"type": "user", "uuid": user_id, "parentUuid": parent, "sessionId": session, "promptId": prompt_id,
                 "isSidechain": False, "message": {"role": "user", "content": text}})
    if complete:
        # The real CLI (2.1.300) writes one row per content block of a message, same message.id, each the parent
        # of the next; the file's first turn mirrors that split (thinking + text), later turns are one text row.
        message_id, final_id = "msg_" + uuid.uuid4().hex, user_id
        blocks = ([{"type": "thinking", "thinking": ""}] if parent is None else []) + [{"type": "text", "text": "ok"}]
        for block in blocks:
            row_parent, final_id = final_id, str(uuid.uuid4())
            rows.append({"type": "assistant", "uuid": final_id, "parentUuid": row_parent, "sessionId": session, "promptId": prompt_id,
                         "isSidechain": False, "message": {"id": message_id, "role": "assistant", "stop_reason": "end_turn", "content": [block]}})
        parent = final_id
if mode == "overlap":
    turn(str(uuid.uuid4()), "external operator turn", True)
prompt_id = str(uuid.uuid4())
turn(prompt_id, prompt, mode not in {"interrupted", "nonzero"})
path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
log_request(session)
emit({"type": "system", "subtype": "init", "session_id": session, "model": "fake"})
if step.get("tool_activity"):
    emit({"type": "assistant", "session_id": session, "message": {"content": [{"type": "tool_use", "id": "shim-tool", "name": "Bash", "input": {"command": "PRIVATE SHIM COMMAND"}}]}})
    emit({"type": "user", "session_id": session, "message": {"content": [{"type": "tool_result", "tool_use_id": "shim-tool", "content": "PRIVATE SHIM RESULT"}]}})
if mode == "interrupted":
    os._exit(137)
if mode == "nonzero":
    sys.exit(9)
write_result()
emit({"type": "assistant", "session_id": session, "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}})
emit({"type": "result", "subtype": "success", "is_error": False, "session_id": session, "result": "ok"})
finish()
'''


def closed_path(*bin_dirs: Path | str) -> str:
    """A PATH that resolves a provider CLI only from `bin_dirs` (in order), then the running Python's directory,
    `/usr/bin` and `/bin`: nothing is inherited, so a test never reaches a real CLI (nor the suite guard's stubs)."""
    return os.pathsep.join([*map(str, bin_dirs), os.path.dirname(sys.executable), "/usr/bin", "/bin"])


def install_agent_shims(bin_dir: Path, monkeypatch, *, codex_home: Path, claude_home: Path, plan: dict) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool, body in (("codex", FAKE_CODEX), ("claude", FAKE_CLAUDE)):
        for marker in (".calls", ".orphan", ".done"):      # a reinstall starts the plan over
            (bin_dir / f".{tool}{marker}").unlink(missing_ok=True)
        (bin_dir / tool).write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
        (bin_dir / tool).chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("AGENT_SHIM_PLAN", json.dumps(plan))


def shim_requests(root: Path) -> list[dict]:
    path = root / "requests.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
