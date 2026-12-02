"""The interactive task turn of a two-turn call under `run --chat` (interactive provider calls plan T1.5).

Runs go through `python -m orchestrator` (in-process `main` where a test shortens a duration of the module) with the
stand-in kit on a closed `PATH`: `claude` without `-p` is the Claude-shaped TUI, run by the real tmux in a private
server per attempt. Claude's homes are scratch directories (`HOME`, `CLAUDE_CONFIG_DIR`), so no test reads or writes
a real home. Assertions read reason codes, argv, records and files, never wording.
"""
from __future__ import annotations

import json
import os
import pty
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow.evaluated import interactive_turns
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import (RUN, build_kit, call_processes, kill_call_processes, resume_args, resume_lines,
                                start_cli)

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is unavailable")

CALL = "(provider-result providers.{cli} :prompt prompts.item :inputs (task r.dir)"
SERIAL = "(provider-result providers.claude :prompt prompts.serial :inputs (task reports)"
LINE = re.compile(r"two-turn task turn: (interactive|open input|headless) \[(\w+)\]")


@pytest.fixture
def homes(tmp_path, monkeypatch):
    """Scratch homes for every process the test starts; the Claude config home the stand-in TUI writes."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    return home / ".claude"


@pytest.fixture
def transport_root(monkeypatch):
    """A private, short transport root for an in-process run (the socket path is limited to 103 bytes)."""
    root = Path(tempfile.mkdtemp(prefix="ir-"))
    monkeypatch.setattr(interactive_turns, "TRANSPORT_ROOT", root)
    yield root
    for socket in root.glob("orc-peer-*/tmux.sock"):
        subprocess.run(["tmux", "-S", str(socket), "kill-server"], capture_output=True, timeout=10)
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def kits(tmp_path, homes):
    made = []

    def make(mode="ok", *, clis=("claude",), timeout=None, task=None, model=None, serial="converse",
             serial_two_turn=False):
        kit = build_kit(tmp_path / f"kit{len(made)}", clis, timeout_sec=timeout)
        source = (kit.ws / "main.orc").read_text()
        for cli in dict.fromkeys(clis):
            source = source.replace(CALL.format(cli=cli), CALL.format(cli=cli) + " :delivery :two-turn")
        if serial_two_turn:
            source = source.replace(SERIAL, SERIAL + " :delivery :two-turn")
        if model is not None:
            source = source.replace(':model "stand-in"', f':model "{model}"')
        (kit.ws / "main.orc").write_text(source)
        if task is not None:
            inputs = json.loads((kit.ws / "inputs.json").read_text())
            (kit.ws / "inputs.json").write_text(json.dumps({**inputs, "task": task}))
        kit.plan({f"item{index}": mode if cli == "claude" else "converse" for index, cli in enumerate(clis)}
                 | {"serial": serial})
        made.append(kit)
        return kit

    yield make
    for kit in made:
        for name in ("item0", "item1", "serial"):
            kit.release(name)
        _end_servers(kit)
        kill_call_processes(kit)


def _run(kit, *arguments: str, timeout: float = 180) -> tuple[int, str, str]:
    process = start_cli(kit, *arguments)
    stdout, stderr = process.communicate(timeout=timeout)
    return process.returncode, stdout, stderr


def _codes(output: str) -> list[tuple[str, str]]:
    return LINE.findall(output)


def _run_dir(kit) -> Path:
    (run,) = kit.ws.glob(".orchestrate/runs/*")
    return run


def _interactive(kit, count: int = 1) -> dict | None:
    """The latest `interactive.json` once `count` exist."""
    found = sorted(kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json"), key=lambda path: path.stat().st_mtime)
    return json.loads(found[-1].read_text()) if len(found) >= count else None


def _socket(record: dict) -> Path:
    return interactive_turns.TRANSPORT_ROOT / record["reservation"]["namespace"] / "tmux.sock"


def _server_alive(record: dict) -> bool:
    return subprocess.run(["tmux", "-S", str(_socket(record)), "list-sessions"], capture_output=True,
                          timeout=10).returncode == 0


def _end_servers(kit) -> None:
    for path in kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json"):
        subprocess.run(["tmux", "-S", str(_socket(json.loads(path.read_text()))), "kill-server"],
                       capture_output=True, timeout=10)


def _tui_alive(session_id: str) -> list[int]:
    found = []
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and session_id.encode() in (entry / "cmdline").read_bytes():
                found.append(int(entry.name))
        except OSError:
            pass
    return found


def _argvs(kit, name: str) -> list[list[str]]:
    path = kit.control / f"argvs-{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _transcript(home: Path, session_id: str) -> list[dict]:
    (path,) = home.glob(f"projects/*/{session_id}.jsonl")
    return [json.loads(line) for line in path.read_text().splitlines()]


def _ends(rows: list[dict]) -> int:
    return sum((row.get("type"), row.get("subtype")) == ("system", "turn_duration") for row in rows)


def _failed(kit) -> list[str]:
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    return [row["code"] for row in rows if row["record"] == "failed"]


def _committed(kit) -> list:
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    return sorted(json.dumps(row["value"]) for row in rows if row["record"] == "committed")


def _nothing_left(kit, record: dict | None) -> None:
    assert call_processes(kit) == []
    if record is not None:
        assert not _server_alive(record) and _tui_alive(record["session_id"]) == []


def _attempt_files(kit, name: str) -> list[str]:
    return sorted(path.name for path in kit.attempt_dir(name).iterdir())


# --- launch: the interactive task turn and its contract launches -----------------------------------------------


def test_launch_interactive_task_turn_pins_the_session_its_contract_launch_resumes(kits, homes):
    kit = kits("ok")
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    record = _interactive(kit)

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("interactive", "interactive")]
    tui, contract = _argvs(kit, "item0")
    assert tui[tui.index("--session-id") + 1] == record["session_id"]
    assert ("-p" not in tui, contract[contract.index("--resume") + 1]) == (True, record["session_id"])
    assert "--input-format" not in contract and not (kit.attempt_dir("item0") / "messages").exists()
    assert _ends(_transcript(homes, record["session_id"])) == 1
    assert record["schema_version"] == "interactive_task_turn.v1" and record["cli"] == "claude"
    _nothing_left(kit, record)


def test_launch_task_turn_argument_is_the_task_slice(kits, homes):
    kit = kits("ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    tui = _argvs(kit, "item0")[0]
    prompt = (kit.attempt_dir("item0") / "prompt.txt").read_text()

    assert tui[-1] and prompt.startswith(tui[-1]) and len(tui[-1]) < len(prompt)
    assert tui[:-1] == ["--model", "stand-in", "--effort", "low", "--permission-mode", "bypassPermissions",
                        "--session-id", _interactive(kit)["session_id"]]


def test_launch_with_chat_commits_what_a_run_without_it_commits(kits):
    plain, chat = kits("converse"), kits("ok")
    assert _run(plain, *RUN)[0] == 0
    assert _run(chat, *RUN, "--chat")[0] == 0

    def record(kit):
        header = json.loads((_run_dir(kit) / "run.json").read_text())
        prompt = (kit.attempt_dir("item0") / "prompt.txt").read_bytes().replace(_run_dir(kit).name.encode(), b"RUN")
        return header["program_digest"], _committed(kit), prompt

    assert record(plain) == record(chat)


def test_launch_without_chat_runs_no_terminal_and_prints_no_line(kits):
    kit = kits("converse")
    code, stdout, stderr = _run(kit, *RUN)

    assert code == 0, stderr
    assert (_codes(stdout + stderr), _interactive(kit)) == ([], None)
    assert all("-p" in argv for argv in _argvs(kit, "item0"))
    assert "interactive.json" not in _attempt_files(kit, "item0")


def test_launch_with_chat_leaves_a_plain_claude_call_on_open_input(kits):
    kit = kits("ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    serial = _argvs(kit, "serial")

    assert len(serial) == 1 and "--input-format" in serial[0]
    assert "interactive.json" not in _attempt_files(kit, "serial")


def test_launch_usage_of_an_interactive_attempt_is_incomplete(kits):
    kit = kits("ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    usage = json.loads((kit.attempt_dir("item0") / "usage.json").read_text())

    assert (usage["complete"], usage["reason"]) == (False, "interactive_task_turn")


@pytest.mark.parametrize("mode, ends", [("bg_after_end", 2), ("bg_during_turn", 1)])
def test_launch_waits_for_background_work_of_the_turn(kits, homes, mode, ends):
    kit = kits(mode)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    record = _interactive(kit)

    assert code == 0, stderr
    assert _ends(_transcript(homes, record["session_id"])) == ends
    _nothing_left(kit, record)


def test_launch_registry_idle_before_the_prompt_does_not_end_the_turn(kits, homes, monkeypatch, transport_root):
    from orchestrator.cli.main import main

    kit = kits("ok")
    for name, value in (("QUIET_SEC", 0.05), ("POLL_SEC", 0.05)):
        monkeypatch.setattr(interactive_turns, name, value)
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))

    assert main([*RUN, "--chat", "--quiet"]) == 0
    rows = _transcript(homes, _interactive(kit)["session_id"])
    assert _ends(rows) == 1 and [row["type"] for row in rows].count("assistant") == 2


# --- headless: the reasons a call runs its task launch, and the precedence under `--chat` ---------------------


@pytest.mark.parametrize("mode", ["exit_unstarted", "dialog"])
def test_headless_when_the_client_does_not_take_the_task(kits, monkeypatch, mode, transport_root):
    from orchestrator.cli.main import main

    kit = kits(mode)
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 2.0)
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))

    assert main([*RUN, "--chat"]) == 0
    record = _interactive(kit)
    task = _argvs(kit, "item0")[1]
    assert "--input-format" in task and "--resume" not in task         # the open-input task launch
    assert (kit.attempt_dir("item0") / "messages" / "closed").exists()
    assert _committed(kit) == ['"reviews/item0.md"', '"reviews/serial.md"']
    _nothing_left(kit, record)


def test_headless_lines_name_interactive_then_not_taken(kits, capsys, monkeypatch, transport_root):
    from orchestrator.cli.main import main

    kit = kits("exit_unstarted")
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))

    assert main([*RUN, "--chat"]) == 0
    out, err = capsys.readouterr()
    assert _codes(out + err) == [("interactive", "interactive"), ("open input", "interactive_task_not_taken")]


def test_headless_with_open_input_when_the_task_is_too_long_for_tmux(kits):
    kit = kits("ok", task="x" * 17_000)
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("open input", "interactive_task_too_long")]
    assert _interactive(kit) is None and (kit.attempt_dir("item0") / "messages").is_dir()


def test_headless_precedence_for_claude_and_agy_items_of_one_map(kits):
    kit = kits("ok", clis=("claude", "agy"))
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert sorted(_codes(stdout + stderr)) == [("interactive", "interactive"),
                                               ("open input", "interactive_unsupported_template")]
    agy = _argvs(kit, "item1")
    assert "--input-format" in agy[0] and (kit.attempt_dir("item1") / "messages").is_dir()


def test_headless_under_a_spend_cap_with_interactive_capped_run(kits):
    kit = kits("ok", model="claude-haiku-5-5")
    _code, stdout, stderr = _run(kit, *RUN, "--chat", "--max-cost-usd", "5")

    assert ("open input", "interactive_capped_run") in _codes(stdout + stderr), stderr
    assert _interactive(kit) is None


# --- cap: an interactive attempt is unmetered for a later cap ----------------------------------------------------


def test_cap_resume_after_an_interactive_attempt_refuses_unmetered_and_report_marks_its_usage(kits):
    kit = kits("ok", model="claude-haiku-5-5", serial="converse_exit_early")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    assert code == 1 and _interactive(kit) is not None, stderr
    kit.plan({"item0": "ok", "serial": "converse"})

    code, _stdout, refused = _run(kit, *resume_args(stderr), "--max-cost-usd", "5")
    _code, report, _err = _run(kit, "report", "--run-id", _run_dir(kit).name)

    assert code != 0 and "spend_cap_unmetered" in refused and "attempt_unmetered" in refused
    assert "≥" in report and "cost_usd unknown" in report


# --- timeout: the rule waits, and the call's timeout bounds it ----------------------------------------------------


@pytest.mark.parametrize("mode", ["bg_never", "no_registry", "unknown_status"])
def test_timeout_when_the_registry_never_reads_idle(kits, homes, mode):
    kit = kits(mode, timeout=8)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    record = _interactive(kit)

    assert code == 1, stderr
    assert _failed(kit) == ["provider_timeout"]
    assert _ends(_transcript(homes, record["session_id"])) == 1, "the turn had ended in the transcript"
    _nothing_left(kit, record)


def test_timeout_over_a_blocked_turn_leaves_no_process(kits):
    kit = kits("block", timeout=2)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    record = _interactive(kit)

    assert code == 1, stderr
    assert _failed(kit) == ["provider_timeout"]
    _nothing_left(kit, record)


def test_timeout_is_not_the_failure_of_a_client_that_exits_early(kits):
    kit = kits("exit_early")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 1, stderr
    assert _failed(kit) == ["interactive_client_exited"]
    _nothing_left(kit, _interactive(kit))


# --- hold: a read-write client attached to the pane holds the turn -----------------------------------------------


def _attach(record: dict, read_only: bool, session: str | None = None):
    primary, secondary = pty.openpty()
    argv = ["tmux", "-S", str(_socket(record)), "attach", *(["-r"] if read_only else []),
            "-t", f"{session or record['reservation']['namespace']}:{interactive_turns.WINDOW}"]
    client = subprocess.Popen(argv, stdin=secondary, stdout=secondary, stderr=secondary,
                              env={**os.environ, "TERM": "xterm"}, start_new_session=True)
    os.close(secondary)
    return client, primary


def _tmux(record: dict, *args: str) -> str:
    return subprocess.run(["tmux", "-S", str(_socket(record)), *args], capture_output=True, text=True,
                          timeout=10).stdout


def _wait(predicate, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.05)


@pytest.mark.parametrize("read_only", [False, True], ids=["read_write", "read_only"])
def test_hold_by_a_read_write_client_until_it_detaches(kits, homes, read_only):
    kit = kits("ok")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        _wait(lambda: _interactive(kit) is not None)
        record = _interactive(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == [str(int(read_only))])
        _wait(lambda: any(_ends([json.loads(line) for line in path.read_text().splitlines() if line.endswith("}")])
                          for path in homes.glob(f"projects/*/{record['session_id']}.jsonl")))
        time.sleep(interactive_turns.QUIET_SEC + 3)
        contracted = len(_argvs(kit, "item0")) > 1

        assert contracted is read_only
        client.terminate()      # the attached terminal closes: the hold is released
        _stdout, stderr = process.communicate(timeout=120)
        assert process.returncode == 0, stderr
        assert len(_argvs(kit, "item0")) == 2
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
            os.close(primary)
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)


# --- signal, kill, resume: processes end with the call (design N11 P1 to P3) ---------------------------------------


def _turn_running(kit, homes, count: int = 1) -> dict:
    """The latest interactive record, of `count`, once its client has taken the task (its transcript exists)."""
    _wait(lambda: _interactive(kit, count) is not None
          and any(homes.glob(f"projects/*/{_interactive(kit, count)['session_id']}.jsonl")))
    return _interactive(kit, count)


def _no_server_left(kit) -> bool:
    return not any(_server_alive(json.loads(path.read_text()))
                   for path in kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json"))


@pytest.mark.parametrize("serial", [False, True], ids=["map", "serial"])
def test_signal_ctrl_c_during_the_task_turn_exits_130_with_one_resume_line(kits, homes, serial):
    kit = kits("converse" if serial else "block", serial="block" if serial else "converse", serial_two_turn=serial)
    process = start_cli(kit, *RUN, "--chat")
    record = _turn_running(kit, homes)
    process.send_signal(signal.SIGINT)
    _stdout, stderr = process.communicate(timeout=60)

    assert process.returncode == 130, stderr
    assert len(resume_lines(stderr)) == 1
    assert (call_processes(kit), _no_server_left(kit), _tui_alive(record["session_id"])) == ([], True, [])


def test_signal_three_in_a_row_leave_no_server_and_no_process(kits, homes):
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    record = _turn_running(kit, homes)
    for _ in range(3):
        process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert process.returncode == 130
    _wait(lambda: call_processes(kit) == [], timeout=10)
    assert (_no_server_left(kit), _tui_alive(record["session_id"])) == (True, [])


def _killed(kits, homes, **options):
    """A `--chat` run SIGKILLed while its interactive call's turn is blocked: the client and its server live on."""
    kit = kits("block", **options) if "serial" not in options else kits("converse", **options)
    process = start_cli(kit, *RUN, "--chat")
    record = _turn_running(kit, homes, 2 if "serial" in options else 1)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=30)
    return kit, record


