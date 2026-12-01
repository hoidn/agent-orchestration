"""The stand-in kit itself, through the public command line."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path
from tests.stand_in_kit import REPO, RUN, build_kit, call_processes, resume_args, start_cli


def test_a_run_of_the_kit_returns_the_serial_report(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)

    stdout, stderr = start_cli(kit, *RUN).communicate(timeout=120)

    assert json.loads(stdout.splitlines()[-1]) == "reviews/serial.md", stderr


def test_a_failed_item_fails_the_run_and_resume_completes_it(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"item1": "fail"})
    failed = start_cli(kit, *RUN)
    _, stderr = failed.communicate(timeout=120)
    assert failed.returncode == 1, stderr
    kit.plan({})

    resumed = start_cli(kit, *resume_args(stderr))
    stdout, stderr = resumed.communicate(timeout=120)

    assert (resumed.returncode, stdout.splitlines()[-1]) == (0, '"reviews/serial.md"'), stderr


def test_a_blocked_call_is_found_by_its_result_locator(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"item0": "block"})
    process = start_cli(kit, *RUN, "--no-chat")
    kit.wait_started("item0", process=process)
    try:
        assert int((kit.control / "started-item0").read_text()) in call_processes(kit)
    finally:
        kit.release("item0")
        process.communicate(timeout=120)


# `converse`: Claude's stream input, driven by a pipe with no orchestrator (dashboard_chat plan T2.1)

FIXTURE = REPO / "tests/fixtures/providers/claude_stream_input"


class _Conversation:
    """The kit's `claude` (or `agy`) stand-in on a pipe: lines written to its stdin, its stdout lines read as they
    arrive."""

    def __init__(self, kit, mode: str, cli: str = "claude") -> None:
        kit.plan({"serial": mode})
        self.kit, self.lines, self.cli = kit, queue.Queue(), cli
        env = {**os.environ, "PATH": closed_path(kit.bin), "STAND_IN_KIT": str(kit.control),
               "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(kit.root / "result.json")}
        argv = [str(kit.bin / cli), "--input-format", "stream-json", *(["-p", ""] if cli == "agy" else [])]
        self.process = subprocess.Popen(argv, cwd=kit.ws, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        threading.Thread(target=self._read, daemon=True).start()
        self.seen: list[dict | str] = []

    def _read(self) -> None:
        for raw in self.process.stdout:
            self.lines.put(raw.decode())

    def send(self, text: str) -> str | None:
        line = ({"event": "user", "message": {"content": text}} if self.cli == "agy" else
                {"type": "user", "message": {"role": "user", "content": text}, "parent_tool_use_id": None,
                 "uuid": str(uuid.uuid4())})
        self.process.stdin.write((json.dumps(line) + "\n").encode())
        self.process.stdin.flush()
        return line.get("uuid")

    def until(self, kind: str) -> dict | str:
        """Read stdout lines up to the next one of `kind` (`"result"`, or `"text"` for an undecodable line)."""
        while True:
            raw = self.lines.get(timeout=30)
            try:
                event = json.loads(raw)
            except ValueError:
                event = raw
            self.seen.append(event)
            if (event.get("type", event.get("event")) if isinstance(event, dict) else "text") == kind:
                return event

    def received(self, count: int) -> list[dict]:
        log = self.kit.control / "received-serial.jsonl"
        deadline = time.monotonic() + 30
        while not log.exists() or len(log.read_text().splitlines()) < count:
            assert time.monotonic() < deadline, f"the stand-in did not receive {count} lines"
            time.sleep(0.02)
        return [json.loads(line) for line in log.read_text().splitlines()]

    def close(self) -> int:
        self.process.stdin.close()
        return self.process.wait(timeout=30)


@pytest.fixture
def conversation(tmp_path):
    started = []

    def start(mode: str, cli: str = "claude") -> _Conversation:
        started.append(_Conversation(build_kit(tmp_path), mode, cli))
        return started[-1]

    yield start
    for each in started:
        each.kit.release("serial")
        each.process.kill()
        each.process.wait(timeout=30)


def _kinds(events) -> dict[tuple, set[tuple]]:
    kinds: dict[tuple, set[tuple]] = {}
    for event in events:
        kinds.setdefault((event["type"], event.get("subtype")), set()).add(tuple(event))
    return kinds


def test_converse_answers_each_line_as_a_turn_and_exits_at_end_of_input(conversation):
    talk = conversation("converse")
    first = talk.send("one")
    acknowledged = [talk.until("result")["user_message_uuids"]]
    second = talk.send("two")
    acknowledged.append(talk.until("result")["user_message_uuids"])

    assert (acknowledged, talk.close()) == ([[first], [second]], 0)
    assert [line["uuid"] for line in talk.received(2)] == [first, second]
    assert (talk.kit.control / "eof-serial").read_text() == "2"
    assert json.loads((talk.kit.root / "result.json").read_text()) == "reviews/serial.md"


def test_converse_line_kinds_and_keys_equal_the_fixture(conversation):
    talk = conversation("converse")
    talk.send("one")
    talk.until("result")
    talk.close()
    fixture = [json.loads(line) for call in (1, 2)
               for line in (FIXTURE / f"call{call}.stdout.jsonl").read_text().splitlines()]
    replays = [event for event in talk.seen if event.get("isReplay")]

    produced, captured = _kinds(talk.seen), _kinds(fixture)
    assert all(keys <= captured[kind] for kind, keys in produced.items()), (produced, captured)
    assert {tuple(event) for event in talk.seen if event["type"] == "result"} == {
        tuple(event) for event in fixture if event["type"] == "result"}
    assert [event["message"] for event in replays] == [{"role": "user", "content": "one"}]


def test_converse_block_folds_the_lines_written_during_its_first_turn_into_one_result(conversation):
    talk = conversation("converse_block")
    sent = [talk.send("one")]
    talk.received(1)
    sent.append(talk.send("two"))
    talk.received(2)
    talk.kit.release("serial")

    assert talk.until("result")["user_message_uuids"] == sent
    assert (talk.close(), sum(event.get("type") == "result" for event in talk.seen)) == (0, 1)


def test_converse_ignore_later_never_acknowledges_a_later_line(conversation):
    talk = conversation("converse_ignore_later")
    talk.send("one")
    talk.until("result")
    talk.send("two")
    talk.received(2)

    assert talk.close() == 0
    assert (talk.kit.control / "eof-serial").read_text() == "1"


def test_converse_garbled_prints_an_undecodable_line_and_answers_none(conversation):
    talk = conversation("converse_garbled")
    talk.send("one")

    assert talk.until("text").strip() == "not json"
    assert (talk.close(), (talk.kit.control / "eof-serial").read_text()) == (0, "0")


def test_converse_ignore_eof_stays_alive_after_end_of_input_until_released(conversation):
    talk = conversation("converse_ignore_eof")
    talk.send("one")
    talk.until("result")
    talk.process.stdin.close()
    with pytest.raises(subprocess.TimeoutExpired):
        talk.process.wait(timeout=1)
    talk.kit.release("serial")

    assert talk.process.wait(timeout=30) == 0


def test_converse_exit_early_exits_before_any_result(conversation):
    talk = conversation("converse_exit_early")
    talk.send("one")

    assert talk.process.wait(timeout=30) == 3
    assert not any(event.get("type") == "result" for event in talk.seen if isinstance(event, dict))


# `converse` as `agy`: its stream input as gate G2 captured it

AGY_FIXTURE = REPO / "tests/fixtures/providers/agy_stream_input"


def _agy_kinds(events) -> dict[tuple, set[tuple]]:
    kinds: dict[tuple, set[tuple]] = {}
    for event in events:
        payload = event.get(event["event"]) if isinstance(event.get(event["event"]), dict) else {}
        kinds.setdefault((event["event"], payload.get("step_type")), set()).add((tuple(event), tuple(payload)))
    return kinds


def test_agy_converse_runs_a_turn_per_line_whose_result_covers_the_launch(conversation):
    talk = conversation("converse", "agy")
    talk.send("one")
    first = talk.until("result")["result"]
    talk.send("two")
    second = talk.until("result")["result"]

    assert (talk.close(), (first["num_turns"], second["num_turns"])) == (0, (1, 2))
    assert {key: 2 * value for key, value in first["usage"].items()} == second["usage"]
    turns = [event["step_update"]["step_type"] for event in talk.seen if event["event"] == "step_update"]
    assert turns == ["user_input", "agent_response"] * 2
    assert [line["message"]["content"] for line in talk.received(2)] == ["one", "two"]


def test_agy_converse_line_kinds_and_keys_equal_the_fixture(conversation):
    talk = conversation("converse", "agy")
    talk.send("one")
    talk.until("result")
    talk.close()
    fixture = [json.loads(line) for call in (1, 2)
               for line in (AGY_FIXTURE / f"call{call}.stdout.jsonl").read_text().splitlines()]

    produced, captured = _agy_kinds(talk.seen), _agy_kinds(fixture)
    assert all(keys <= captured[kind] for kind, keys in produced.items()), (produced, captured)


def test_agy_converse_block_runs_a_line_written_during_its_first_turn_as_the_next_turn(conversation):
    talk = conversation("converse_block", "agy")
    talk.send("one")
    talk.received(1)
    talk.send("two")
    talk.received(2)
    talk.kit.release("serial")

    assert [talk.until("result")["result"]["num_turns"] for _ in range(2)] == [1, 2]
    assert talk.close() == 0
