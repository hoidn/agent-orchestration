"""The reads of the `agy` client's state (design provider_interactive_calls AG2, AG3, AG4, AG9): the home, the status
filter and its reader, the conversation index, the lock the CLI's process holds, and the transcript. Every file is
synthesized under the test's own directory; nothing under the owner's `~/.gemini` is read."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import quote

import pytest

import orchestrator.providers.native_store_agy as native_store_agy
from orchestrator.providers.native_store import NativeStoreError
from orchestrator.providers.native_store_agy import (
    INDEX,
    AgyIndex,
    AgyStatus,
    agy_held_conversations,
    agy_home,
    agy_index_supported,
    agy_new_taken,
    agy_session_source,
    agy_status,
    agy_transcript,
    agy_turn_facts,
    last_not_idle,
    read_agy_statuses,
    read_agy_transcript,
)

ROOT = Path(__file__).resolve().parents[1]
C = "6f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f"
D = "7a2b3c4d-5e6f-4a7b-9c8d-1e2f3a4b5c6d"
IDLE, RUNNING = "CASCADE_RUN_STATUS_IDLE", "CASCADE_RUN_STATUS_RUNNING"
# The six values L3 recorded (design, The `agy` Client, *Live*, E17), in the order it saw them.
L3_VALUES = [
    ("state=blocked:kind=auth:app=antigravity:msg=U2lnbiBpbiByZXF1aXJlZA==", "blocked", "auth"),
    ("state=idle:app=antigravity", "idle", None),
    ("state=working:app=antigravity", "working", None),
    ("state=done:app=antigravity:msg=VGFzayBjb21wbGV0ZQ==", "done", None),
    ("state=idle:app=antigravity", "idle", None),
    ("state=blocked:kind=question:app=antigravity:msg=QW5zd2VyIHF1ZXN0aW9u", "blocked", "question"),
]


def _jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


# --- the home ---


def test_home_is_the_call_environments_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "own"))
    assert agy_home({"HOME": str(tmp_path / "call")}) == tmp_path / "call" / ".gemini" / "antigravity-cli"


def test_home_set_only_in_the_orchestrators_environment_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "own"))
    with pytest.raises(NativeStoreError):
        agy_home({"PATH": "/usr/bin"})


# --- the status filter, run as `pipe-pane` runs it ---


def _filter(tmp_path: Path, *reads: bytes) -> tuple[list[dict], subprocess.CompletedProcess]:
    """Run the filter as a module with `reads` arriving as separate reads on its standard input."""
    out = tmp_path / "status" / "interactive-status.jsonl"
    out.parent.mkdir()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    proc = subprocess.Popen([sys.executable, "-m", "orchestrator.providers.native_store_agy", str(out)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=tmp_path)
    for chunk in reads:
        proc.stdin.write(chunk)
        proc.stdin.flush()
        time.sleep(0.3)     # each chunk is its own read
    stdout, stderr = proc.communicate(timeout=20)
    done = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
    lines = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
    return lines, done


def _values(lines: list[dict]) -> list:
    return [line.get("value", "too long" if line.get("too_long") else None) for line in lines]


def test_filter_writes_one_line_for_a_sequence_ended_by_bel(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;state=working:app=antigravity\x07")
    assert _values(lines) == ["state=working:app=antigravity"]


def test_filter_writes_one_line_for_a_sequence_ended_by_st(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;state=done:app=antigravity\x1b\\")
    assert _values(lines) == ["state=done:app=antigravity"]


def test_filter_line_carries_its_time(tmp_path):
    before = time.time()
    lines, _ = _filter(tmp_path, b"\x1b]7501;state=idle:app=antigravity\x07")
    assert before <= lines[0]["time"] <= time.time()


def test_filter_joins_a_sequence_split_inside_its_value(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;state=wor", b"king:app=antigravity\x07")
    assert _values(lines) == ["state=working:app=antigravity"]


def test_filter_joins_a_sequence_split_inside_its_opener(tmp_path):
    lines, _ = _filter(tmp_path, b"text\x1b]75", b"01;state=done:app=antigravity\x07")
    assert _values(lines) == ["state=done:app=antigravity"]


def test_filter_joins_a_sequence_split_inside_its_st(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;state=done:app=antigravity\x1b", b"\\more")
    assert _values(lines) == ["state=done:app=antigravity"]


def test_filter_writes_no_line_for_other_output(tmp_path):
    other = b"plain text\r\n\x1b[1;32mgreen\x1b[0m\x1b]0;a title\x07\x1b]8;;http://x\x1b\\\x07bell\x1b]750;x\x07"
    lines, _ = _filter(tmp_path, other)
    assert lines == []


def test_filter_finds_sequences_among_other_output(tmp_path):
    lines, _ = _filter(tmp_path, b"esc to cancel\x1b]0;t\x07\x1b]7501;state=working:app=antigravity\x07 more \x1b[2J",
                       b"? for shortcuts\x1b]7501;state=done:app=antigravity:msg=VGFzayBjb21wbGV0ZQ==\x1b\\tail")
    assert _values(lines) == ["state=working:app=antigravity", "state=done:app=antigravity:msg=VGFzayBjb21wbGV0ZQ=="]


def test_filter_records_a_value_over_256_bytes_as_too_long(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;" + b"a" * 257 + b"\x07")
    assert lines and all(set(line) == {"time", "too_long"} and line["too_long"] is True for line in lines)


def test_filter_keeps_a_value_of_256_bytes(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;" + b"a" * 256 + b"\x07")
    assert _values(lines) == ["a" * 256]


def test_filter_records_an_unended_value_over_256_bytes_as_too_long_and_goes_on(tmp_path):
    lines, _ = _filter(tmp_path, b"\x1b]7501;" + b"b" * 300, b"c" * 300 + b"\x07\x1b]7501;state=idle:app=antigravity\x07")
    assert _values(lines) == ["too long", "state=idle:app=antigravity"]


OVERSIZED_THEN_DONE = b"\x1b]7501;" + b"x" * 300 + b"\x1b]7501;state=done:app=antigravity\x07"


@pytest.mark.parametrize("reads", [(OVERSIZED_THEN_DONE,), (OVERSIZED_THEN_DONE[:200], OVERSIZED_THEN_DONE[200:]),
                                   (OVERSIZED_THEN_DONE[:270], OVERSIZED_THEN_DONE[270:])],
                         ids=["one_read", "split_inside_the_limit", "split_past_the_limit"])
def test_filter_finds_a_complete_sequence_after_an_oversized_one_however_it_is_read(tmp_path, reads):
    lines, _ = _filter(tmp_path, *reads)
    assert _values(lines) == ["too long", "state=done:app=antigravity"]


def test_filter_writes_nothing_else(tmp_path):
    lines, done = _filter(tmp_path, b"screen \x1b]7501;state=working:app=antigravity\x07 text")
    assert (done.returncode, done.stdout, done.stderr, os.listdir(tmp_path / "status")) == (
        0, b"", b"", ["interactive-status.jsonl"])


# --- the status file's reader ---


@pytest.mark.parametrize(("value", "state", "kind"), L3_VALUES)
def test_status_reads_each_value_l3_recorded(value, state, kind):
    assert agy_status({"time": 1.0, "value": value}) == AgyStatus(state, kind)


def test_status_done_with_its_msg_reads_done():
    assert agy_status({"time": 1.0, "value": "state=done:app=antigravity:msg=VGFzayBjb21wbGV0ZQ=="}).state == "done"


def test_status_without_a_state_field_reads_unknown():
    assert agy_status({"time": 1.0, "value": "app=antigravity:kind=auth"}) == AgyStatus(None, "auth")


def test_status_too_long_reads_unknown():
    assert agy_status({"time": 1.0, "too_long": True}).state is None


def _statuses(*states: str) -> list[AgyStatus]:
    return [AgyStatus(state) for state in states]


def test_last_not_idle_after_done_then_idle_is_done():
    assert last_not_idle(_statuses("working", "done", "idle")) == AgyStatus("done")


def test_last_not_idle_after_working_then_idle_is_working():
    assert last_not_idle(_statuses("working", "idle")) == AgyStatus("working")


def test_last_not_idle_over_idle_alone_is_none():
    assert last_not_idle(_statuses("idle")) is None


def test_last_not_idle_keeps_an_unknown_state():
    assert last_not_idle([AgyStatus("done"), AgyStatus(None), AgyStatus("idle")]) == AgyStatus(None)


def test_status_reader_reads_complete_lines_from_a_cursor(tmp_path):
    path = tmp_path / "interactive-status.jsonl"
    path.write_text(json.dumps({"time": 1.0, "value": "state=working:app=antigravity"}) + "\n"
                    + '{"time": 2.0, "value": "state=do')
    first, cursor = read_agy_statuses(path)
    with path.open("a") as handle:
        handle.write('ne:app=antigravity"}\n')
    second, _ = read_agy_statuses(path, cursor)
    assert (first, second) == ([AgyStatus("working")], [AgyStatus("done")])


def test_status_reader_over_a_file_not_yet_written_sees_no_status(tmp_path):
    assert read_agy_statuses(tmp_path / "interactive-status.jsonl") == ([], 0)


@pytest.mark.parametrize("line", ["not json", "[1, 2]", '"a string"'])
def test_status_reader_reads_a_line_that_is_no_json_object_as_an_unknown_status(tmp_path, line):
    """The file lies in the attempt directory, which the agent can write: such a line is a status the rule does not
    know, which keeps the turn open, not a store that cannot be read."""
    path = tmp_path / "interactive-status.jsonl"
    path.write_text(line + "\n" + json.dumps({"time": 2.0, "value": "state=done:app=antigravity"}) + "\n")
    assert read_agy_statuses(path)[0] == [AgyStatus(None), AgyStatus("done")]


def test_filter_output_reads_back_as_statuses(tmp_path):
    _filter(tmp_path, *(b"\x1b]7501;" + value.encode() + b"\x07" for value, _, _ in L3_VALUES[:4]))
    statuses, _ = read_agy_statuses(tmp_path / "status" / "interactive-status.jsonl")
    assert statuses == [AgyStatus(state, kind) for _, state, kind in L3_VALUES[:4]]


# --- the conversation index ---


def _index(home: Path, rows=(), *, columns="conversation_id TEXT PRIMARY KEY, status TEXT, not_fully_idle INTEGER, "
           "killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT, nesting_depth INTEGER") -> None:
    home.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(home / INDEX)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(f"CREATE TABLE conversation_summaries ({columns})")
    for row in rows:
        connection.execute(f"INSERT INTO conversation_summaries ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                           list(row.values()))
    connection.commit()
    connection.close()


def _row(conversation_id=C, status=IDLE, not_fully_idle=0, directory="/tmp/x") -> dict:
    return {"conversation_id": conversation_id, "status": status, "not_fully_idle": not_fully_idle,
            "workspace_uris": json.dumps([f"file://{quote(str(directory))}"])}


@pytest.fixture
def index_reader():
    readers = []

    def make(home: Path) -> AgyIndex:
        readers.append(AgyIndex(home))
        return readers[-1]
    yield make
    for reader in readers:
        reader.close()


def test_index_shape_with_the_columns_the_turn_reads_is_supported(tmp_path):
    _index(tmp_path)
    assert agy_index_supported(tmp_path) is True


def test_index_shape_without_a_column_the_turn_reads_is_unsupported(tmp_path):
    _index(tmp_path, columns="conversation_id TEXT PRIMARY KEY, status TEXT, workspace_uris TEXT")
    assert agy_index_supported(tmp_path) is False


def test_index_shape_of_a_missing_index_is_unsupported_and_creates_nothing(tmp_path):
    assert (agy_index_supported(tmp_path), os.listdir(tmp_path)) == (False, [])


def test_index_shape_of_a_file_that_is_no_database_is_unsupported(tmp_path):
    (tmp_path / INDEX).write_bytes(b"not a database, just some bytes" * 10)
    assert agy_index_supported(tmp_path) is False


def _held_index(home: Path, seconds: float) -> threading.Thread:
    """A writer that holds the index in exclusive locking mode from now for `seconds`, as another `agy` start writing
    it does for a moment."""
    writer = sqlite3.connect(home / INDEX, check_same_thread=False)
    writer.execute("PRAGMA locking_mode=EXCLUSIVE")
    writer.execute("UPDATE conversation_summaries SET status = status")
    writer.commit()
    release = threading.Timer(seconds, writer.close)
    release.start()
    return release


def test_index_shape_held_by_a_writer_for_less_than_the_wait_is_read_and_supported(tmp_path):
    _index(tmp_path)
    release = _held_index(tmp_path, 0.4)
    try:
        assert agy_index_supported(tmp_path) is True
    finally:
        release.join(timeout=10)


def test_index_shape_held_by_a_writer_for_longer_than_the_wait_is_unsupported_after_the_wait(tmp_path):
    _index(tmp_path)
    release = _held_index(tmp_path, 3.0)
    started = time.monotonic()
    try:
        supported = agy_index_supported(tmp_path)
        waited = time.monotonic() - started
    finally:
        release.join(timeout=10)
    assert (supported, 0.8 <= waited <= 2.0) == (False, True), waited


@pytest.mark.parametrize("columns", [None, "conversation_id TEXT PRIMARY KEY, status TEXT, workspace_uris TEXT"],
                         ids=["missing_index", "missing_column"])
def test_index_shape_missing_or_without_a_column_is_answered_at_once(tmp_path, columns):
    if columns is not None:
        _index(tmp_path, columns=columns)
    started = time.monotonic()
    assert (agy_index_supported(tmp_path), time.monotonic() - started < 0.3) == (False, True)


def test_index_row_reads_status_and_not_fully_idle(tmp_path, index_reader):
    _index(tmp_path, [_row(status=RUNNING, not_fully_idle=1)])
    row = index_reader(tmp_path).row(C)
    assert (row.state, row.status, row.not_fully_idle) == ("present", RUNNING, 1)


def test_index_row_idle_and_fully_idle(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE, not_fully_idle=0)])
    row = index_reader(tmp_path).row(C)
    assert (row.idle, row.fully_idle) == (True, True)


def test_index_row_idle_with_work_outstanding_is_not_fully_idle(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE, not_fully_idle=1)])
    row = index_reader(tmp_path).row(C)
    assert (row.idle, row.fully_idle) == (True, False)


def test_index_row_running_is_not_idle(tmp_path, index_reader):
    _index(tmp_path, [_row(status=RUNNING, not_fully_idle=0)])
    assert index_reader(tmp_path).row(C).idle is False


def test_index_row_reads_rows_not_yet_checkpointed(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE)])
    writer = sqlite3.connect(tmp_path / INDEX)
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("UPDATE conversation_summaries SET status = ?, not_fully_idle = 1", (RUNNING,))
    writer.commit()
    try:
        row = index_reader(tmp_path).row(C)
    finally:
        writer.close()
    assert (row.status, row.not_fully_idle) == (RUNNING, 1)


def test_index_row_follows_an_index_replaced_by_a_new_file(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE)])
    reader = index_reader(tmp_path)
    assert reader.row(C).status == IDLE
    _index(tmp_path / "new", [_row(status=RUNNING, not_fully_idle=1)])
    os.replace(tmp_path / "new" / INDEX, tmp_path / INDEX)
    assert reader.row(C).status == RUNNING


def test_index_row_reader_leaves_no_transaction_open(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE)])
    writer = sqlite3.connect(tmp_path / INDEX)
    writer.execute("PRAGMA wal_autocheckpoint=0")
    reader = index_reader(tmp_path)
    reader.row(C)
    writer.execute("UPDATE conversation_summaries SET status = ?", (RUNNING,))
    writer.commit()
    busy, _, _ = writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    writer.close()
    assert busy == 0


def test_index_row_of_a_locked_index_is_unreadable(tmp_path, index_reader):
    _index(tmp_path, [_row(status=IDLE)])
    writer = sqlite3.connect(tmp_path / INDEX)
    writer.execute("PRAGMA locking_mode=EXCLUSIVE")
    writer.execute("UPDATE conversation_summaries SET not_fully_idle = 0")
    writer.commit()
    try:
        row = index_reader(tmp_path).row(C)
    finally:
        writer.close()
    assert (row.state, row.idle) == ("unreadable", False)


def test_index_row_of_a_missing_index_is_missing(tmp_path, index_reader):
    row = index_reader(tmp_path).row(C)
    assert (row.state, row.idle, os.listdir(tmp_path)) == ("missing", False, [])


def test_index_row_of_a_conversation_with_no_row_is_missing(tmp_path, index_reader):
    _index(tmp_path, [_row(conversation_id=D)])
    row = index_reader(tmp_path).row(C)
    assert (row.state, row.idle) == ("missing", False)


@pytest.mark.parametrize("null", ["status", "not_fully_idle"])
def test_index_row_with_a_null_is_unreadable(tmp_path, index_reader, null):
    _index(tmp_path, [{**_row(), null: None}])
    row = index_reader(tmp_path).row(C)
    assert (row.state, row.idle, row.fully_idle) == ("unreadable", False, False)


def test_index_row_without_a_column_is_unreadable(tmp_path, index_reader):
    _index(tmp_path, [{"conversation_id": C, "status": IDLE, "workspace_uris": "[]"}],
           columns="conversation_id TEXT PRIMARY KEY, status TEXT, workspace_uris TEXT")
    row = index_reader(tmp_path).row(C)
    assert (row.state, row.idle) == ("unreadable", False)


def test_index_row_reader_opens_again_after_an_error(tmp_path, index_reader):
    reader = index_reader(tmp_path)
    assert reader.row(C).state == "missing"
    _index(tmp_path, [_row(status=IDLE)])
    assert reader.row(C).state == "present"


# --- the lock the CLI's own process holds ---


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + 10
    while not path.exists():
        assert time.monotonic() < deadline, f"{path} never appeared"
        time.sleep(0.02)


class _Procs:
    """Process trees started in sessions of their own, each ended by its group at teardown."""

    def __init__(self) -> None:
        self.started: list[subprocess.Popen] = []

    def wrapper(self, child_script: str, *args: str, shell: str = "sh") -> subprocess.Popen:
        """A `sh -c` wrapper that stays (as the pane's does) with one child running `child_script` under `shell`."""
        child = shlex.join([shell, "-c", child_script, "holder", *args])
        return self.start(["sh", "-c", f"{child}; true"])

    def start(self, argv: list[str]) -> subprocess.Popen:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, start_new_session=True)
        self.started.append(proc)
        return proc

    def end(self) -> None:
        for proc in self.started:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=10)