def _kill_server_line(stderr: str) -> list[str]:
    return [line.split(" && ", 1)[1].split() for line in stderr.splitlines() if line.endswith(" kill-server")]


def test_kill_of_the_run_leaves_the_client_and_its_server_and_resume_refuses_with_their_lines(kits, homes):
    kit, record = _killed(kits, homes)
    survivors = call_processes(kit)
    socket = str(_socket(record))

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert _server_alive(record) and survivors
    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    target = f"{record['reservation']['namespace']}:{interactive_turns.WINDOW}"
    assert any(line.split()[-5:] == ["-S", socket, "attach", "-t", target] for line in stderr.splitlines()), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", socket, "kill-server"]]


def test_kill_then_the_printed_kill_server_lets_resume_rerun_the_call_and_commit(kits, homes):
    kit, record = _killed(kits, homes)
    _code, _stdout, refused = _run(kit, "resume", _run_dir(kit).name)
    (command,) = _kill_server_line(refused)
    subprocess.run(command, check=True, timeout=10)
    _wait(lambda: call_processes(kit) == [], timeout=15)
    kit.plan({"item0": "converse", "serial": "converse"})

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert code == 0, stderr
    assert (kit.attempt_dir("item0").name, _committed(kit)) == ("attempt-2", ['"reviews/item0.md"', '"reviews/serial.md"'])


