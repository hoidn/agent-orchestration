"""The Open WebUI agent proxy (scripts/agent_webui_proxy.py): store readers and one tmux round trip.

No provider CLI runs: the round trip launches a stand-in TUI, by absolute path, that keeps a
Claude-shaped session store under a temporary `CLAUDE_CONFIG_DIR`.
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path

_SPEC = importlib.util.spec_from_file_location("agent_webui_proxy", Path(__file__).parents[1] / "scripts" / "agent_webui_proxy.py")
assert _SPEC and _SPEC.loader
proxy = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(proxy)

# A TUI stand-in: prints a prompt, and for each line typed appends a user row, an assistant row
# numbered by turn and a turn_duration row to <CLAUDE_CONFIG_DIR>/projects/p/<session id>.jsonl.
FAKE_TUI = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
flag = "--resume" if "--resume" in args else "--session-id"
store = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "p" / (args[args.index(flag) + 1] + ".jsonl")
store.parent.mkdir(parents=True, exist_ok=True)
turns = store.read_text().count('"turn_duration"') if store.exists() else 0
if "--trust-dialog" in args:  # like Claude Code in a new directory: Enter alone exits, Down then Enter goes on
    print("> No, exit\n  Yes, I trust this folder", flush=True)
    if not input():
        sys.exit(0)
print("fake tui ready", flush=True)
for line in sys.stdin:
    turns += 1
    rows = [{"type": "user", "message": {"role": "user", "content": line.strip()}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": f"reply {turns} to: {line.strip()}"}]}},
            {"type": "system", "subtype": "turn_duration"}]
    with store.open("a") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
    print("> ", flush=True)
'''


def _jsonl(path: Path, rows: list[dict]) -> str:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(path)


def test_claude_read_gives_main_thread_text_and_tool_calls_and_ends_at_turn_duration(tmp_path):
    path = _jsonl(tmp_path / "s.jsonl", [
        {"type": "user", "message": {"role": "user", "content": "hi"}},
        {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "subagent"}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "done"}]}},
        {"type": "system", "subtype": "turn_duration"},
    ])
    texts, pos, done = proxy.claude_read(path, None)
    assert (texts, done) == (['> `Bash` {"command": "ls"}', "done"], True)
    assert proxy.claude_read(path, pos) == ([], pos, False)


def test_jsonl_reader_leaves_a_half_written_line_for_the_next_read(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text('{"type": "system", "subtype": "turn_duration"}\n{"type": "assis')
    _, pos, done = proxy.claude_read(str(path), None)
    assert done and pos == len('{"type": "system", "subtype": "turn_duration"}\n')


def test_codex_read_gives_assistant_messages_and_ends_at_task_complete(tmp_path):
    path = _jsonl(tmp_path / "rollout.jsonl", [
        {"type": "response_item", "payload": {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "rules"}]}},
        {"type": "event_msg", "payload": {"type": "task_started"}},
        {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "input": "ls"}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "CODEX"}]}},
        {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "CODEX"}},
    ])
    texts, _, done = proxy.codex_read(path, None)
    assert (texts, done) == (["> `exec` ls", "CODEX"], True)


def _varint(value: int) -> bytes:
    out = b""
    while value >= 0x80:
        out, value = out + bytes([value & 0x7F | 0x80]), value >> 7
    return out + bytes([value])


def _field(number: int, value: bytes | int) -> bytes:
    """One protobuf field: a varint, or a length-delimited value."""
    if isinstance(value, int):
        return _varint(number << 3) + _varint(value)
    return _varint(number << 3 | 2) + _varint(len(value)) + value


def _agy_db(path: Path, steps: list[tuple[int, int, bytes]]) -> str:
    db = sqlite3.connect(path)
    db.execute("create table steps (idx integer primary key, step_type integer, status integer, step_payload blob)")
    db.executemany("insert into steps values (?, ?, ?, ?)", [(i, kind, status, payload) for i, (kind, status, payload) in enumerate(steps)])
    db.commit()
    db.close()
    return str(path)


def _agy_reply(text: str, tool: str | None = None) -> bytes:
    call = _field(7, _field(2, tool.encode()) + _field(3, b"{}")) if tool else b""
    return _field(1, 15) + _field(20, _field(1, text.encode()) + call)


def test_agy_read_ends_at_a_finished_reply_without_a_tool_call(tmp_path):
    user = _field(1, 14) + _field(19, _field(2, b"hello agy"))
    path = _agy_db(tmp_path / "c.db", [(14, 3, user), (15, 3, _agy_reply("working", "run_command")), (132, 3, b""), (15, 3, _agy_reply("AGY-DONE"))])
    texts, pos, done = proxy.agy_read(path, None)
    assert (texts, pos, done) == (["working", "> `run_command` {}", "AGY-DONE"], 3, True)


def test_agy_read_waits_for_a_step_that_is_still_running(tmp_path):
    for running in (2, 6):  # observed: a reply being generated is stored with status 6
        path = _agy_db(tmp_path / f"c{running}.db", [(15, 3, _agy_reply("first", "run_command")), (15, running, _agy_reply("partial"))])
        assert proxy.agy_read(path, None) == (["first", "> `run_command` {}"], 0, False)


def test_agy_read_passes_an_abandoned_step_that_later_steps_follow(tmp_path):
    path = _agy_db(tmp_path / "c.db", [(15, 6, _agy_reply("cut off")), (14, 3, b""), (15, 3, _agy_reply("answer"))])
    assert proxy.agy_read(path, None) == (["cut off", "answer"], 2, True)


def test_agy_find_matches_the_conversation_by_its_first_user_message(tmp_path, monkeypatch):
    monkeypatch.setitem(proxy.CFG, "agy", tmp_path)
    (tmp_path / "conversations").mkdir()
    for name, text in (("aaa", b"other"), ("bbb", b"hello agy")):
        _agy_db(tmp_path / "conversations" / f"{name}.db", [(14, 3, _field(1, 14) + _field(19, _field(2, text)))])
    assert proxy.agy_find("hello agy", time.time(), set()) == "bbb"
    assert proxy.agy_find("hello agy", time.time(), {"bbb"}) is None


def test_codex_find_matches_a_new_history_row_and_skips_known_sessions(tmp_path, monkeypatch):
    monkeypatch.setitem(proxy.CFG, "codex", tmp_path)
    now = time.time()
    _jsonl(tmp_path / "history.jsonl", [
        {"session_id": "old", "ts": now - 3600, "text": "two\nlines"},
        {"session_id": "taken", "ts": now, "text": "two\nlines"},
        {"session_id": "mine", "ts": now, "text": "two\r lines "},
    ])
    assert proxy.codex_find("two\nlines", now, {"taken"}) == "mine"


def test_a_stored_line_that_is_not_json_is_skipped_and_the_reply_continues(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text('{"type": "assis\n{"type": "assistant", "message": {"content": [{"type": "text", "text": "after"}]}}\n')
    assert proxy.claude_read(str(path), None)[0] == ["after"]


def test_an_attached_file_is_given_to_the_agent_as_its_path_on_this_host(tmp_path, monkeypatch):
    monkeypatch.setitem(proxy.CFG, "uploads", str(tmp_path))
    mine, other = "18d5516f-4ac5-4917-abbd-948c9a3565cb", "1a63ecc1-0ce9-4db6-92f0-6db4f84f9232"
    for name in (f"{mine}_plot.png", f"{other}_secret.png"):
        (tmp_path / name).write_bytes(b"png")
    text = f'<attached_files>\n<file type="file" id="{mine}" url="{mine}" content_type="image/png" name="plot.png"/>\n</attached_files>\n\nwhat is this?'
    assert proxy.with_attachments(text) == f"{text}\nAttached file: {tmp_path}/{mine}_plot.png"
    assert proxy.with_attachments("no attachment") == "no attachment"


def test_last_user_text_joins_text_parts_and_drops_control_characters():
    body = {"messages": [{"role": "user", "content": "first"}, {"role": "assistant", "content": "a"},
                         {"role": "user", "content": [{"type": "text", "text": "two\nlines\x1b[201~"}, {"type": "image_url", "image_url": {}}]}]}
    assert proxy.last_user_text(body) == "two\nlines[201~"


@pytest.fixture
def served(tmp_path, monkeypatch):
    """The proxy on a free port with the stand-in TUI as its `claude`, on a tmux socket of its own."""
    fake = tmp_path / "fake_tui.py"
    fake.write_text(FAKE_TUI)
    socket = f"awp-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("PATH", closed_path())  # the tmux server, and so the stand-in, can reach no provider CLI
    proxy.SESSIONS.clear()
    proxy.configure({
        "AGENT_WEBUI_NAME": socket, "AGENT_WEBUI_TOKEN": "secret", "AGENT_WEBUI_WORKSPACE_ROOT": str(tmp_path / "ws"),
        "AGENT_WEBUI_STATE": str(tmp_path / "sessions.json"), "AGENT_WEBUI_POLL_SEC": "0.1",
        "AGENT_WEBUI_CLAUDE_CMD": f"{sys.executable} {fake}", "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
    })
    server = ThreadingHTTPServer(("127.0.0.1", 0), proxy.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", socket
    server.shutdown()
    subprocess.run(["tmux", "-L", socket, "kill-server"], capture_output=True)


def _chat(base: str, text: str, chat: str, token: str = "secret", user: str = "ann@example.org") -> str:
    """One streamed completion; returns the concatenated content."""
    body = json.dumps({"model": "fable-5.2", "stream": True, "messages": [{"role": "user", "content": text}]}).encode()
    headers = {"Authorization": f"Bearer {token}", "X-OpenWebUI-Chat-Id": chat, "X-OpenWebUI-User-Email": user}
    request = urllib.request.Request(f"{base}/v1/chat/completions", body, headers)
    content = ""
    with urllib.request.urlopen(request, timeout=60) as response:
        for line in response:
            if line.startswith(b"data: {"):
                content += json.loads(line[6:])["choices"][0]["delta"].get("content", "")
    return content


def test_a_chat_keeps_one_interactive_session_and_another_chat_gets_its_own(served):
    base, socket = served
    assert _chat(base, "hello", "chat-a").strip() == "reply 1 to: hello"
    assert _chat(base, "again", "chat-a").strip() == "reply 2 to: again"
    assert _chat(base, "hello", "chat-b").strip() == "reply 1 to: hello"
    sessions = subprocess.run(["tmux", "-L", socket, "ls", "-F", "#{session_name}"], capture_output=True, text=True).stdout.split()
    assert sorted(sessions) == ["fable-5_2-chat-a", "fable-5_2-chat-b"]


def test_a_chat_whose_tmux_session_is_gone_resumes_its_conversation(served):
    base, socket = served
    _chat(base, "hello", "chat-a")
    subprocess.run(["tmux", "-L", socket, "kill-session", "-t", "=fable-5_2-chat-a"], check=True)
    assert _chat(base, "back", "chat-a").strip() == "reply 2 to: back"


def test_every_chat_of_a_user_runs_in_that_users_one_workspace(served, tmp_path):
    base, socket = served
    _chat(base, "hello", "chat-a")
    _chat(base, "hello", "chat-b")
    _chat(base, "hello", "chat-c", user="bob@example.org")
    panes = subprocess.run(["tmux", "-L", socket, "list-panes", "-a", "-F", "#{session_name} #{pane_current_path}"], capture_output=True, text=True).stdout
    assert dict(line.split() for line in panes.splitlines()) == {
        "fable-5_2-chat-a": str(tmp_path / "ws" / "ann_example_org"),
        "fable-5_2-chat-b": str(tmp_path / "ws" / "ann_example_org"),
        "fable-5_2-chat-c": str(tmp_path / "ws" / "bob_example_org"),
    }


def test_a_trust_dialog_at_startup_is_answered_yes_before_the_message_is_sent(served, monkeypatch):
    base, _ = served
    monkeypatch.setitem(proxy.CFG["cmd"], "claude-code", proxy.CFG["cmd"]["claude-code"] + " --trust-dialog")
    assert _chat(base, "hello", "chat-a").strip() == "reply 1 to: hello"


def test_the_model_list_is_the_four_named_models(served):
    base, _ = served
    request = urllib.request.Request(f"{base}/v1/models", headers={"Authorization": "Bearer secret"})
    with urllib.request.urlopen(request, timeout=10) as response:
        listed = json.loads(response.read())["data"]
    assert [(m["id"], m["name"]) for m in listed] == [("fable-5.2", "Fable 5.2"), ("astra-6.2", "Astra 6.2"), ("carbon", "Gemini Carbon"), ("neon", "Gemini Neon")]


def test_a_request_without_the_token_is_refused(served):
    base, _ = served
    with pytest.raises(urllib.error.HTTPError) as refused:
        _chat(base, "hello", "chat-a", token="wrong")
    assert refused.value.code == 401
