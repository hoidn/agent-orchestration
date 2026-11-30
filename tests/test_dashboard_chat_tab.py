"""The run page's Chat tab (design A1 to A5): one state line with at most one reason, the readable stream, and the
commands that apply, read through `DashboardApp.handle` over stand-in runs. Reasons are read by their code and
commands by their argv, never by a sentence's wording."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.workflow.evaluated.attempts import map_item
from orchestrator.workflow.evaluated.views import load_evaluated_view, report_snapshot
from tests.dashboard_html import chat, panel
from tests.stand_in_kit import REPO, RUN, build_kit, kill_call_processes, start_cli
from tests.test_dashboard_server import _failing_run


def _get(workspace: Path, target: str) -> str:
    response = DashboardApp(RunScanner([workspace])).handle("GET", target)
    assert response.status == 200, response.body
    return response.body.decode()


def _tab(workspace: Path, run_root: Path, identity: str, tab: str = "chat") -> str:
    return _get(workspace, f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab={tab}")


def _names(run_root: Path) -> dict[str, str]:
    """The kit's call names (`item<i>`, `serial`) to their row identities."""
    rows = load_evaluated_view(run_root)["steps"]
    return {("serial" if map_item(identity) is None else f"item{map_item(identity)[2]}"): identity for identity in rows}


@pytest.fixture
def live(tmp_path):
    """The kit with its three map items (`claude`, `codex`, `agy` on their plain templates) blocked in flight."""
    kit = build_kit(tmp_path)
    kit.plan({"item0": "block", "item1": "block", "item2": "block"})
    process = start_cli(kit, *RUN)
    try:
        kit.wait_started("item0", "item1", "item2", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        yield kit, run_root
    finally:
        for name in ("item0", "item1", "item2"):
            kit.release(name)
        process.communicate(timeout=120)
        kill_call_processes(kit)


@pytest.mark.parametrize(("name", "reason"), [("item0", "run_without_chat"), ("item1", "cli_reads_prompt_once"),
                                              ("item2", "prompt_in_argv")])
def test_reason_of_a_live_plain_call_follows_its_cli_and_input_mode(live, name, reason):
    kit, run_root = live
    assert chat(_tab(kit.ws, run_root, _names(run_root)[name]))["reasons"] == [reason]


def test_follow_command_of_a_live_row_tails_the_path_report_prints(live):
    kit, run_root = live
    identity = _names(run_root)["item1"]
    snapshot = report_snapshot(load_evaluated_view(run_root, describe=True), run_root)
    stream = next(step["stream"] for step in snapshot["steps"] if step["identity"] == identity)
    assert chat(_tab(kit.ws, run_root, identity))["commands"] == [["tail", "-f", stream]]


def test_follow_the_chat_tab_shows_the_stream_as_activity_does(live):
    kit, run_root = live
    identity = _names(run_root)["item0"]
    page, activity = _tab(kit.ws, run_root, identity), _tab(kit.ws, run_root, identity, "activity")
    stream = activity.split('<div class="content">', 1)[1].split("</div>", 1)[0]
    assert (panel(page)["selected"], stream in page) == ("Chat", True)


def test_reason_of_a_command_row_is_not_a_provider_call_and_it_shows_no_command(tmp_path):
    run_root = _failing_run(tmp_path)
    pages = [chat(_tab(tmp_path, run_root, identity)) for identity in load_evaluated_view(run_root)["steps"]]
    assert pages == [{"reasons": ["not_a_provider_call"], "commands": [], "notes": []}] * 2


def test_reason_tab_unknown_still_falls_back_to_activity(tmp_path):
    run_root = _failing_run(tmp_path)
    identity = next(iter(load_evaluated_view(run_root)["steps"]))
    assert panel(_tab(tmp_path, run_root, identity, "nonsense"))["selected"] == "Activity"


# A4: the continue command of an ended row

CLAUDE_STREAM = (REPO / "tests/fixtures/provider_usage/claude-stream-json.jsonl").read_text()
CLAUDE_ID = "00000000-0000-4000-8000-000000000000"
AGY_STREAM = (REPO / "tests/fixtures/agy/fresh.jsonl").read_text()
AGY_ID = "5078e3ed-4db2-4afe-9be7-47b241073d21"
CODEX_ID = "0199a213-81c0-7800-8aa1-bbab2a035a53"
CODEX_STREAM = "".join(json.dumps(event) + "\n" for event in (        # the lines the `codex` shim prints
    {"type": "thread.started", "thread_id": CODEX_ID}, {"type": "turn.started"},
    {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}}, {"type": "turn.completed"}))