def test_kill_then_invalidate_refuses_with_the_lines(kits, homes):
    kit, record = _killed(kits, homes, serial="block", serial_two_turn=True)
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    first = next(row["identity"] for row in rows if row["record"] == "committed")

    code, _stdout, stderr = _run(kit, "invalidate", _run_dir(kit).name, first)

    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", str(_socket(record)), "kill-server"]]


def test_kill_with_a_forged_interactive_record_gives_no_tmux_command(kits, homes):
    kit, record = _killed(kits, homes)
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
    forged = {**record, "reservation": {**record["reservation"], "adapter_token": "0" * 32}}
    path.write_text(json.dumps(forged))

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert (code, [line for line in stderr.splitlines() if "tmux" in line]) == (2, [])
    subprocess.run(["tmux", "-S", str(_socket(record)), "kill-server"], capture_output=True, timeout=10)


# --- typed, switch: what a person does in the terminal (design N10) -----------------------------------------------


def _send(record: dict, *keys: str) -> None:
    subprocess.run(["tmux", "-S", str(_socket(record)), "send-keys", "-t",
                    f"{record['reservation']['namespace']}:{interactive_turns.WINDOW}", *keys], check=True, timeout=10)


def test_typed_line_during_the_turn_is_a_further_turn_the_contract_waits_for(kits, homes):
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _turn_running(kit, homes)
        _send(record, "go on with the review", "Enter")
        time.sleep(1)
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    rows = _transcript(homes, record["session_id"])

    assert process.returncode == 0, stderr
    assert (_ends(rows), sum(row.get("turnOrigin") == "human" for row in rows)) == (2, 2)
    assert len(_argvs(kit, "item0")) == 2