@pytest.fixture
def procs():
    tree = _Procs()
    yield tree
    tree.end()


HOLD = 'exec 9>>"$1"; : > "$2"; read x'                      # hold the file open; wait on the wrapper's stdin
HOLD_ASIDE = 'exec 9>>"$1"; : > "$2"; exec sleep 60'                # the same, for a job in the background
HOLD_IN_GRANDCHILD = f'sh -c {shlex.quote(HOLD_ASIDE)} g "$1" "$2" & wait'


def _presence(tmp_path: Path, *ids: str) -> Path:
    presence = tmp_path / "presence"
    presence.mkdir(exist_ok=True)
    for conversation_id in ids:
        (presence / f"{conversation_id}.lock").touch()
    return presence


def test_lock_read_returns_the_id_held_by_the_child_of_the_given_pid(tmp_path, procs):
    presence = _presence(tmp_path, C, D)
    wrapper = procs.wrapper(HOLD, str(presence / f"{C}.lock"), str(tmp_path / "ready"))
    _wait_for(tmp_path / "ready")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset({C})


@pytest.mark.parametrize(("fd_order", "fd_error", "expected"), [
    (["1", "0"], PermissionError, frozenset()),
    (["0", "1"], FileNotFoundError, frozenset({C})),
])
def test_lock_read_discards_an_unreadable_observation_but_ignores_closed_fds(
    tmp_path, monkeypatch, fd_order, fd_error, expected
):
    presence = _presence(tmp_path, C)

    def readlink(path):
        if path.endswith("/fd/0"):
            raise fd_error("injected fd read failure")
        return str(presence / f"{C}.lock")

    with monkeypatch.context() as patch:
        patch.setattr(native_store_agy, "_children", lambda _parent: [4242])
        patch.setattr(native_store_agy.os, "listdir", lambda _path: fd_order)
        patch.setattr(native_store_agy.os, "readlink", readlink)

        assert agy_held_conversations(tmp_path, 1) == expected


