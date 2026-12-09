"""The interactive clients' store reads of a task turn (interactive provider calls design N5, N6, N9): Claude's
transcript and registry (plan T1.4), over synthesized files with the row kinds and keys of Claude Code 2.1.333, and
Codex's rollouts (plan T3.3), over synthesized rollouts and helper processes that hold files open."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from orchestrator.providers.native_store import NativeStoreError
from orchestrator.providers.native_store import (claude_home, claude_transcript, claude_turn_facts,
                                                 codex_held_rollouts, codex_home, codex_rollouts_created_since,
                                                 codex_thread_facts, read_claude_registry, read_complete_lines)
from tests.test_provider_native_store import CLAUDE_SID, _jsonl


def _user(text, origin="human", **flags):
    return {"type": "user", "sessionId": CLAUDE_SID, "message": {"role": "user", "content": text},
            "turnOrigin": origin, **flags}


def _assistant(model="claude-haiku-5-5"):
    return {"type": "assistant", "sessionId": CLAUDE_SID, "message": {"role": "assistant", "model": model}}


TURN_END = {"type": "system", "subtype": "turn_duration", "isMeta": False, "sessionId": CLAUDE_SID}
INTERRUPTED = _user([{"type": "text", "text": "[Request interrupted by user]"}], origin=None)
TOOL_RESULT = {"type": "user", "message": {"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}]}}


def test_interactive_end_marker_counts_only_after_the_task_prompt_row():
    assert claude_turn_facts([TURN_END, _user("the task"), _assistant()]).ended is False
    assert claude_turn_facts([_user("the task"), _assistant(), TURN_END]).ended is True
    assert claude_turn_facts([_user("the task"), _assistant(), INTERRUPTED]).ended is True
    assert claude_turn_facts([_user("x", isMeta=True), TURN_END, _user("the task")]).ended is False


def test_interactive_typed_count_excludes_rows_no_person_submitted_and_counts_peer_apart():
    rows = [_user("the task"), _assistant(), _user("typed one"), TOOL_RESULT, _user("meta", isMeta=True),
            _user("side", isSidechain=True), _user("summary", isCompactSummary=True), INTERRUPTED,
            _user("<task-notification><status>completed</status></task-notification>", origin="task_notification"),
            _user("from another session", origin="peer"), _assistant("claude-sonnet-5-5"), _user("typed two"),
            TURN_END]

    facts = claude_turn_facts(rows)

    assert (facts.typed, facts.peer) == (2, 1)
    assert facts.typed_lines == ("typed one", "typed two")
    assert facts.models == ("claude-haiku-5-5", "claude-sonnet-5-5")


def test_interactive_typed_line_keeps_its_text_blocks_beside_an_image_and_an_image_alone_is_an_empty_line():
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}}
    rows = [_user("the task"), _assistant(), _user([{"type": "text", "text": "look at this"}, image]),
            _user([image]), TURN_END]

    facts = claude_turn_facts(rows)

    assert facts.typed_lines == ("look at this", "")


def _queued(text, kind="human", mode="prompt"):
    """Claude Code's row (seen from 2.1.302 to 2.1.336) for a prompt submitted while the turn runs and absorbed."""
    return {"type": "attachment", "sessionId": CLAUDE_SID, "isSidechain": False, "attachment": {
        "type": "queued_command", "prompt": text, "commandMode": mode, "origin": {"kind": kind}}}


def test_interactive_counts_prompts_absorbed_mid_turn_by_origin():
    rows = [_queued("before the task"), _user("the task"), _assistant(),
            {"type": "queue-operation", "operation": "enqueue", "content": "typed mid-turn"},
            {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "content": "typed mid-turn"},
            _queued("typed mid-turn"), _queued("from another session", kind="peer"),
            _queued("<task-notification>done</task-notification>", kind="task-notification", mode="task-notification"),
            _queued("auto", kind="auto-continuation"),
            _assistant(), TURN_END, _user("typed after the turn"), _assistant(), TURN_END]

    facts = claude_turn_facts(rows)

    assert (facts.typed, facts.peer) == (2, 1)
    assert facts.typed_lines == ("typed mid-turn", "typed after the turn")


