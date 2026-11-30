"""Native-store adapters read position and completion evidence; they never write."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from orchestrator.providers.native_store import NativePosition, NativeStoreError, native_store_adapter

CODEX_SID = "01a13777-79ec-7511-8b2b-42a6111e33cf"
CLAUDE_SID = "1930ae6b-5267-4eec-b1e1-b430dad86844"


def _jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _codex_rows(turns: list[tuple[str, str, bool]]):
    rows = [{"type": "session_meta", "payload": {"id": CODEX_SID}}]
    for turn_id, marker, complete in turns:
        rows.append({"type": "event_msg", "payload": {"type": "task_started", "turn_id": turn_id}})
        rows.append({"type": "event_msg", "payload": {"type": "item_completed", "turn_id": turn_id, "thread_id": CODEX_SID,
                     "item": {"id": f"u-{turn_id}", "type": "UserMessage", "content": [{"text_elements": [marker]}]}}})
        if complete:
            rows.append({"type": "event_msg", "payload": {"type": "item_completed", "turn_id": turn_id, "thread_id": CODEX_SID,
                         "item": {"id": f"a-{turn_id}", "type": "AgentMessage", "phase": "final_answer", "content": [{"type": "Text", "text": "{}"}]}}})
            rows.append({"type": "event_msg", "payload": {"type": "task_complete", "turn_id": turn_id, "last_agent_message": "{}"}})
    return rows


def _claude_rows(turns: list[tuple[str, str, bool]]):
    rows, parent = [], None
    for prompt_id, marker, complete in turns:
        user_id = f"user-{prompt_id}"
        rows.append({"type": "user", "uuid": user_id, "parentUuid": parent, "sessionId": CLAUDE_SID, "promptId": prompt_id,
                     "isSidechain": False, "message": {"role": "user", "content": marker}})
        if complete:
            final_id = f"assistant-{prompt_id}"
            rows.append({"type": "assistant", "uuid": final_id, "parentUuid": user_id, "sessionId": CLAUDE_SID, "promptId": prompt_id,
                         "isSidechain": False, "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "ok"}]}})
            parent = final_id
    return rows


@pytest.mark.parametrize("mode, sid, rows_for, home_env, relpath", [
    ("codex_exec_jsonl_stdout", CODEX_SID, _codex_rows, "CODEX_HOME", f"sessions/2026/10/14/rollout-2026-10-14T00-00-00-{CODEX_SID}.jsonl"),
    ("claude_stream_json_stdout", CLAUDE_SID, _claude_rows, "CLAUDE_CONFIG_DIR", f"projects/-tmp-ws/{CLAUDE_SID}.jsonl"),
])
def test_head_and_completed_turn_follow_the_store(tmp_path, monkeypatch, mode, sid, rows_for, home_env, relpath) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(home_env, str(home))
    adapter = native_store_adapter(mode)
    assert adapter.metadata_mode == mode
    assert adapter.locate(sid).path is None  # nothing yet
    path = home / relpath
    _jsonl(path, rows_for([("t1", "attempt-1/result.json", True)]))
    located = adapter.locate(sid)
    assert (located.path, located.ambiguous) == (path, False)
    head = adapter.head(path)
    assert head.locator == sid and head.open_turn is False and head.position.turn_id == "t1"
    first = adapter.completed_turn(path, after=None, prompt_marker="attempt-1/result.json")
    assert first is not None and first.position == head.position
    _jsonl(path, rows_for([("t1", "attempt-1/result.json", True), ("t2", "attempt-2/result.json", True)]))
    second = adapter.completed_turn(path, after=head.position, prompt_marker="attempt-2/result.json")
    assert second.position.turn_id == "t2" and second.position.end_line > head.position.end_line
    assert adapter.completed_turn(path, after=None, prompt_marker="attempt-2/result.json") is None  # wrong predecessor


@pytest.mark.parametrize("mode, sid, rows_for, home_env, relpath", [
    ("codex_exec_jsonl_stdout", CODEX_SID, _codex_rows, "CODEX_HOME", f"sessions/a/rollout-x-{CODEX_SID}.jsonl"),
    ("claude_stream_json_stdout", CLAUDE_SID, _claude_rows, "CLAUDE_CONFIG_DIR", f"projects/p/{CLAUDE_SID}.jsonl"),
])
def test_open_turn_and_ambiguity_are_reported_not_guessed(tmp_path, monkeypatch, mode, sid, rows_for, home_env, relpath) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(home_env, str(home))
    adapter = native_store_adapter(mode)
    path = home / relpath
    _jsonl(path, rows_for([("t1", "m1", True), ("t2", "m2", False)]))
    head = adapter.head(path)
    assert head.open_turn is True and head.position.turn_id == "t1"
    assert adapter.completed_turn(path, after=head.position, prompt_marker="m2") is None
    copy = path.with_name("copy-" + path.name) if mode.startswith("codex") else path.parent.parent / "q" / path.name
    _jsonl(copy, rows_for([("t1", "m1", True)]))
    located = adapter.locate(sid)
    assert located.path is None and located.ambiguous is True


def test_claude_store_identity_must_match_its_filename(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "home"))
    path = tmp_path / "home" / "projects" / "p" / f"{CLAUDE_SID}.jsonl"
    rows = _claude_rows([("t1", "m1", True)])
    foreign_id = "a35c7d52-28a9-4c42-a589-f206f2e112c9"
    for row in rows:
        row["sessionId"] = foreign_id
    _jsonl(path, rows)
    adapter = native_store_adapter("claude_stream_json_stdout")
    assert adapter.locate(CLAUDE_SID).path == path
    with pytest.raises(NativeStoreError, match="session identity does not match"):
        adapter.head(path)
    with pytest.raises(NativeStoreError, match="session identity does not match"):
        adapter.completed_turn(path, after=None, prompt_marker="m1")


def test_unknown_mode_has_no_adapter_and_env_is_not_required(monkeypatch) -> None:
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert native_store_adapter("omp_json_stdout") is None
    assert native_store_adapter("codex_exec_jsonl_stdout").home == Path.home() / ".codex"


def test_codex_accumulator_counts_completed_turns() -> None:
    from orchestrator.providers.session_transport import CodexExecJsonlAccumulator
    acc = CodexExecJsonlAccumulator()
    acc.feed(b'{"type":"thread.started","thread_id":"%s"}\n{"type":"turn.started"}\n{"type":"turn.completed"}\n' % CODEX_SID.encode())
    metadata, error = acc.finalize(expected_session_id=None, require_terminal=True)
    assert error is None and metadata["turns_completed"] == 1


# --- Claude completion rule beyond the brief's fixtures -------------------------------------------------------------

def _claude_structured_turn(prompt_id: str, marker: str, parent, *, attachment: bool = True):
    user, assistant, completion = f"user-{prompt_id}", f"tool-asst-{prompt_id}", f"done-{prompt_id}"
    rows = [
        {"type": "user", "uuid": user, "parentUuid": parent, "sessionId": CLAUDE_SID, "promptId": prompt_id,
         "message": {"role": "user", "content": [{"type": "text", "text": marker}]}},
        {"type": "assistant", "uuid": assistant, "parentUuid": user, "sessionId": CLAUDE_SID,
         "message": {"role": "assistant", "stop_reason": "tool_use",
                     "content": [{"type": "tool_use", "id": f"tu-{prompt_id}", "name": "StructuredOutput", "input": {"ok": True}}]}},
    ]
    if attachment:
        rows.append({"type": "attachment", "uuid": f"att-{prompt_id}", "parentUuid": assistant, "sessionId": CLAUDE_SID,
                     "attachment": {"type": "structured_output", "toolUseID": f"tu-{prompt_id}", "data": {"ok": True}}})
    rows.append({"type": "user", "uuid": completion, "parentUuid": assistant, "sessionId": CLAUDE_SID, "promptId": prompt_id,
                 "sourceToolAssistantUUID": assistant, "toolEndsTurn": True,
                 "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"tu-{prompt_id}", "content": "ok"}]}})
    return rows


def test_claude_structured_output_terminal_binds_the_turn(tmp_path) -> None:
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, _claude_structured_turn("p1", "m1", None))
    turn = native_store_adapter("claude_stream_json_stdout").completed_turn(path, after=None, prompt_marker="m1")
    assert turn is not None and turn.position == NativePosition("p1", 4) and turn.user_line == 1


def test_claude_structured_output_without_its_attachment_is_incomplete(tmp_path) -> None:
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, _claude_structured_turn("p1", "m1", None, attachment=False))
    head = native_store_adapter("claude_stream_json_stdout").head(path)
    assert (head.position, head.open_turn) == (None, True)


def test_claude_turn_with_two_finals_is_incomplete(tmp_path) -> None:
    rows = _claude_rows([("p1", "m1", True)])
    rows.append({**rows[-1], "uuid": "assistant-again", "parentUuid": "assistant-p1"})
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    adapter = native_store_adapter("claude_stream_json_stdout")
    assert adapter.completed_turn(path, after=None, prompt_marker="m1") is None


def test_claude_turn_after_a_broken_turn_is_not_a_position(tmp_path) -> None:
    rows = _claude_rows([("p1", "m1", True), ("p2", "m2", True)])
    rows[2]["parentUuid"] = "elsewhere"  # p2 does not descend from p1's final
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    head = native_store_adapter("claude_stream_json_stdout").head(path)
    assert (head.position, head.open_turn) == (NativePosition("p1", 2), True)


def test_claude_prompt_attachment_cannot_point_forward_to_prior_final(tmp_path) -> None:
    rows = _claude_rows([("p1", "m1", True), ("p2", "m2", True)])
    rows.insert(1, {"type": "attachment", "uuid": "pre-p2", "parentUuid": "assistant-p1", "sessionId": CLAUDE_SID,
                    "isSidechain": False, "attachment": {"type": "hook_success", "hookEvent": "SessionStart"}})
    rows[3]["parentUuid"] = "pre-p2"
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    adapter = native_store_adapter("claude_stream_json_stdout")
    first = NativePosition("p1", 3)
    head = adapter.head(path)
    assert head.position == first and head.open_turn is True
    assert adapter.completed_turn(path, after=first, prompt_marker="m2") is None


def test_position_record_round_trips_and_rejects_malformed_rows() -> None:
    position = NativePosition("t1", 3)
    assert NativePosition.from_record(position.record()) == position
    with pytest.raises(ValueError):
        NativePosition.from_record({"turn_id": "t1", "end_line": True})


# --- Codex strictness and reader error paths -------------------------------------------------------------------------

def _codex_store(tmp_path: Path, rows) -> Path:
    path = tmp_path / f"rollout-x-{CODEX_SID}.jsonl"
    _jsonl(path, rows)
    return path


def test_codex_turn_without_final_answer_is_not_bound(tmp_path) -> None:
    rows = _codex_rows([("t1", "m1", True)])
    del rows[3]  # the AgentMessage final_answer
    path = _codex_store(tmp_path, rows)
    assert native_store_adapter("codex_exec_jsonl_stdout").completed_turn(path, after=None, prompt_marker="m1") is None


@pytest.mark.parametrize("later_complete", [False, True], ids=["later-open-turn", "external-completed-turn"])
def test_codex_turn_followed_by_another_turn_is_not_bound(tmp_path, later_complete) -> None:
    path = _codex_store(tmp_path, _codex_rows([("t1", "m1", True), ("t2", "external", later_complete)]))
    assert native_store_adapter("codex_exec_jsonl_stdout").completed_turn(path, after=None, prompt_marker="m1") is None


def _overlapping_start():
    return _codex_rows([("t1", "m1", False), ("t2", "m2", True)])


def _repeated_start():
    rows = _codex_rows([("t1", "m1", True)])
    return rows + [{"type": "event_msg", "payload": {"type": "task_started", "turn_id": "t1"}}]


def _item_outside_turn():
    rows = _codex_rows([("t1", "m1", True)])
    return rows + [{"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "t1", "thread_id": CODEX_SID,
                                                     "item": {"id": "late", "type": "AgentMessage"}}}]


@pytest.mark.parametrize("rows_for", [_overlapping_start, _repeated_start, _item_outside_turn])
def test_codex_unsupported_lifecycle_raises(tmp_path, rows_for) -> None:
    path = _codex_store(tmp_path, rows_for())
    with pytest.raises(NativeStoreError):
        native_store_adapter("codex_exec_jsonl_stdout").head(path)


@pytest.mark.parametrize("text", [
    "{not json\n",
    '{"type": "session_meta", "type": "event_msg"}\n',
    '{"type": "session_meta", "payload": {"id": NaN}}\n',
], ids=["malformed", "duplicate-key", "nan"])
def test_unreadable_store_rows_raise(tmp_path, text) -> None:
    path = tmp_path / f"rollout-x-{CODEX_SID}.jsonl"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(NativeStoreError):
        native_store_adapter("codex_exec_jsonl_stdout").head(path)


@pytest.mark.parametrize("mode, home_env, store", [
    ("codex_exec_jsonl_stdout", "CODEX_HOME", "sessions"),
    ("claude_stream_json_stdout", "CLAUDE_CONFIG_DIR", "projects"),
])
@pytest.mark.parametrize("locator", ["../escape", "a/b", "*", "id[0]"])
def test_locate_rejects_a_locator_that_is_not_a_plain_id(tmp_path, monkeypatch, mode, home_env, store, locator) -> None:
    monkeypatch.setenv(home_env, str(tmp_path))
    (tmp_path / store).mkdir()
    with pytest.raises(NativeStoreError):
        native_store_adapter(mode).locate(locator)


# --- Claude final message split across content-block rows (observed with CLI 2.1.300) ---------------------------------

def _split_final(rows, prompt_id: str):
    """Rewrite one turn's final as the observed split: a thinking row then a text row, same message.id, chained."""
    index = next(i for i, row in enumerate(rows) if row["uuid"] == f"assistant-{prompt_id}")
    text = rows[index]
    thinking = {**text, "uuid": f"thinking-{prompt_id}",
                "message": {**text["message"], "id": f"msg-{prompt_id}", "content": [{"type": "thinking", "thinking": ""}]}}
    text["message"]["id"] = f"msg-{prompt_id}"
    text["parentUuid"] = thinking["uuid"]
    return rows[:index] + [thinking] + rows[index:]