LONG_LINE = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 70_000}]}}) + "\n"
STREAMS = {  # name: (cli, stdout the call replays)
    "item0": ("claude", CLAUDE_STREAM),
    "item1": ("codex", CODEX_STREAM),
    "item2": ("agy", AGY_STREAM),
    "item3": ("claude", CLAUDE_STREAM.replace(CLAUDE_ID, "not-a-uuid")),
    "item4": ("claude", CLAUDE_STREAM.replace(CLAUDE_ID, "--dangerously-skip-permissions")),
    "item5": ("agy", AGY_STREAM.replace(AGY_ID, "-rf")),
    "item6": ("claude", "".join(line + "\n" for line in CLAUDE_STREAM.splitlines() if CLAUDE_ID not in line)),
    "item7": ("claude", LONG_LINE + CLAUDE_STREAM),      # the id lies past the first 64 KiB
}
BYPASS = ("dangerously", "bypass", "permission", "yolo")


@pytest.fixture(scope="module")
def ended(tmp_path_factory):
    """A metered kit run whose items replay captured streams (and `serial` prints plain text), released and ended."""
    kit = build_kit(tmp_path_factory.mktemp("continue"), tuple(cli for cli, _ in STREAMS.values()), metered=True)
    kit.plan({**{name: "replay" for name in STREAMS}, "serial": "lines"})
    for name, (_cli, stream) in STREAMS.items():
        kit.stream(name, stream.encode())
    for name in (*STREAMS, "serial"):
        kit.release(name)
    process = start_cli(kit, *RUN)
    try:
        _out, err = process.communicate(timeout=120)
        assert process.returncode == 0, err
    finally:
        kill_call_processes(kit)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    return kit, run_root


@pytest.mark.parametrize(("name", "command"), [
    ("item0", ["claude", "--resume", CLAUDE_ID, "--fork-session"]),
    ("item1", ["codex", "fork", CODEX_ID]),
    ("item2", ["agy", "--conversation", AGY_ID])])
def test_continue_command_of_an_ended_call_carries_its_session_id(ended, name, command):
    kit, run_root = ended
    facts = chat(_tab(kit.ws, run_root, _names(run_root)[name]))
    assert (facts["reasons"], facts["commands"]) == (
        ["call_ended"], [["cd", str(kit.ws.resolve() / "reviews" / name), "&&", *command]])


def test_continue_command_of_agy_notes_that_it_appends_to_the_conversation(ended):
    kit, run_root = ended
    notes = {name: chat(_tab(kit.ws, run_root, _names(run_root)[name]))["notes"] for name in ("item0", "item1", "item2")}
    assert ([len(notes[name]) for name in ("item0", "item1", "item2")]) == [0, 0, 1]


@pytest.mark.parametrize("name", ["item3", "item4", "item5", "item6", "item7", "serial"])
def test_continue_shows_no_session_id_without_an_id_of_its_cli_s_shape(ended, name):
    kit, run_root = ended
    facts = chat(_tab(kit.ws, run_root, _names(run_root)[name]))
    assert (facts["reasons"], facts["commands"]) == (["no_session_id"], [])


def test_continue_commands_carry_no_permission_bypass_flag(ended):
    kit, run_root = ended
    words = [word for identity in _names(run_root).values()
             for command in chat(_tab(kit.ws, run_root, identity))["commands"] for word in command]
    assert (len(words) > 0, [word for word in words if any(flag in word.lower() for flag in BYPASS)]) == (True, [])
