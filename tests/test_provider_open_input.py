"""The executor's open-input writer (design dashboard_chat I2, I3, I5): an invocation built by hand over the kit's
`converse` stand-in, run through `ProviderExecutor.execute`. The stand-in's `eof-serial` file counts the `result`
lines it printed before its input closed."""
from __future__ import annotations

import json
import os
import threading
import time

import pytest

from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.session_transport_agy import frame_input_line
from orchestrator.providers.session_transport_claude import frame_user_line
from orchestrator.providers.types import InputMode, OpenInput, ProviderInvocation
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import build_kit, kill_call_processes

PROMPT = "Review one item.\n"


@pytest.fixture
def kit(tmp_path):
    kit = build_kit(tmp_path)
    yield kit
    kit.release("serial")
    kill_call_processes(kit)


def _execute(kit, mode: str, *, messages=None, quiet: float = 30.0, grace: float = 10.0, timeout=None,
             cli: str = "claude"):
    kit.plan({"serial": mode})
    agy = cli == "agy"
    invocation = ProviderInvocation(
        command=[str(kit.bin / cli), "--input-format", "stream-json", *(["-p", ""] if agy else [])],
        input_mode=InputMode.STDIN, prompt=PROMPT, timeout_sec=timeout,
        env={"PATH": closed_path(kit.bin), "STAND_IN_KIT": str(kit.control),
             "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(kit.ws / "result.json")},
        metadata_mode="agy_stream_json_stdout" if agy else "claude_stream_json_stdout",
        open_input=OpenInput(frame=frame_input_line if agy else frame_user_line, messages=messages, by_count=agy,
                             quiet_sec=quiet, exit_grace_sec=grace))
    started = time.monotonic()
    execution = ProviderExecutor(kit.ws, ProviderRegistry()).execute(invocation, cwd=kit.ws)
    return execution, time.monotonic() - started


def _received(kit) -> list[str]:
    return [json.loads(line)["message"]["content"]
            for line in (kit.control / "received-serial.jsonl").read_text().splitlines()]


def _group_gone(kit) -> bool:
    try:
        os.killpg(int((kit.control / "started-serial").read_text()), 0)
    except ProcessLookupError:
        return True
    return False


def _later_line(text: str):
    """A message source that sends `text` once, at its first look."""
    looks = []

    def source(send, closing: bool) -> None:
        looks.append(closing)
        if len(looks) == 1:
            send(text)
    source.looks = looks
    return source


def test_the_input_closes_at_the_first_result_and_the_call_exits_0(kit):
    execution, _ = _execute(kit, "converse")

    assert (execution.exit_code, execution.error) == (0, None)
    assert (_received(kit), (kit.control / "eof-serial").read_text()) == ([PROMPT], "1")


def _closing_source(kit):
    """A message source that sends nothing and creates `messages/closed` (beside the result locator) when asked
    with `closing`, as `run --chat`'s does; it records each look."""
    looks = []

    def source(send, closing: bool) -> None:
        looks.append(closing)
        if closing:
            (kit.ws / "messages").mkdir(exist_ok=True)
            (kit.ws / "messages" / "closed").touch()
    source.looks = looks
    return source


def test_closed_exists_when_the_process_reads_end_of_input(kit):
    execution, _ = _execute(kit, "converse", messages=_closing_source(kit))

    assert (execution.exit_code, (kit.control / "closed-at-eof-serial").read_text()) == (0, "yes")


def test_a_line_written_at_the_last_look_is_delivered_and_waits_for_its_turn(kit):
    """Design O3: the look made before the close may still write; the input then stays open for that turn."""
    def source(send, closing: bool) -> None:
        if closing:
            send("a late line")

    execution, _ = _execute(kit, "converse", messages=source)

    assert (execution.exit_code, _received(kit)) == (0, [PROMPT, "a late line"])
    assert (kit.control / "eof-serial").read_text() == "2"


@pytest.mark.parametrize(("mode", "timeout"), [("converse_exit_early", None), ("converse_block", 1)])
def test_the_source_is_asked_with_closing_when_the_call_ends_before_the_close_rule(kit, mode, timeout):
    """Design O2: `closed` before the input closes on every path: an early exit, `:timeout-sec`."""
    source = _closing_source(kit)
    execution, _ = _execute(kit, mode, messages=source, timeout=timeout)

    assert execution.exit_code != 0 and source.looks[-1] is True and source.looks.count(True) == 1


def test_an_unacknowledged_line_closes_the_input_after_the_quiet_period(kit):
    source = _later_line("a later line")
    execution, elapsed = _execute(kit, "converse_ignore_later", messages=source, quiet=1.0)

    assert (execution.exit_code, execution.error) == (0, None)
    assert (_received(kit), (kit.control / "eof-serial").read_text()) == ([PROMPT, "a later line"], "1")
    assert elapsed >= 1.0 and source.looks[-1] is True


def test_a_line_acknowledged_by_a_later_result_closes_the_input_at_that_result(kit):
    execution, elapsed = _execute(kit, "converse", messages=_later_line("a later line"))

    assert (execution.exit_code, _received(kit)) == (0, [PROMPT, "a later line"])
    assert (kit.control / "eof-serial").read_text() == "2" and elapsed < 10


def test_a_result_without_acknowledgments_closes_the_input_at_once_when_nothing_else_was_written(kit):
    """Design I3.1: the first `result` closes the input, whatever else the stream shows."""
    execution, elapsed = _execute(kit, "converse_no_uuids", quiet=30.0, timeout=20)

    assert (execution.exit_code, (kit.control / "eof-serial").read_text()) == (0, "1")
    assert elapsed < 10


def test_an_undecodable_line_closes_the_input_at_once_and_the_call_ends_as_a_one_shot_call(kit):
    execution, elapsed = _execute(kit, "converse_garbled", timeout=20)

    assert (execution.exit_code, execution.error) == (0, None)
    assert ((kit.control / "eof-serial").read_text(), elapsed < 10) == ("0", True)


def test_a_process_that_ignores_end_of_input_is_ended_after_the_grace_and_the_call_fails(kit):
    execution, elapsed = _execute(kit, "converse_ignore_eof", grace=0.5)

    assert execution.exit_code != 0 and execution.error["type"] == "provider_open_input_not_exited"
    assert (elapsed < 10, _group_gone(kit)) == (True, True)


def test_a_process_that_keeps_streaming_after_its_input_closed_is_not_ended_by_the_grace(kit):
    """Design I3.3: the grace counts from the later of the close and the last stream line."""
    # The stand-in emits every 250 ms for two seconds. Leave room for a busy runner.
    execution, _ = _execute(kit, "converse_after_eof", grace=1.0)

    assert (execution.exit_code, execution.error) == (0, None)
    closed = (kit.control / "eof-serial").stat().st_mtime
    assert (kit.ws / "reviews/serial.md").stat().st_mtime - closed >= 1.5


def test_a_process_that_exits_before_any_result_fails_and_leaves_no_writer_thread(kit):
    execution, _ = _execute(kit, "converse_exit_early")

    assert execution.exit_code == 3
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("provider-stdin-")]


