"""Operator messages (design dashboard_chat O1 to O6): the message files of an open-input attempt, their delivery by
the run's own process, `orchestrator message`, and what `resume`, `invalidate` and `report` do with them."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest

from orchestrator.providers.observation import terminal_safe_line
from orchestrator.providers.types import OpenInputRefused
from orchestrator.workflow.evaluated import operator_messages as om
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli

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


# T3.2: delivery in the launch (O3, O4)

TEXT = 'stop after the first file\n"quoted" \x07 end'


@pytest.fixture
def chat_kit(tmp_path):
    """The kit with one map item, `claude`, whose call blocks in its first turn, and a `converse` serial call."""
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "converse_block", "serial": "converse"})
    yield kit
    for name in ("item0", "serial"):
        kit.release(name)
    kill_call_processes(kit)


def _attempt(kit, name: str = "item0") -> Path:
    """The kit call's attempt directory, relative to its run root."""
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    return kit.attempt_dir(name).relative_to(run_root)


def _run_root(kit) -> Path:
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    return run_root


def _deliver(kit, text: str = TEXT, by: str = "ollie") -> int:
    messages = om.open_messages(_run_root(kit), _attempt(kit))
    try:
        return om.send(messages, text, by=by, via="cli")
    finally:
        messages.close()


def _state(kit, number: int, *, wait: float = 10, ended: bool = False):
    """The message's state, once it has an outcome or `wait` seconds have passed."""
    deadline = time.monotonic() + wait
    messages = om.open_messages(_run_root(kit), _attempt(kit))
    try:
        while om.read_outcome(messages, number) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        return om.state(messages, number, ended=ended)
    finally:
        messages.close()


def _received(kit, name: str = "item0") -> list[str]:
    return [json.loads(line)["message"]["content"]
            for line in (kit.control / f"received-{name}.jsonl").read_text().splitlines()]


def _operator_lines(kit, name: str = "item0") -> list[str]:
    return [line for line in (kit.attempt_dir(name) / "activity.txt").read_text().splitlines()
            if line.startswith("Operator (")]


def test_deliver_a_message_created_while_the_call_blocks_reaches_it_as_one_line_and_shows_once(chat_kit):
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    number = _deliver(kit)
    offered = _state(kit, number)
    kit.release("item0")
    stdout, stderr = process.communicate(timeout=120)

    assert (process.returncode, offered) == (0, ("offered", None)), stderr
    assert _received(kit)[1:] == [TEXT]
    assert _operator_lines(kit) == [f"Operator (ollie): {terminal_safe_line(TEXT)}"]
    assert stdout.count("Operator (ollie): ") == 1


def test_deliver_a_broken_pipe_on_an_operator_line_leaves_the_call_s_outcome_unchanged(chat_kit, monkeypatch):
    from orchestrator.cli.main import main
    from orchestrator.providers.executor import _OpenInputWriter

    kit, send = chat_kit, _OpenInputWriter._send

    def broken_for_messages(self, pipe, text):
        if text == TEXT:
            raise BrokenPipeError(32, "Broken pipe")
        return send(self, pipe, text)

    monkeypatch.setattr(_OpenInputWriter, "_send", broken_for_messages)
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    states = []

    def operator():
        kit.wait_started("item0")
        states.append(_state(kit, _deliver(kit)))
        kit.release("item0")

    thread = threading.Thread(target=operator, daemon=True)
    thread.start()
    code = main([*RUN, "--chat", "--quiet"])
    thread.join(timeout=30)

    assert (code, states) == (0, [("offer_failed", "write_failed")])
    assert (_received(kit), _operator_lines(kit)) == ([(kit.attempt_dir("item0") / "prompt.txt").read_text()], [])


