"""Claude's interactive client: the transcript and registry reads of a task turn (interactive provider calls design
N5, N6, N9; plan T1.4), over synthesized files with the row kinds and keys of Claude Code 2.1.333."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from orchestrator.providers.native_store import NativeStoreError
from orchestrator.providers.native_store import (claude_home, claude_transcript, claude_turn_facts,
                                                 read_claude_registry, read_complete_lines)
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
    assert facts.models == ("claude-haiku-5-5", "claude-sonnet-5-5")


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