def test_switch_by_clear_fails_interactive_session_switched_once_the_terminal_detaches(kits, homes):
    kit = kits("switch")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _turn_running(kit, homes)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _send(record, "/clear", "Enter")
        _wait(lambda: len(list(homes.glob("projects/*/*.jsonl"))) == 2)
        time.sleep(interactive_turns.QUIET_SEC + 1)
        assert process.poll() is None, "the run went on while a read-write terminal was attached"
        client.terminate()
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
            os.close(primary)
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert (process.returncode, _failed(kit)) == (1, ["interactive_session_switched"]), stderr
    assert _usage(kit) == UNKNOWN
    assert len(_argvs(kit, "item0")) == 1           # no contract launch resumes the old session
    _nothing_left(kit, record)


# --- record: `session.jsonl` and `interactive-turn.json` once the client has ended (design N9) --------------------


def _turn_record(kit) -> dict:
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive-turn.json")
    return json.loads(path.read_text())


@pytest.mark.parametrize("mode, timeout, ended", [("ok", None, "idle"), ("block", 3, "timeout"),
                                                  ("exit_early", None, "client_exited"),
                                                  ("exit_unstarted", None, "not_taken")])
def test_record_names_how_the_turn_ended(kits, mode, timeout, ended):
    kit = kits(mode, timeout=timeout)
    _run(kit, *RUN, "--chat")

    assert _turn_record(kit)["ended"] == ended