def test_lock_read_ignores_a_lock_held_by_a_grandchild(tmp_path, procs):
    presence = _presence(tmp_path, C)
    wrapper = procs.wrapper(HOLD_IN_GRANDCHILD, str(presence / f"{C}.lock"), str(tmp_path / "ready"))
    _wait_for(tmp_path / "ready")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset()


def test_lock_read_ignores_a_lock_held_by_a_process_outside(tmp_path, procs):
    presence = _presence(tmp_path, C, D)
    procs.start(["sh", "-c", HOLD, "outside", str(presence / f"{D}.lock"), str(tmp_path / "outside")])
    wrapper = procs.wrapper(HOLD, str(presence / f"{C}.lock"), str(tmp_path / "ready"))
    _wait_for(tmp_path / "outside")
    _wait_for(tmp_path / "ready")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset({C})


def test_lock_read_ignores_a_lock_file_nobody_holds(tmp_path, procs):
    _presence(tmp_path, C)
    wrapper = procs.wrapper(HOLD, str(tmp_path / "other.file"), str(tmp_path / "ready"))
    _wait_for(tmp_path / "ready")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset()


def test_lock_read_finds_a_child_whose_exe_names_a_deleted_file(tmp_path, procs):
    presence = _presence(tmp_path, C)
    binary = tmp_path / "agy.1.old"
    shutil.copy2(shutil.which("sh"), binary)
    wrapper = procs.wrapper(HOLD, str(presence / f"{C}.lock"), str(tmp_path / "ready"), shell=str(binary))
    _wait_for(tmp_path / "ready")
    binary.unlink()
    child = [pid for pid in os.listdir("/proc") if pid.isdigit() and _ppid(pid) == wrapper.pid]
    assert os.readlink(f"/proc/{child[0]}/exe").endswith("(deleted)")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset({C})