def test_deliver_an_outcome_that_cannot_be_written_cancels_the_call_and_never_delivers_twice(chat_kit):
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    directory = kit.attempt_dir("item0")
    (directory / "staged" / "messages").mkdir(parents=True)        # written beside, then moved in at once
    staging = om.open_messages(_run_root(kit), _attempt(kit) / "staged")
    om.send(staging, TEXT, by="ollie", via="cli")
    staging.close()
    os.rename(directory / "staged" / "messages" / "0001.json", directory / "messages" / "0001.json")
    (directory / "messages").chmod(0o500)
    try:
        _stdout, stderr = process.communicate(timeout=30)      # the cancel ends the call within seconds
    finally:
        (directory / "messages").chmod(0o700)

    failed = [json.loads(line) for line in (_run_root(kit) / "memo.jsonl").read_text().splitlines()
              if json.loads(line)["record"] == "failed"]
    assert (process.returncode, len(failed)) == (1, 1), stderr
    assert (_received(kit)[1:], (directory / "messages" / "0001.outcome.json").exists()) == ([TEXT], False)


def test_deliver_a_refused_line_records_its_reason_and_shows_nothing(run_root):
    _send(run_root)
    shown = []

    def refuse(text):
        raise OpenInputRefused("stream_unreadable")

    messages = _messages(run_root)
    om.message_source(messages, lambda by, text: shown.append(text))(refuse, False)
    messages.close()
    assert (_states(run_root), shown) == ([(1, "hello", "offer_failed", "stream_unreadable")], [])


def test_deliver_the_closing_look_creates_closed_first_then_delivers_what_arrived(run_root):
    _send(run_root, "late")
    sent, seen_closed = [], []
    messages = _messages(run_root)

    def send(text):
        seen_closed.append((run_root / ATTEMPT / "messages" / "closed").exists())
        sent.append(text)

    source = om.message_source(messages, lambda by, text: None)
    source(send, True)
    source(send, True)          # a number it handled is never offered again
    messages.close()
    assert (sent, seen_closed, _states(run_root)) == (["late"], [True], [(1, "late", "offered", None)])


def test_deliver_an_unreadable_stream_refuses_the_closing_look_with_stream_unreadable(tmp_path):
    """The executor's side of I5: the look made when the stream is unreadable refuses every line it is given."""
    from tests.test_provider_open_input import _execute

    kit, reasons = build_kit(tmp_path), []

    def source(send, closing: bool) -> None:
        if closing:
            try:
                send("too late")
            except OpenInputRefused as refused:
                reasons.append(refused.reason)

    try:
        execution, _ = _execute(kit, "converse_garbled", messages=source, timeout=20)
    finally:
        kill_call_processes(kit)
    assert (execution.exit_code, reasons) == (0, ["stream_unreadable"])


# T3.3: `orchestrator message` (O1)

def _message(kit, monkeypatch, capsys, *arguments: str) -> tuple[int, str, str]:
    """`orchestrator message RUN_ID ARGUMENTS` through `main()`, from the kit's workspace."""
    from orchestrator.cli.main import main

    monkeypatch.chdir(kit.ws)
    capsys.readouterr()
    code = main(["message", _run_root(kit).name, *arguments])
    out, err = capsys.readouterr()
    return code, out, err


def _identities(kit) -> dict[str, str]:
    from orchestrator.workflow.evaluated.attempts import map_item
    from orchestrator.workflow.evaluated.views import load_evaluated_view

    rows = load_evaluated_view(_run_root(kit))["steps"]
    return {("serial" if map_item(identity) is None else f"item{map_item(identity)[2]}"): identity for identity in rows}


def test_command_a_message_sent_while_the_call_blocks_prints_offered_and_exits_0(chat_kit, monkeypatch, capsys):
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    code, out, err = _message(kit, monkeypatch, capsys, TEXT, "--by", "ollie")
    kit.release("item0")
    _stdout, stderr = process.communicate(timeout=120)

    assert (code, out.split()[-1], err) == (0, "offered", ""), out
    assert (process.returncode, _received(kit)[1:]) == (0, [TEXT]), stderr


def test_command_two_in_flight_calls_without_step_are_refused_and_named(tmp_path, monkeypatch, capsys):
    kit = build_kit(tmp_path, ("claude", "claude"))
    kit.plan({"item0": "converse_block", "item1": "converse_block", "serial": "converse"})
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started("item0", "item1", process=process)
        names = _identities(kit)
        refused = _message(kit, monkeypatch, capsys, "hello")
        stepped = _message(kit, monkeypatch, capsys, "hello", "--step", names["item1"])
    finally:
        for name in ("item0", "item1", "serial"):
            kit.release(name)
        process.communicate(timeout=120)
        kill_call_processes(kit)

    assert (refused[0], "[several_calls_accept_messages]" in refused[2]) == (1, True)
    assert all(names[name] in refused[2] for name in ("item0", "item1"))
    assert (stepped[0], stepped[1].split()[-1], _received(kit, "item1")[1:], _received(kit, "item0")[1:]) == (
        0, "offered", ["hello"], [])