def test_interactive_reads_complete_lines_from_a_byte_cursor(tmp_path):
    path = tmp_path / "t.jsonl"
    first = json.dumps(_user("the task")) + "\n"
    path.write_text(first + json.dumps(TURN_END)[:20])

    rows, cursor = read_complete_lines(path, 0)
    assert (rows, cursor) == ([_user("the task")], len(first))
    with path.open("a") as more:
        more.write(json.dumps(TURN_END)[20:] + "\n")
    assert read_complete_lines(path, cursor) == ([TURN_END], path.stat().st_size)


def test_interactive_line_that_is_not_json_raises(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text("not json\n")

    with pytest.raises(NativeStoreError):
        read_complete_lines(path, 0)


def test_interactive_transcript_shorter_than_the_cursor_or_gone_raises(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text("{}\n")

    with pytest.raises(NativeStoreError):
        read_complete_lines(path, 10)
    path.unlink()
    with pytest.raises(NativeStoreError):
        read_complete_lines(path, 3)


def test_interactive_transcript_is_found_by_id_under_the_call_home_or_missing(tmp_path):
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "config")}
    assert claude_transcript(env, CLAUDE_SID) is None
    path = tmp_path / "config" / "projects" / "-tmp-ws" / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, [_user("the task")])

    assert claude_transcript(env, CLAUDE_SID) == path


def test_interactive_home_is_the_call_environment_never_the_orchestrator_own(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "orchestrator"))
    _jsonl(tmp_path / "orchestrator" / "projects" / "-tmp-ws" / f"{CLAUDE_SID}.jsonl", [_user("the task")])
    _registry_file(tmp_path / "orchestrator", os.getpid(), "idle")
    env = {"HOME": str(tmp_path / "client")}

    assert claude_home(env) == tmp_path / "client" / ".claude"
    assert claude_transcript(env, CLAUDE_SID) is None
    assert read_claude_registry(env, os.getpgid(0)).state == "missing"


def _registry_file(home: Path, pid: int, status, **extra) -> Path:
    path = home / "sessions" / f"{pid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pid": pid, "sessionId": CLAUDE_SID, "status": status, **extra}))
    return path


@pytest.fixture
def group():
    """A process in a process group of its own; its pid is the group id."""
    process = subprocess.Popen(["sleep", "60"], start_new_session=True)
    yield process.pid
    process.kill()
    process.wait(timeout=10)


def test_interactive_registry_read_returns_the_file_of_a_pid_in_the_group(tmp_path, group):
    home = tmp_path / "config"
    env = {"CLAUDE_CONFIG_DIR": str(home)}
    assert read_claude_registry(env, group).state == "missing"
    _registry_file(home, os.getpid(), "busy")          # another group's client
    _registry_file(home, 999999999, "busy")            # no such process
    (home / "sessions" / f"{group}.key").write_text("not a registry file")
    _registry_file(home, group, "idle", cwd="/tmp/ws")

    read = read_claude_registry(env, group)

    assert (read.state, read.session_id, read.status) == ("present", CLAUDE_SID, "idle")


@pytest.mark.parametrize("content", ["{not json", "[]", json.dumps({"pid": 1, "sessionId": CLAUDE_SID})])
def test_interactive_malformed_registry_file_is_unreadable(tmp_path, group, content):
    home = tmp_path / "config"
    (home / "sessions").mkdir(parents=True)
    (home / "sessions" / f"{group}.json").write_text(content)

    assert read_claude_registry({"CLAUDE_CONFIG_DIR": str(home)}, group).state == "unreadable"


# --- Codex's interactive client: rollout reads (design N5, N6, N9; plan T3.3), over synthesized rollouts with the
# envelopes of the design's table "Codex Rollout Lines" and over helper processes that hold files open ---

ROOT = "01a23908-43ef-74c0-9deb-00452101fd94"
CHILD = "01a23909-0000-7000-8000-000000000001"
STAMP = "2026-12-02T15:12:52.000Z"


def _rollout_path(home: Path, thread_id: str) -> Path:
    return home / "sessions" / "2026" / "12" / "02" / f"rollout-2026-12-02T15-12-52-{thread_id}.jsonl"


def _meta(thread_id=ROOT, session_id=None, cwd="/tmp/ws", timestamp=STAMP, originator="codex-tui"):
    return {"timestamp": timestamp, "type": "session_meta", "payload": {
        "id": thread_id, "session_id": session_id or thread_id, "cwd": cwd, "timestamp": timestamp,
        "source": "cli", "originator": originator}}


def _event(kind, **payload):
    return {"timestamp": STAMP, "type": "event_msg", "payload": {"type": kind, **payload}}


