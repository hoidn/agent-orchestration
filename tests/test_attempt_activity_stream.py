"""Every metered provider call and agent turn has a readable live stream, `activity.txt` (design V3): the assistant
text and one notice per tool call, with a one-line summary of the call and no result body; `report` names it for
a call in flight, and the dashboard links it instead of the raw transport stream.

Provider calls run through the public command line with the stand-in kit replaying captured streams: Claude
`claude-2.1.327` (tests/experiments/fixtures/seed_set), `agy` 1.5.16 (tests/fixtures/agy) and Codex 0.145.0
(tests/experiments/fixtures/es_task3), into which two command items in the reader's documented shape are inserted,
since no Codex capture with a tool call is kept.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.observation import ActivityStream
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.session_transport import _TOOL_ITEM_LABELS
from orchestrator.providers.types import InputMode, LiveOutput, ProviderInvocation, ProviderSessionMetadataMode
from tests.agent_session_shims import install_agent_shims
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli
from tests.test_workflow_evaluated_agent_turns import PLAN, fixture as agent_fixture
from tests.test_workflow_evaluated_invalidate import _cli
from tests.test_workflow_evaluated_resume_kills import _run_root

TESTS = Path(__file__).parent
CLAUDE = (TESTS / "experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl").read_bytes()
AGY = (TESTS / "fixtures/agy/tools.jsonl").read_bytes()
_CODEX_LINES = (TESTS / "experiments/fixtures/es_task3/codex-0.145.0-success.jsonl").read_bytes().splitlines(True)
CODEX_COMMAND = "set -e\n" + "printf '%s\\n' " + "word " * 40
CODEX = b"".join([*_CODEX_LINES[:2], *(json.dumps(item).encode() + b"\n" for item in (
    {"type": "item.started", "item": {"id": "c-1", "type": "command_execution", "command": CODEX_COMMAND}},
    {"type": "item.completed", "item": {"id": "c-1", "type": "command_execution", "exit_code": 0,
                                        "aggregated_output": "RESULT BODY"}})), *_CODEX_LINES[2:]])
CAPTURES = {"claude": CLAUDE, "codex": CODEX, "agy": AGY}
# Failures a stream carries and stderr may not: Claude's `result` with `is_error` (a 403 recorded by the long-horizon
# probe), `agy`'s refused `result` (agy 1.5.16), and Codex's `error` and `turn.failed` events, in the shapes the reader
# handles (no Codex failure capture is kept).
_REFUSED_CLAUDE = json.loads((TESTS.parent / "experiments/long_horizon_tasks/fixtures/"
                              "passthrough-stopped-UnknownApiError.json").read_text())
CODEX_FAILURE = "stand-in failure: the usage limit was reached"
FAILURES = {
    "claude": (b"".join(json.dumps(event).encode() + b"\n" for event in (
        _REFUSED_CLAUDE["init"], _REFUSED_CLAUDE["stream_tail"][-1])), _REFUSED_CLAUDE["stream_tail"][-1]["result"]),
    "codex": (b"".join([*_CODEX_LINES[:2], *(json.dumps(event).encode() + b"\n" for event in (
        {"type": "error", "message": CODEX_FAILURE},
        {"type": "turn.failed", "error": {"message": CODEX_FAILURE}}))]), CODEX_FAILURE),
    "agy": ((TESTS / "fixtures/agy/refused.jsonl").read_bytes(),
            json.loads((TESTS / "fixtures/agy/refused.jsonl").read_text())["result"]["error"].splitlines()[0]),
}


@pytest.fixture
def cleanup():
    kits = []
    yield kits.append
    for kit in kits:
        kill_call_processes(kit)


def _events(capture: bytes) -> list[dict]:
    return [json.loads(line) for line in capture.splitlines() if line.strip()]


def _content(content) -> str:
    """A Claude tool result's text: a string, or the text blocks of a list."""
    return content if isinstance(content, str) else "".join(block.get("text", "") for block in content)


def _expected(cli: str) -> dict:
    """What the capture holds, read from its events: the tool calls, the assistant text and the result bodies."""
    events = _events(CAPTURES[cli])
    if cli == "claude":
        blocks = [(event["type"], block) for event in events if event["type"] in ("assistant", "user")
                  for block in event["message"]["content"]]
        return {"calls": sum(block["type"] == "tool_use" for _, block in blocks),
                "texts": [block["text"] for kind, block in blocks if block["type"] == "text"],
                "results": [_content(block["content"]) for _, block in blocks if block["type"] == "tool_result"]}
    if cli == "codex":
        items = [event["item"] for event in events if "item" in event]
        return {"calls": sum(item["type"] == "command_execution" for item in items) // 2,
                "texts": [item["text"] for item in items if item["type"] == "agent_message"],
                "results": [item["aggregated_output"] for item in items if "aggregated_output" in item]}
    steps = [event["step_update"] for event in events if event["event"] == "step_update"]
    return {"calls": sum(step["step_type"] == "tool" and step["state"] == "ACTIVE" for step in steps),
            "texts": ["".join(step.get("text_delta", "") for step in steps if step["step_type"] == "agent_response")],
            "results": [step["tool_info"]["output"] for step in steps if "output" in step.get("tool_info", {})]}