def test_record_of_a_signal(kits, homes):
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    _turn_running(kit, homes)
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert _turn_record(kit)["ended"] == "signal"


def test_record_copies_the_transcript_at_hang_up_with_mode_0600(kits, homes):
    kit = kits("ok")
    _run(kit, *RUN, "--chat")
    record = _turn_record(kit)
    (copy,) = kit.ws.glob(".orchestrate/runs/*/effects/**/session.jsonl")
    (store,) = homes.glob(f"projects/*/{record['session_id']}.jsonl")

    assert (copy.read_bytes(), oct(copy.stat().st_mode & 0o777)) == (store.read_bytes(), "0o600")
    assert (record["typed"], record["peer"], record["models"]) == (0, 0, ["stand-in"])
    assert record["registry"] == {"session_id": record["session_id"], "status": "idle"}


def test_record_counts_a_peer_message_apart_from_typed_lines(kits):
    kit = kits("peer")
    _run(kit, *RUN, "--chat")

    assert (_turn_record(kit)["peer"], _turn_record(kit)["typed"]) == (1, 0)


def test_record_names_a_model_switched_in_the_terminal_and_counts_the_typed_line(kits, homes):
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _turn_running(kit, homes)
        _send(record, "/model stand-in-other", "Enter")
        _send(record, "go on", "Enter")
        time.sleep(1)
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert process.returncode == 0, stderr
    assert (_turn_record(kit)["models"], _turn_record(kit)["typed"]) == (["stand-in", "stand-in-other"], 1)


# --- cap: a failed or interrupted interactive attempt spent tokens nobody metered (design N12) --------------------

UNKNOWN = {"status": "unknown", "reason": "interactive_task_turn"}


def _usage(kit) -> dict:
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
    return json.loads((path.parent / "usage.json").read_text())


@pytest.mark.parametrize("mode, timeout, code", [("block", 3, "provider_timeout"),
                                                 ("exit_early", None, "interactive_client_exited"),
                                                 ("garbled", None, "interactive_store_unreadable")])
def test_cap_usage_of_a_failed_interactive_attempt_is_unknown(kits, mode, timeout, code):
    kit = kits(mode, timeout=timeout)
    _run(kit, *RUN, "--chat")
    _code, report, _err = _run(kit, "report", "--run-id", _run_dir(kit).name)
    step = report.split("### 1.", 1)[1].split("### 2.", 1)[0]

    assert (_failed(kit), _usage(kit)) == ([code], UNKNOWN)
    assert "- usage: `unknown; attempts 1, 1 unknown`" in step


def test_cap_usage_of_an_interrupted_interactive_attempt_is_unknown_and_a_capped_resume_refuses(kits, homes):
    kit = kits("block", model="claude-haiku-5-5")
    process = start_cli(kit, *RUN, "--chat")
    _turn_running(kit, homes)
    process.send_signal(signal.SIGINT)
    _stdout, stderr = process.communicate(timeout=60)

    code, _stdout, refused = _run(kit, *resume_args(stderr), "--max-cost-usd", "5")

    assert _usage(kit) == UNKNOWN
    assert code != 0 and "spend_cap_unmetered" in refused and "attempt_unmetered" in refused