def _item(turn, item_type, **fields):
    item = {"id": f"{item_type}-{turn}", "type": item_type, **fields}
    return _event("item_completed", turn_id=turn, thread_id=ROOT, item=item)


def _context(turn, model):
    return {"timestamp": STAMP, "type": "turn_context", "payload": {"turn_id": turn, "model": model, "effort": "low"}}


def _user_response(text):
    return {"timestamp": STAMP, "type": "response_item", "payload": {"type": "message", "role": "user",
                                                                     "content": [{"type": "input_text", "text": text}]}}


def _turn(turn, *, end="task_complete", model="gpt-6-luna"):
    rows = [_event("task_started", turn_id=turn), _context(turn, model), _user_response("the task"),
            _item(turn, "UserMessage"), _item(turn, "AgentMessage", phase="final_answer")]
    return rows + ([_event(end, turn_id=turn)] if end else [])


def _facts(*rows, path=None):
    return codex_thread_facts(path or _rollout_path(Path("/h"), ROOT), [_meta(), *rows])


SETTINGS = _event("thread_settings_applied", thread_id=ROOT, thread_settings={})
COMMAND = _item("t1", "CommandExecution")
SUBAGENT = _item("t1", "SubAgentActivity", agent_thread_id=CHILD, kind="completed")


@pytest.mark.parametrize("end", ["task_complete", "turn_aborted"])
def test_codex_at_rest_after_an_end_of_the_last_turn(end):
    assert _facts(*_turn("t1", end=end)).at_rest is True


def test_codex_not_at_rest_while_the_last_task_started_has_no_end():
    assert _facts(*_turn("t1"), *_turn("t2", end=None)).at_rest is False


def test_codex_not_at_rest_when_the_last_end_names_another_turn():
    assert _facts(*_turn("t1", end=None), _event("task_complete", turn_id="t0")).at_rest is False


def test_codex_an_earlier_turn_without_an_end_does_not_keep_a_later_ended_turn_open():
    assert _facts(*_turn("t1", end=None), *_turn("t2")).at_rest is True


@pytest.mark.parametrize("line", [SETTINGS, COMMAND, SUBAGENT], ids=["settings", "command", "subagent"])
def test_codex_allowlisted_line_after_an_end_leaves_it_at_rest(line):
    assert _facts(*_turn("t1"), line, SETTINGS).at_rest is True


OFF_LIST = {
    "response_item": {"timestamp": STAMP, "type": "response_item", "payload": {"type": "reasoning"}},
    "token_count": _event("token_count", info={"total_token_usage": {}}),
    "thread_goal_updated": _event("thread_goal_updated", threadId=ROOT, goal={"status": "active"}),
    "other_item": _item("t1", "AgentMessage", phase="commentary"),
    "unknown_type": {"timestamp": STAMP, "type": "a_kind_of_later_versions", "payload": {}},
}


@pytest.mark.parametrize("name", OFF_LIST)
def test_codex_other_line_after_an_end_keeps_it_open_until_a_further_end(name):
    assert _facts(*_turn("t1"), SETTINGS, OFF_LIST[name]).at_rest is False
    assert _facts(*_turn("t1"), OFF_LIST[name], *_turn("t2")).at_rest is True
    assert _facts(*_turn("t1"), OFF_LIST[name], _event("task_complete", turn_id="t1")).at_rest is True


def test_codex_task_end_is_an_end_after_the_first_user_message():
    before = [_event("task_started", turn_id="t0"), _event("task_complete", turn_id="t0")]
    assert _facts(*before, *_turn("t1", end=None)).task_ended is False
    assert _facts(*before, *_turn("t1", end="turn_aborted")).task_ended is True
    assert _facts().task_ended is False


def test_codex_named_threads_are_the_sub_agent_activity_thread_ids_of_any_kind():
    rows = [*_turn("t1", end=None), _item("t1", "SubAgentActivity", agent_thread_id=CHILD, kind="started"),
            _item("t1", "SubAgentActivity", agent_thread_id="other-thread", kind="interacted"),
            _item("t1", "SubAgentActivity", agent_thread_id=CHILD, kind="completed"),
            _event("task_complete", turn_id="t1")]

    assert _facts(*rows).named_threads == (CHILD, "other-thread")