def test_command_a_run_without_chat_has_no_call_that_accepts_messages(tmp_path, monkeypatch, capsys):
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "block"})
    process = start_cli(kit, *RUN, "--no-chat")
    try:
        kit.wait_started("item0", process=process)
        code, _out, err = _message(kit, monkeypatch, capsys, "hello")
        stepped = _message(kit, monkeypatch, capsys, "hello", "--step", _identities(kit)["item0"])
    finally:
        kit.release("item0")
        process.communicate(timeout=120)
        kill_call_processes(kit)

    assert (code, "[no_call_accepts_messages]" in err) == (1, True)
    assert (stepped[0], "[no_open_input]" in stepped[2]) == (1, True)


def test_command_a_killed_run_answers_call_not_running_and_its_left_message_reads_call_ended(chat_kit, monkeypatch,
                                                                                          capsys):
    from orchestrator.workflow.evaluated.views import load_evaluated_view

    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    identity = _identities(kit)["item0"]
    process.kill()
    process.communicate(timeout=30)
    kill_call_processes(kit)
    _deliver(kit, "left behind")
    code, _out, err = _message(kit, monkeypatch, capsys, "hello", "--step", identity)

    view = load_evaluated_view(_run_root(kit))
    (attempt, rows), = om.row_messages(_run_root(kit), view["steps"][identity], view["status"])
    assert (code, "[call_not_running]" in err) == (1, True), err
    assert (attempt, [(row["text"], row["state"], row["reason"]) for row in rows]) == (
        1, [("left behind", "offer_failed", "call_ended")])


# T3.4: the record (O5, O6)

def _cli(kit, *arguments: str, code: int = 0) -> str:
    process = start_cli(kit, *arguments)
    stdout, stderr = process.communicate(timeout=120)
    assert process.returncode == code, stderr
    return stdout


def _report(kit, form: str = "md"):
    out = _cli(kit, "report", "--run-id", _run_root(kit).name, "--format", form)
    return json.loads(out) if form == "json" else out


@pytest.fixture
def steered(chat_kit):
    """Attempt 1 of `item0` offered one message, then its run was killed and a second message left behind;
    `resume --chat` then ran attempt 2, which nobody messaged, and the run completed."""
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    assert _state(kit, _deliver(kit, "first")) == ("offered", None)
    process.kill()
    process.communicate(timeout=30)
    kill_call_processes(kit)
    _deliver(kit, "left behind")
    (kit.control / "received-item0.jsonl").unlink()
    kit.plan({"item0": "converse", "serial": "converse"})
    _cli(kit, "resume", _run_root(kit).name, "--chat")
    return kit


def test_resume_attempt_2_receives_nothing_from_attempt_1_and_commits(steered):
    kit = steered
    attempt = kit.attempt_dir("item0")
    assert (attempt.name, _received(kit)) == ("attempt-2", [(attempt / "prompt.txt").read_text()])
    assert sorted(os.listdir(attempt / "messages")) == ["closed"]
    assert _report(kit, "json")["run"]["status"] == "completed"


def test_report_prints_the_counts_of_each_attempt_with_messages(steered):
    lines = [line for line in _report(steered).splitlines() if "operator messages" in line]
    assert lines == ["- operator messages: `1 offered, 1 offer_failed (attempt 1)`"]


def test_report_json_carries_the_counts_per_step_and_for_the_run(steered):
    snapshot = _report(steered, "json")
    steps = {step["identity"]: step.get("operator_messages") for step in snapshot["steps"]}
    item0 = _identities(steered)["item0"]
    assert steps == {**{identity: None for identity in steps},
                     item0: [{"attempt": 1, "offered": 1, "offer_failed": 1, "recorded": 0}]}
    assert snapshot["run"]["operator_messages"] == {"offered": 1, "offer_failed": 1, "recorded": 0}