def test_lock_read_of_a_parent_with_two_children_is_empty(tmp_path, procs):
    presence = _presence(tmp_path, C, D)
    first = shlex.join(["sh", "-c", HOLD_ASIDE, "a", str(presence / f"{C}.lock"), str(tmp_path / "a")])
    second = shlex.join(["sh", "-c", HOLD_ASIDE, "b", str(presence / f"{D}.lock"), str(tmp_path / "b")])
    wrapper = procs.start(["sh", "-c", f"{first} & {second}; wait"])
    _wait_for(tmp_path / "a")
    _wait_for(tmp_path / "b")
    assert agy_held_conversations(tmp_path, wrapper.pid) == frozenset()


def _ppid(pid: str) -> int | None:
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    except OSError:
        return None


# --- the conversations new since a listing ---


def _conversation(home: Path, conversation_id: str, directory: Path | str, transcript, *, uri: str | None = None):
    (home / "conversations").mkdir(parents=True, exist_ok=True)
    (home / "conversations" / f"{conversation_id}.db").touch()
    _jsonl(agy_transcript(home, conversation_id), transcript)
    return {"conversation_id": conversation_id, "status": IDLE, "not_fully_idle": 0,
            "workspace_uris": json.dumps([uri or f"file://{quote(str(directory))}"])}