def test_codex_typed_lines_are_items_after_the_first_not_user_role_response_lines_and_models_are_in_order_of_use():
    facts = _facts(*_turn("t1", model="gpt-6-luna"), *_turn("t2", model="gpt-6-sol"), _context("t3", "gpt-6-luna"),
                   _event("task_started", turn_id="t3"), _item("t3", "UserMessage"), _user_response("more"))

    assert (len(facts.typed_lines), facts.models) == (2, ("gpt-6-luna", "gpt-6-sol"))


def test_codex_identity_is_the_session_meta_and_a_root_has_its_own_id_as_session_id():
    root = _facts()
    child = codex_thread_facts(_rollout_path(Path("/h"), CHILD), [_meta(CHILD, session_id=ROOT)])

    assert (root.id, root.session_id, root.cwd, root.timestamp, root.originator, root.root) == (
        ROOT, ROOT, "/tmp/ws", STAMP, "codex-tui", True)
    assert (child.id, child.session_id, child.root) == (CHILD, ROOT, False)


def test_codex_no_complete_line_yet_has_no_facts():
    assert codex_thread_facts(_rollout_path(Path("/h"), ROOT), []) is None


@pytest.mark.parametrize("rows", [
    [_event("task_started", turn_id="t1")],
    [{"type": "session_meta", "payload": {"id": "not-a-uuid", "session_id": "not-a-uuid"}}],
    [_meta(CHILD)],
    [_meta(), _event("task_started")],
    [_meta(), _event("task_started", turn_id="t1"), _event("turn_aborted", turn_id=7)],
], ids=["first_line_not_meta", "id_not_uuid", "id_not_the_file_name", "start_without_turn_id", "end_turn_id_not_str"])
def test_codex_malformed_header_or_turn_event_raises(rows):
    with pytest.raises(NativeStoreError):
        codex_thread_facts(_rollout_path(Path("/h"), ROOT), rows)


def test_codex_torn_last_line_is_not_read_until_complete_and_a_line_that_is_not_json_raises(tmp_path):
    path = _rollout_path(tmp_path, ROOT)
    _jsonl(path, [_meta(), *_turn("t1", end=None)])
    end = json.dumps(_event("task_complete", turn_id="t1")) + "\n"
    with path.open("a") as rollout:
        rollout.write(end[:15])

    rows, cursor = read_complete_lines(path)
    assert codex_thread_facts(path, rows).at_rest is False
    with path.open("a") as rollout:
        rollout.write(end[15:])
    more, cursor = read_complete_lines(path, cursor)
    assert codex_thread_facts(path, rows + more).at_rest is True
    with path.open("a") as rollout:
        rollout.write("not json\n")
    with pytest.raises(NativeStoreError):
        read_complete_lines(path, cursor)

HOLDER = r'''
import os, subprocess, sys, time
args = sys.argv[1:]
if args[0] == "--pty":
    os.setsid()
    os.open(args[1], os.O_RDWR)
    args = args[2:]
if args[0] == "--group":
    os.setpgid(0, 0)
    args = args[1:]
if args[0] == "--child":
    child = subprocess.Popen([sys.executable, __file__, "--group", args[1]], stdout=subprocess.PIPE, text=True)
    child.stdout.readline()
    print(child.pid, flush=True)
    args = args[2:]
held = []
for path in args:
    if path.startswith("closed:"):
        open(path[7:], "a").close()
    else:
        held.append(open(path, "a"))
print("ready", flush=True)
time.sleep(120)
'''


@pytest.fixture
def hold(tmp_path):
    """Start a helper process that holds the given files open for appending; returns it once they are open."""
    script = tmp_path / "holder.py"
    script.write_text(HOLDER)
    started = []

    def start(*args, new_session=True):
        process = subprocess.Popen([sys.executable, str(script), *map(str, args)], stdout=subprocess.PIPE, text=True,
                                   start_new_session=new_session)
        started.append(process)
        first = process.stdout.readline().strip()
        process.child_pid = int(first) if first.isdigit() else None
        if process.child_pid:
            assert process.stdout.readline().strip() == "ready"
        return process

    yield start
    for process in started:
        if process.child_pid:
            os.kill(process.child_pid, 9)
        process.kill()
        process.wait(timeout=10)


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