def test_resume_after_invalidate_reruns_the_step_without_the_messages(chat_kit):
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    assert _state(kit, _deliver(kit, "first")) == ("offered", None)
    kit.release("item0")
    _stdout, stderr = process.communicate(timeout=120)
    assert process.returncode == 0, stderr
    (kit.control / "received-item0.jsonl").unlink()
    kit.plan({"item0": "converse", "serial": "converse"})

    _cli(kit, "invalidate", _run_root(kit).name, _identities(kit)["item0"])
    _cli(kit, "resume", _run_root(kit).name, "--chat")

    attempt = kit.attempt_dir("item0")
    assert (attempt.name, _received(kit), sorted(os.listdir(attempt / "messages"))) == (
        "attempt-2", [(attempt / "prompt.txt").read_text()], ["closed"])


def test_report_of_a_row_without_message_files_is_unchanged(chat_kit):
    """A `--chat` run nobody messaged reports as it does once its `messages/` directories are removed, which is
    how a run recorded before operator messages reads; neither form names them."""
    import shutil

    kit = chat_kit
    kit.plan({"item0": "converse", "serial": "converse"})
    _cli(kit, *RUN, "--chat")
    with_directories, json_form = _report(kit), _report(kit, "json")
    for directory in _run_root(kit).rglob("messages"):
        shutil.rmtree(directory)
    assert (with_directories, "operator messages" in with_directories) == (_report(kit), False)
    assert ("operator_messages" in json_form["run"], [step for step in json_form["steps"]
                                                     if "operator_messages" in step]) == (False, [])


# Review rulings R1 to R5

@pytest.fixture
def messaged_run(chat_kit):
    """A completed `--chat` run whose `item0` was offered one message."""
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    assert _state(kit, _deliver(kit, "first")) == ("offered", None)
    kit.release("item0")
    _stdout, stderr = process.communicate(timeout=120)
    assert process.returncode == 0, stderr
    return kit


def test_report_of_a_run_whose_messages_directory_is_unreadable_succeeds_without_its_line(messaged_run):
    kit = messaged_run
    directory = kit.attempt_dir("item0") / "messages"
    directory.chmod(0)
    try:
        markdown, snapshot = _report(kit), _report(kit, "json")
    finally:
        directory.chmod(0o700)
    assert ("operator messages" in markdown, "operator_messages" in snapshot["run"]) == (False, False)


def test_command_refuses_no_open_input_when_the_messages_directory_is_unreadable(chat_kit, monkeypatch, capsys):
    kit = chat_kit
    process = start_cli(kit, *RUN, "--chat")
    kit.wait_started("item0", process=process)
    directory = kit.attempt_dir("item0") / "messages"
    directory.chmod(0)
    try:
        code, _out, err = _message(kit, monkeypatch, capsys, "hello", "--step", _identities(kit)["item0"])
    finally:
        directory.chmod(0o700)
        kit.release("item0")
        process.communicate(timeout=120)
    assert (code, "[no_open_input]" in err) == (1, True), err


def test_files_a_name_of_other_unicode_digits_is_not_a_message(run_root):
    _send(run_root, "kept")
    directory = run_root / ATTEMPT / "messages"
    (directory / "٠٠٠١.json").write_bytes((directory / "0001.json").read_bytes())
    assert _states(run_root) == [(1, "kept", "recorded", None)]


def test_deliver_a_sender_skips_a_number_whose_outcome_already_exists(run_root):
    directory = run_root / ATTEMPT / "messages"
    (directory / "0001.outcome.json").write_text(json.dumps({"status": "offered", "reason": None, "at": "x"}))
    number, sent = _send(run_root, "hello"), []
    messages = _messages(run_root)
    om.message_source(messages, lambda by, text: None)(sent.append, False)
    messages.close()
    assert (number, sent, _states(run_root)) == (2, ["hello"], [(2, "hello", "offered", None)])