USER = {"step_index": 0, "type": "USER_INPUT", "status": "DONE", "source": "USER_EXPLICIT",
        "content": "<USER_REQUEST>\nthe prompt and more"}
REPLY = {"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "source": "MODEL", "model": "m1"}
SYSTEM = {"step_index": 0, "type": "SYSTEM_MESSAGE", "status": "DONE", "source": "SYSTEM"}


def test_new_taken_names_a_new_conversation_in_the_directory_with_a_user_input(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY])])
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == (C,)


def test_new_taken_leaves_out_a_conversation_in_the_listing(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY])])
    assert agy_new_taken(tmp_path, frozenset({f"{C}.db"}), work, index_reader(tmp_path)) == ()


def test_new_taken_leaves_out_a_conversation_in_another_directory(tmp_path, index_reader):
    (tmp_path / "work").mkdir()
    (tmp_path / "other").mkdir()
    _index(tmp_path, [_conversation(tmp_path, C, tmp_path / "other", [USER, REPLY])])
    assert agy_new_taken(tmp_path, frozenset(), tmp_path / "work", index_reader(tmp_path)) == ()


def test_new_taken_compares_a_directory_given_through_a_symlink_as_its_real_path(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "link").symlink_to(work)
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY])])
    assert agy_new_taken(tmp_path, frozenset(), tmp_path / "link", index_reader(tmp_path)) == (C,)