def test_claude_split_final_binds_its_last_row(tmp_path) -> None:
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, _split_final(_claude_rows([("p1", "m1", True)]), "p1"))
    turn = native_store_adapter("claude_stream_json_stdout").completed_turn(path, after=None, prompt_marker="m1")
    assert (turn.position, turn.user_line) == (NativePosition("p1", 3), 1)


def test_claude_sequential_turns_after_a_split_final_bind_in_order(tmp_path) -> None:
    adapter = native_store_adapter("claude_stream_json_stdout")
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    turns = [("p1", "m1", True), ("p2", "m2", True), ("p3", "m3", True)]
    bound, after = [], None
    for count in (1, 2, 3):
        _jsonl(path, _split_final(_claude_rows(turns[:count]), "p1"))
        turn = adapter.completed_turn(path, after=after, prompt_marker=f"m{count}")
        bound.append((turn.position, turn.user_line))
        after = turn.position
    assert bound == [(NativePosition("p1", 3), 1), (NativePosition("p2", 5), 4), (NativePosition("p3", 7), 6)]


def test_claude_two_distinct_final_messages_in_one_turn_stay_unbound(tmp_path) -> None:
    rows = _claude_rows([("p1", "m1", True)])
    rows[-1]["message"]["id"] = "msg-a"
    rows.append({**rows[-1], "uuid": "assistant-b", "parentUuid": "assistant-p1",
                 "message": {**rows[-1]["message"], "id": "msg-b"}})
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    assert native_store_adapter("claude_stream_json_stdout").completed_turn(path, after=None, prompt_marker="m1") is None


