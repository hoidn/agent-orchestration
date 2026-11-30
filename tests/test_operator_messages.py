"""Operator messages (design dashboard_chat O1 to O6): the message files of an open-input attempt, their delivery by
the run's own process, `orchestrator message`, and what `resume`, `invalidate` and `report` do with them."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest

from orchestrator.workflow.evaluated import operator_messages as om

ATTEMPT = Path("effects/abc/attempt-1")


@pytest.fixture
def run_root(tmp_path):
    (tmp_path / ATTEMPT / "messages").mkdir(parents=True, mode=0o700)
    return tmp_path


def _messages(run_root: Path):
    return om.open_messages(run_root, ATTEMPT)


def _send(run_root: Path, text: str = "hello", **options) -> int:
    messages = _messages(run_root)
    try:
        return om.send(messages, text, by=options.get("by", "ollie"), via="cli")
    finally:
        messages.close()


def _states(run_root: Path, *, ended: bool = False) -> list[tuple]:
    messages = _messages(run_root)
    try:
        return [(row["number"], row["text"], row["state"], row["reason"]) for row in om.states(messages, ended=ended)]
    finally:
        messages.close()


def _names(run_root: Path) -> list[str]:
    return sorted(os.listdir(run_root / ATTEMPT / "messages"))


# T3.1: the files

def test_files_two_senders_get_two_numbers(run_root):
    barrier, numbers = threading.Barrier(2), []

    def sender(text):
        barrier.wait()
        numbers.append((_send(run_root, text), text))

    threads = [threading.Thread(target=sender, args=(text,)) for text in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(number for number, _ in numbers) == [1, 2]
    assert {(number, text) for number, text, _, _ in _states(run_root)} == set(numbers)


def test_files_a_message_file_holds_the_schema_and_is_private(run_root):
    number = _send(run_root, "line one\nline \"two\"\x01", by="ollie")
    path = run_root / ATTEMPT / "messages" / f"{number:04d}.json"
    record = json.loads(path.read_text())
    assert (sorted(record), record["text"], record["via"], oct(path.stat().st_mode & 0o777)) == (
        ["by", "schema_version", "sent_at", "text", "via"], "line one\nline \"two\"\x01", "cli", "0o600")


@pytest.mark.parametrize("text", ["x" * 8001, "é" * 4001, "a\0b", "\ud800"], ids=["bytes", "utf8-bytes", "nul", "surrogate"])
def test_files_a_message_over_a_limit_is_refused_and_writes_nothing(run_root, text):
    with pytest.raises(om.MessageRefused) as refused:
        _send(run_root, text)
    assert (refused.value.code, _names(run_root)) == ("message_invalid", [])


def test_files_a_message_of_8000_bytes_is_accepted(run_root):
    assert _send(run_root, "é" * 4000) == 1


def test_files_the_101st_message_is_refused_and_writes_nothing(run_root):
    for _ in range(om.MESSAGE_LIMIT):
        _send(run_root)
    before = _names(run_root)
    with pytest.raises(om.MessageRefused) as refused:
        _send(run_root)
    assert (refused.value.code, _names(run_root), len(before)) == ("too_many_messages", before, 100)


def test_files_a_message_after_closed_is_refused_with_input_closed(run_root):
    om.create_closed(_messages(run_root))
    with pytest.raises(om.MessageRefused) as refused:
        _send(run_root)
    assert (refused.value.code, _names(run_root)) == ("input_closed", ["closed"])


def test_files_the_outcome_is_created_exclusively(run_root):
    number = _send(run_root)
    messages = _messages(run_root)
    om.record_outcome(messages, number, "offered", None)
    with pytest.raises(FileExistsError):
        om.record_outcome(messages, number, "offer_failed", "write_failed")
    messages.close()
    assert _states(run_root) == [(1, "hello", "offered", None)]


def test_files_the_three_states_and_the_call_ended_rule(run_root):
    for _ in range(4):
        _send(run_root)
    messages = _messages(run_root)
    om.record_outcome(messages, 1, "offered", None)
    om.record_outcome(messages, 2, "offer_failed", "write_failed")
    messages.close()
    live = [(number, state, reason) for number, _, state, reason in _states(run_root)]
    ended = [(number, state, reason) for number, _, state, reason in _states(run_root, ended=True)]
    assert live == [(1, "offered", None), (2, "offer_failed", "write_failed"), (3, "recorded", None),
                    (4, "recorded", None)]
    assert ended == [*live[:2], (3, "offer_failed", "call_ended"), (4, "offer_failed", "call_ended")]


def test_files_a_reader_takes_only_message_files_of_the_shape_it_accepts(run_root):
    directory = run_root / ATTEMPT / "messages"
    _send(run_root, "kept")
    good = (directory / "0001.json").read_bytes()
    (run_root / "elsewhere.json").write_bytes(good)
    (directory / "0002.json").symlink_to(run_root / "elsewhere.json")
    (directory / "0003.json").write_bytes(good.replace(b"operator_message.v1", b"other.v1"))
    (directory / "0004.json").write_bytes(b"{" * 70_000)
    (directory / "0005.json").write_bytes(b"\xff\xfe")
    (directory / "5.json").write_bytes(good)
    (directory / "0101.json").write_bytes(good)
    (directory / "0006.json").write_bytes(json.dumps({**json.loads(good), "text": "x" * 8001}).encode())
    (directory / "0007.json").mkdir()
    assert _states(run_root) == [(1, "kept", "recorded", None)]


def test_files_an_outcome_a_reader_cannot_accept_counts_as_none(run_root):
    _send(run_root)
    directory = run_root / ATTEMPT / "messages"
    (directory / "0001.outcome.json").write_text(json.dumps({"status": "seen", "reason": None}))
    assert _states(run_root, ended=True) == [(1, "hello", "offer_failed", "call_ended")]


def test_files_a_messages_directory_that_is_a_symlink_is_not_opened(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / ATTEMPT).mkdir(parents=True)
    (tmp_path / ATTEMPT / "messages").symlink_to(tmp_path / "real")
    assert om.open_messages(tmp_path, ATTEMPT) is None