def test_deliver_decides_from_the_numbers_it_handled_not_from_outcome_files(run_root):
    """O3: an `offer_failed` outcome that cannot be written leaves no outcome file; a second look offers nothing."""
    directory = run_root / ATTEMPT / "messages"
    _send(run_root)
    (directory / "0001.outcome.json").mkdir()       # the outcome cannot be created
    calls = []

    def broken(text):
        calls.append(text)
        raise OSError("write failed")

    messages = _messages(run_root)
    source = om.message_source(messages, lambda by, text: None)
    source(broken, False)
    source(broken, False)
    messages.close()
    assert calls == ["hello"]


def test_deliver_the_executor_s_last_look_on_an_early_exit_refuses_with_input_closed(tmp_path):
    from tests.test_provider_open_input import _execute

    kit, reasons = build_kit(tmp_path), []

    def source(send, closing: bool) -> None:
        if closing:
            try:
                send("too late")
            except OpenInputRefused as refused:
                reasons.append(refused.reason)

    try:
        execution, _ = _execute(kit, "converse_exit_early", messages=source, timeout=20)
    finally:
        kill_call_processes(kit)
    assert (execution.exit_code, reasons) == (3, ["input_closed"])


def test_files_a_sender_refuses_a_messages_directory_it_can_list_but_not_search(run_root):
    directory = run_root / ATTEMPT / "messages"
    messages = _messages(run_root)
    directory.chmod(0o400)
    try:
        with pytest.raises(om.MessageRefused) as refused:
            om.send(messages, "hello", by="tester", via="cli")
    finally:
        directory.chmod(0o700)
        messages.close()
    assert (refused.value.code, sorted(path.name for path in directory.iterdir())) == ("input_closed", [])


# `agy` (rulings A to F): `orchestrator message` reaches an `agy` call, and the task turn of a two-turn call

def _agy_kit(tmp_path, *, two_turn: bool = False):
    kit = build_kit(tmp_path, ("agy",))
    if two_turn:
        call = "(provider-result providers.agy :prompt prompts.item :inputs (task r.dir)"
        (kit.ws / "main.orc").write_text((kit.ws / "main.orc").read_text().replace(call, f"{call} :delivery :two-turn"))
    kit.plan({"item0": "converse_block", "serial": "converse"})
    return kit


@pytest.mark.parametrize("two_turn", [False, True])
def test_command_a_message_to_an_agy_call_runs_as_its_own_turn_after_the_first(tmp_path, monkeypatch, capsys,
                                                                               two_turn):
    """A line written while the first turn runs is queued: the first turn's text, then the message's own turn."""
    kit = _agy_kit(tmp_path, two_turn=two_turn)
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started("item0", process=process)
        code, out, _err = _message(kit, monkeypatch, capsys, TEXT, "--by", "ollie")
        kit.release("item0")
        released = time.monotonic()
        _stdout, stderr = process.communicate(timeout=120)
        ended = time.monotonic() - released
    finally:
        kill_call_processes(kit)
    lines = (kit.attempt_dir("item0") / "activity.txt").read_text().splitlines()
    replies = [index for index, line in enumerate(lines) if line.startswith("item0: reply")]
    (operator,) = [index for index, line in enumerate(lines) if line.startswith("Operator (ollie): ")]

    assert (code, out.split()[-1], process.returncode) == (0, "offered", 0), stderr
    assert (_received(kit)[1:], len(replies) - two_turn, operator < replies[1]) == ([TEXT], 2, True)
    assert "- operator messages: `1 offered, 0 offer_failed (attempt 1)`" in _report(kit).splitlines()
    assert ended < 15        # well under the 30 s quiet period: the message's `result` closed the input (by count)


def test_command_a_message_during_a_two_turn_agy_call_s_contract_turn_is_refused_input_closed(tmp_path, monkeypatch,
                                                                                              capsys):
    """`closed` exists when the contract launch starts, so the sender refuses (O3)."""
    kit = _agy_kit(tmp_path, two_turn=True)
    kit.plan({"item0": "converse", "serial": "converse"})
    _cli(kit, *RUN, "--chat")
    messages = om.open_messages(_run_root(kit), _attempt(kit))
    try:
        with pytest.raises(om.MessageRefused) as refused:
            om.send(messages, "too late", by="ollie", via="cli")
    finally:
        messages.close()
        kill_call_processes(kit)
    assert ((kit.control / "closed-at-start-item0").read_text(), refused.value.code) == ("yes", "input_closed")