@pytest.mark.parametrize("field", ["stop_reason", "promptId"])
def test_claude_inconsistent_split_message_is_rejected(tmp_path, field) -> None:
    rows = _split_final(_claude_rows([("p1", "m1", True)]), "p1")
    if field == "stop_reason":
        rows[1]["message"]["stop_reason"] = None
    else:
        del rows[1]["promptId"]
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    assert native_store_adapter("claude_stream_json_stdout").completed_turn(path, after=None, prompt_marker="m1") is None


# --- Claude prompt descending from pre-prompt attachments (SessionStart hooks, resume context; CLI 2.1.300) ----------

def _pre_prompt(rows, prompt_id: str, kinds=("hook_success", "hook_success", "hook_additional_context")):
    """Insert a chain of promptless attachments between `prompt_id`'s submitted row and its parent."""
    index = next(i for i, row in enumerate(rows) if row["uuid"] == f"user-{prompt_id}")
    parent, chain = rows[index]["parentUuid"], []
    for n, kind in enumerate(kinds):
        chain.append({"type": "attachment", "uuid": f"pre-{prompt_id}-{n}", "parentUuid": parent, "sessionId": CLAUDE_SID,
                      "isSidechain": False, "attachment": {"type": kind, "hookEvent": "SessionStart"}})
        parent = chain[-1]["uuid"]
    rows[index]["parentUuid"] = parent
    return rows[:index] + chain + rows[index:]


