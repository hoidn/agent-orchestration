"""The run page's Chat tab (design A1 to A5): one state line with at most one reason, the readable stream, and the
commands that apply, read through `DashboardApp.handle` over stand-in runs. Reasons are read by their code and
commands by their argv, never by a sentence's wording."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.commands import chat_state
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.workflow.evaluated.attempts import map_item
from orchestrator.workflow.evaluated.views import load_evaluated_view, report_snapshot
from tests.agent_session_shims import install_agent_shims
from orchestrator.workflow.evaluated import operator_messages as om
from tests.dashboard_html import chat, messages, panel
from tests.stand_in_kit import REPO, RUN, build_kit, kill_call_processes, kill_processes_under, start_cli
from tests.test_dashboard_server import _failing_run
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.test_workflow_evaluated_agent_turns import fixture as agent_fixture
from tests.test_workflow_evaluated_dashboard_previews import _agent_turn_run
from tests.test_workflow_evaluated_interactive_turn import homes  # noqa: F401
from tests.workflow_evaluated_phased_helpers import (public_case, public_cli, public_events, public_phased_cleanup,  # noqa: F401
                                                     public_run_root)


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
    """The kit with its three map items (`claude`, `codex`, `agy` on their plain templates) blocked in flight, launched
    under `--no-chat`."""
    kit = build_kit(tmp_path)
    kit.plan({"item0": "block", "item1": "block", "item2": "block"})
    process = start_cli(kit, *RUN, "--no-chat")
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
                                              ("item2", "run_without_chat")])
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


def _stdout(run_root: Path, identity: str) -> Path:
    return (run_root / load_evaluated_view(run_root)["steps"][identity]["result_path"]).with_name("stdout.txt")


@pytest.mark.parametrize(("name", "stdout"), [         # each file is restored after its one read
    ("item6", b"[" * 60_000 + b"\n"), ("item6", b'{"a":' * 12_000 + b"\n"), ("item6", b"\xff\xfe\n"),
    ("item1", b'{"type": "thread.started", "thread_id": ' + b"1" * 5_000 + b"}\n")],
    ids=["deep-array", "deep-object", "not-utf8", "codex-long-integer"])
def test_continue_shows_no_session_id_for_a_stdout_its_codec_cannot_read(ended, name, stdout):
    kit, run_root = ended
    identity = _names(run_root)[name]
    path = _stdout(run_root, identity)
    original = path.read_bytes()
    path.write_bytes(stdout)
    try:
        facts = chat(_tab(kit.ws, run_root, identity))
    finally:
        path.write_bytes(original)
    assert (facts["reasons"], facts["commands"]) == (["no_session_id"], [])


def test_continue_shows_no_session_id_when_stdout_is_a_symlink(ended):
    kit, run_root = ended
    identity = _names(run_root)["item0"]      # its stdout names a good id; the link points at the same bytes
    path = _stdout(run_root, identity)
    copy = path.with_name("stdout-copy.txt")
    path.rename(copy)
    path.symlink_to(copy.name)
    try:
        facts = chat(_tab(kit.ws, run_root, identity))
    finally:
        path.unlink()
        copy.rename(path)
    assert (facts["reasons"], facts["commands"]) == (["no_session_id"], [])


def test_continue_commands_carry_no_permission_bypass_flag(ended):
    kit, run_root = ended
    words = [word for identity in _names(run_root).values()
             for command in chat(_tab(kit.ws, run_root, identity))["commands"] for word in command]
    assert (len(words) > 0, [word for word in words if any(flag in word.lower() for flag in BYPASS)]) == (True, [])


# The rest of the reach table: phased calls, agent turns, OMP and unknown templates

def _rows_of(run_root: Path, effect_class: str) -> list[str]:
    return [identity for identity, row in load_evaluated_view(run_root)["steps"].items()
            if row["effect_class"] == effect_class]


def _wait(predicate, process: subprocess.Popen, what: str, timeout: float = 60):
    deadline = time.monotonic() + timeout
    while not (found := predicate()):
        assert process.poll() is None and time.monotonic() < deadline, f"{what} not reached"
        time.sleep(0.05)
    return found


@pytest.fixture
def phased_live(tmp_path):
    """A public phased run held after its first materialization, before it submits; killed afterwards (the
    autouse `public_phased_cleanup` reaps its reservation)."""
    args, env, root = public_case(tmp_path)
    process = subprocess.Popen([sys.executable, "-m", "orchestrator", *args], cwd=root,
                               env={**env, "ORC_FAKE_HOLD_BEFORE_SUBMIT": "1"}, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        _wait(lambda: any(row["event"] == "candidates" for row in public_events(root)), process, "materialization")
        run_root = public_run_root(root)
        (identity,) = _rows_of(run_root, "provider_phased")
        yield root, run_root, identity
    finally:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)


def _receipt(run_root: Path, identity: str) -> Path:
    return (run_root / load_evaluated_view(run_root)["steps"][identity]["result_path"]).with_name("phased-attempt.json")


def test_phased_live_row_shows_the_read_only_attach_line_of_its_reservation(phased_live):
    root, run_root, identity = phased_live
    namespace = json.loads(_receipt(run_root, identity).read_text())["transport"]["namespace"]
    facts = chat(_tab(root, run_root, identity))
    assert (facts["reasons"], facts["commands"][-1:]) == (["phased"], [
        ["tmux", "-S", f"/tmp/{namespace}/tmux.sock", "attach", "-r", "-t", f"{namespace}:provider-interactive"]])


def _forged(**fields):
    return lambda record: json.dumps({**record, "transport": {**record["transport"], **fields}}).encode()


@pytest.mark.parametrize("forge", [
    _forged(adapter_token="../" + "a" * 29, namespace="orc-peer-../" + "a" * 29),
    _forged(namespace="orc-peer-" + "b" * 32),
    _forged(boot_id="00000000-0000-0000-0000-000000000000"),
    lambda record: b"[" * 100_000,
    lambda record: _forged(namespace_ino=record["transport"]["namespace_ino"] + 1)(record)],
    ids=["token", "namespace", "boot-id", "deep-json", "other-directory"])
def test_phased_reservation_that_is_not_this_attempt_s_shows_no_attach_line(phased_live, forge):
    root, run_root, identity = phased_live
    receipt = _receipt(run_root, identity)
    original = receipt.read_bytes()
    receipt.write_bytes(forge(json.loads(original)))
    try:
        facts = chat(_tab(root, run_root, identity))
    finally:
        receipt.write_bytes(original)
    assert (facts["reasons"], [command for command in facts["commands"] if command[0] == "tmux"]) == (["phased"], [])


def test_phased_row_that_ended_shows_no_session_id(tmp_path):
    case = public_case(tmp_path)
    result = public_cli(case, case[0])
    assert result.returncode == 0, result.stdout + result.stderr
    run_root = public_run_root(tmp_path)
    (identity,) = _rows_of(run_root, "provider_phased")
    facts = chat(_tab(tmp_path, run_root, identity))
    assert (facts["reasons"], facts["commands"]) == (["no_session_id"], [])


def test_agent_turns_that_ended_show_agent_turn_and_allocations_not_a_provider_call(tmp_path, monkeypatch):
    run_root = _agent_turn_run(tmp_path, monkeypatch)
    rows = load_evaluated_view(run_root)["steps"]
    pages = {identity: chat(_tab(tmp_path, run_root, identity)) for identity, row in rows.items()
             if row["effect_class"] in ("agent_turn", "agent")}
    expected = {identity: {"reasons": ["agent_turn" if rows[identity]["effect_class"] == "agent_turn"
                                       else "not_a_provider_call"], "commands": [], "notes": []} for identity in pages}
    assert (len(_rows_of(run_root, "agent_turn")), pages) == (4, expected)


def test_agent_turn_in_flight_shows_agent_turn_and_no_continue_command(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude",
                        plan={"claude": [{"mode": "timeout", "result": {"text": "d1"}}]})
    process = subprocess.Popen([sys.executable, "-m", "orchestrator", "run", *agent_fixture(tmp_path)], cwd=tmp_path,
                               env={**os.environ, "PYTHONPATH": str(REPO)}, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        _wait(lambda: (tmp_path / "bin" / ".claude.calls").exists(), process, "the claude shim")
        (run_root,) = (tmp_path / ".orchestrate" / "runs").glob("*")
        identity = _wait(lambda: next((identity for identity, row in load_evaluated_view(run_root)["steps"].items()
                                       if row["effect_class"] == "agent_turn" and row["status"] == "running"), None),
                         process, "a running agent turn")
        facts = chat(_tab(tmp_path, run_root, identity))
    finally:   # end the call only: the run then fails and tears down its own observation server
        kill_processes_under(tmp_path)
        try:
            process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
    assert (facts["reasons"], [command[:2] for command in facts["commands"]]) == (
        ["agent_turn"], [["tail", "-f"]] * len(facts["commands"]))


@pytest.mark.parametrize("template", ["omp_unrestricted_workspace", "no_such_template"])
def test_omp_or_unknown_template_of_a_live_call_has_no_open_input(live, template):
    kit, run_root = live
    (run,) = RunScanner([kit.ws]).scan().runs
    payload = run.state["steps"][_names(run_root)["item0"]]
    payload = {**payload, "call": {**payload["call"], "provider": template}}
    reason, commands = chat_state(run.workspace.root, run_root, payload, live=True)
    assert (reason, [command.argv[:2] for command in commands]) == ("no_open_input", [["tail", "-f"]])


# A live call that never opens its input, even under `--chat`, shows `no_open_input`, not `run_without_chat`.

CLAUDE_ITEM = "(provider-result providers.claude :prompt prompts.item :inputs (task r.dir)"
AGY_ITEM = "(provider-result providers.agy :prompt prompts.item :inputs (task r.dir)"
SERIAL = "(provider-result providers.claude :prompt prompts.serial :inputs (task reports)"
SOURCE_ID = "11111111-1111-4111-8111-111111111111"


def _live_reason(tmp_path, name: str, *, item: str = CLAUDE_ITEM, operand: str = "", bind=None, mode: str = "block",
                 task: str | None = None, **kit_options) -> list[str]:
    """The Chat tab's reasons for the live call `name` of a `--chat` run of the kit, the call `item` given
    `operand` and the externs rebound by `bind`; `name` waits in `mode` (`converse_block` for a call that opens its
    input). `task` replaces the input every call's prompt carries."""
    kit = build_kit(tmp_path, **kit_options)
    if task is not None:
        inputs = json.loads((kit.ws / "inputs.json").read_text())
        (kit.ws / "inputs.json").write_text(json.dumps({**inputs, "task": task}))
    source = (kit.ws / "main.orc").read_text()
    (kit.ws / "main.orc").write_text(source.replace(item, f"{item} {operand}"))
    providers = json.loads((kit.ws / "providers.json").read_text())
    (kit.ws / "providers.json").write_text(json.dumps({**providers, **(bind or {})}))
    kit.plan({"serial": "converse", name: mode})     # the serial call opens its input when it is a plain one
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started(name, process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        return chat(_tab(kit.ws, run_root, _names(run_root)[name]))["reasons"]
    finally:
        kit.release(name)
        process.communicate(timeout=120)
        kill_call_processes(kit)


@pytest.mark.parametrize("binding", ["metered", "plain"])
def test_reason_of_an_explicit_metered_or_plain_claude_name_is_no_open_input(tmp_path, binding):
    assert _live_reason(tmp_path, "item0", **{binding: True}) == ["no_open_input"]


@pytest.mark.parametrize("binding", ["metered", "plain"])
def test_reason_of_an_explicit_metered_or_plain_agy_name_is_prompt_in_argv(tmp_path, binding):
    assert _live_reason(tmp_path, "item2", **{binding: True}) == ["prompt_in_argv"]


@pytest.mark.parametrize(("name", "item", "task"), [("item0", CLAUDE_ITEM, "x" * 17_000), ("item2", AGY_ITEM, None)])
def test_reason_of_a_two_turn_call_of_a_template_that_opens_its_input_is_none(tmp_path, name, item, task):
    """Ruling F: the task turn of a two-turn call accepts messages. A Claude call runs that task turn interactive
    when it can (interactive provider calls design N1); with a task too long for tmux it falls back to open input."""
    assert _live_reason(tmp_path, name, item=item, operand=":delivery :two-turn", mode="converse_block",
                        task=task) == []


def test_reason_of_a_two_turn_codex_call_under_chat_is_interactive(interactive_live_codex):
    """Its task turn runs in the Codex client (interactive provider calls plan T3.4), so the live row's reason is
    `interactive`, as a Claude call's is."""
    kit, run_root, _record, _process = interactive_live_codex
    assert chat(_tab(kit.ws, run_root, _names(run_root)["item0"]))["reasons"] == ["interactive"]


def test_reason_of_a_live_agy_call_under_chat_is_none_and_it_shows_the_message_line(tmp_path):
    kit = build_kit(tmp_path, ("agy",))
    kit.plan({"item0": "converse_block", "serial": "converse"})
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started("item0", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        identity = _names(run_root)["item0"]
        facts = chat(_tab(kit.ws, run_root, identity))
    finally:
        kit.release("item0")
        process.communicate(timeout=120)
        kill_call_processes(kit)
    assert (facts["reasons"], facts["commands"][-1][3:6]) == ([], ["orchestrator", "message", run_root.name])


def test_reason_of_a_fork_call_is_no_open_input(tmp_path, monkeypatch):
    home = tmp_path / "claude-home"
    source = home / "projects" / "-work-source" / f"{SOURCE_ID}.jsonl"
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps({"type": "user", "sessionId": SOURCE_ID}) + "\n")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    assert _live_reason(tmp_path / "kit", "item0", operand=f':fork-session "{SOURCE_ID}"') == ["no_open_input"]


def test_reason_of_a_continue_session_call_is_no_open_input(tmp_path):
    """An `agy` append (the serial call, bound to `agy`: a parallel worker cannot reach one)."""
    reasons = _live_reason(tmp_path, "serial", item=SERIAL, operand=':continue-session "conversation-1"',
                           clis=("codex",), bind={"providers.claude": "agy"})
    assert reasons == ["no_open_input"]


def _live_direct_provider_prompt(tmp_path, prompt: str, mode: str, *, native=False):
    kit = build_kit(tmp_path)
    kit.plan({"serial": mode})
    if native:
        standin = kit.bin / "agy"
        standin.write_text(f"#!{sys.executable}\n" + r'''import os, time
from pathlib import Path
kit = Path(os.environ["STAND_IN_KIT"])
release = kit / "release-serial"
(kit / "started-serial").write_text(str(os.getpid()))
deadline = time.monotonic() + 60
while not release.exists() and time.monotonic() < deadline:
    time.sleep(0.05)
''', encoding="utf-8")
        standin.chmod(0o700)
    (kit.ws / "main.orc").write_text(
        f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt ordinary (:fills) -> String "/plugin:skill")
  (defworkflow run () -> String (providers.agy {prompt})))''')
    (kit.ws / "inputs.json").write_text("{}")
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started("serial", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        return chat(_tab(kit.ws, run_root, _names(run_root)["serial"]))
    finally:
        kit.release("serial")
        process.communicate(timeout=120)
        kill_call_processes(kit)


def test_reason_of_a_live_native_slash_command_under_chat_is_no_open_input(tmp_path):
    assert _live_direct_provider_prompt(tmp_path, "/plugin:skill", "block", native=True)[
        "reasons"] == ["no_open_input"]


def test_reason_of_a_live_quoted_slash_prompt_under_chat_stays_open(tmp_path):
    facts = _live_direct_provider_prompt(tmp_path, "(ordinary)", "converse_block")
    assert (facts["reasons"], facts["commands"][-1][3:5], facts["commands"][-1][-1]) == (
        [], ["orchestrator", "message"], "<your message>")


# A5: level 1 changes no posture

def _response(workspace: Path, target: str, method: str = "GET"):
    return DashboardApp(RunScanner([workspace])).handle(method, target)


def test_posture_chat_tab_headers_equal_the_activity_tab_s(ended):
    kit, run_root = ended
    identity = _names(run_root)["item2"]
    base = f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab="
    assert _response(kit.ws, base + "chat").headers == _response(kit.ws, base + "activity").headers


def test_posture_no_tab_or_file_page_holds_a_script_a_form_or_a_frame(ended):
    kit, run_root = ended
    pages = [_tab(kit.ws, run_root, identity, tab) for identity in _names(run_root).values()
             for tab in ("activity", "prompt", "result", "errors", "chat")]
    files = [link for link in panel(pages[-1])["links"] if "/files/" in link]
    pages.extend(_get(kit.ws, link) for link in files)
    assert (len(files) > 0, [tag for page in pages for tag in ("<script", "<form", "<iframe") if tag in page.lower()]) == (
        True, [])


def test_posture_a_post_to_the_chat_tab_is_still_refused(ended):
    kit, run_root = ended
    identity = _names(run_root)["item0"]
    target = f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab=chat"
    assert _response(kit.ws, target, "POST").status == 405


def test_posture_reading_every_chat_tab_changes_no_file(ended):
    kit, run_root = ended
    before = _tree_bytes(kit.root)
    for identity in _names(run_root).values():
        _tab(kit.ws, run_root, identity)
    assert _tree_bytes(kit.root) == before


# T3.5: the messages of a row and the `orchestrator message` line (A1, A3)

MARKUP = '<b>bold</b> & <script>x</script> "q"'


def _send_message(run_root: Path, identity: str, text: str) -> int:
    row = load_evaluated_view(run_root)["steps"][identity]
    messages = om.open_messages(run_root, om.attempt_directory(row["result_path"]))
    try:
        return om.send(messages, text, by="ollie", via="cli")
    finally:
        messages.close()


def _await_outcome(run_root: Path, identity: str, number: int, timeout: float = 10) -> None:
    row = load_evaluated_view(run_root)["steps"][identity]
    outcome = run_root / om.attempt_directory(row["result_path"]) / "messages" / f"{number:04d}.outcome.json"
    deadline = time.monotonic() + timeout
    while not outcome.exists():
        assert time.monotonic() < deadline, "the run did not answer"
        time.sleep(0.05)


@pytest.fixture
def chat_live(tmp_path):
    """A `--chat` kit run whose one `claude` item blocks in its first turn."""
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "converse_block", "serial": "converse"})
    process = start_cli(kit, *RUN, "--chat")
    try:
        kit.wait_started("item0", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        yield kit, run_root, process
    finally:
        for name in ("item0", "serial"):
            kit.release(name)
        process.communicate(timeout=120)
        kill_call_processes(kit)


def test_message_a_live_open_input_row_shows_the_message_line_and_no_reason(chat_live):
    kit, run_root, _process = chat_live
    identity = _names(run_root)["item0"]
    facts = chat(_tab(kit.ws, run_root, identity))
    assert (facts["reasons"], facts["commands"][-1]) == ([], [
        "cd", str(kit.ws.resolve()), "&&", "orchestrator", "message", run_root.name, "--step", identity,
        "<your message>"])


def test_message_a_live_claude_row_of_a_default_run_shows_the_message_line_and_no_reason(tmp_path):
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "converse_block", "serial": "converse"})
    process = start_cli(kit, *RUN)
    try:
        kit.wait_started("item0", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        facts = chat(_tab(kit.ws, run_root, _names(run_root)["item0"]))
    finally:
        for name in ("item0", "serial"):
            kit.release(name)
        process.communicate(timeout=120)
        kill_call_processes(kit)
    assert (facts["reasons"], facts["commands"][-1][3:5]) == ([], ["orchestrator", "message"])


def test_message_the_same_row_after_its_input_closed_shows_input_closed_and_no_message_line(chat_live):
    kit, run_root, _process = chat_live
    identity = _names(run_root)["item0"]
    row = load_evaluated_view(run_root)["steps"][identity]
    (run_root / om.attempt_directory(row["result_path"]) / "messages" / "closed").touch()
    facts = chat(_tab(kit.ws, run_root, identity))
    assert (facts["reasons"], [command[3:5] for command in facts["commands"]]) == (["input_closed"], [[]])


def test_message_an_ended_row_lists_its_messages_with_their_states(chat_live):
    kit, run_root, process = chat_live
    identity = _names(run_root)["item0"]
    _await_outcome(run_root, identity, _send_message(run_root, identity, "first"))
    kit.release("item0")
    process.communicate(timeout=120)
    directory = run_root / om.attempt_directory(load_evaluated_view(run_root)["steps"][identity]["result_path"])
    (directory / "messages" / "0002.json").write_bytes((directory / "messages" / "0001.json").read_bytes())
    listed = [(item["attempt"], item["number"], item["state"], item["reason"], item["text"])
              for item in messages(_tab(kit.ws, run_root, identity))]
    assert listed == [(1, 1, "offered", None, "first"), (1, 2, "offer_failed", "call_ended", "first")]


def test_message_text_holding_markup_is_shown_escaped(chat_live):
    kit, run_root, _process = chat_live
    identity = _names(run_root)["item0"]
    _await_outcome(run_root, identity, _send_message(run_root, identity, MARKUP))
    page = _tab(kit.ws, run_root, identity)
    assert ([item["text"] for item in messages(page)], "<b>bold" in page, "<script" in page.lower()) == (
        [MARKUP], False, False)


def test_message_a_closed_that_is_a_dangling_symlink_reads_as_closed(chat_live):
    kit, run_root, _process = chat_live
    identity = _names(run_root)["item0"]
    row = load_evaluated_view(run_root)["steps"][identity]
    (run_root / om.attempt_directory(row["result_path"]) / "messages" / "closed").symlink_to(run_root / "nowhere")
    assert chat(_tab(kit.ws, run_root, identity))["reasons"] == ["input_closed"]


def test_message_a_run_page_whose_messages_directory_is_unreadable_still_renders_every_tab(chat_live):
    kit, run_root, process = chat_live
    identity = _names(run_root)["item0"]
    _await_outcome(run_root, identity, _send_message(run_root, identity, "first"))
    kit.release("item0")
    process.communicate(timeout=120)
    directory = run_root / om.attempt_directory(load_evaluated_view(run_root)["steps"][identity]["result_path"])
    (directory / "messages").chmod(0)
    try:
        pages = [_tab(kit.ws, run_root, identity, tab) for tab in ("activity", "prompt", "result", "errors", "chat")]
    finally:
        (directory / "messages").chmod(0o700)
    assert messages(pages[-1]) == []


# --- interactive: the live row of a two-turn call whose task turn runs in its CLI's terminal (design N10) ---------


def _interactive_live(tmp_path, cli: str, taken, timeout_sec: int | None = None):
    """A `--chat` run whose one map item, a two-turn call of `cli`, has its task turn blocked in the stand-in TUI,
    once `taken(record)` holds; yields the kit, the run root, the interactive record and the run's process."""
    from tests.test_workflow_evaluated_interactive_turn import CALL, _end_servers, _interactive, _wait
    if shutil.which("tmux") is None:
        pytest.skip("tmux is unavailable")
    kit = build_kit(tmp_path, (cli,), timeout_sec=timeout_sec)
    source = (kit.ws / "main.orc").read_text()
    (kit.ws / "main.orc").write_text(source.replace(CALL.format(cli=cli),
                                                    CALL.format(cli=cli) + " :delivery :two-turn"))
    kit.plan({"item0": "block", "serial": "converse"})
    process = start_cli(kit, *RUN, "--chat")
    try:
        _wait(lambda: _interactive(kit) is not None and taken(_interactive(kit)))
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        yield kit, run_root, _interactive(kit), process
    finally:
        kit.release("item0")
        process.communicate(timeout=120)
        _end_servers(kit)
        kill_call_processes(kit)


@pytest.fixture
def interactive_live(tmp_path, homes):
    """A `--chat` run whose one map item, a two-turn Claude call, has its task turn blocked in the stand-in TUI."""
    yield from _interactive_live(tmp_path, "claude",
                                 lambda record: any(homes.glob(f"projects/*/{record['session_id']}.jsonl")))


@pytest.fixture
def interactive_live_codex(tmp_path, homes):
    """The same with a two-turn Codex call, once the Codex stand-in has a rollout in the scratch `CODEX_HOME`."""
    codex = homes.parent / ".codex"
    yield from _interactive_live(tmp_path, "codex", lambda _record: any(codex.glob("sessions/**/rollout-*.jsonl")))


def _agy_home(homes: Path) -> Path:
    """The scratch `agy` home, with the conversation index the shape check before the launch reads."""
    from tests.test_workflow_evaluated_interactive_turn import AGY_SCHEMA, _agy_index
    home = homes.parent / ".gemini" / "antigravity-cli"
    home.mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA)
    return home


@pytest.fixture
def interactive_live_agy(tmp_path, homes):
    """The same with a two-turn `agy` call (it needs a `:timeout-sec`), once the stand-in has stored the task."""
    home = _agy_home(homes)
    yield from _interactive_live(tmp_path, "agy", lambda _record: any(home.glob("brain/*/.system_generated/logs/*")),
                                 timeout_sec=120)


def _state(page: str) -> list[str]:
    return re.findall(r'data-state="([^"]*)"', page)


def test_interactive_live_row_has_its_reason_then_the_watch_and_type_lines(interactive_live):
    kit, run_root, record, _process = interactive_live
    socket, target = f"/tmp/{record['reservation']['namespace']}/tmux.sock", \
        f"{record['reservation']['namespace']}:provider-interactive"
    page = _tab(kit.ws, run_root, _names(run_root)["item0"])

    assert chat(page)["reasons"] == ["interactive"]
    assert chat(page)["commands"][-2:] == [["tmux", "-S", socket, "attach", "-r", "-t", target],
                                           ["tmux", "-S", socket, "attach", "-t", target]]
    assert _state(page) == ["running"]


def test_interactive_row_held_by_a_read_write_client_until_it_detaches(interactive_live):
    from tests.test_workflow_evaluated_interactive_turn import _attach, _tmux, _wait
    kit, run_root, record, _process = interactive_live
    client, primary = _attach(record, read_only=False)
    try:
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _wait(lambda: _state(_tab(kit.ws, run_root, _names(run_root)["item0"])) == ["held"])
        client.terminate()
        client.wait(timeout=10)
        _wait(lambda: _state(_tab(kit.ws, run_root, _names(run_root)["item0"])) == ["running"])
    finally:
        client.kill()
        client.wait(timeout=10)
        os.close(primary)


def test_interactive_state_is_absent_from_the_state_line_of_another_row(live):
    kit, run_root = live
    page = _tab(kit.ws, run_root, _names(run_root)["item0"])

    assert '<p class="state" data-reason="run_without_chat">' in page


def test_interactive_row_after_its_terminal_ended_shows_no_attach_line(interactive_live):
    from orchestrator.dashboard.commands import interactive_state
    kit, run_root, record, process = interactive_live
    subprocess.run(["tmux", "-S", f"/tmp/{record['reservation']['namespace']}/tmux.sock", "kill-server"],
                   capture_output=True, timeout=10)
    process.communicate(timeout=120)            # the client went with its terminal: the call fails
    payload = load_evaluated_view(run_root)["steps"][_names(run_root)["item0"]]
    reason, commands = chat_state(kit.ws, run_root, payload, live=True)

    assert (reason, [command.argv[0] for command in commands if command.argv[0] == "tmux"]) == ("interactive", [])
    assert interactive_state(kit.ws, run_root, payload) == "ended"


def test_interactive_row_with_a_forged_reservation_shows_no_attach_line(interactive_live):
    kit, run_root, record, _process = interactive_live
    (path,) = run_root.glob("effects/**/interactive.json")
    path.write_text(json.dumps({**record, "reservation": {**record["reservation"], "adapter_token": "0" * 32}}))
    page = _tab(kit.ws, run_root, _names(run_root)["item0"])

    assert chat(page)["reasons"] == ["interactive"]
    assert not any(command[0] == "tmux" for command in chat(page)["commands"])


def test_interactive_row_refuses_orchestrator_message_no_open_input(interactive_live):
    kit, run_root, _record, _process = interactive_live
    done = subprocess.run([sys.executable, "-m", "orchestrator", "message", run_root.name, "--step",
                           _names(run_root)["item0"], "hello"], cwd=kit.ws, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONPATH": str(REPO)})

    assert (done.returncode != 0, "no_open_input" in done.stderr) == (True, True), done.stderr


def test_interactive_row_in_flight_in_report_prints_the_type_line(interactive_live):
    kit, run_root, record, _process = interactive_live
    done = subprocess.run([sys.executable, "-m", "orchestrator", "report", "--run-id", run_root.name], cwd=kit.ws,
                          capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONPATH": str(REPO)})
    socket = f"/tmp/{record['reservation']['namespace']}/tmux.sock"
    flight = done.stdout.split("## In Flight", 1)[1].split("\n\n", 1)[0]

    assert f"tmux -S {socket} attach -t {record['reservation']['namespace']}:provider-interactive" in flight



def _state_text(page: str) -> str:
    return re.search(r'<p class="state"[^>]*>(.*?)</p>', page, re.S)[1]


@pytest.mark.parametrize("reservation", ["removed", "kept"])
def test_interactive_row_whose_turn_ended_says_so_without_promising_a_command(interactive_live, reservation):
    """`removed`: a clean hang-up removes the reservation's directory, so the record names none; `kept`: a cleanup
    that could not prove the terminal gone leaves it."""
    kit, run_root, record, _process = interactive_live
    identity = _names(run_root)["item0"]
    running = _state_text(_tab(kit.ws, run_root, identity))
    (path,) = run_root.glob("effects/**/interactive.json")
    if reservation == "removed":
        token = uuid.uuid4().hex
        path.write_text(json.dumps({**record, "reservation": {**record["reservation"], "adapter_token": token,
                                                              "namespace": f"orc-peer-{token}"}}))
    (path.parent / "interactive-turn.json").write_text("{}")       # the reader's sign that the turn has ended
    page = _tab(kit.ws, run_root, identity)
    path.write_text(json.dumps(record))         # the fixture ends the server its record names

    assert (_state(page), _state_text(page) != running) == (["ended"], True)
    assert not any(command[0] == "tmux" for command in chat(page)["commands"])


def test_interactive_row_with_an_untrusted_record_says_so_without_promising_a_command(interactive_live):
    kit, run_root, record, _process = interactive_live
    identity = _names(run_root)["item0"]
    running = _state_text(_tab(kit.ws, run_root, identity))
    (path,) = run_root.glob("effects/**/interactive.json")
    path.write_text(json.dumps({**record, "reservation": {**record["reservation"], "adapter_token": "0" * 32}}))
    page = _tab(kit.ws, run_root, identity)

    assert (chat(page)["reasons"], _state(page), _state_text(page) != running) == (["interactive"], [], True)


# --- interactive, Codex: the rows of a Codex call (plan T3.5; design N9, N10) ---------------------------------------


def test_interactive_codex_row_whose_client_did_not_take_the_task_shows_its_template_reason(tmp_path, homes,
                                                                                            monkeypatch):
    """A Codex client that did not take the task leaves `interactive.json` and a turn record that reads
    `not_taken`, and no `messages/` (its template opens no input): its row is not an interactive one, so it shows
    the template's reason, as the call's headless task launch runs."""
    from orchestrator.cli.main import main
    from orchestrator.workflow.evaluated import interactive_turns
    from tests.agent_session_shims import closed_path
    from tests.test_workflow_evaluated_interactive_turn import CALL, _end_servers
    if shutil.which("tmux") is None:
        pytest.skip("tmux is unavailable")
    kit = build_kit(tmp_path, ("codex",))
    source = (kit.ws / "main.orc").read_text()
    (kit.ws / "main.orc").write_text(source.replace(CALL.format(cli="codex"),
                                                    CALL.format(cli="codex") + " :delivery :two-turn"))
    kit.plan({"item0": "dialog", "serial": "converse"})
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 2.0)
    monkeypatch.setattr(interactive_turns, "TRANSPORT_ROOT", Path(tempfile.mkdtemp(prefix="ir-")))
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    try:
        assert main([*RUN, "--chat", "--quiet"]) == 0
    finally:
        _end_servers(kit)
        kill_call_processes(kit)
        shutil.rmtree(interactive_turns.TRANSPORT_ROOT, ignore_errors=True)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    (run,) = RunScanner([kit.ws]).scan().runs
    payload = run.state["steps"][_names(run_root)["item0"]]
    (turn,) = run_root.glob("effects/**/interactive-turn.json")

    assert json.loads(turn.read_text())["ended"] == "not_taken"
    assert chat_state(kit.ws, run_root, payload, live=True)[0] == "no_open_input"


def test_interactive_codex_live_row_has_its_reason_then_the_watch_and_type_lines(interactive_live_codex):
    kit, run_root, record, _process = interactive_live_codex
    socket, target = f"/tmp/{record['reservation']['namespace']}/tmux.sock", \
        f"{record['reservation']['namespace']}:provider-interactive"
    page = _tab(kit.ws, run_root, _names(run_root)["item0"])

    assert chat(page)["reasons"] == ["interactive"]
    assert chat(page)["commands"][-2:] == [["tmux", "-S", socket, "attach", "-r", "-t", target],
                                           ["tmux", "-S", socket, "attach", "-t", target]]
    assert _state(page) == ["running"]


def test_interactive_codex_ended_row_continues_with_codex_fork_of_the_session_launch_two_printed(tmp_path, homes):
    from tests.test_workflow_evaluated_interactive_turn import CALL, _end_servers
    if shutil.which("tmux") is None:
        pytest.skip("tmux is unavailable")
    kit = build_kit(tmp_path, ("codex",))
    source = (kit.ws / "main.orc").read_text()
    (kit.ws / "main.orc").write_text(source.replace(CALL.format(cli="codex"),
                                                    CALL.format(cli="codex") + " :delivery :two-turn"))
    kit.plan({"item0": "ok", "serial": "converse"})
    try:
        done = start_cli(kit, *RUN, "--chat")
        _out, err = done.communicate(timeout=120)
    finally:
        _end_servers(kit)
        kill_call_processes(kit)
    assert done.returncode == 0, err
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    (run,) = RunScanner([kit.ws]).scan().runs
    payload = run.state["steps"][_names(run_root)["item0"]]
    attempt = run_root / Path(payload["result_path"]).parent
    printed = json.loads((attempt / "stdout.txt").read_text().splitlines()[0])["thread_id"]
    reason, (command,) = chat_state(kit.ws, run_root, payload, live=False)

    assert (reason, command.argv, command.cwd) == ("call_ended", ["codex", "fork", printed],
                                                   kit.ws / "reviews" / "item0")
    assert printed == json.loads((attempt / "interactive-turn.json").read_text())["session_id"]


# --- interactive, agy (plan T5.6): the live and ended rows of a two-turn `agy` call ----------------------------------

def test_interactive_agy_live_row_has_its_reason_then_the_watch_and_type_lines(interactive_live_agy):
    kit, run_root, record, _process = interactive_live_agy
    socket, target = f"/tmp/{record['reservation']['namespace']}/tmux.sock", \
        f"{record['reservation']['namespace']}:provider-interactive"
    page = _tab(kit.ws, run_root, _names(run_root)["item0"])

    assert chat(page)["reasons"] == ["interactive"]
    assert chat(page)["commands"][-2:] == [["tmux", "-S", socket, "attach", "-r", "-t", target],
                                           ["tmux", "-S", socket, "attach", "-t", target]]
    assert _state(page) == ["running"]


def test_interactive_agy_ended_row_continues_the_claimed_conversation(tmp_path, homes):
    from tests.test_workflow_evaluated_interactive_turn import CALL
    if shutil.which("tmux") is None:
        pytest.skip("tmux is unavailable")
    home = _agy_home(homes)
    kit = build_kit(tmp_path, ("agy",), timeout_sec=60)
    source = (kit.ws / "main.orc").read_text()
    (kit.ws / "main.orc").write_text(source.replace(CALL.format(cli="agy"), CALL.format(cli="agy") + " :delivery :two-turn"))
    kit.plan({"item0": "ok", "serial": "converse"})
    process = start_cli(kit, *RUN, "--chat")
    try:
        _out, err = process.communicate(timeout=120)
    finally:
        kill_call_processes(kit)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    (conversation,) = [path.stem for path in (home / "presence").glob("*.lock")]
    facts = chat(_tab(kit.ws, run_root, _names(run_root)["item0"]))

    assert process.returncode == 0, err
    assert (facts["reasons"], facts["commands"]) == (
        ["call_ended"], [["cd", str(kit.ws.resolve() / "reviews" / "item0"), "&&", "agy", "--conversation", conversation]])