def test_codex_held_rollouts_list_each_process_of_the_session_by_pid(tmp_path, hold):
    home = _touch(tmp_path / "real-home" / "x").parent
    (tmp_path / "home-link").symlink_to(home)
    leader_file, child_file = _touch(_rollout_path(home, ROOT)), _touch(_rollout_path(home, CHILD))
    closed = _touch(_rollout_path(home, "01a23909-0000-7000-8000-000000000002"))
    outside = _touch(home / "archived" / f"rollout-2026-12-02T15-12-52-{ROOT}.jsonl")
    other = hold(_touch(_rollout_path(home, "01a23909-0000-7000-8000-000000000003")))
    leader = hold("--child", child_file, leader_file, f"closed:{closed}", outside)

    held = codex_held_rollouts({"CODEX_HOME": str(tmp_path / "home-link")}, leader.pid)

    assert os.getpgid(leader.child_pid) == leader.child_pid != leader.pid
    assert held == {leader.pid: frozenset({leader_file}), leader.child_pid: frozenset({child_file})}
    assert other.pid not in held


def test_codex_home_is_the_call_environment_never_the_orchestrator_own(tmp_path, monkeypatch, hold):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "orchestrator"))
    rollout = _rollout_path(tmp_path / "orchestrator", ROOT)
    _jsonl(rollout, [_meta(cwd=str(tmp_path))])
    holder = hold(rollout)
    env = {"HOME": str(tmp_path / "client")}

    assert codex_home(env) == tmp_path / "client" / ".codex"
    assert codex_held_rollouts(env, holder.pid) == {}
    assert codex_rollouts_created_since(env, tmp_path, 0.0, set()) == []


def _created(home: Path, thread_id: str, **meta) -> Path:
    path = _rollout_path(home, thread_id)
    _jsonl(path, [_meta(thread_id, **meta), *_turn("t1")])
    return path


def test_codex_created_since_finds_root_tui_rollouts_of_the_directory_not_held_from_a_terminal(tmp_path, hold):
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    (tmp_path / "ws-link").symlink_to(ws)
    after, before = "2026-12-02T15:12:52.000Z", "2026-12-02T15:12:50.999Z"
    since = datetime(2026, 12, 2, 15, 12, 52, tzinfo=timezone.utc).timestamp()
    ids = [f"01a23909-0000-7000-8000-00000000001{n}" for n in range(8)]
    found = _created(home, ids[0], cwd=str(ws), timestamp=after)
    held_without_terminal = _created(home, ids[1], cwd=str(tmp_path / "ws-link"), timestamp="2026-12-02T15:13:00Z")
    _created(home, ids[2], cwd=str(ws), timestamp=before)
    _created(home, ids[3], cwd=str(tmp_path), timestamp=after)
    _created(home, ids[4], session_id=ids[0], cwd=str(ws), timestamp=after)
    _created(home, ids[5], cwd=str(ws), timestamp=after, originator="codex_exec")
    under_pty = _created(home, ids[6], cwd=str(ws), timestamp=after)
    _created(home, ids[7], cwd=str(ws), timestamp=after)
    hold(held_without_terminal)
    master, slave = os.openpty()
    try:
        pty_holder = hold("--pty", os.ttyname(slave), under_pty, new_session=False)
        tty_nr = int(Path(f"/proc/{pty_holder.pid}/stat").read_text().rsplit(")", 1)[1].split()[4])

        result = codex_rollouts_created_since({"CODEX_HOME": str(home)}, tmp_path / "ws-link", since, {ids[7]})
    finally:
        os.close(master)
        os.close(slave)

    assert tty_nr != 0
    assert sorted(result) == sorted([found, held_without_terminal])


# --- the check before a headless run reads only each recent file's header (review R1, R2) -------------------------

def test_codex_created_since_skips_files_gone_or_unfinished_and_reads_no_further_than_a_header(tmp_path):
    """One gone between the listing and the read (a dangling link), one with no complete first line, and another
    directory's rollout with a line that is not JSON after its header are skipped; a candidate is found."""
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    ids = [f"01a23909-0000-7000-8000-00000000002{n}" for n in range(4)]
    found = _created(home, ids[0], cwd=str(ws), timestamp=STAMP)
    garbled = _created(home, ids[1], cwd=str(tmp_path / "elsewhere"), timestamp=STAMP)
    with garbled.open("a") as rollout:
        rollout.write("not json\n")
    _rollout_path(home, ids[2]).write_text('{"type": "session_meta", "payload"')
    _rollout_path(home, ids[3]).symlink_to(tmp_path / "gone.jsonl")
    since = datetime(2026, 12, 2, 15, 12, 52, tzinfo=timezone.utc).timestamp()

    assert codex_rollouts_created_since({"CODEX_HOME": str(home)}, ws, since, set()) == [found]