def test_new_taken_compares_a_uri_naming_a_symlink_as_its_real_path(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "link").symlink_to(work)
    _index(tmp_path, [_conversation(tmp_path, C, tmp_path / "link", [USER, REPLY])])
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == (C,)


def test_new_taken_decodes_an_escaped_character_in_the_uri(tmp_path, index_reader):
    work = tmp_path / "a b%c"
    work.mkdir()
    uri = "file://" + str(tmp_path).replace(" ", "%20") + "/a%20b%25c"
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY], uri=uri)])
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == (C,)


def test_new_taken_leaves_out_a_conversation_whose_transcript_begins_with_a_system_row(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    _index(tmp_path, [_conversation(tmp_path, D, work, [SYSTEM, REPLY])])
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == ()


def test_new_taken_leaves_out_a_conversation_with_no_transcript(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    row = _conversation(tmp_path, C, work, [USER])
    agy_transcript(tmp_path, C).unlink()
    _index(tmp_path, [row])
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == ()


def test_new_taken_leaves_out_a_conversation_with_no_index_row(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    _conversation(tmp_path, C, work, [USER, REPLY])
    _index(tmp_path)
    assert agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path)) == ()


def test_new_taken_with_the_index_held_by_an_exclusive_writer_raises(tmp_path, index_reader):
    """A row the check cannot read is no answer: the call must not run headless beside a task the client may hold."""
    work = tmp_path / "work"
    work.mkdir()
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY])])
    writer = sqlite3.connect(tmp_path / INDEX)
    writer.execute("PRAGMA locking_mode=EXCLUSIVE")
    writer.execute("UPDATE conversation_summaries SET not_fully_idle = 0")
    writer.commit()
    try:
        with pytest.raises(NativeStoreError):
            agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path))
    finally:
        writer.close()