def test_the_timeout_ends_the_tree_while_the_input_is_open(kit):
    execution, elapsed = _execute(kit, "converse_block", timeout=1)

    assert (execution.exit_code, execution.error["type"]) == (124, "timeout")
    assert (elapsed < 10, _group_gone(kit)) == (True, True)


# `agy` (design dashboard_chat I3 for a CLI whose lines carry no id): the n-th `result` acknowledges the n-th line

def test_agy_the_input_closes_at_the_first_result_when_only_the_prompt_was_written(kit):
    execution, elapsed = _execute(kit, "converse", cli="agy")

    assert (execution.exit_code, execution.error) == (0, None)
    assert (_received(kit), (kit.control / "eof-serial").read_text(), elapsed < 10) == ([PROMPT], "1", True)


def test_agy_a_line_written_after_the_first_result_closes_the_input_at_the_second(kit):
    execution, elapsed = _execute(kit, "converse", messages=_later_line("a later line"), cli="agy")

    assert (execution.exit_code, _received(kit)) == (0, [PROMPT, "a later line"])
    assert ((kit.control / "eof-serial").read_text(), elapsed < 10) == ("2", True)


def test_agy_a_line_queued_during_the_first_turn_keeps_the_input_open_for_its_own_turn(kit):
    """The first `result` answers the prompt only; the queued line's turn ends with the second, which closes."""
    def source(send, closing: bool) -> None:
        if not source.sent and (kit.control / "received-serial.jsonl").exists():
            source.sent = True
            send("a queued line")
            kit.release("serial")
    source.sent = False

    execution, elapsed = _execute(kit, "converse_block", messages=source, cli="agy")

    assert (execution.exit_code, _received(kit)) == (0, [PROMPT, "a queued line"])
    assert ((kit.control / "eof-serial").read_text(), elapsed < 10) == ("2", True)


def test_agy_an_undecodable_line_closes_the_input_at_once(kit):
    execution, elapsed = _execute(kit, "converse_garbled", timeout=20, cli="agy")

    assert ((kit.control / "eof-serial").read_text(), elapsed < 10) == ("0", True)


def _hold_second_turn(kit, seconds: float):
    """A message source for `converse_block`: once the prompt is read it sends one line and releases the first turn
    only; `seconds` later a thread records whether end of input has arrived, then releases the second turn."""
    seen = []

    def release_later() -> None:
        time.sleep(seconds)
        seen.append((kit.control / "eof-serial").exists())
        kit.release("serial")

    def source(send, closing: bool) -> None:
        if not source.sent and (kit.control / "received-serial.jsonl").exists():
            source.sent = True
            send("a queued line")
            kit.release("serial", second=False)
            threading.Thread(target=release_later, daemon=True).start()
    source.sent, source.seen = False, seen
    return source


def test_agy_end_of_input_arrives_only_after_the_queued_line_s_own_result(kit):
    source = _hold_second_turn(kit, 1.5)
    execution, _ = _execute(kit, "converse_block", messages=source, cli="agy")

    assert (execution.exit_code, source.seen, (kit.control / "eof-serial").read_text()) == (0, [False], "2")


def test_agy_a_message_turn_silent_past_the_quiet_period_and_the_grace_completes(kit):
    """R1: while a written line's turn has not ended, the quiet close does not apply to a count-acknowledged input."""
    source = _hold_second_turn(kit, 2.0)
    execution, _ = _execute(kit, "converse_block", messages=source, quiet=0.3, grace=0.3, cli="agy")

    assert (execution.exit_code, execution.error, (kit.control / "eof-serial").read_text()) == (0, None, "2")


def test_agy_a_turn_the_cli_starts_by_itself_acknowledges_no_line(kit):
    """R3: a `result` without a `user_input` step leaves the queued line unacknowledged until its own turn ends."""
    source = _hold_second_turn(kit, 1.5)
    execution, _ = _execute(kit, "converse_block_self", messages=source, cli="agy")

    assert (execution.exit_code, source.seen, (kit.control / "eof-serial").read_text()) == (0, [False], "3")