def test_codex_created_since_finds_a_candidate_with_a_line_that_is_not_json_after_its_header(tmp_path):
    """Only the header is read: a candidate whose later line is garbled gives the answer a clean one gives."""
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    found = _created(home, ROOT, cwd=str(ws), timestamp=STAMP)
    with found.open("a") as rollout:
        rollout.write("not json\n")
    since = datetime(2026, 12, 2, 15, 12, 52, tzinfo=timezone.utc).timestamp()

    assert codex_rollouts_created_since({"CODEX_HOME": str(home)}, ws, since, set()) == [found]


BAD_HEADERS = {"not_json": "{not json\n",
               "not_a_session_meta": json.dumps({"type": "turn_context", "payload": {}}) + "\n",
               "id_not_the_file_name": json.dumps(_meta(CHILD)) + "\n"}


@pytest.mark.parametrize("header", BAD_HEADERS)
def test_codex_created_since_fails_on_a_recent_file_whose_first_line_is_not_its_own_session_meta(tmp_path, header):
    """Design N5: a header of a changed format fails the check (the call fails closed) rather than being skipped."""
    home = tmp_path / "codex"
    path = _rollout_path(home, ROOT)
    path.parent.mkdir(parents=True)
    path.write_text(BAD_HEADERS[header])

    with pytest.raises(NativeStoreError):
        codex_rollouts_created_since({"CODEX_HOME": str(home)}, tmp_path, 0.0, set())


def test_codex_created_since_reads_no_rollout_held_from_a_terminal(tmp_path, hold):
    """The owner's own live sessions (held by a process with a controlling terminal) are left out before any header
    is read, so even one whose first line could not be read does not fail the check."""
    home = tmp_path / "codex"
    path = _rollout_path(home, ROOT)
    path.parent.mkdir(parents=True)
    path.write_text(BAD_HEADERS["not_json"])
    master, slave = os.openpty()
    try:
        hold("--pty", os.ttyname(slave), path, new_session=False)
        result = codex_rollouts_created_since({"CODEX_HOME": str(home)}, tmp_path, 0.0, set())
    finally:
        os.close(master)
        os.close(slave)

    assert result == []


@pytest.mark.parametrize("stamp", [None, 1764688372, "yesterday"], ids=["missing", "number", "not_iso"])
def test_codex_created_since_counts_a_candidate_whose_timestamp_cannot_be_read(tmp_path, stamp):
    """A rollout of this directory's root TUI thread, written since the start, whose time cannot be read may be the
    client's own: it counts (fails closed) rather than letting the task run a second time."""
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    path = _rollout_path(home, ROOT)
    meta = _meta(cwd=str(ws))
    if stamp is None:
        del meta["payload"]["timestamp"]
    else:
        meta["payload"]["timestamp"] = stamp
    _jsonl(path, [meta])

    assert codex_rollouts_created_since({"CODEX_HOME": str(home)}, ws, time.time() - 60, set()) == [path]


def test_codex_created_since_screens_by_written_time_two_seconds_before_the_start(tmp_path):
    """A header stamped up to a second before the start counts, and its file can have been written a little before
    that stamp: the written-time screen keeps it."""
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    since = datetime(2026, 12, 2, 15, 12, 52, tzinfo=timezone.utc).timestamp()
    path = _created(home, ROOT, cwd=str(ws), timestamp="2026-12-02T15:12:51.500Z")
    os.utime(path, (since - 1.5, since - 1.5))

    assert codex_rollouts_created_since({"CODEX_HOME": str(home)}, ws, since, set()) == [path]


@pytest.mark.parametrize("stamp, counted", [("2026-12-02T15:12:51Z", True), ("2026-12-02T15:12:50.899Z", False)],
                         ids=["whole_second_below", "more_than_a_second_before"])
def test_codex_created_since_allows_a_second_for_a_coarse_timestamp(tmp_path, stamp, counted):
    """A `session_meta.timestamp` coarser than the start (whole seconds) can read up to a second before it."""
    home, ws = tmp_path / "codex", _touch(tmp_path / "ws" / "x").parent
    path = _created(home, ROOT, cwd=str(ws), timestamp=stamp)
    since = datetime(2026, 12, 2, 15, 12, 51, 900000, tzinfo=timezone.utc).timestamp()

    assert codex_rollouts_created_since({"CODEX_HOME": str(home)}, ws, since, set()) == ([path] if counted else [])