def test_cap_usage_of_an_attempt_whose_interactive_launch_was_not_prepared_is_not_dispatched(kits, monkeypatch,
                                                                                            capsys, transport_root):
    """Nothing was dispatched, so the attempt's usage is that of any attempt that dispatched nothing, and a capped
    resume is admitted: it starts the call's next attempt (whose stand-in stream has no priced usage, so the run
    stops after it)."""
    from orchestrator.workflow.evaluated.providers import NOT_DISPATCHED_USAGE

    def unprepared(*args, **kwargs):
        raise interactive_turns.InteractiveTurnError("provider_preparation_failed", "not prepared")

    monkeypatch.setattr(interactive_turns, "_invocation", unprepared)
    kit = kits("dialog", model="claude-haiku-5-5")       # a TUI mode: the kit's headless launches converse
    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()
    (attempt,) = _started(kit)
    usage = json.loads((_run_dir(kit) / Path(attempt).parent / "usage.json").read_text())

    _code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name, "--max-cost-usd", "5")

    assert (_failed(kit)[:1], usage) == (["provider_preparation_failed"], NOT_DISPATCHED_USAGE)
    assert len(_started(kit)) == 2, stderr


def _started(kit) -> list[str]:
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    return [row["result_path"] for row in rows if row["record"] == "started" and row.get("result_path")]


def test_kill_refusal_prints_the_lines_of_the_live_attempt_not_of_a_dead_one_beside_it(kits, homes):
    kit = kits("block", clis=("claude", "claude"))
    process = start_cli(kit, *RUN, "--chat")
    _wait(lambda: len([record for path in kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
                       if any(homes.glob(f"projects/*/{(record := json.loads(path.read_text()))['session_id']}.jsonl"))])
          == 2)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=30)
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    first, second = [json.loads((_run_dir(kit) / Path(row["result_path"]).parent / "interactive.json").read_text())
                     for row in rows if row["record"] == "started" and row.get("result_path")][:2]
    subprocess.run(["tmux", "-S", str(_socket(first)), "kill-server"], capture_output=True, timeout=10)
    _wait(lambda: not _server_alive(first))
    time.sleep(1)                                   # the first attempt's client goes with its terminal

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert code == 2, stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", str(_socket(second)), "kill-server"]]



def _tui_exit(kit, name: str = "item0") -> dict:
    return json.loads((kit.control / f"tui-exit-{name}.json").read_text())


def test_hold_released_restarts_the_quiet_window(kits, homes):
    """A person who types and detaches at once: the registry still reads `idle` for a moment, so the idle clock
    must not have run during the hold, or the client is hung up before the typed turn starts."""
    kit = kits("slow_busy")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _turn_running(kit, homes)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _wait(lambda: _ends(_transcript(homes, record["session_id"])) == 1)
        time.sleep(interactive_turns.QUIET_SEC + 1)         # held, the registry idle all along
        os.write(primary, b"one more thing\r")
        time.sleep(0.2)
        client.terminate()
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
            os.close(primary)
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert process.returncode == 0, stderr
    assert _tui_exit(kit)["ends"] == 2              # hung up after the typed turn, not in it



def test_headless_never_after_a_client_that_took_the_task_and_exited(kits):
    """The client exits right after its transcript has the task's prompt row, before or after the adapter's start
    has checked the pane: the task was taken, so the call fails and does not run its task again headless."""
    kit = kits("exit_after_prompt")
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert (code, _failed(kit)) == (1, ["interactive_client_exited"]), stderr
    assert _codes(stdout + stderr) == [("interactive", "interactive")]
    assert len(_argvs(kit, "item0")) == 1



@pytest.fixture
def failing_start(monkeypatch, homes):
    """The adapter's start sees the pane exited (as when the client exits before the start has checked it), once
    the client's transcript exists when `taken` is set: the start-failure branch, deterministically."""
    from orchestrator.providers import interactive_terminal as terminal
    started, original = terminal.InteractiveTerminalTurnQueueAdapter.start, terminal.PaneProcessStatus
    state = {"in_start": False, "taken": False}

    def start(self, *args, **kwargs):
        state["in_start"] = True
        try:
            return started(self, *args, **kwargs)
        finally:
            state["in_start"] = False

    def status(self, *args, **kwargs):
        if state["in_start"]:
            if state["taken"]:
                _wait(lambda: any(homes.glob("projects/*/*.jsonl")))
            return original(state="exited", return_code=1)
        return real(self, *args, **kwargs)

    real = terminal._TmuxInteractiveTerminalBackend.pane_process_status
    monkeypatch.setattr(terminal.InteractiveTerminalTurnQueueAdapter, "start", start)
    monkeypatch.setattr(terminal._TmuxInteractiveTerminalBackend, "pane_process_status", status)
    return state


def _in_process(kit, monkeypatch, *arguments) -> int:
    from orchestrator.cli.main import main
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    return main([*RUN, *arguments])


def test_headless_after_a_failed_start_still_prints_the_interactive_line_first(kits, monkeypatch, capsys,
                                                                                failing_start, transport_root):
    kit = kits("exit_unstarted")
    assert _in_process(kit, monkeypatch, "--chat") == 0
    out, err = capsys.readouterr()

    assert _codes(out + err) == [("interactive", "interactive"), ("open input", "interactive_task_not_taken")]