def _facts(activity: str, expected: dict) -> dict:
    """The readable stream's facts: one started notice per call, each on one line with a summary of at most 80
    characters, the assistant text in order, each whole message (an agy reply is one, joined from its deltas)
    starting a line, and no result body."""
    started = [line[2:] for line in activity.splitlines() if line.startswith("→ ")]
    labels = [next((label for label in _TOOL_ITEM_LABELS.values() if line.startswith(label)), line.split(" ", 1)[0])
              for line in started]     # a Codex label holds a space; the other CLIs' tool names do not
    summaries = [line[len(label) + 1:] for line, label in zip(started, labels) if len(line) > len(label)]
    position, in_order = 0, True
    for text in expected["texts"]:
        found = activity.find(text, position)
        in_order, position = in_order and found >= 0, max(found, position)
    return {"notices": len(started), "summarized": len(summaries), "longest": max(map(len, summaries), default=0) <= 80,
            "texts in order": in_order,
            "messages start lines": all("\n" + text in "\n" + activity for text in expected["texts"]),
            "result bodies": [body for body in expected["results"] if body and body[:60] in activity]}


def _wait_for_text(path: Path, text: str, process: subprocess.Popen, timeout: float = 30) -> str:
    deadline = time.monotonic() + timeout
    content = ""
    while time.monotonic() < deadline and process.poll() is None:
        content = path.read_text(encoding="utf-8") if path.exists() else ""
        if text in content:
            break
        time.sleep(0.05)
    return content


def _held_call(tmp_path: Path, cleanup, cli: str, name: str = "item0", clis=None):
    kit = build_kit(tmp_path, clis or (cli,), metered=True)
    cleanup(kit)
    kit.stream(name, CAPTURES[cli])
    kit.plan({name: "replay"})
    process = start_cli(kit, *RUN)
    kit.wait_started(name, process=process)
    return kit, process


def _finish(kit, process, *names: str) -> str:
    for name in names:
        kit.release(name)
    return process.communicate(timeout=120)[0]


@pytest.mark.parametrize("cli", sorted(CAPTURES))
def test_a_running_metered_call_s_activity_holds_text_and_one_summarized_notice_per_tool_call(
        tmp_path: Path, cleanup, cli: str) -> None:
    kit, process = _held_call(tmp_path, cleanup, cli)
    expected = _expected(cli)
    activity = _wait_for_text(kit.attempt_dir("item0") / "activity.txt", expected["texts"][-1][-20:], process)
    _finish(kit, process, "item0")

    assert _facts(activity, expected) == {"notices": expected["calls"], "summarized": expected["calls"],
                                          "longest": True, "texts in order": True, "messages start lines": True,
                                          "result bodies": []}


def test_two_parallel_items_write_separate_activity_files(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("claude", "codex"), metered=True)
    cleanup(kit)
    kit.stream("item0", CLAUDE)
    kit.stream("item1", CODEX)
    kit.plan({"item0": "replay", "item1": "replay"})
    _finish(kit, start_cli(kit, *RUN), "item0", "item1")
    first, second = ((kit.attempt_dir(name) / "activity.txt").read_text(encoding="utf-8") for name in ("item0", "item1"))

    assert ("→ Bash" in first, "command execution" in first,
            "command execution" in second, "→ Bash" in second) == (True, False, True, False)


def test_a_map_item_s_decoded_text_and_notices_are_labelled_on_the_console(tmp_path: Path, cleanup) -> None:
    kit, process = _held_call(tmp_path, cleanup, "codex", clis=("codex",))
    stdout = _finish(kit, process, "item0")
    shown = [line for line in stdout.splitlines() if "command execution" in line]

    assert shown and all(line.startswith("r[0] | → ") for line in shown)


@pytest.mark.parametrize("cli", sorted(FAILURES))
def test_a_failure_the_stream_reports_reaches_the_console_and_the_activity_file(
        tmp_path: Path, cleanup, cli: str) -> None:
    """A call of the bare built-in name (metered, design M1) whose stream reports a failure: one notice naming it."""
    stream, message = FAILURES[cli]
    kit = build_kit(tmp_path, (cli,))
    cleanup(kit)
    kit.stream("item0", stream)
    kit.plan({"item0": "replay"})
    kit.release("item0")
    console = start_cli(kit, *RUN, "--no-chat").communicate(timeout=120)[0]
    activity = (kit.attempt_dir("item0") / "activity.txt").read_text(encoding="utf-8")
    shown = message[:60]

    assert (shown in activity, shown in console) == (True, True), (activity, console)


_CODEX_FAILURE_EVENTS = {"error": {"type": "error", "message": CODEX_FAILURE},
                         "turn.failed": {"type": "turn.failed", "error": {"message": CODEX_FAILURE}}}