def test_new_taken_with_the_conversations_unlistable_raises(tmp_path, index_reader):
    work = tmp_path / "work"
    work.mkdir()
    _index(tmp_path, [_conversation(tmp_path, C, work, [USER, REPLY])])
    (tmp_path / "conversations").chmod(0)
    try:
        with pytest.raises(NativeStoreError):
            agy_new_taken(tmp_path, frozenset(), work, index_reader(tmp_path))
    finally:
        (tmp_path / "conversations").chmod(0o700)


def test_new_taken_with_no_conversations_directory_names_none(tmp_path, index_reader):
    _index(tmp_path)
    assert agy_new_taken(tmp_path, frozenset(), tmp_path, index_reader(tmp_path)) == ()


# --- the transcript ---


def _tool(status="DONE"):
    return {"step_index": 2, "type": "GENERIC", "status": status, "source": "MODEL"}


CALLING = {**REPLY, "tool_calls": [{"name": "run_command"}]}
NOT_ENDING = {
    "tool row": [USER, CALLING, _tool()],
    "system row": [USER, REPLY, SYSTEM],
    "checkpoint": [USER, REPLY, {"step_index": 2, "type": "CHECKPOINT", "status": "DONE", "source": "SYSTEM"}],
    "error row": [USER, {"step_index": 1, "type": "ERROR_MESSAGE", "status": "ERROR", "source": "SYSTEM"}],
    "canceled row": [USER, CALLING, _tool("CANCELED")],
    "canceled reply": [USER, {**REPLY, "status": "CANCELED"}],
    "running reply": [USER, {**REPLY, "status": "RUNNING"}],
    "reply calling a tool": [USER, CALLING],
    "the input itself": [USER],
    "a reply with no input": [SYSTEM, REPLY],
    "nothing": [],
}


@pytest.mark.parametrize("rows", NOT_ENDING.values(), ids=NOT_ENDING.keys())
def test_transcript_not_ending_on_a_reply(rows):
    assert agy_turn_facts(rows).ends_on_reply is False


def test_transcript_ending_on_a_done_reply_without_a_tool_call_ends_on_a_reply():
    assert agy_turn_facts([USER, CALLING, _tool(), REPLY]).ends_on_reply is True


FINISH = {**REPLY, "tool_calls": [{"name": "finish", "args": {}}]}


def _result(status="DONE"):
    return {"step_index": 3, "type": "GENERIC", "status": status, "source": "MODEL"}


def test_transcript_ending_on_a_finish_call_and_its_done_result_ends_on_a_reply():
    assert agy_turn_facts([USER, CALLING, _tool(), FINISH, _result()]).ends_on_reply is True


FINISH_NOT_ENDING = {
    "finish beside another call": [USER, {**REPLY, "tool_calls": [{"name": "finish", "args": {}},
                                                                    {"name": "run_command", "args": {}}]}, _result()],
    "finish result running": [USER, FINISH, _result("RUNNING")],
    "finish result canceled": [USER, FINISH, _result("CANCELED")],
    "finish with no result yet": [USER, FINISH],
    "another tool with a done result": [USER, {**REPLY, "tool_calls": [{"name": "run_command", "args": {}}]}, _result()],
    "finish call not done": [USER, {**FINISH, "status": "RUNNING"}, _result()],
    "finish result not a model row": [USER, FINISH, {**_result(), "source": "SYSTEM"}],
    "finish result not generic": [USER, FINISH, {**_result(), "type": "SYSTEM_MESSAGE"}],
    "finish with no input before it": [SYSTEM, FINISH, _result()],
}


@pytest.mark.parametrize("rows", FINISH_NOT_ENDING.values(), ids=FINISH_NOT_ENDING.keys())
def test_transcript_finish_not_ending_on_a_reply(rows):
    assert agy_turn_facts(rows).ends_on_reply is False


# A transcript the CLI compacted (ruling of 2026-12-02 on `compacted`): no `USER_INPUT` row is left, it begins with
# a `CHECKPOINT` row, and its last row (or last two) after that checkpoint is a reply that ends the turn.

CHECKPOINT = {"step_index": 0, "type": "CHECKPOINT", "status": "DONE", "source": "SYSTEM"}


@pytest.mark.parametrize("rows", [[CHECKPOINT, REPLY], [CHECKPOINT, CALLING, _tool(), REPLY],
                                  [CHECKPOINT, FINISH, _result()]], ids=["reply", "tools_then_reply", "finish"])
def test_transcript_compacted_to_a_checkpoint_then_a_reply_ends_after_the_checkpoint(rows):
    assert (agy_turn_facts(rows).ends_after_checkpoint, agy_turn_facts(rows).ends_on_reply) == (True, False)