def test_headless_never_after_a_failed_start_whose_client_took_the_task(kits, monkeypatch, capsys, failing_start,
                                                                        transport_root):
    failing_start["taken"] = True
    kit = kits("exit_after_prompt")
    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()

    assert (_failed(kit), len(_argvs(kit, "item0"))) == (["interactive_client_exited"], 1)



def test_headless_never_after_a_watch_that_read_not_taken_just_before_the_transcript(kits, homes, monkeypatch,
                                                                                    capsys, transport_root):
    """The watch can read `not_taken` (no transcript yet, then the client gone) just before the client's transcript
    appears: after the hang-up the runtime looks again, so a task the client took is not run again headless."""
    def run(self):
        _wait(lambda: any(homes.glob(f"projects/*/{self.session_id}.jsonl")))
        return "not_taken"

    monkeypatch.setattr(interactive_turns._Watch, "run", run)
    kit = kits("ok")
    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()

    assert (_failed(kit), len(_argvs(kit, "item0"))) == (["interactive_client_exited"], 1)


@pytest.mark.parametrize("failing", ["reserve", "adapter"])
def test_headless_when_the_private_terminal_cannot_be_set_up(kits, monkeypatch, capsys, transport_root, failing):
    """The reservation or the adapter fails before anything has launched: the call runs headless with
    `interactive_tmux_unavailable` and leaves no reservation and no interactive record."""
    from orchestrator.providers.interactive_terminal import InteractiveTerminalError
    from orchestrator.providers.interactive_terminal import InteractiveTerminalTurnQueueAdapter as Adapter

    def fail(*args, **kwargs):
        raise InteractiveTerminalError("interactive_terminal_socket_path_unavailable")

    monkeypatch.setattr(Adapter, *(("reserve_recoverable", staticmethod(fail)) if failing == "reserve"
                                   else ("__init__", fail)))
    kit = kits("dialog")        # a TUI mode: the kit's headless launches converse
    code = _in_process(kit, monkeypatch, "--chat")
    out, err = capsys.readouterr()

    assert (code, [reason for _how, reason in _codes(out + err)]) == (0, ["interactive_tmux_unavailable"])
    assert (list(transport_root.iterdir()), _interactive(kit)) == ([], None)


# --- launch: the three rules of the end, pinned by when the client is hung up (design N5) --------------------------


def test_launch_idle_before_the_prompt_row_with_a_transcript_does_not_end_the_turn(kits):
    """An end marker is required: the transcript exists and the registry reads `idle` for 5 s before the prompt is
    submitted, with no marker yet, and the client is hung up only after the turn. That the marker must follow the
    task's prompt row is pinned by
    `tests/test_provider_native_store_interactive.py::test_interactive_end_marker_counts_only_after_the_task_prompt_row`."""
    kit = kits("pre_row")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _tui_exit(kit)["ends"] == 1


def test_launch_short_idle_between_two_turns_of_the_client_does_not_end_the_turn(kits):
    """The quiet window: a 1-second `idle` between the client's own turns is not the end."""
    kit = kits("short_idle")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _tui_exit(kit)["ends"] == 2


def test_launch_registry_missing_after_idle_does_not_end_the_turn(kits):
    """The quiet window needs the registry present throughout: a registry file that goes missing for 5 s after its
    `idle` keeps the turn open, so the client is hung up only after the turn it then starts."""
    kit = kits("registry_gone")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _tui_exit(kit)["ends"] == 2


def test_launch_client_exit_after_its_turn_ended_goes_on_to_the_contract(kits):
    """A client that exits by itself after the turn's end marker and an `idle` registry, inside the quiet window:
    the call goes on to the contract launch, which resumes the pinned session, and commits."""
    kit = kits("exit_after_end")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    record = _interactive(kit)
    contract = _argvs(kit, "item0")[1]
    turn = json.loads((kit.attempt_dir("item0") / "interactive-turn.json").read_text())

    assert code == 0, stderr
    assert (contract[contract.index("--resume") + 1], turn["ended"]) == (record["session_id"], "idle")
    assert _committed(kit) == ['"reviews/item0.md"', '"reviews/serial.md"']


def test_record_copies_the_transcript_before_reading_its_facts(tmp_path):
    """`session.jsonl` is written before the record's facts are read, so a transcript row the facts cannot read
    still leaves its copy."""
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    session_id = "0b6f1c1e-2f1d-4d53-9b0e-5f9f4c7c1a11"
    home = tmp_path / "claude"
    transcript = home / "projects" / "-work" / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({"type": "user", "message": {"content": [{"type": "text",
                                                                               "text_elements": 1}]}}) + "\n")
    (tmp_path / "attempt").mkdir()
    reader = interactive_turns._ClaudeReader({"CLAUDE_CONFIG_DIR": str(home)}, session_id)

    with pytest.raises(TypeError):
        interactive_turns._record(WorkspaceFiles(tmp_path / "attempt"), reader, "idle")
    assert (tmp_path / "attempt" / "session.jsonl").read_bytes() == transcript.read_bytes()