@pytest.mark.parametrize("events", [("error", "turn.failed"), ("error",), ("turn.failed",)],
                         ids=["both", "error-only", "turn-failed-only"])
def test_a_codex_failure_is_shown_once_whichever_events_carry_it(tmp_path: Path, cleanup, events) -> None:
    kit = build_kit(tmp_path, ("codex",))
    cleanup(kit)
    kit.stream("item0", b"".join([*_CODEX_LINES[:2], *(
        json.dumps(_CODEX_FAILURE_EVENTS[name]).encode() + b"\n" for name in events)]))
    kit.plan({"item0": "replay"})
    kit.release("item0")
    console = start_cli(kit, *RUN).communicate(timeout=120)[0]
    activity = (kit.attempt_dir("item0") / "activity.txt").read_text(encoding="utf-8")

    assert (activity.count(CODEX_FAILURE), console.count(CODEX_FAILURE)) == (1, 1), (activity, console)


def test_a_plain_call_has_no_activity_file(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("claude",), plain=True)
    cleanup(kit)
    kit.plan({"item0": "lines"})
    _finish(kit, start_cli(kit, *RUN), "item0")

    assert sorted(path.name for path in kit.attempt_dir("item0").iterdir()) == [
        "prompt.txt", "result.json", "stderr.txt", "stdout.txt", "usage.json"]


@pytest.mark.parametrize("metered", [True, False], ids=["metered", "plain"])
def test_report_names_the_readable_stream_of_each_call_in_flight(tmp_path: Path, cleanup, metered) -> None:
    kit = build_kit(tmp_path, ("claude",), metered=metered, plain=not metered)
    cleanup(kit)
    kit.stream("item0", CLAUDE)
    kit.plan({"item0": "replay" if metered else "block"})
    process = start_cli(kit, *RUN)
    kit.wait_started("item0", process=process)
    (run,) = kit.ws.glob(".orchestrate/runs/*")
    report = _report(kit, run.name)
    _finish(kit, process, "item0")
    stream = kit.attempt_dir("item0") / ("activity.txt" if metered else "stdout.txt")

    assert f"`{stream}`" in report.split("## In Flight", 1)[1].split("##", 1)[0]


def _report(kit, run_id: str) -> str:
    process = start_cli(kit, "report", "--run-id", run_id)
    stdout, stderr = process.communicate(timeout=60)
    assert process.returncode == 0, stderr
    return stdout


def test_the_run_page_links_the_activity_stream_and_not_the_raw_transport(tmp_path: Path, cleanup) -> None:
    kit, process = _held_call(tmp_path, cleanup, "claude", name="serial")
    attempt = kit.attempt_dir("serial")
    (run,) = kit.ws.glob(".orchestrate/runs/*")
    page = DashboardApp(RunScanner([kit.ws])).handle("GET", f"/runs/w0/{run.name}").body.decode()
    _finish(kit, process, "serial")
    route = quote(attempt.relative_to(run).as_posix())

    assert (f"{route}/activity.txt" in page, f"{route}/stdout.txt" in page,
            "unmasked provider output" in page) == (True, False, True)


def test_agent_turns_write_their_readable_stream(tmp_path: Path, monkeypatch) -> None:
    plan = {name: [dict(step) for step in steps] for name, steps in PLAN.items()}
    plan["claude"][0]["tool_activity"] = True
    plan["codex"][0]["tool_activity"] = True
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude",
                        plan=plan)
    assert _cli(tmp_path, "run", *agent_fixture(tmp_path)).returncode == 0
    activities = [path.read_text(encoding="utf-8") for path in _run_root(tmp_path).glob("effects/*/*/activity.txt")]

    assert (len(activities), sorted(text for text in activities if "→ " in text)) == (sum(map(len, PLAN.values())), [
        "→ Bash PRIVATE SHIM COMMAND\nok",
        "→ command execution PRIVATE SHIM COMMAND\ndone"])


class _BrokenConsole:
    """A console whose every write fails, as a closed pipe does."""

    @property
    def buffer(self):
        return self

    def write(self, _data):
        raise BrokenPipeError("console closed")

    def flush(self):
        pass


def test_a_failed_console_write_keeps_the_text_in_the_readable_stream(tmp_path: Path, monkeypatch) -> None:
    events = [{"type": "system", "subtype": "init", "session_id": "s-1"},
              {"type": "assistant", "session_id": "s-1", "message": {"content": [{"type": "text", "text": "hello"}]}}]
    raw = b"".join(json.dumps(event).encode() + b"\n" for event in events)
    received: list[bytes] = []
    invocation = ProviderInvocation(
        command=[sys.executable, "-c", f"import sys; sys.stdout.buffer.write({raw!r}); sys.stdout.flush()"],
        input_mode=InputMode.STDIN, metadata_mode=ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
        live_output=LiveOutput(activity=ActivityStream(received.append, whole_messages=True)))
    monkeypatch.setattr(sys, "stdout", _BrokenConsole())

    ProviderExecutor(tmp_path, ProviderRegistry()).execute(invocation, stream_output=True)

    assert b"".join(received) == b"hello"