COMPACTED_NOT_ENDING = {
    "checkpoint then a tool row": [CHECKPOINT, CALLING, _tool()],
    "checkpoint then a running reply": [CHECKPOINT, {**REPLY, "status": "RUNNING"}],
    "checkpoint then a reply calling a tool": [CHECKPOINT, CALLING],
    "checkpoint then nothing": [CHECKPOINT],
    "a reply then a checkpoint": [REPLY, CHECKPOINT, REPLY],
    "nothing": [],
}


@pytest.mark.parametrize("rows", COMPACTED_NOT_ENDING.values(), ids=COMPACTED_NOT_ENDING.keys())
def test_transcript_compacted_not_ending_after_the_checkpoint(rows):
    assert agy_turn_facts(rows).ends_after_checkpoint is False


@pytest.mark.parametrize("rows, ends", [([USER, REPLY, CHECKPOINT, REPLY], True), ([USER, REPLY, CHECKPOINT], False),
                                        ([CHECKPOINT, USER, REPLY], True), ([CHECKPOINT, USER, CALLING], False)],
                         ids=["checkpoint_later_then_reply", "checkpoint_last", "checkpoint_first_then_input",
                              "checkpoint_first_then_input_then_a_call"])
def test_transcript_with_a_user_input_uses_the_ordinary_rule_and_not_the_checkpoint_one(rows, ends):
    assert (agy_turn_facts(rows).ends_on_reply, agy_turn_facts(rows).ends_after_checkpoint) == (ends, False)


def test_transcript_holding_a_user_input_is_taken():
    assert agy_turn_facts([USER]).taken is True


def test_transcript_without_a_user_input_is_not_taken():
    assert agy_turn_facts([SYSTEM, REPLY]).taken is False


def test_typed_count_leaves_out_the_first_input_and_rows_not_user_explicit():
    rows = [USER, REPLY, {**USER, "source": "SYSTEM"}, REPLY, {**USER, "source": "MODEL"}, {**USER}, REPLY, {**USER}]
    assert agy_turn_facts(rows).typed == 2


def test_models_are_those_of_the_planner_responses_in_order_of_use():
    rows = [USER, {**REPLY, "model": "a"}, {**USER, "model": "u"}, {**REPLY, "model": "b"}, {**REPLY, "model": "a"}]
    assert agy_turn_facts(rows).models == ("a", "b")


def test_transcript_reader_reads_complete_lines_from_its_position(tmp_path):
    path = agy_transcript(tmp_path, C)
    _jsonl(path, [USER])
    rows, position = read_agy_transcript(path)
    with path.open("a") as handle:
        handle.write(json.dumps(REPLY) + "\n" + '{"type": "GEN')
    rows, position = read_agy_transcript(path, rows, position)
    assert rows == [USER, REPLY]


def test_transcript_rewritten_shorter_is_read_again_from_its_start(tmp_path):
    path = agy_transcript(tmp_path, C)
    _jsonl(path, [USER, REPLY, _tool(), REPLY])
    rows, position = read_agy_transcript(path)
    with path.open("r+") as handle:
        handle.truncate(0)
        handle.write(json.dumps(USER) + "\n")
    assert read_agy_transcript(path, rows, position)[0] == [USER]


def test_transcript_replaced_by_another_file_is_read_again_from_its_start(tmp_path):
    path = agy_transcript(tmp_path, C)
    _jsonl(path, [USER])
    rows, position = read_agy_transcript(path)
    _jsonl(path.with_name("new.jsonl"), [SYSTEM, USER, REPLY])
    os.replace(path.with_name("new.jsonl"), path)
    assert read_agy_transcript(path, rows, position)[0] == [SYSTEM, USER, REPLY]


def test_transcript_missing_has_no_rows(tmp_path):
    assert read_agy_transcript(agy_transcript(tmp_path, C)) == ([], None)


def test_session_source_is_the_full_transcript(tmp_path):
    _jsonl(agy_transcript(tmp_path, C), [USER])
    _jsonl(agy_transcript(tmp_path, C).with_name("transcript_full.jsonl"), [USER])
    assert agy_session_source(tmp_path, C) == agy_transcript(tmp_path, C).with_name("transcript_full.jsonl")


def test_session_source_is_the_transcript_when_only_it_exists(tmp_path):
    _jsonl(agy_transcript(tmp_path, C), [USER])
    assert agy_session_source(tmp_path, C) == agy_transcript(tmp_path, C)


def test_session_source_is_none_when_neither_exists(tmp_path):
    assert agy_session_source(tmp_path, C) is None