@pytest.mark.parametrize("mode, taken", [("block", True), ("dialog", False)], ids=["taken", "not_taken"])
def test_signal_during_the_client_start_leaves_no_server_and_no_client(kits, homes, monkeypatch, capsys,
                                                                       transport_root, mode, taken):
    """A run's signal that arrives while the adapter starts the client (its server and pane exist, nothing is
    registered yet) still ends both. A client that had taken the task leaves the turn's records, as every ending
    does; one that had not leaves none, since nothing ran."""
    from orchestrator.providers import interactive_terminal as terminal
    from orchestrator.providers.control import RunSignal
    original = terminal._TmuxInteractiveTerminalBackend.start_pane

    def start_pane(self, *args, **kwargs):
        target = original(self, *args, **kwargs)
        if taken:
            _wait(lambda: any(homes.glob("projects/*/*.jsonl")))       # the client runs and has taken the task
        raise RunSignal(signal.SIGINT)

    monkeypatch.setattr(terminal._TmuxInteractiveTerminalBackend, "start_pane", start_pane)
    kit = kits(mode)
    assert _in_process(kit, monkeypatch, "--chat") == 130
    capsys.readouterr()
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
    record = json.loads(path.read_text())
    socket = transport_root / record["reservation"]["namespace"] / "tmux.sock"

    _wait(lambda: _tui_alive(record["session_id"]) == [], timeout=10)
    assert subprocess.run(["tmux", "-S", str(socket), "list-sessions"], capture_output=True).returncode != 0
    turn = path.parent / "interactive-turn.json"
    assert ((path.parent / "session.jsonl").exists(), turn.exists() and json.loads(turn.read_text())["ended"]) \
        == ((True, "signal") if taken else (False, False))


def _watch_of(socket: Path):
    watch = object.__new__(interactive_turns._Watch)
    watch.handle, watch.held, watch.hold_unknown, watch.notes = SimpleNamespace(socket_path=socket), False, False, []
    watch.note = watch.notes.append
    return watch


def test_hold_is_on_when_tmux_cannot_list_the_clients(tmp_path):
    """A failing `list-clients` keeps the turn open (the client-exit and deadline checks still end it)."""
    assert _watch_of(tmp_path / "no-such.sock")._held() is True


def test_hold_is_on_when_listing_the_clients_times_out(tmp_path, monkeypatch):
    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))

    monkeypatch.setattr(interactive_turns.subprocess, "run", slow)
    assert _watch_of(tmp_path / "tmux.sock")._held() is True


def test_hold_unknown_is_noted_once_a_turn_when_tmux_cannot_list_the_clients(tmp_path):
    watch = _watch_of(tmp_path / "no-such.sock")
    held = [watch._held() for _poll in range(3)]

    assert (held, [note.split("]")[0] for note in watch.notes]) == ([True] * 3, ["[interactive_hold_unknown"])


def test_hold_starts_when_telling_the_attached_terminal_fails(tmp_path, monkeypatch):
    """The notice shown in the attached terminal is a courtesy: its failure neither ends the turn nor drops the hold."""
    def run(argv, **kwargs):
        if "display-message" in argv:
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))
        return subprocess.CompletedProcess(argv, 0, stdout="0 /dev/pts/9\n", stderr="")

    monkeypatch.setattr(interactive_turns.subprocess, "run", run)
    watch = _watch_of(tmp_path / "tmux.sock")

    assert (watch._held(), watch.notes) == (True, [interactive_turns.HELD_NOTE])


def _activity_lines(kit) -> list[str]:
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
    activity = path.parent / "activity.txt"
    return activity.read_text().splitlines() if activity.exists() else []


def test_hold_by_a_read_write_client_of_a_renamed_session_until_it_detaches(kits, homes):
    """The private server has one session: a person who renames it still holds the turn, and detaching releases
    it. The name is restored after the release, for the adapter's cleanup, which checks the reserved name."""
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _turn_running(kit, homes)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        session = record["reservation"]["namespace"]
        _tmux(record, "rename-session", "-t", session, "renamed")
        client, primary = _attach(record, read_only=False, session="renamed")
        _wait(lambda: interactive_turns.HELD_NOTE in _activity_lines(kit))
        kit.release("item0")
        _wait(lambda: _ends(_transcript(homes, record["session_id"])) == 1)
        time.sleep(interactive_turns.QUIET_SEC + 1)
        held = len(_argvs(kit, "item0")) == 1
        client.terminate()
        _wait(lambda: _activity_lines(kit)[-1:] == [interactive_turns.RELEASED_NOTE])
        _tmux(record, "rename-session", "-t", "renamed", session)
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
            os.close(primary)
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert (held, process.returncode) == (True, 0), stderr


@pytest.mark.parametrize("mode", ["ok", "exit_unstarted"])
def test_launch_removes_the_reservation_directory_once_its_cleanup_is_proved(kits, mode):
    kit = kits(mode)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")

    assert code == 0, stderr
    assert not (interactive_turns.TRANSPORT_ROOT / json.loads(path.read_text())["reservation"]["namespace"]).exists()
    assert interactive_turns.attempt_terminal(path.parent) is None