def _resume_padding(parent: str):
    usage = dict.fromkeys(("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), 0)
    return {"type": "assistant", "uuid": f"pad-{parent}", "parentUuid": parent, "sessionId": CLAUDE_SID, "isSidechain": False,
            "isApiErrorMessage": False,
            "message": {"id": f"msg-pad-{parent}", "model": "<synthetic>", "role": "assistant", "type": "message",
                        "stop_reason": "stop_sequence", "stop_sequence": "", "usage": usage,
                        "content": [{"type": "text", "text": "No response requested."}]}}


def test_claude_first_prompt_after_session_start_hooks_binds(tmp_path) -> None:
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, _pre_prompt(_claude_rows([("p1", "m1", True)]), "p1"))
    adapter = native_store_adapter("claude_stream_json_stdout")
    assert adapter.head(path).position == NativePosition("p1", 5)
    turn = adapter.completed_turn(path, after=None, prompt_marker="m1")
    assert (turn.position, turn.user_line) == (NativePosition("p1", 5), 4)


@pytest.mark.parametrize("padded", [False, True], ids=["from-final", "from-resume-padding"])
def test_claude_resumed_prompt_after_pre_prompt_attachments_binds(tmp_path, padded) -> None:
    rows = _claude_rows([("p1", "m1", True), ("p2", "m2", True)])
    if padded:
        rows.insert(2, _resume_padding("assistant-p1"))
        rows[3]["parentUuid"] = rows[2]["uuid"]
    rows = _pre_prompt(_pre_prompt(rows, "p1"), "p2", kinds=("environment", "model", "hook_success"))
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    turn = native_store_adapter("claude_stream_json_stdout").completed_turn(
        path, after=NativePosition("p1", 5), prompt_marker="m2")
    assert (turn.position, turn.user_line) == (NativePosition("p2", 10 + padded), 9 + padded)


@pytest.mark.parametrize("change", [{"promptId": "p1"}, {"isSidechain": True}, {"type": "system"}],
                         ids=["carries-prompt-id", "sidechain", "not-an-attachment"])
def test_claude_prompt_after_an_unsupported_pre_prompt_row_is_not_a_position(tmp_path, change) -> None:
    rows = _pre_prompt(_claude_rows([("p1", "m1", True)]), "p1")
    rows[1].update(change)
    path = tmp_path / f"{CLAUDE_SID}.jsonl"
    _jsonl(path, rows)
    head = native_store_adapter("claude_stream_json_stdout").head(path)
    assert (head.position, head.open_turn) == (None, True)


# Claude's interactive client: the transcript and registry reads of a task turn (interactive provider calls design
# N5, N6, N9; plan T1.4), over synthesized files with the row kinds and keys of Claude Code 2.1.333.

from orchestrator.providers.native_store import (claude_home, claude_transcript, claude_turn_facts,  # noqa: E402
                                                 read_claude_registry, read_complete_lines)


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
