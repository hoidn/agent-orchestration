"""The interactive task turn of a two-turn call under `run --chat` (interactive provider calls plan T1.5, T3.4).

Runs go through `python -m orchestrator` (in-process `main` where a test shortens a duration of the module) with the
stand-in kit on a closed `PATH`: `claude` without `-p` is the Claude-shaped TUI and `codex` without `exec` the
Codex-shaped one, run by the real tmux in a private server per attempt. The CLIs' homes are scratch directories
(`HOME`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`), so no test reads or writes a real home. Assertions read reason codes,
argv, records and files, never wording.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import pty
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.providers.bundled import interactive as bundled_interactive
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
    """Scratch homes for every process the test starts (`HOME`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`); the Claude
    config home the stand-in TUI writes."""
    home = tmp_path / "home"
    for name in (".claude", ".codex"):
        (home / name).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    return home / ".claude"


@pytest.fixture
def agy(homes) -> Path:
    """The scratch `agy` home under `HOME`, with the conversation index the shape check before the launch reads (the
    stand-in creates it only at its first write)."""
    home = homes.parent / ".gemini" / "antigravity-cli"
    home.mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA)
    return home


@pytest.fixture
def codex(homes) -> Path:
    """The scratch `CODEX_HOME` the Codex stand-in TUI writes its rollouts into."""
    return homes.parent / ".codex"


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
        kit.plan({f"item{index}": mode for index in range(len(clis))} | {"serial": serial})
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
    assert stderr.count("[provider_host_access]") == 1 and "[provider_host_access]" not in stdout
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
        prompt = kit.sent_as_digested("item0").replace(_run_dir(kit).name.encode(), b"RUN")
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


def test_launch_claude_and_agy_items_of_one_map_each_run_interactive(kits, agy):
    kit = kits("ok", clis=("claude", "agy"), timeout=60)
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert sorted(_codes(stdout + stderr)) == [("interactive", "interactive"), ("interactive", "interactive")]
    tui = _argvs(kit, "item1")[0]
    assert "-i" in tui and not (kit.attempt_dir("item1") / "messages").exists()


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
    threading.Thread(target=_drain_terminal, args=(os.dup(primary),), daemon=True).start()
    return client, primary


def _drain_terminal(fd: int) -> None:
    """Read screen updates like a terminal so tmux cannot block on a full pty during detach."""
    with os.fdopen(fd, "rb", buffering=0) as terminal:
        try:
            while terminal.read(65536):
                pass
        except OSError as error:
            if error.errno != errno.EIO:  # Linux reports EIO when the last slave closes.
                raise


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


TYPED = "Operator (terminal): "


def _typed_activity(kit) -> list[str]:
    return [line for line in _activity_lines(kit) if line.startswith(TYPED)]


def _send_line(record: dict, text: str) -> None:
    _send(record, "-l", text)
    _send(record, "Enter")


def test_typed_activity_shows_each_line_a_person_submitted_once_in_order(kits, homes):
    """N9: each typed line once, in order, one terminal-safe line each (a tab shows as `\\t`); the task, a meta row
    and a task notification show none."""
    kit = kits("notices")
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _turn_running(kit, homes)
        _send_line(record, "first typed line")
        _send_line(record, "second\ttyped line")
        time.sleep(1)
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert process.returncode == 0, stderr
    assert _typed_activity(kit) == [TYPED + "first typed line", TYPED + "second\\ttyped line"]


def test_codex_typed_activity_shows_each_line_a_person_submitted_once_in_order(kits, codex):
    """The same for Codex: the `UserMessage` items after the task's; the task and the injected item show none."""
    kit = kits("block", clis=("codex",))
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _codex_turn_running(kit, codex)
        for count, text in ((2, "first typed line"), (3, "second typed line")):
            _send_line(record, text)
            _wait(lambda: _codex_items(next(iter(_roots(codex).values())), "UserMessage") == count)
        _wait(lambda: _typed_activity(kit) == [TYPED + "first typed line", TYPED + "second typed line"])
        kit.release("item0")     # shown while the turn still runs, not only at its end
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert process.returncode == 0, stderr
    assert _typed_activity(kit) == [TYPED + "first typed line", TYPED + "second typed line"]


def _shown(tmp_path, reader) -> tuple[list[str], int]:
    """The lines `_Watch._show_typed` appends over `reader`, called twice, and how many lines it took as shown."""
    watch = _watch_of(tmp_path / "unused.sock")
    watch.reader, watch.shown = reader, 0
    watch._show_typed()
    watch._show_typed()
    return watch.notes, watch.shown


IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}}


def test_typed_activity_a_claude_line_with_no_text_shows_nothing_and_is_still_counted(tmp_path):
    made, _transcript_path = _claude_reader_of(tmp_path)
    made.rows = [{"type": "user", "message": {"role": "user", "content": content}, "turnOrigin": "human"}
                 for content in ("the task", [IMAGE], "typed")]

    assert _shown(tmp_path, made) == ([TYPED + "typed"], 2)


def test_typed_activity_a_codex_item_with_no_text_shows_nothing_and_is_still_counted(tmp_path):
    from orchestrator.providers.native_store import codex_thread_facts
    home, thread = tmp_path / "codex", str(uuid.uuid4())
    path = home / f"rollout-2026-12-02T15-12-52-{thread}.jsonl"
    meta = {"timestamp": "2026-12-02T15:12:52.000Z", "type": "session_meta",
            "payload": {"id": thread, "session_id": thread}}
    rows = [meta, _codex_row("task_started", turn_id="t1"), *[
        _codex_row("item_completed", turn_id="t1", thread_id=thread, item={"id": f"u{index}", "type": "UserMessage",
                                                                            "content": content})
        for index, content in enumerate(([{"type": "text", "text": "the task", "text_elements": []}], [IMAGE],
                                         [{"type": "text", "text": "typed", "text_elements": []}]))]]
    made = interactive_turns._READERS["codex"]({"CODEX_HOME": str(home)}, None, tmp_path, 0.0)
    made.path, made.threads = path, {path: codex_thread_facts(path, rows)}

    assert _shown(tmp_path, made) == ([TYPED + "typed"], 2)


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


# --- codex: the Codex client's task turn (plan T3.4; design N3 to N6 for Codex) ------------------------------------
#
# The kit's `codex` without `exec` is the Codex-shaped TUI (`tests/fixtures/providers/fake_interactive_codex.py`),
# writing its rollouts under the scratch `CODEX_HOME` of `homes`. A Codex row pins no session id: the runtime claims
# the rollout the client's session holds open, and the contract launch is `exec resume <id> - --json`.

CODEX_ROW = ["--no-daemon", "--dangerously-bypass-approvals-and-sandbox", "--model", "stand-in", "--config",
             "model_reasoning_effort=low", "--config", "check_for_update_on_startup=false"]


def _rollouts(codex: Path) -> dict[Path, list[dict]]:
    """Every rollout of the scratch store, by path, as its complete lines."""
    return {path: [json.loads(line) for line in path.read_text().splitlines() if line.endswith("}")]
            for path in sorted(codex.glob("sessions/**/rollout-*.jsonl"))}


def _meta_of(rows: list[dict]) -> dict:
    return rows[0]["payload"]


def _roots(codex: Path) -> dict[str, list[dict]]:
    """The root rollouts (`id` equals `session_id`), by id; one just created, with no complete line yet, is left
    out."""
    return {_meta_of(rows)["id"]: rows for rows in _rollouts(codex).values()
            if rows and _meta_of(rows)["id"] == _meta_of(rows)["session_id"]}


def _held_root(codex: Path) -> str:
    """The id of the stand-in's own root rollout: the earliest `session_meta.timestamp` among the roots (a `decoy`
    rollout, written and closed first, bears a timestamp 1 s later than the stand-in's own)."""
    return min(_roots(codex).items(), key=lambda item: _meta_of(item[1])["timestamp"])[0]


def _kinds(rows: list[dict]) -> list[str]:
    return [row["payload"]["type"] if row["type"] == "event_msg" else row["type"] for row in rows]


def _codex_items(rows: list[dict], item_type: str) -> int:
    return sum(row["type"] == "event_msg" and row["payload"]["type"] == "item_completed"
               and row["payload"]["item"]["type"] == item_type for row in rows)


def _codex_done(kit, record: dict | None) -> bool:
    """No process of the call and no tmux server of the attempt left."""
    return call_processes(kit) == [] and (record is None or not _server_alive(record))


def _codex_turn_running(kit, codex: Path, count: int = 1) -> dict:
    """The latest interactive record, of `count`, once a root rollout exists in the store."""
    _wait(lambda: _interactive(kit, count) is not None and len(_roots(codex)) >= count)
    return _interactive(kit, count)


def _contract_session(argv: list[str]) -> str:
    """The session a Codex contract launch resumes: `exec resume <id> - ... --json`."""
    assert (argv[:2], argv[3], "--json" in argv) == (["exec", "resume"], "-", True), argv
    return argv[2]


def test_codex_launch_commits_what_a_run_without_chat_commits(kits):
    plain, chat = kits("ok", clis=("codex",)), kits("ok", clis=("codex",))
    assert _run(plain, *RUN)[0] == 0
    assert _run(chat, *RUN, "--chat")[0] == 0

    def record(kit):
        header = json.loads((_run_dir(kit) / "run.json").read_text())
        prompt = kit.sent_as_digested("item0").replace(_run_dir(kit).name.encode(), b"RUN")
        return header["program_digest"], _committed(kit), prompt

    assert record(plain) == record(chat)


def test_codex_launch_prints_the_interactive_line_with_the_attach_command(kits):
    kit = kits("ok", clis=("codex",))
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    socket = _socket(_interactive(kit))
    target = f"{_interactive(kit)['reservation']['namespace']}:{interactive_turns.WINDOW}"

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("interactive", "interactive")]
    assert f"attach: tmux -S {socket} attach -t {target}" in stdout + stderr


@pytest.mark.parametrize("mode", ["ok", "decoy", "child_writer"])
def test_codex_launch_argv_is_the_row_and_the_contract_resumes_the_held_rollout(kits, codex, mode):
    kit = kits(mode, clis=("codex",))
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    tui, contract = _argvs(kit, "item0")
    prompt = (kit.attempt_dir("item0") / "prompt.txt").read_text()

    assert code == 0, stderr
    assert tui[:-1] == CODEX_ROW and prompt.startswith(tui[-1]) and len(tui[-1]) < len(prompt)
    assert _contract_session(contract) == _held_root(codex)
    assert _codex_done(kit, _interactive(kit))


def test_codex_launch_records_no_pinned_id_in_interactive_json(kits):
    kit = kits("ok", clis=("codex",))
    assert _run(kit, *RUN, "--chat")[0] == 0

    assert sorted(_interactive(kit)) == ["cli", "reservation", "schema_version"]


def test_codex_launch_two_items_of_one_map_each_resume_their_own_claim(kits, codex):
    kit = kits("ok", clis=("codex", "codex"))
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    resumed = [_contract_session(argvs[1]) for argvs in (_argvs(kit, "item0"), _argvs(kit, "item1"))]
    records = [json.loads(path.read_text()) for path in kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")]

    assert code == 0, stderr
    assert len({json.dumps(record["reservation"], sort_keys=True) for record in records}) == 2
    assert sorted(resumed) == sorted(_roots(codex)) and len(set(resumed)) == 2


def test_codex_launch_two_calls_in_one_directory_with_one_prompt_each_resume_their_own_claim(kits, codex):
    """A parallel map refuses two items in one directory (`parallel_workspace_shared`) and a workspace runs one run
    at a time, so the two calls are the one item of two runs in two workspaces started together, the second
    workspace's item directory a link to the first's: one launch directory, one prompt, two clients."""
    first, second = kits("ok", clis=("codex",)), kits("ok", clis=("codex",))
    (second.ws / "reviews" / "item0").rmdir()
    (second.ws / "reviews" / "item0").symlink_to(first.ws / "reviews" / "item0")
    processes = [start_cli(kit, *RUN, "--chat") for kit in (first, second)]
    outcomes = [(process.communicate(timeout=180)[1], process.returncode) for process in processes]
    resumed = [_contract_session(_argvs(kit, "item0")[1]) for kit in (first, second)]

    assert [code for _stderr, code in outcomes] == [0, 0], outcomes
    assert {Path(_meta_of(rows)["cwd"]) for rows in _roots(codex).values()} == {first.ws / "reviews" / "item0"}
    assert sorted(resumed) == sorted(_roots(codex)) and len(set(resumed)) == 2


def test_codex_launch_each_contract_resumes_the_rollout_of_its_own_directory(kits, codex):
    kit = kits("ok", clis=("codex", "codex"))
    assert _run(kit, *RUN, "--chat")[0] == 0
    directory = {Path(_meta_of(rows)["cwd"]).name: session for session, rows in _roots(codex).items()}

    assert {name: _contract_session(_argvs(kit, name)[1]) for name in ("item0", "item1")} == directory


@pytest.mark.parametrize("mode", ["dialog", "exit_unstarted"])
def test_codex_headless_when_the_client_does_not_take_the_task(kits, codex, monkeypatch, capsys, transport_root, mode):
    kit = kits(mode, clis=("codex",))
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 2.0)

    assert _in_process(kit, monkeypatch, "--chat") == 0
    out, err = capsys.readouterr()
    task = _argvs(kit, "item0")[1]
    assert _codes(out + err) == [("interactive", "interactive"), ("headless", "interactive_task_not_taken")]
    assert task[:2] == ["exec", "--json"] or (task[0] == "exec" and "resume" not in task)
    assert _committed(kit) == ['"reviews/item0.md"', '"reviews/serial.md"']
    assert _codex_done(kit, _interactive(kit))


def _plant_rollout(codex: Path, cwd: Path, later: float = 0.0) -> tuple[str, Path]:
    """A root TUI rollout of `cwd`, timestamped now (or `later` seconds from now), held by nobody."""
    from datetime import datetime, timezone
    session = str(uuid.uuid4())
    path = codex / "sessions" / "2026" / "12" / "02" / f"rollout-2026-12-02T00-00-00-{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    written = time.time() + later
    stamp = datetime.fromtimestamp(written, timezone.utc).isoformat()
    meta = {"id": session, "session_id": session, "cwd": str(cwd), "timestamp": stamp, "source": "cli",
            "originator": "codex-tui"}
    path.write_text(json.dumps({"timestamp": meta["timestamp"], "type": "session_meta", "payload": meta}) + "\n")
    os.utime(path, (written, written))
    return session, path


@pytest.mark.parametrize("holder", ["nobody", "claimed", "pty"])
def test_codex_headless_never_after_a_rollout_appears_in_the_launch_directory_during_the_grace(
        kits, codex, monkeypatch, capsys, transport_root, tmp_path, holder):
    """The check before a headless run (N5): a root TUI rollout of the launch directory, created after the client's
    start, may be the client's own; the attempt fails rather than run the task again. It is not when this run has
    claimed it for another attempt, or when a process started under a pty holds it (another client's)."""
    import threading
    kit = kits("dialog", clis=("codex",))
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)
    planted, pty_holder = {}, []

    def plant():
        _wait(lambda: (kit.control / "tui-item0").exists())
        time.sleep(0.3)
        planted["id"], path = _plant_rollout(codex, kit.ws / "reviews" / "item0")
        if holder == "claimed":
            bundled_interactive._CLAIMED.add(planted["id"])
        if holder == "pty":
            master, slave = os.openpty()
            pty_holder.append((subprocess.Popen(
                [sys.executable, "-c", "import os, sys, time\nos.setsid()\nos.open(sys.argv[1], os.O_RDWR)\n"
                 "held = open(sys.argv[2], 'a')\nprint('ready', flush=True)\ntime.sleep(120)",
                 os.ttyname(slave), str(path)], stdout=subprocess.PIPE, text=True), master, slave))
            assert pty_holder[0][0].stdout.readline().strip() == "ready"

    thread = threading.Thread(target=plant)
    thread.start()
    try:
        code = _in_process(kit, monkeypatch, "--chat")
    finally:
        thread.join(timeout=30)
        bundled_interactive._CLAIMED.discard(planted.get("id"))
        for process, master, slave in pty_holder:
            process.kill()
            process.wait(timeout=10)
            os.close(master)
            os.close(slave)
    capsys.readouterr()

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (
        (1, ["interactive_client_exited"], 1) if holder == "nobody" else (0, [], 3))


def _unrelated_rollouts(codex: Path, elsewhere: Path) -> None:
    """Rollouts the check before a headless run must step over: one with no complete first line, a line that is not
    JSON after the header of another directory's rollout, and a file gone since the listing (a dangling link)."""
    _, unrelated = _plant_rollout(codex, elsewhere, later=60.0)
    written = unrelated.stat().st_mtime
    incomplete = unrelated.with_name(f"rollout-2026-12-02T00-00-00-{uuid.uuid4()}.jsonl")
    incomplete.write_text('{"type": "session_meta", "payload"')
    with unrelated.open("a") as stream:
        stream.write("not json\n")
    for path in (incomplete, unrelated):
        os.utime(path, (written, written))
    unrelated.with_name(f"rollout-2026-12-02T00-00-00-{uuid.uuid4()}.jsonl").symlink_to(elsewhere / "gone.jsonl")


@pytest.mark.parametrize("candidate", [False, True], ids=["unrelated_only", "with_a_candidate"])
def test_codex_headless_check_steps_over_unrelated_rollouts(kits, codex, monkeypatch, capsys, transport_root, tmp_path,
                                                            candidate):
    """Unreadable rollouts of other sessions do not fail a `dialog` call that did not take its task: it runs
    headless. A candidate beside them (this directory, since the start, the TUI's, a root) is still found."""
    kit = kits("dialog", clis=("codex",))
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 2.0)
    _unrelated_rollouts(codex, tmp_path)
    if candidate:       # stamped a minute ahead, so it reads as created after the client's start
        _plant_rollout(codex, kit.ws / "reviews" / "item0", later=60.0)

    code = _in_process(kit, monkeypatch, "--chat")
    capsys.readouterr()

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (
        (1, ["interactive_client_exited"], 1) if candidate else (0, [], 3))


def _plant_recent_unknown_header(codex: Path) -> None:
    day = codex / "sessions" / "2026" / "12" / "02"
    day.mkdir(parents=True, exist_ok=True)
    path = day / f"rollout-2026-12-02T00-00-00-{uuid.uuid4()}.jsonl"
    path.write_text('{"type": "something_else"}\n')
    # Keep the file in the launch window even when startup takes more than two seconds.
    written = time.time() + 60
    os.utime(path, (written, written))


def test_codex_headless_check_fails_closed_on_a_header_it_does_not_recognise(kits, codex, monkeypatch, capsys,
                                                                            transport_root):
    """A recent rollout whose first line is not a `session_meta` of its own id (a changed format) fails a `dialog`
    call that did not take its task, rather than letting it run the task headless."""
    kit = kits("dialog", clis=("codex",))
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 2.0)
    _plant_recent_unknown_header(codex)

    code = _in_process(kit, monkeypatch, "--chat")
    capsys.readouterr()

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (1, ["interactive_store_unreadable"], 1)


def test_codex_reader_a_store_it_cannot_look_in_once_the_client_ended_is_unreadable(tmp_path):
    made = interactive_turns._READERS["codex"]({}, None, tmp_path, 0.0)      # neither CODEX_HOME nor HOME

    with pytest.raises(interactive_turns.InteractiveTurnError) as raised:
        made.taken_after_end()
    assert raised.value.code == "interactive_store_unreadable"


def test_codex_handed_off_client_fails_client_exited_without_a_headless_launch(kits, codex, monkeypatch, capsys,
                                                                              transport_root):
    """`handed_off`: the rollout's writer is in a session of its own, which the claim does not reach, so the client
    never takes the task in the runtime's sight; the check before a headless run finds its rollout."""
    kit = kits("handed_off", clis=("codex",))
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)

    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()
    assert (_failed(kit), len(_argvs(kit, "item0")), len(_roots(codex))) == (["interactive_client_exited"], 1, 1)


# The end rule (N5), pinned by when the client is hung up: `tui-exit` counts the root turns the client ended.

def test_codex_end_waits_for_a_turn_the_session_starts_by_itself(kits):
    kit = kits("self_start", clis=("codex",), timeout=30)       # a rule that never ends fails, not hangs
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _tui_exit(kit)["ends"] == 2


@pytest.mark.parametrize("mode", ["late_item", "settings_only", "abort"])
def test_codex_end_after_one_turn_whose_later_lines_are_on_the_allowlist(kits, mode):
    """`late_item` and `settings_only` write one allowlisted line after the end; `abort` ends with `turn_aborted`.
    Each goes on to the contract launch (bounded, so a rule that waited fails here rather than hangs)."""
    kit = kits(mode, clis=("codex",), timeout=30)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert (_tui_exit(kit)["ends"], len(_argvs(kit, "item0"))) == (1, 2)


@pytest.mark.parametrize("mode", ["subagent", "subagent_late"])
def test_codex_end_waits_for_the_sub_agent_thread(kits, codex, mode):
    """`subagent`: the thread's rollout is held from the start and ends 4 s after the root; `subagent_late`: it
    appears 5 s after the root's end. Either way the client is hung up only after the thread's end."""
    kit = kits(mode, clis=("codex",))
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    (thread,) = [rows for rows in _rollouts(codex).values() if _meta_of(rows)["id"] != _meta_of(rows)["session_id"]]

    assert code == 0, stderr
    assert _kinds(thread)[-1] == "task_complete"


@pytest.mark.parametrize("mode", ["unknown_after_end", "work_after_end", "subagent_never"])
def test_codex_end_waits_until_the_timeout(kits, codex, mode):
    kit = kits(mode, clis=("codex",), timeout=8)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    (root,) = _roots(codex).values()

    assert code == 1, stderr
    assert _failed(kit) == ["provider_timeout"]
    assert "task_complete" in _kinds(root), "the task's turn had ended in the rollout"
    assert _codex_done(kit, _interactive(kit))


def test_codex_foreign_thread_commits_and_the_log_names_it_once(kits, codex):
    kit = kits("foreign_thread", clis=("codex",))
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    (foreign,) = [_meta_of(rows)["id"] for rows in _rollouts(codex).values()
                  if _meta_of(rows)["id"] != _meta_of(rows)["session_id"]]

    assert code == 0, stderr
    assert sum(foreign in line for line in stderr.splitlines()) == 1, stderr


def test_codex_torn_end_is_read_once_whole(kits):
    kit = kits("torn", clis=("codex",))
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert (_tui_exit(kit)["ends"], len(_argvs(kit, "item0"))) == (1, 2)


@pytest.mark.parametrize("mode, timeout, failure", [("exit_early", None, "interactive_client_exited"),
                                                     ("garbled", None, "interactive_store_unreadable"),
                                                     ("block", 2, "provider_timeout")])
def test_codex_failures_of_a_taken_turn_leave_no_process(kits, mode, timeout, failure):
    kit = kits(mode, clis=("codex",), timeout=timeout)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (1, [failure], 1), stderr
    assert _codex_done(kit, _interactive(kit))


# Typing and the hold (N5, N6, N10): what a person does in the Codex client's terminal.

@pytest.mark.parametrize("read_only", [False, True], ids=["read_write", "read_only"])
def test_codex_hold_by_a_read_write_client_until_it_detaches(kits, codex, read_only):
    kit = kits("ok", clis=("codex",))
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        _wait(lambda: _interactive(kit) is not None)
        record = _interactive(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == [str(int(read_only))])
        _wait(lambda: any("task_complete" in _kinds(rows) for rows in _roots(codex).values()))
        time.sleep(interactive_turns.QUIET_SEC + 3)
        contracted = len(_argvs(kit, "item0")) > 1

        assert contracted is read_only
        client.terminate()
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


def test_codex_typed_line_during_the_turn_joins_it(kits, codex):
    kit = kits("block", clis=("codex",))
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _codex_turn_running(kit, codex)
        _send(record, "go on with the review", "Enter")
        _wait(lambda: _codex_items(next(iter(_roots(codex).values())), "UserMessage") == 2)
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    (root,) = _roots(codex).values()

    assert process.returncode == 0, stderr
    assert (_kinds(root).count("task_started"), _tui_exit(kit)["ends"], len(_argvs(kit, "item0"))) == (1, 1, 2)


def test_codex_typed_line_after_the_end_starts_a_further_turn_the_contract_waits_for(kits, codex, monkeypatch,
                                                                                     transport_root):
    """Sent once the first turn has ended, inside the quiet window (made 6 s here, so the line is sure to land in
    it): the line starts a further turn, and the client is hung up only after that turn's end."""
    import threading
    kit = kits("ok", clis=("codex",), timeout=30)       # a rule that never ends fails, not hangs
    monkeypatch.setattr(interactive_turns, "QUIET_SEC", 6.0)

    def type_after_the_end():
        _wait(lambda: any("task_complete" in _kinds(rows) for rows in _roots(codex).values()))
        _send(_interactive(kit), "one more thing", "Enter")

    thread = threading.Thread(target=type_after_the_end)
    thread.start()
    try:
        assert _in_process(kit, monkeypatch, "--chat", "--quiet") == 0
    finally:
        thread.join(timeout=30)

    assert (_tui_exit(kit)["ends"], len(_argvs(kit, "item0"))) == (2, 2)


def test_codex_switch_by_new_fails_interactive_session_switched_once_the_terminal_detaches(kits, codex):
    kit = kits("switch", clis=("codex",))
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        _wait(lambda: _interactive(kit) is not None)
        record = _interactive(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _wait(lambda: any("task_complete" in _kinds(rows) for rows in _roots(codex).values()))
        _send(record, "/new", "Enter")
        _send(record, "a new thread", "Enter")
        _wait(lambda: len(_roots(codex)) == 2)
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
    assert len(_argvs(kit, "item0")) == 1           # no contract launch resumes the old session
    assert _codex_done(kit, record)
    assert _turn_record(kit)["ended"] == "session_switched"


# The one-word task, the cap and usage (N1, N4, N12).

@pytest.mark.parametrize("cli", ["claude", "codex"])
def test_one_word_task_runs_headless_with_interactive_task_one_word(kits, cli):
    """The item prompt is one word, and the call takes no inputs and runs in the run's own workspace, in a serial
    map, so no path block is appended: its task is one word. Its stand-in is then named `serial`, as the serial
    call's is."""
    kit = kits("ok", clis=(cli,), serial="ok")
    source = (kit.ws / "main.orc").read_text().replace(" :parallel 4 :workspace r.dir", "")
    without_inputs = f"(provider-result providers.{cli} :prompt prompts.item :inputs ()"
    (kit.ws / "main.orc").write_text(source.replace(CALL.format(cli=cli), without_inputs))
    (kit.ws / "item.md").write_text("Review")
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert [reason for _how, reason in _codes(stdout + stderr)] == ["interactive_task_one_word"]
    assert _interactive(kit) is None


def test_codex_headless_under_a_spend_cap_with_interactive_capped_run(kits):
    kit = kits("ok", clis=("codex",), model="gpt-6-luna")
    _code, stdout, stderr = _run(kit, *RUN, "--chat", "--max-cost-usd", "5")

    assert ("headless", "interactive_capped_run") in _codes(stdout + stderr), stderr
    assert _interactive(kit) is None


def test_codex_usage_of_an_interactive_attempt_is_incomplete(kits):
    kit = kits("ok", clis=("codex",))
    assert _run(kit, *RUN, "--chat")[0] == 0
    usage = json.loads((kit.attempt_dir("item0") / "usage.json").read_text())

    assert (usage["complete"], usage["reason"]) == (False, "interactive_task_turn")


def test_codex_cap_resume_after_an_interactive_attempt_refuses_unmetered(kits):
    kit = kits("ok", clis=("codex",), model="gpt-6-luna", serial="converse_exit_early")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    assert code == 1 and _interactive(kit) is not None, stderr
    kit.plan({"item0": "ok", "serial": "converse"})

    code, _stdout, refused = _run(kit, *resume_args(stderr), "--max-cost-usd", "5")

    assert code != 0 and "spend_cap_unmetered" in refused and "attempt_unmetered" in refused


def test_every_interactive_launch_row_has_a_reader():
    from orchestrator.providers.registry import INTERACTIVE_LAUNCH
    assert {row[0] for row in INTERACTIVE_LAUNCH.values()} == set(interactive_turns._READERS)


# The Codex reader's rules (N5, N6), over synthesized rollouts held open by a helper process in a session of its
# own: its pid is the session id the reader is given, as the pane leader's is.

def _codex_row(kind, **payload):
    return {"timestamp": "2026-12-02T15:12:52.000Z", "type": "event_msg", "payload": {"type": kind, **payload}}


def _codex_rollout(home: Path, session: str | None = None, *, ended: bool = True, names: tuple[str, ...] = (),
                   thread: str | None = None, user: bool = True) -> tuple[str, Path]:
    """A rollout under `home`: a root (or, with `session`, a thread of that session) whose one turn holds its
    `UserMessage` (unless not `user`), a `SubAgentActivity` naming each of `names`, and its end when `ended`."""
    thread = thread or str(uuid.uuid4())
    path = home / "sessions" / "2026" / "12" / "02" / f"rollout-2026-12-02T15-12-52-{thread}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"id": thread, "session_id": session or thread, "cwd": "/tmp/ws", "timestamp": "2026-12-02T15:12:52.000Z",
            "source": "cli", "originator": "codex-tui"}
    item = {"turn_id": "t1", "thread_id": thread}
    rows = [{"timestamp": meta["timestamp"], "type": "session_meta", "payload": meta},
            _codex_row("task_started", turn_id="t1"),
            *([_codex_row("item_completed", **item, item={"id": "u", "type": "UserMessage"})] if user else []),
            *[_codex_row("item_completed", **item, item={"id": name, "type": "SubAgentActivity",
                                                         "agent_thread_id": name, "kind": "started"})
              for name in names],
            *([_codex_row("task_complete", turn_id="t1")] if ended else [])]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return thread, path


def _append(path: Path, row: dict) -> None:
    with path.open("a") as rollout:
        rollout.write(json.dumps(row) + "\n")


HOLDER = """import subprocess, sys
held = []
for line in sys.stdin:
    if line.startswith("child "):       # a child in this session that holds the path, as a tool the agent ran would
        held.append(subprocess.Popen([sys.executable, "-c", "import sys, time\\nheld = open(sys.argv[1], 'a')\\n"
                                      "print('ok', flush=True)\\ntime.sleep(120)", line[6:].strip()],
                                     stdout=subprocess.PIPE, text=True))
        held[-1].stdout.readline()
    else:
        held.append(open(line.strip(), "a"))
    print("ok", flush=True)
"""


class _Holder:
    """A helper process in a session of its own that opens, for appending, each path it is given (or has a child in
    its session open it)."""

    def __init__(self) -> None:
        self.process = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, start_new_session=True)
        self.pid = self.process.pid

    def hold(self, *paths: Path, child: bool = False) -> None:
        for path in paths:
            self.process.stdin.write(f"{'child ' if child else ''}{path}\n")
            self.process.stdin.flush()
            assert self.process.stdout.readline().strip() == "ok"

    def end(self) -> None:
        """End it and any child it started (its process group); a second call finds nothing left."""
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait(timeout=10)


@pytest.fixture
def holder():
    made = _Holder()
    yield made
    made.end()


@pytest.fixture
def reader(tmp_path):
    home = tmp_path / "codex"
    made = interactive_turns._READERS["codex"]({"CODEX_HOME": str(home)}, None, tmp_path, 0.0)
    yield home, made
    bundled_interactive._CLAIMED.discard(made.session_id)


def _poll(made, group: int, now: float) -> bool:
    """One poll of the loop's reads, as `_Watch.poll` makes them while the client lives; whether the turn is over."""
    made.read(group)
    made.read_live(group, now)
    return made.quiet(now)


def test_codex_reader_claims_the_one_root_rollout_its_session_holds(reader, holder):
    home, made = reader
    root, path = _codex_rollout(home)
    holder.hold(path)
    made.read(holder.pid)

    assert (made.taken(), made.session_id, made.switched(), root in bundled_interactive._CLAIMED) == (
        True, root, False, True)


def test_codex_reader_two_roots_held_before_a_claim_have_left_the_session(reader, holder):
    home, made = reader
    holder.hold(_codex_rollout(home)[1], _codex_rollout(home)[1])
    made.read(holder.pid)

    assert (made.switched(), made.session_id) == (True, None)


def test_codex_reader_a_root_of_another_id_held_after_the_claim_has_left_the_session(reader, holder):
    home, made = reader
    holder.hold(_codex_rollout(home)[1])
    made.read(holder.pid)
    holder.hold(_codex_rollout(home)[1])
    made.read(holder.pid)

    assert made.switched() is True


def test_codex_reader_reads_only_the_processes_that_held_the_claim(reader, holder):
    """After the claim a later process of the session (a `codex` the agent ran as a tool, say) is not read, so the
    root it holds is not a switch."""
    home, made = reader
    holder.hold(_codex_rollout(home)[1])
    made.read(holder.pid)
    holder.hold(_codex_rollout(home)[1], child=True)
    made.read(holder.pid)

    assert made.switched() is False


def test_codex_reader_a_rollout_of_no_thread_of_the_session_is_logged_once_and_left_alone(reader, holder, caplog):
    home, made = reader
    _root, path = _codex_rollout(home)
    _foreign, other = _codex_rollout(home, session=str(uuid.uuid4()), ended=False)
    holder.hold(path, other)
    with caplog.at_level("WARNING", logger=interactive_turns.__name__):
        over = [_poll(made, holder.pid, now) for now in (0.0, 1.0, interactive_turns.QUIET_SEC)]

    assert (over, made.switched()) == ([False, False, True], False)
    assert sum(str(other.name) in record.getMessage() for record in caplog.records) == 1


def test_codex_reader_waits_for_every_held_thread_of_the_session_to_be_at_rest(reader, holder):
    home, made = reader
    root, path = _codex_rollout(home)
    _thread, child = _codex_rollout(home, session=root, ended=False)
    holder.hold(path, child)
    open_over = [_poll(made, holder.pid, now) for now in (0.0, 10.0)]
    _append(child, _codex_row("task_complete", turn_id="t1"))

    assert (open_over, _poll(made, holder.pid, 11.0), _poll(made, holder.pid, 11.0 + interactive_turns.QUIET_SEC)) \
        == ([False, False], False, True)


def test_codex_reader_waits_for_a_named_thread_to_be_held_and_at_rest(reader, holder):
    home, made = reader
    named = str(uuid.uuid4())
    root, path = _codex_rollout(home, names=(named,))
    holder.hold(path)
    unheld = [_poll(made, holder.pid, now) for now in (0.0, 10.0)]
    holder.hold(_codex_rollout(home, session=root, thread=named)[1])

    assert (unheld, _poll(made, holder.pid, 11.0), _poll(made, holder.pid, 11.0 + interactive_turns.QUIET_SEC)) \
        == ([False, False], False, True)


def test_codex_reader_waits_while_the_claimed_rollout_is_no_longer_held(reader, holder):
    home, made = reader
    holder.hold(_codex_rollout(home)[1])
    made.read(holder.pid)
    holder.end()

    assert [_poll(made, holder.pid, now) for now in (0.0, 10.0)] == [False, False]


def test_codex_reader_a_new_line_of_the_session_restarts_the_quiet_clock(reader, holder):
    home, made = reader
    _root, path = _codex_rollout(home)
    holder.hold(path)
    _poll(made, holder.pid, 0.0)
    _append(path, _codex_row("thread_settings_applied", thread_id=_root, thread_settings={}))   # allowlisted

    assert (_poll(made, holder.pid, 2.0), made.quiet(2.0 + interactive_turns.QUIET_SEC - 0.1),
            made.quiet(2.0 + interactive_turns.QUIET_SEC)) == (False, False, True)


def test_codex_reader_a_released_hold_restarts_the_quiet_clock(reader, holder):
    home, made = reader
    holder.hold(_codex_rollout(home)[1])
    _poll(made, holder.pid, 0.0)
    made.restart_quiet()        # what the loop does in a poll that finds a read-write client attached

    assert (_poll(made, holder.pid, 2.0), made.quiet(2.0 + interactive_turns.QUIET_SEC - 0.1),
            made.quiet(2.0 + interactive_turns.QUIET_SEC)) == (False, False, True)


@pytest.mark.parametrize("ended", [True, False])
def test_codex_reader_a_client_that_exited_had_ended_its_turn_by_its_rollouts(reader, holder, ended):
    home, made = reader
    holder.hold(_codex_rollout(home, ended=ended)[1])
    made.read(holder.pid)
    holder.end()
    made.read(holder.pid)

    assert made.ended_before_exit() is ended


# --- codex: processes, the operator and the record of a Codex call (plan T3.5; design N9 to N11) -------------------

CODEX_SERIAL = "(provider-result providers.codex :prompt prompts.serial :inputs (task reports)"


def _codex_kit(kits, mode: str, *, serial: str | None = None, **options):
    """The kit with one two-turn Codex map item in `mode`; with `serial`, the serial call is a two-turn Codex call
    in that mode (its stand-in is named `serial`)."""
    kit = kits(mode, clis=("codex",), serial=serial or "converse", **options)
    if serial is not None:
        source = (kit.ws / "main.orc").read_text()
        (kit.ws / "main.orc").write_text(source.replace(SERIAL, CODEX_SERIAL + " :delivery :two-turn"))
    return kit


@pytest.mark.parametrize("serial", [False, True], ids=["map", "serial"])
def test_codex_signal_ctrl_c_during_the_task_turn_exits_130_with_one_resume_line(kits, codex, serial):
    kit = _codex_kit(kits, "ok" if serial else "block", serial="block" if serial else None)
    process = start_cli(kit, *RUN, "--chat")
    _codex_turn_running(kit, codex, 2 if serial else 1)
    process.send_signal(signal.SIGINT)
    _stdout, stderr = process.communicate(timeout=60)

    assert process.returncode == 130, stderr
    assert len(resume_lines(stderr)) == 1
    assert (call_processes(kit), _no_server_left(kit)) == ([], True)


def test_codex_signal_three_in_a_row_leave_no_server_and_no_process(kits, codex):
    kit = _codex_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    _codex_turn_running(kit, codex)
    for _ in range(3):
        process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert process.returncode == 130
    _wait(lambda: call_processes(kit) == [], timeout=10)
    assert _no_server_left(kit)


def _codex_killed(kits, codex, *, serial: bool = False):
    """A `--chat` run SIGKILLed while its Codex call's turn is blocked: the client and its server live on."""
    kit = _codex_kit(kits, "ok" if serial else "block", serial="block" if serial else None)
    process = start_cli(kit, *RUN, "--chat")
    record = _codex_turn_running(kit, codex, 2 if serial else 1)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=30)
    return kit, record


def test_codex_kill_of_the_run_leaves_the_client_and_resume_refuses_with_its_lines(kits, codex):
    kit, record = _codex_killed(kits, codex)
    survivors = call_processes(kit)
    socket = str(_socket(record))

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert _server_alive(record) and survivors
    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    target = f"{record['reservation']['namespace']}:{interactive_turns.WINDOW}"
    assert any(line.split()[-5:] == ["-S", socket, "attach", "-t", target] for line in stderr.splitlines()), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", socket, "kill-server"]]


def test_codex_kill_then_invalidate_refuses_with_the_lines(kits, codex):
    kit, record = _codex_killed(kits, codex, serial=True)
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    first = next(row["identity"] for row in rows if row["record"] == "committed")

    code, _stdout, stderr = _run(kit, "invalidate", _run_dir(kit).name, first)

    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", str(_socket(record)), "kill-server"]]


def test_codex_kill_then_the_printed_kill_server_lets_resume_rerun_the_call_and_commit(kits, codex):
    kit, _record = _codex_killed(kits, codex)
    _code, _stdout, refused = _run(kit, "resume", _run_dir(kit).name)
    (command,) = _kill_server_line(refused)
    subprocess.run(command, check=True, timeout=10)
    _wait(lambda: call_processes(kit) == [], timeout=15)
    kit.plan({"item0": "ok", "serial": "converse"})

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert code == 0, stderr
    assert (kit.attempt_dir("item0").name, _committed(kit)) == (
        "attempt-2", ['"reviews/item0.md"', '"reviews/serial.md"'])


@pytest.mark.parametrize("mode, timeout, ended", [("ok", None, "idle"), ("block", 3, "timeout"),
                                                  ("exit_early", None, "client_exited"),
                                                  ("exit_unstarted", None, "not_taken")])
def test_codex_record_names_how_the_turn_ended(kits, mode, timeout, ended):
    """`session_switched` is read in the `/new` test above, `signal` below."""
    kit = _codex_kit(kits, mode, timeout=timeout)
    _run(kit, *RUN, "--chat")

    assert _turn_record(kit)["ended"] == ended


def test_codex_record_of_a_signal(kits, codex):
    kit = _codex_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    _codex_turn_running(kit, codex)
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert _turn_record(kit)["ended"] == "signal"


def test_codex_record_copies_the_claimed_rollout_at_hang_up_with_mode_0600(kits, codex):
    kit = _codex_kit(kits, "ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    (copy,) = kit.ws.glob(".orchestrate/runs/*/effects/**/session.jsonl")
    (store,) = [path for path in _rollouts(codex) if _meta_of(_rollouts(codex)[path])["id"] == _held_root(codex)]

    assert (copy.read_bytes(), oct(copy.stat().st_mode & 0o777)) == (store.read_bytes(), "0o600")


def test_codex_record_holds_the_claimed_id_its_counts_and_models_and_no_registry(kits, codex, monkeypatch,
                                                                                 transport_root):
    """A `/model` typed during the turn names the model of the turn a line typed after its end starts (inside the
    quiet window, made 6 s here so the line is sure to land in it)."""
    import threading
    kit = _codex_kit(kits, "block")
    monkeypatch.setattr(interactive_turns, "QUIET_SEC", 6.0)

    def type_in_the_terminal():
        _codex_turn_running(kit, codex)
        _send(_interactive(kit), "/model stand-in-other", "Enter")
        _wait(lambda: _kinds(next(iter(_roots(codex).values()))).count("thread_settings_applied") == 2)
        kit.release("item0")
        _wait(lambda: "task_complete" in _kinds(next(iter(_roots(codex).values()))))
        _send(_interactive(kit), "one more thing", "Enter")

    thread = threading.Thread(target=type_in_the_terminal)
    thread.start()
    try:
        assert _in_process(kit, monkeypatch, "--chat", "--quiet") == 0
    finally:
        thread.join(timeout=60)
    record = _turn_record(kit)

    assert sorted(record) == ["ended", "models", "peer", "schema_version", "session_id", "typed"]
    assert (record["session_id"], record["typed"], record["peer"], record["models"]) == (
        _contract_session(_argvs(kit, "item0")[1]), 1, 0, ["stand-in", "stand-in-other"])


def test_codex_record_of_a_turn_not_taken_has_no_session_id_and_no_copy(kits):
    kit = _codex_kit(kits, "exit_unstarted")
    assert _run(kit, *RUN, "--chat")[0] == 0

    assert (_turn_record(kit)["session_id"], list(kit.ws.glob(".orchestrate/runs/*/effects/**/session.jsonl"))) == (
        None, [])


def test_codex_reader_reads_a_named_thread_again_once_nobody_holds_it(reader, holder):
    """An end a sub-agent thread wrote in the last poll interval, after the client's processes had gone, is read."""
    home, made = reader
    named = str(uuid.uuid4())
    root, path = _codex_rollout(home, names=(named,))
    _thread, child = _codex_rollout(home, session=root, thread=named, ended=False)
    holder.hold(path, child)
    made.read(holder.pid)
    holder.end()
    _append(child, _codex_row("task_complete", turn_id="t1"))
    made.read(holder.pid)

    assert made.ended_before_exit() is True


def test_codex_reader_reads_the_claimed_rollout_again_once_nobody_holds_it(reader, holder):
    """The claimed rollout's end written after the client's processes had gone is read (a rule older than the
    session's other threads being read again)."""
    home, made = reader
    _root, path = _codex_rollout(home, ended=False)
    holder.hold(path)
    made.read(holder.pid)
    holder.end()
    _append(path, _codex_row("task_complete", turn_id="t1"))
    made.read(holder.pid)

    assert made.ended_before_exit() is True


def test_codex_reader_does_not_read_again_a_rollout_of_no_thread_of_the_session(reader, holder):
    """A rollout another process of the session held before the claim, and that is no thread of the claimed session,
    is not read once it is no longer held: its truncation does not fail the turn."""
    home, made = reader
    _root, path = _codex_rollout(home)
    _foreign, other = _codex_rollout(home, session=str(uuid.uuid4()), ended=False)
    holder.hold(path)
    holder.hold(other, child=True)          # a process of the session that does not hold the claimed rollout
    made.read(holder.pid)
    other.write_text("")

    assert [_poll(made, holder.pid, now) for now in (0.0, interactive_turns.QUIET_SEC)] == [False, True]


def test_codex_reader_a_rollout_held_before_a_claim_with_no_complete_line_counts_as_taken(reader, holder):
    """The client's session held a rollout, which may be the task's, so the call does not run the task again
    headless."""
    home, made = reader
    path = home / "sessions" / "2026" / "12" / "02" / f"rollout-2026-12-02T15-12-52-{uuid.uuid4()}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"type": "session_meta"')
    holder.hold(path)
    made.read(holder.pid)
    holder.end()
    made.read(holder.pid)

    assert (made.taken(), made.taken_after_end()) == (False, True)


def test_codex_reader_a_turn_ended_with_no_user_message_is_not_the_task_s(reader, holder):
    home, made = reader
    holder.hold(_codex_rollout(home, user=False)[1])

    assert [_poll(made, holder.pid, now) for now in (0.0, interactive_turns.QUIET_SEC + 1)] == [False, False]


@pytest.mark.parametrize("cli", ["claude", "codex"])
def test_record_of_a_store_the_facts_cannot_read_keeps_the_copy_and_how_the_turn_ended(
    kits, homes, codex, cli, monkeypatch, capsys
):
    """A line that is not JSON fails the attempt `interactive_store_unreadable` (unchanged) and still leaves the
    copy, byte for byte, and a record with the ending and the session id, without the counts the facts would give;
    `report` reads that record."""
    if cli == "codex":
        kit = kits("block", clis=(cli,))
        claimed_paths = []
        original_claim = bundled_interactive._CodexReader._claim

        def claim_then_garble(reader, holders):
            original_claim(reader, holders)
            if reader.session_id is not None and not claimed_paths:
                assert reader.path is not None
                with reader.path.open("ab") as store:
                    store.write(b"{not json\n")
                claimed_paths.append(reader.path)

        monkeypatch.setattr(bundled_interactive._CodexReader, "_claim", claim_then_garble)
        code = _in_process(kit, monkeypatch, "--chat")
        stderr = capsys.readouterr().err
        assert len(claimed_paths) == 1
    else:
        kit = kits("garbled", clis=(cli,))
        code, _stdout, stderr = _run(kit, *RUN, "--chat")
    record = _turn_record(kit)
    (copy,) = kit.ws.glob(".orchestrate/runs/*/effects/**/session.jsonl")
    (store,) = (homes.glob(f"projects/*/{record['session_id']}.jsonl") if cli == "claude"
                else [path for path in _rollouts(codex) if record["session_id"] in path.name])
    report_code, report, _err = _run(kit, "report", "--run-id", _run_dir(kit).name)

    assert (code, _failed(kit)) == (1, ["interactive_store_unreadable"]), stderr
    assert copy.read_bytes() == store.read_bytes()
    claude_only = ["registry"] if cli == "claude" else []
    assert sorted(record) == sorted(["schema_version", "ended", "session_id", *claude_only])
    assert record["ended"] == "interactive_store_unreadable"
    assert (report_code, "typed in the terminal" in report) == (0, False)


# --- second review (S1 to S6) -----------------------------------------------------------------------------------

def _claude_reader_of(tmp_path):
    """A Claude reader whose pinned session has a transcript, and that transcript."""
    session_id = str(uuid.uuid4())
    home = tmp_path / "claude"
    transcript = home / "projects" / "-work" / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({"type": "system", "subtype": "init"}) + "\n")
    return interactive_turns._ClaudeReader({"CLAUDE_CONFIG_DIR": str(home)}, session_id), transcript


@pytest.mark.parametrize("cli", ["claude", "codex"])
@pytest.mark.parametrize("change", ["removed", "unreadable"])
def test_record_of_a_store_file_gone_or_unreadable_at_the_copy_fails_store_unreadable(tmp_path, holder, monkeypatch,
                                                                                      cli, change):
    """The store file the record copies is gone, or cannot be read, when the client has ended with no error in
    flight: the attempt fails `interactive_store_unreadable`, and the turn's record is still written."""
    from orchestrator.workflow.workspace_files import WorkspaceFiles
    if cli == "claude":
        made, path = _claude_reader_of(tmp_path)
        monkeypatch.setattr(bundled_interactive, "claude_transcript", lambda env, session_id: path)  # found, then gone
    else:
        made = interactive_turns._READERS["codex"]({"CODEX_HOME": str(tmp_path / "codex")}, None, tmp_path, 0.0)
        _root, path = _codex_rollout(tmp_path / "codex")
        holder.hold(path)
        made.read(holder.pid)
        bundled_interactive._CLAIMED.discard(made.session_id)
    if change == "removed":
        path.unlink()
    else:
        path.chmod(0)
    (tmp_path / "attempt").mkdir()

    with pytest.raises(interactive_turns.InteractiveTurnError) as raised:
        interactive_turns._record(WorkspaceFiles(tmp_path / "attempt"), made, "idle")
    assert raised.value.code == "interactive_store_unreadable"
    assert json.loads((tmp_path / "attempt" / "interactive-turn.json").read_text())["ended"] == "idle"


@pytest.mark.parametrize("store", ["clean", "unrecognised_header"])
def test_codex_signal_during_the_client_start_leaves_no_server_and_its_records_by_the_store(
        kits, codex, monkeypatch, capsys, caplog, transport_root, store):
    """A run's signal while the adapter starts a Codex client ends the server and client (`_abandon_start`). With
    nothing held and nothing new in the store, nothing ran and no record is left; when the store cannot be looked in
    (a header it does not recognise), the start is taken as taken: the turn's record is left, ended `signal`, the
    store's failure is logged once, and the run still exits by its signal."""
    from orchestrator.providers import interactive_terminal as terminal
    from orchestrator.providers.control import RunSignal
    original = terminal._TmuxInteractiveTerminalBackend.start_pane

    def start_pane(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise RunSignal(signal.SIGINT)

    monkeypatch.setattr(terminal._TmuxInteractiveTerminalBackend, "start_pane", start_pane)
    if store == "unrecognised_header":
        _plant_recent_unknown_header(codex)
    kit = kits("block", clis=("codex",))
    with caplog.at_level("WARNING", logger=interactive_turns.__name__):
        code = _in_process(kit, monkeypatch, "--chat")
    capsys.readouterr()
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
    turn = path.parent / "interactive-turn.json"
    unreadable = [record for record in caplog.records if "interactive_store_unreadable" in record.getMessage()]

    assert (code, _no_server_left(kit)) == (130, True)
    _wait(lambda: call_processes(kit) == [], timeout=10)
    if store == "clean":
        assert (turn.exists(), unreadable) == (False, [])
    else:
        assert (json.loads(turn.read_text())["ended"], json.loads(turn.read_text())["session_id"], len(unreadable)) \
            == ("signal", None, 1)


def test_claude_reader_a_store_it_cannot_look_in_once_the_client_ended_is_unreadable(tmp_path):
    """Two transcripts named for the pinned id: the lookup fails, and the attempt's failure is
    `interactive_store_unreadable`, as Codex's is, not a bare store error."""
    made, transcript = _claude_reader_of(tmp_path)
    other = transcript.parent.parent / "-elsewhere" / transcript.name
    other.parent.mkdir()
    other.write_bytes(transcript.read_bytes())

    with pytest.raises(interactive_turns.InteractiveTurnError) as raised:
        made.taken_after_end()
    assert raised.value.code == "interactive_store_unreadable"


# --- agy: the `agy` client's task turn (plan T5.5; design AG1 to AG9) -----------------------------------------------
#
# The kit's `agy -i` is the `agy`-shaped TUI (`tests/fixtures/providers/fake_agy.py`, its `Tui`), writing its store
# under the scratch `HOME` of `homes`; the `agy` fixture seeds the conversation index the shape check reads. The row
# pins no id: the runtime claims the conversation whose presence lock the client's own process holds, and the contract
# launch is `-p` with `--conversation <id>`. Every run has a `:timeout-sec`, so a rule that never ends fails the test
# instead of hanging it.

AGY_ROW = ["--model", "stand-in", "--effort", "low", "--dangerously-skip-permissions", "-i"]
AGY_STATUS_NAMES = ["AGY_CLI_OSC7501", "AGY_CLI_OSC7501_MESSAGES"]
AGY_SCHEMA = ("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, status TEXT, "
              "not_fully_idle INTEGER, killed INTEGER, step_count INTEGER, last_user_input_step_index INTEGER, "
              "workspace_uris TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)")
NOTICE = re.compile(r"\[(interactive_status_\w+)\]")


def _agy_index(home: Path, schema: str) -> None:
    connection = sqlite3.connect(home / "conversation_summaries.db")
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(schema)
        connection.commit()
    finally:
        connection.close()


def _agy_kit(kits, mode: str, **options):
    options.setdefault("timeout", 40)
    return kits(mode, clis=("agy",), **options)


def _agy_log(kit, name: str = "item0") -> list[dict]:
    path = kit.control / f"agy-tui-{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _agy_keys(kit, name: str = "item0") -> list[str]:
    return [row["key"] for row in _agy_log(kit, name) if "key" in row]


def _agy_statuses(kit, name: str = "item0") -> list[str]:
    """The `state` (and `kind`) of each status the stand-in set, in order."""
    return [":".join(field for field in row["status"].split(":") if field.startswith(("state=", "kind=")))
            for row in _agy_log(kit, name) if "status" in row]


def _agy_held(agy: Path) -> list[str]:
    """The conversations that have a presence lock file: those whose lock a client of the stand-in held."""
    return sorted(path.stem for path in (agy / "presence").glob("*.lock"))


def _agy_labels(agy: Path, conversation: str) -> list[str]:
    path = agy / "brain" / conversation / ".system_generated" / "logs" / "transcript.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    return [row["type"] + ("+" + ",".join(call["name"] for call in row["tool_calls"]) if row.get("tool_calls") else "")
            for row in rows]


def _conversation_of(argv: list[str]) -> str:
    return argv[argv.index("--conversation") + 1]


def _filters(kit) -> list[int]:
    """Live status filters writing a file under the kit's workspace (their command line names it)."""
    found = []
    for entry in Path("/proc").iterdir():
        try:
            words = (entry / "cmdline").read_bytes().split(b"\0") if entry.name.isdigit() else []
        except OSError:
            continue
        if b"orchestrator.providers.native_store_agy" in words and any(str(kit.ws).encode() in w for w in words):
            found.append(int(entry.name))
    return found


def _agy_done(kit, keys: tuple[str, ...] = ()) -> None:
    """The stand-in received only `keys` (never one from the runtime) and ended; no process of the call, no server
    and no status filter is left."""
    assert _agy_keys(kit) == list(keys)
    assert all(any("end" in row for row in _agy_log(kit)) for _start in _agy_log(kit)[:1]), "the stand-in lives"
    assert (call_processes(kit), _filters(kit)) == ([], [])
    assert _no_server_left(kit)


def _agy_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if NOTICE.search(line)]


@pytest.mark.parametrize("mode", ["ok", "late_rows"])
def test_agy_launch_commits_what_a_run_without_chat_commits(kits, agy, mode):
    """`late_rows`: the index row and the input row land late, as the live CLI writes them."""
    plain, chat = _agy_kit(kits, "converse"), _agy_kit(kits, mode)
    assert _run(plain, *RUN)[0] == 0
    code, stdout, stderr = _run(chat, *RUN, "--chat")

    def record(kit):
        header = json.loads((_run_dir(kit) / "run.json").read_text())
        prompt = kit.sent_as_digested("item0").replace(_run_dir(kit).name.encode(), b"RUN")
        return header["program_digest"], _committed(kit), prompt

    assert code == 0, stderr
    assert record(plain) == record(chat)
    assert _codes(stdout + stderr) == [("interactive", "interactive")]
    _agy_done(chat)


def test_agy_launch_argv_is_the_row_and_the_contract_resumes_the_conversation_whose_lock_the_client_held(kits, agy):
    kit = _agy_kit(kits, "ok")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    tui, *contracts = _argvs(kit, "item0")
    tui_env, *contract_envs = [json.loads(line) for line in (kit.control / "envs-item0.jsonl").read_text().splitlines()]
    prompt = (kit.attempt_dir("item0") / "prompt.txt").read_text()
    (start,) = [row for row in _agy_log(kit) if "start" in row]

    assert code == 0, stderr
    assert tui[:-1] == [*AGY_ROW[:-1], "--settings", _agy_trusts(kit.ws / "reviews" / "item0"), "-i"]
    assert prompt.startswith(tui[-1]) and len(tui[-1]) < len(prompt)
    assert start["env"]["PATH"] == closed_path(kit.bin)
    assert (tui_env, contract_envs) == (AGY_STATUS_NAMES, [[]] * len(contracts))
    assert sorted(_interactive(kit)) == ["cli", "reservation", "schema_version"]
    assert contracts and {_conversation_of(argv) for argv in contracts} == set(_agy_held(agy))
    assert _turn_record(kit)["session_id"] == _agy_held(agy)[0]
    _agy_done(kit)


def _agy_trusts(directory: Path) -> str:
    """The `--settings` value that trusts `directory`, as an absolute real path, for the TUI's session only."""
    return json.dumps({"trustedWorkspaces": [os.path.realpath(directory)]})


def test_agy_serial_call_trusts_the_workspace_root_for_its_session_and_writes_no_settings(kits, agy):
    """A call with no `:workspace` is launched in the workspace root, which is what it trusts; the owner's
    `settings.json` (here the scratch home's) is not touched."""
    settings = agy / "settings.json"
    settings.write_text('{"trustedWorkspaces": ["/somewhere"]}\n')
    before = (settings.read_bytes(), settings.stat().st_mtime_ns)
    kit = _agy_serial_kit(kits, "ok", serial="ok")
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    tui = _argvs(kit, "serial")[0]

    assert code == 0, stderr
    assert tui[tui.index("--settings") + 1:tui.index("--settings") + 3] == [_agy_trusts(kit.ws), "-i"]
    assert _codes(stdout + stderr).count(("interactive", "interactive")) == 2
    assert (settings.read_bytes(), settings.stat().st_mtime_ns) == before


@pytest.mark.parametrize("name, real", [('it"em \\ 0', None), ("link0", "real0"), ("it#Sem#{pane_id}", None)],
                         ids=["quote_backslash_space", "symlink", "tmux_format"])
def test_agy_item_directory_is_trusted_as_its_absolute_real_path(kits, agy, name, real):
    """The value is JSON, so the CLI reads the directory back whatever its name holds; a directory reached through
    a link is passed as its real path, which is what the CLI's own working directory reads; the task stays last."""
    kit = _agy_kit(kits, "ok")
    if real is None:
        (kit.ws / "reviews" / name).mkdir()
    else:
        (kit.ws / "reviews" / real).mkdir()
        (kit.ws / "reviews" / name).symlink_to(real)
    inputs = json.loads((kit.ws / "inputs.json").read_text())
    inputs["items"][0]["dir"] = f"reviews/{name}"
    (kit.ws / "inputs.json").write_text(json.dumps(inputs))
    kit.plan({real or name: "ok", "serial": "converse"})       # the stand-in names itself by its real directory
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    tui = _argvs(kit, real or name)[0]
    trusted = json.loads(tui[tui.index("--settings") + 1])

    assert code == 0, stderr
    assert (trusted, tui[-2]) == ({"trustedWorkspaces": [str((kit.ws / "reviews" / (real or name)).resolve())]}, "-i")
    assert _codes(stdout + stderr) == [("interactive", "interactive")]


def test_agy_launch_ok_ends_on_a_done_with_its_msg_and_the_start_writes_no_notice(kits, agy):
    """The start's statuses (sign-in for a second, then idle) end nothing and stand too briefly for a notice; the
    turn ends on the done value, which carries `app` and `msg`."""
    kit = _agy_kit(kits, "ok")
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    record = _turn_record(kit)

    assert code == 0, stderr
    assert _agy_statuses(kit)[:2] == ["state=blocked:kind=auth", "state=idle"]
    assert (record["status"], record["index"]) == ({"state": "done", "kind": None},
                                                   {"status": "CASCADE_RUN_STATUS_IDLE", "not_fully_idle": 0})
    assert _agy_lines(stdout + stderr) == [] and _agy_lines("\n".join(_activity_lines(kit))) == []
    _agy_done(kit)


def test_agy_usage_of_an_interactive_attempt_is_incomplete(kits, agy):
    kit = _agy_kit(kits, "ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    usage = json.loads((kit.attempt_dir("item0") / "usage.json").read_text())

    assert (usage["complete"], usage["reason"]) == (False, "interactive_task_turn")


def test_agy_headless_with_its_reason_when_the_index_lacks_a_column_the_turn_reads(kits, homes):
    home = homes.parent / ".gemini" / "antigravity-cli"
    home.mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA.replace("not_fully_idle INTEGER, ", ""))
    kit = _agy_kit(kits, "ok")
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("open input", "interactive_store_unsupported")]
    assert (_interactive(kit), (kit.control / "tui-item0").exists()) == (None, False)


def _agy_index_held(home: Path) -> sqlite3.Connection:
    writer = sqlite3.connect(home / "conversation_summaries.db", check_same_thread=False)
    writer.execute("PRAGMA locking_mode=EXCLUSIVE")
    writer.execute("UPDATE conversation_summaries SET status = status")
    writer.commit()
    return writer


@pytest.mark.parametrize("held, reason", [(0.4, None), (3.0, "interactive_store_unsupported")],
                         ids=["shorter_than_the_wait", "longer_than_the_wait"])
def test_agy_check_before_the_start_waits_briefly_for_an_index_another_start_holds(agy, held, reason):
    """Items of one map start together, and another `agy` start may hold the index for a moment: the check waits
    about a second for it; an index it still cannot read sends the call to its non-interactive launch."""
    release = threading.Timer(held, _agy_index_held(agy).close)
    release.start()
    try:
        answered = interactive_turns._READERS["agy"].headless_reason({"HOME": str(agy.parents[1])}, 40)
    finally:
        release.join(timeout=10)

    assert answered == reason


def test_agy_headless_with_its_reason_when_the_index_cannot_be_read(kits, agy, monkeypatch, capsys, transport_root):
    kit = _agy_kit(kits, "ok")
    writer = _agy_index_held(agy)
    try:
        assert _in_process(kit, monkeypatch, "--chat") == 0
    finally:
        writer.close()
    out, err = capsys.readouterr()

    assert _codes(out + err) == [("open input", "interactive_store_unsupported")]
    assert (_interactive(kit), (kit.control / "tui-item0").exists()) == (None, False)


def test_agy_headless_with_its_reason_when_the_call_has_no_timeout(kits, agy):
    kit = _agy_kit(kits, "ok", timeout=None)
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("open input", "interactive_no_timeout")]
    assert (_interactive(kit), (kit.control / "tui-item0").exists()) == (None, False)


def test_agy_headless_under_a_spend_cap_with_interactive_capped_run(kits, agy):
    """A model the price table prices (the stand-in answers any): a Gemini model is refused by the cap before."""
    kit = _agy_kit(kits, "ok", model="claude-haiku-5-5")
    _code, stdout, stderr = _run(kit, *RUN, "--chat", "--max-cost-usd", "5")

    assert ("open input", "interactive_capped_run") in _codes(stdout + stderr), stderr
    assert _interactive(kit) is None


def test_agy_trust_dialog_runs_headless_long_before_the_grace_and_no_key_is_sent(kits, agy):
    kit = _agy_kit(kits, "trust")
    started = time.monotonic()
    code, stdout, stderr = _run(kit, *RUN, "--chat")
    lines = [line for line in (stdout + stderr).splitlines() if "interactive_task_not_taken" in line]

    assert code == 0, stderr
    assert time.monotonic() - started < interactive_turns.START_GRACE_SEC / 2
    assert _codes(stdout + stderr) == [("interactive", "interactive"), ("open input", "interactive_task_not_taken")]
    assert len(lines) == 1 and str(kit.ws / "reviews" / "item0") in lines[0]
    assert "--input-format" in _argvs(kit, "item0")[1]
    assert _committed(kit) == ['"reviews/item0.md"', '"reviews/serial.md"']
    _agy_done(kit)


def _done_to_end(kit) -> float:
    """Seconds from the first done the status filter recorded to the stand-in's end."""
    (status,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive-status.jsonl")
    done = next(row["time"] for row in map(json.loads, status.read_text().splitlines())
                if row.get("value", "").startswith("state=done"))
    return next(row["end"] for row in _agy_log(kit) if "end" in row) - done


def test_agy_quote_trust_after_the_claim_ends_nothing_and_commits(kits, agy):
    """The reply shows the dialog's sentence on the pane: the client is ended by the rule, after the quiet window,
    not on sight of the text."""
    kit = _agy_kit(kits, "quote_trust")
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _codes(stdout + stderr) == [("interactive", "interactive")]
    assert _done_to_end(kit) >= interactive_turns.QUIET_SEC
    _agy_done(kit)


@pytest.mark.parametrize("mode", ["exit_unstarted", "auth"])
def test_agy_not_taken_runs_headless(kits, agy, monkeypatch, capsys, transport_root, mode):
    """`auth` stands blocked for a sign-in, `exit_unstarted` exits first: neither claimed a conversation nor left one
    with an input, so the call runs its open-input task launch. `auth`'s line says that a sign-in is needed."""
    kit = _agy_kit(kits, mode)
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)

    assert _in_process(kit, monkeypatch, "--chat") == 0
    out, err = capsys.readouterr()
    (line,) = [line for line in (out + err).splitlines() if "interactive_task_not_taken" in line]
    assert _codes(out + err) == [("interactive", "interactive"), ("open input", "interactive_task_not_taken")]
    assert (interactive_turns.AGY_SIGN_IN in line) is (mode == "auth")
    assert "--input-format" in _argvs(kit, "item0")[1]
    _agy_done(kit)


@pytest.mark.parametrize("mode", ["no_lock", "child_lock"])
def test_agy_not_claimed_but_an_input_stored_in_the_directory_fails_client_exited(kits, agy, monkeypatch, capsys,
                                                                                  transport_root, mode):
    """No lock the client's own process holds, so nothing is claimed and the task is not taken in the runtime's
    sight; the check before a headless run finds the conversation with the input in the launch directory, so the
    attempt fails and nothing runs twice."""
    kit = _agy_kit(kits, mode)
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)

    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()
    assert (_failed(kit), len(_argvs(kit, "item0"))) == (["interactive_client_exited"], 1)


def test_agy_exit_early_fails_client_exited(kits, agy):
    kit = _agy_kit(kits, "exit_early")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (1, ["interactive_client_exited"], 1), stderr


# The end rule (AG3), pinned by when the client is hung up: the transcript of the claimed conversation shows whether
# the turn the stand-in starts itself (a `SYSTEM_MESSAGE` row, then its reply) ran before the hang-up.

OWN_TURN = ["SYSTEM_MESSAGE", "PLANNER_RESPONSE"]


@pytest.mark.parametrize("mode", ["bg_after_end", "reconciled", "timer", "subagent", "early_done", "index_replaced"])
def test_agy_end_waits_for_the_turn_the_session_starts_itself(kits, agy, mode):
    """`bg_after_end`, `timer`, `subagent`: the status reads working through the wait. `reconciled`: the row reads
    idle and fully idle through most of it, and the status holds the turn. `early_done`: the status reads done, and
    the row holds it. `index_replaced`: the old index file reads idle; the new one, which replaced it coherently (its
    old `-wal` and `-shm` removed with it) and is read after the inode changed, holds it."""
    kit = _agy_kit(kits, mode)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert _agy_labels(agy, _agy_held(agy)[0])[-2:] == OWN_TURN
    _agy_done(kit)


def test_agy_reader_a_transcript_rewritten_without_the_input_stays_taken(tmp_path):
    """The CLI rewrites the transcript shorter when it compacts it, and the rewrite need not keep the task's input
    row: the task stays taken, so a start grace that runs out later cannot send the task to a headless launch too."""
    home = tmp_path / ".gemini" / "antigravity-cli"
    (home / "conversations").mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA)
    reader = interactive_turns._READERS["agy"]({"HOME": str(tmp_path), "PATH": closed_path(tmp_path / "bin")}, None,
                                               tmp_path, 0.0)
    conversation = str(uuid.uuid4())
    transcript = home / "brain" / conversation / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("".join(json.dumps(row) + "\n" for row in (
        {"type": "USER_INPUT", "status": "DONE", "source": "USER_EXPLICIT"},
        {"type": "PLANNER_RESPONSE", "status": "DONE", "tool_calls": [{"name": "run_command", "args": {}}]})))
    reader.session_id, reader.index = conversation, bundled_interactive.AgyIndex(home)
    reader.status_path = tmp_path / "interactive-status.jsonl"
    childless = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])     # holds no lock
    try:
        reader.read(childless.pid)
        before = reader.taken()
        transcript.write_text(json.dumps({"type": "CHECKPOINT", "status": "DONE", "source": "SYSTEM"}) + "\n")
        reader.read(childless.pid)

        assert (before, reader.taken()) == (True, True)
    finally:
        childless.kill()
        childless.wait(timeout=10)
        reader.index.close()


REPLY = {"type": "PLANNER_RESPONSE", "status": "DONE"}
INDEX_AT_REST = ("CASCADE_RUN_STATUS_IDLE", 0)


USER_INPUT = {"type": "USER_INPUT", "status": "DONE", "source": "USER_EXPLICIT"}


def _agy_reader_at_rest(tmp_path: Path, statuses: list[dict], last: tuple[dict, ...] = (REPLY,),
                        index: tuple | None = INDEX_AT_REST, first: tuple[dict, ...] = (USER_INPUT,)):
    """A reader whose claimed conversation's transcript is the rows `first` (a user input) and `last`, whose index row
    reads `index` (`status`, `not_fully_idle`; None for no row), with `statuses` as the status filter's lines; read
    once over a parent holding no lock."""
    home = tmp_path / ".gemini" / "antigravity-cli"
    (home / "conversations").mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA)
    conversation = str(uuid.uuid4())
    connection = sqlite3.connect(home / "conversation_summaries.db")
    if index is not None:
        connection.execute("INSERT INTO conversation_summaries (conversation_id, status, not_fully_idle, "
                           "workspace_uris) VALUES (?, ?, ?, '[]')", (conversation, *index))
    connection.commit()
    connection.close()
    transcript = home / "brain" / conversation / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("".join(json.dumps(row) + "\n" for row in (*first, *last)))
    reader = interactive_turns._READERS["agy"]({"HOME": str(tmp_path), "PATH": closed_path(tmp_path / "bin")}, None,
                                               tmp_path, 0.0)
    reader.session_id, reader.index = conversation, bundled_interactive.AgyIndex(home)
    reader.status_path = tmp_path / "interactive-status.jsonl"
    reader.status_path.write_text("".join(json.dumps({"time": 0, **line}) + "\n" for line in statuses))
    childless = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        reader.read(childless.pid)
    finally:
        childless.kill()
        childless.wait(timeout=10)
        reader.index.close()
    return reader


DONE_VALUE = {"value": "state=done:app=antigravity:msg=VGFzayBjb21wbGV0ZQ=="}
IDLE_VALUE = {"value": "state=idle:app=antigravity"}


@pytest.mark.parametrize("statuses, over", [
    ([DONE_VALUE], True),
    ([DONE_VALUE, IDLE_VALUE], True),                     # a key typed at the prompt after the done
    ([{"value": "state=blocked:kind=auth:app=antigravity"}, IDLE_VALUE], False),      # the start: no done before
    ([], False),
    ([{"value": "state=working:app=antigravity"}], False),
    ([DONE_VALUE, {"value": "state=working:app=antigravity"}, IDLE_VALUE], False),
    ([DONE_VALUE, {"value": "state=blocked:kind=question:app=antigravity"}], False),
    ([DONE_VALUE, {"value": "state=failed:app=antigravity"}], False),
    ([DONE_VALUE, {"value": "app=antigravity"}], False),
    ([DONE_VALUE, {"too_long": True}], False)],
    ids=["done", "idle_after_done", "idle_without_done", "none", "working", "working_after_done", "blocked",
         "unknown_state", "no_state_field", "too_long"])
def test_agy_reader_the_status_says_done_when_the_last_state_that_is_not_idle_is_done(tmp_path, statuses, over):
    """Condition 1 of the end rule, over a transcript that ends on a reply and an index row at rest: read through the
    question a client that exited answers (whether its turn had ended)."""
    assert _agy_reader_at_rest(tmp_path, statuses).ended_before_exit() is over


@pytest.mark.parametrize("statuses, last", [([{"value": "state=working:app=antigravity"}], (REPLY,)),
                                            ([DONE_VALUE], ({**REPLY, "tool_calls": [{"name": "run_command"}]},))],
                         ids=["status_working", "transcript_on_a_tool_call"])
def test_agy_reader_an_index_replaced_under_a_stale_log_does_not_end_the_turn(tmp_path, statuses, last):
    """A stated limit of the held connection: an index file replaced while the old file's `-wal` and `-shm` stay
    under its name (the held connection keeps them) may be read through that stale log, so the reader may see the
    old row, here idle and fully idle, where the new file reads running. Only what is safe is asserted: the index is
    a witness, so such a read does not end the turn while the status or the transcript objects."""
    reader = _agy_reader_at_rest(tmp_path, statuses, last)
    index = reader.home / "conversation_summaries.db"
    reader.index = bundled_interactive.AgyIndex(reader.home)
    childless = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        _agy_set_row(index, reader.session_id, ("CASCADE_RUN_STATUS_RUNNING", 1))
        reader.read(childless.pid)                  # the held connection opens the old file
        _agy_set_row(index, reader.session_id, INDEX_AT_REST)       # its frames stay in the old log
        fresh = index.with_name("conversation_summaries.new")
        connection = sqlite3.connect(fresh)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(AGY_SCHEMA)
        connection.commit()
        connection.close()
        _agy_set_row(fresh, reader.session_id, ("CASCADE_RUN_STATUS_RUNNING", 1))
        os.replace(fresh, index)
        reader.read(childless.pid)

        assert reader.ended_before_exit() is False
    finally:
        childless.kill()
        childless.wait(timeout=10)
        reader.index.close()


def _agy_set_row(index: Path, conversation: str, row: tuple) -> None:
    connection = sqlite3.connect(index, timeout=5)
    try:
        connection.execute("INSERT INTO conversation_summaries (conversation_id, status, not_fully_idle, "
                           "workspace_uris) VALUES (?, ?, ?, '[]') ON CONFLICT(conversation_id) DO UPDATE SET "
                           "status = excluded.status, not_fully_idle = excluded.not_fully_idle", (conversation, *row))
        connection.commit()
    finally:
        connection.close()


CHECKPOINT_ROW = {"type": "CHECKPOINT", "status": "DONE", "source": "SYSTEM"}


def _agy_read_again(reader, rows: tuple[dict, ...]) -> None:
    """Rewrite the claimed transcript shorter, as the CLI's compaction does, and read once more."""
    transcript = reader.home / "brain" / reader.session_id / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.write_text("".join(json.dumps(row) + "\n" for row in rows))
    reader.index = bundled_interactive.AgyIndex(reader.home)
    childless = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        reader.read(childless.pid)
    finally:
        childless.kill()
        childless.wait(timeout=10)
        reader.index.close()


@pytest.mark.parametrize("after, over", [((CHECKPOINT_ROW, REPLY), True),
                                         ((CHECKPOINT_ROW, {**REPLY, "tool_calls": [{"name": "run_command"}]}), False),
                                         ((CHECKPOINT_ROW,), False)], ids=["reply", "tool_call", "checkpoint_only"])
def test_agy_reader_a_transcript_compacted_after_the_input_was_seen_ends_after_its_checkpoint(tmp_path, after, over):
    reader = _agy_reader_at_rest(tmp_path, [DONE_VALUE], ({**REPLY, "tool_calls": [{"name": "run_command"}]},))
    _agy_read_again(reader, after)

    assert reader.ended_before_exit() is over


def test_agy_reader_a_transcript_compacted_before_the_input_was_seen_ends_nothing(tmp_path):
    reader = _agy_reader_at_rest(tmp_path, [DONE_VALUE], (CHECKPOINT_ROW, REPLY), first=())

    assert (reader.taken(), reader.ended_before_exit()) == (False, False)


# The claim and condition 4 (AG2, AG7), at the reader, with a real pane piped into the status filter and a real
# `sh` wrapper whose one child holds presence locks, as the pane's wrapper and the CLI do.

LOCK_HOLDER = """import fcntl, os, sys
fds = [os.open(path, os.O_RDWR | os.O_CREAT, 0o600) for path in sys.argv[2:]]
for fd in fds:
    fcntl.flock(fd, fcntl.LOCK_EX)
open(sys.argv[1], "w").close()
sys.stdin.readline()
for fd in fds:
    os.close(fd)
open(sys.argv[1] + ".released", "w").close()
sys.stdin.readline()
"""


class _AgyLockHolder:
    """`sh` (whose pid is the reader's `group`) and its one child, a Python process holding `ids`' presence locks
    until `release`, then living on with none."""

    def __init__(self, home: Path, root: Path, *ids: str) -> None:
        (home / "presence").mkdir(parents=True, exist_ok=True)
        self.ready = root / f"held-{uuid.uuid4().hex}"
        self.process = subprocess.Popen(
            ["sh", "-c", '"$@"; true', "sh", sys.executable, "-c", LOCK_HOLDER, str(self.ready),
             *(str(home / "presence" / f"{held}.lock") for held in ids)], stdin=subprocess.PIPE, text=True)
        _wait(self.ready.exists, timeout=10)

    @property
    def group(self) -> int:
        return self.process.pid

    def release(self) -> None:
        self.process.stdin.write("\n")
        self.process.stdin.flush()
        _wait(Path(f"{self.ready}.released").exists, timeout=10)

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=10)


@pytest.fixture
def agy_live(tmp_path):
    """A reader of a scratch `agy` home told a real pane (running `sleep`, in a private tmux server), and a factory of
    lock holders; the store's files are the test's to write."""
    short = Path(tempfile.mkdtemp(prefix="agl-"))
    socket = short / "s"
    subprocess.run(["tmux", "-S", str(socket), "-f", "/dev/null", "new-session", "-d", "-s", "t", "sleep", "300"],
                   check=True, timeout=10)
    target = subprocess.run(["tmux", "-S", str(socket), "display-message", "-p", "-t", "t", "#{pane_id}"],
                            capture_output=True, text=True, check=True, timeout=10).stdout.strip()
    home = tmp_path / ".gemini" / "antigravity-cli"
    (home / "conversations").mkdir(parents=True)
    _agy_index(home, AGY_SCHEMA)
    holders: list[_AgyLockHolder] = []
    reader = interactive_turns._READERS["agy"]({"HOME": str(tmp_path), "PATH": closed_path(tmp_path / "bin")}, None,
                                               tmp_path, 0.0)
    notes: list[str] = []
    reader.started(SimpleNamespace(socket_path=socket, target=target), tmp_path, notes.append, notes.append)
    live = SimpleNamespace(reader=reader, home=home, notes=notes,
                           hold=lambda *ids: holders.append(_AgyLockHolder(home, short, *ids)) or holders[-1])
    yield live
    for holder in holders:
        holder.close()
    if reader.index is not None:
        reader.index.close()
    subprocess.run(["tmux", "-S", str(socket), "kill-server"], capture_output=True, timeout=10)
    shutil.rmtree(short, ignore_errors=True)


def _agy_conversation_at_rest(home: Path, root: Path) -> str:
    """A new conversation whose transcript ends on a reply and whose index row is at rest, and a done status."""
    conversation = str(uuid.uuid4())
    (home / "conversations" / f"{conversation}.db").write_text("{}\n")
    _agy_set_row(home / "conversation_summaries.db", conversation, INDEX_AT_REST)
    transcript = home / "brain" / conversation / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("".join(json.dumps(row) + "\n" for row in (USER_INPUT, REPLY)))
    (root / "interactive-status.jsonl").write_text(json.dumps({"time": 0, **DONE_VALUE}) + "\n")
    return conversation


def test_agy_reader_a_claimed_client_that_no_longer_holds_its_lock_keeps_the_turn_open(agy_live, tmp_path):
    """Condition 4: the turn is over only while the client's process holds `C`'s lock; with no lock held (a client
    that decides nothing for the moment) the quiet window does not run."""
    conversation = _agy_conversation_at_rest(agy_live.home, tmp_path)
    holder = agy_live.hold(conversation)
    reader, start = agy_live.reader, 1000.0
    reader.read(holder.group)
    reader.read_live(holder.group, start)
    held = reader.quiet(start + interactive_turns.QUIET_SEC)
    holder.release()
    reader.read(holder.group)
    reader.read_live(holder.group, start + 10)

    assert (reader.session_id, held, reader.quiet(start + 10 + interactive_turns.QUIET_SEC), reader.switched()) == (
        conversation, True, False, False)


def test_agy_reader_two_new_conversations_held_at_the_claim_fail_session_ambiguous(agy_live, tmp_path):
    first, second = (_agy_conversation_at_rest(agy_live.home, tmp_path) for _ in range(2))
    holder = agy_live.hold(first, second)

    with pytest.raises(interactive_turns.InteractiveTurnError) as raised:
        agy_live.reader.read(holder.group)
    assert (raised.value.code, agy_live.reader.session_id) == ("interactive_session_ambiguous", None)


def test_agy_reader_a_conversation_that_existed_before_the_start_is_not_claimed(agy_live, tmp_path):
    """The listing is taken before the start: a conversation already there is never the call's, whoever holds it."""
    conversation = _agy_conversation_at_rest(agy_live.home, tmp_path)
    reader = type(agy_live.reader)(agy_live.reader.env, None, tmp_path, 0.0)       # its listing names it
    reader.started(agy_live.reader.pane, tmp_path, agy_live.notes.append, agy_live.notes.append)
    holder = agy_live.hold(conversation)
    reader.read(holder.group)

    assert (reader.session_id, reader.taken()) == (None, False)


def _call(name: str) -> dict:
    return {"name": name, "args": {}}


@pytest.mark.parametrize("last, index, over", [
    ((REPLY,), INDEX_AT_REST, True),
    (({**REPLY, "tool_calls": [_call("run_command")]}, {"type": "GENERIC", "status": "DONE", "source": "MODEL"}),
     INDEX_AT_REST, False),
    (({**REPLY, "tool_calls": [_call("finish")]}, {"type": "GENERIC", "status": "DONE", "source": "MODEL"}),
     INDEX_AT_REST, True),
    ((REPLY, {"type": "SYSTEM_MESSAGE", "status": "DONE", "source": "SYSTEM"}), INDEX_AT_REST, False),
    ((), INDEX_AT_REST, False),
    ((REPLY,), ("CASCADE_RUN_STATUS_IDLE", 1), False),
    ((REPLY,), ("CASCADE_RUN_STATUS_RUNNING", 0), False),
    ((REPLY,), None, False)],
    ids=["reply", "tool_row", "finish", "system_row", "input_only", "not_fully_idle", "running", "no_row"])
def test_agy_reader_the_transcript_and_the_index_are_witnesses_that_keep_a_done_turn_open(tmp_path, last, index,
                                                                                           over):
    """Conditions 2 and 3 of the end rule, with the status done: the transcript must end on a reply (or a `finish`
    call and its result) and the index row read idle and fully idle."""
    assert _agy_reader_at_rest(tmp_path, [DONE_VALUE], last, index).ended_before_exit() is over


def test_agy_end_does_not_wait_for_a_daemon(kits, agy):
    kit = _agy_kit(kits, "daemon")
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    daemons = [pid for pid in call_processes(kit) if b"time.sleep(300)" in Path(f"/proc/{pid}/cmdline").read_bytes()]
    try:
        assert code == 0, stderr
        assert len(daemons) == 1, "the stand-in's daemon is still running"
        assert _agy_labels(agy, _agy_held(agy)[0])[-1] == "PLANNER_RESPONSE"
    finally:
        for pid in daemons:
            os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize("mode, last", [("written_done", ["GENERIC", "PLANNER_RESPONSE"]),
                                        ("queued", ["USER_INPUT", "PLANNER_RESPONSE"]),
                                        ("compacted", ["CHECKPOINT", "PLANNER_RESPONSE"]),
                                        ("finish", ["PLANNER_RESPONSE+finish", "GENERIC"])])
def test_agy_end_after_the_turns_last_step(kits, agy, mode, last):
    """`written_done`: a done value another process writes to the pane during a tool step ends nothing. `queued`:
    the queued line's turn runs before the end. `compacted` and `finish` end after their turn."""
    kit = _agy_kit(kits, mode)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")
    labels = _agy_labels(agy, _agy_held(agy)[0])

    assert code == 0, stderr
    assert labels[-2:] == last
    assert labels.count("USER_INPUT") == {"queued": 2, "compacted": 0}.get(mode, 1)     # compacted: rewritten away
    _agy_done(kit)


@pytest.mark.parametrize("mode", ["bg_never", "no_status", "unknown_state", "question", "no_row"])
def test_agy_end_waits_until_the_timeout(kits, agy, mode):
    kit = _agy_kit(kits, mode, timeout=10)
    code, _stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 1, stderr
    assert (_failed(kit), len(_argvs(kit, "item0"))) == (["provider_timeout"], 1)
    assert _agy_labels(agy, _agy_held(agy)[0])[-1].startswith("PLANNER_RESPONSE") or mode == "question"
    _agy_done(kit)


def _wait_status(kit, state: str, timeout: float = 30, name: str = "item0") -> None:
    _wait(lambda: f"state={state}" in _agy_statuses(kit, name), timeout=timeout)


def _kill_filters(kit) -> None:
    _wait(lambda: _filters(kit) != [])
    for pid in _filters(kit):
        os.kill(pid, signal.SIGKILL)


def test_agy_end_waits_until_the_timeout_once_the_status_filter_is_killed(kits, agy):
    """`early_done`: the filter is killed after it recorded the done while the row holds the turn; the turn the
    stand-in then starts, and its end, are never recorded, so the status is unknown and the call waits for its
    timeout, though every other condition holds once that turn has ended."""
    kit = _agy_kit(kits, "early_done", timeout=14)
    process = start_cli(kit, *RUN, "--chat")
    try:
        _wait_status(kit, "done")
        _kill_filters(kit)
        _stdout, stderr = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert (process.returncode, _failed(kit)) == (1, ["provider_timeout"]), stderr
    assert _agy_labels(agy, _agy_held(agy)[0])[-2:] == OWN_TURN


@pytest.mark.parametrize("mode, code, named", [("no_status", "interactive_status_unseen", None),
                                               ("question", "interactive_status_blocked", "question"),
                                               ("unknown_state", "interactive_status_unknown", "stand-in-unknown"),
                                               ("early_done", "interactive_status_held", "index"),
                                               ("filter_killed", "interactive_status_unpiped", None)])
def test_agy_notice_of_a_stalled_rule_is_one_line_to_activity_and_one_to_the_console(kits, agy, monkeypatch, capsys,
                                                                                     transport_root, mode, code,
                                                                                     named):
    import threading
    kit = _agy_kit(kits, "block" if mode == "filter_killed" else mode, timeout=9)
    monkeypatch.setattr(interactive_turns, "NOTICE_SEC", 2.0)
    killer = threading.Thread(target=lambda: (_wait_status(kit, "working"), _kill_filters(kit),
                                              kit.release("item0")) if mode == "filter_killed" else None)
    killer.start()
    try:
        _in_process(kit, monkeypatch, "--chat")
    finally:
        killer.join(timeout=60)
    out, err = capsys.readouterr()
    console, activity = _agy_lines(out + err), _agy_lines("\n".join(_activity_lines(kit)))

    assert [NOTICE.search(line).group(1) for line in console] == [code]
    assert [NOTICE.search(line).group(1) for line in activity] == [code]
    assert named is None or named in activity[0]


@pytest.mark.parametrize("submitted", [False, True], ids=["key_only", "key_and_line"])
def test_agy_typing_after_the_done(kits, agy, monkeypatch, transport_root, submitted):
    """Sent once the turn's done stands, inside the quiet window (made 6 s here): a key alone turns the status to
    `idle`, which still ends the turn; a submitted line turns it to `working`, and the client is hung up only after
    that turn's end."""
    import threading
    kit = _agy_kit(kits, "ok", timeout=40)
    monkeypatch.setattr(interactive_turns, "QUIET_SEC", 6.0)

    def type_after_the_done():
        _wait_status(kit, "done")
        _send(_interactive(kit), *(["more", "Enter"] if submitted else ["x"]))

    thread = threading.Thread(target=type_after_the_done)
    thread.start()
    try:
        assert _in_process(kit, monkeypatch, "--chat", "--quiet") == 0
    finally:
        thread.join(timeout=60)

    labels = _agy_labels(agy, _agy_held(agy)[0])
    assert _agy_statuses(kit)[-1] == ("state=done" if submitted else "state=idle")
    assert (labels.count("USER_INPUT"), labels[-1], len(_argvs(kit, "item0"))) == (
        2 if submitted else 1, "PLANNER_RESPONSE", 2)


@pytest.mark.parametrize("read_only", [False, True], ids=["read_write", "read_only"])
def test_agy_hold_by_a_read_write_client_until_it_detaches(kits, agy, read_only):
    kit = _agy_kit(kits, "ok")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        _wait(lambda: _interactive(kit) is not None)
        record = _interactive(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == [str(int(read_only))])
        _wait_status(kit, "done")
        time.sleep(interactive_turns.QUIET_SEC + 3)
        contracted = len(_argvs(kit, "item0")) > 1

        assert contracted is read_only
        client.terminate()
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


def test_agy_switch_by_a_typed_fork_fails_interactive_session_switched(kits, agy):
    kit = _agy_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    try:
        _wait_status(kit, "working")
        _send(_interactive(kit), "/fork", "Enter")
        _wait(lambda: "/" in _agy_keys(kit))
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert (process.returncode, _failed(kit)) == (1, ["interactive_session_switched"]), stderr
    assert (len(_argvs(kit, "item0")), len(_agy_held(agy))) == (1, 2)       # the source is not resumed
    assert _turn_record(kit)["ended"] == "session_switched"


def test_agy_two_items_in_one_directory_with_one_prompt_each_resume_their_own_conversation(kits, agy):
    """Two runs in two workspaces started together, the second's item directory a link to the first's: one launch
    directory, one prompt, two clients, each claiming the conversation its own process holds."""
    first, second = _agy_kit(kits, "ok"), _agy_kit(kits, "ok")
    (second.ws / "reviews" / "item0").rmdir()
    (second.ws / "reviews" / "item0").symlink_to(first.ws / "reviews" / "item0")
    processes = [start_cli(kit, *RUN, "--chat") for kit in (first, second)]
    outcomes = [(process.communicate(timeout=180)[1], process.returncode) for process in processes]
    resumed = [_conversation_of(_argvs(kit, "item0")[1]) for kit in (first, second)]

    assert [code for _stderr, code in outcomes] == [0, 0], outcomes
    assert sorted(resumed) == _agy_held(agy) and len(set(resumed)) == 2
    assert [_turn_record(kit)["session_id"] for kit in (first, second)] == resumed


def test_agy_map_item_in_an_untrusted_directory_runs_headless_and_the_other_interactive(kits, agy):
    kit = kits("ok", clis=("agy", "agy"), timeout=40)
    kit.plan({"item0": "trust", "item1": "ok", "serial": "converse"})
    code, stdout, stderr = _run(kit, *RUN, "--chat")

    assert code == 0, stderr
    assert sorted(_codes(stdout + stderr)) == [("interactive", "interactive"), ("interactive", "interactive"),
                                               ("open input", "interactive_task_not_taken")]
    assert ("--input-format" in _argvs(kit, "item0")[1], _conversation_of(_argvs(kit, "item1")[1])) == (
        True, _agy_held(agy)[0])


# --- agy: processes, the operator and the record (plan T5.6; design AG9, AG10, AG12) --------------------------------
#
# T1.6 to T1.8's cases for an `agy` call. Every ending is checked for what it leaves: no process carrying the call's
# result locator, no status filter and no tmux server.

AGY_SERIAL = "(provider-result providers.agy :prompt prompts.serial :inputs (task reports)"


def _agy_serial_kit(kits, mode: str, *, serial: str | None = None, **options):
    """The kit with one two-turn `agy` map item in `mode`; with `serial`, the serial call is a two-turn `agy` call
    in that mode (its stand-in is named `serial`)."""
    options.setdefault("timeout", 60)
    kit = kits(mode, clis=("agy",), serial=serial or "converse", **options)
    if serial is not None:
        source = (kit.ws / "main.orc").read_text()
        (kit.ws / "main.orc").write_text(source.replace(SERIAL, AGY_SERIAL + " :delivery :two-turn"))
    return kit


def _agy_turn_running(kit, name: str = "item0", count: int = 1) -> dict:
    """The latest interactive record, of `count`, once the call `name`'s client has taken the task (it reads
    working)."""
    _wait(lambda: _interactive(kit, count) is not None and "state=working" in _agy_statuses(kit, name))
    return _interactive(kit, count)


def _agy_left(kit) -> tuple[list[int], list[int], bool]:
    """What an ending leaves: call processes, status filters, and whether every server is gone."""
    return call_processes(kit), _filters(kit), _no_server_left(kit)


@pytest.mark.parametrize("serial", [False, True], ids=["map", "serial"])
def test_agy_signal_ctrl_c_during_the_task_turn_exits_130_with_one_resume_line(kits, agy, serial):
    kit = _agy_serial_kit(kits, "ok" if serial else "block", serial="block" if serial else None)
    process = start_cli(kit, *RUN, "--chat")
    _agy_turn_running(kit, "serial" if serial else "item0", 2 if serial else 1)
    process.send_signal(signal.SIGINT)
    _stdout, stderr = process.communicate(timeout=60)

    assert process.returncode == 130, stderr
    assert len(resume_lines(stderr)) == 1
    _wait(lambda: _agy_left(kit) == ([], [], True), timeout=10)
    assert _agy_keys(kit, "serial" if serial else "item0") == []


def test_agy_signal_three_in_a_row_leave_no_server_no_filter_and_no_process(kits, agy):
    kit = _agy_serial_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    _agy_turn_running(kit)
    for _ in range(3):
        process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert process.returncode == 130
    _wait(lambda: _agy_left(kit) == ([], [], True), timeout=10)


def _agy_killed(kits, *, serial: bool = False):
    """A `--chat` run SIGKILLed while its `agy` call's turn is blocked: the client, its server and its status filter
    live on."""
    kit = _agy_serial_kit(kits, "ok" if serial else "block", serial="block" if serial else None)
    process = start_cli(kit, *RUN, "--chat")
    record = _agy_turn_running(kit, "serial" if serial else "item0", 2 if serial else 1)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=30)
    return kit, record


def test_agy_kill_of_the_run_leaves_the_client_and_resume_refuses_with_its_lines(kits, agy):
    kit, record = _agy_killed(kits)
    survivors, filters = call_processes(kit), _filters(kit)
    socket = str(_socket(record))

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)

    assert _server_alive(record) and survivors and filters
    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    target = f"{record['reservation']['namespace']}:{interactive_turns.WINDOW}"
    assert any(line.split()[-5:] == ["-S", socket, "attach", "-t", target] for line in stderr.splitlines()), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", socket, "kill-server"]]


def test_agy_kill_then_invalidate_refuses_with_the_lines(kits, agy):
    kit, record = _agy_killed(kits, serial=True)
    rows = [json.loads(line) for line in (_run_dir(kit) / "memo.jsonl").read_text().splitlines()]
    first = next(row["identity"] for row in rows if row["record"] == "committed")

    code, _stdout, stderr = _run(kit, "invalidate", _run_dir(kit).name, first)

    assert (code, "[resume_attempt_process_alive]" in stderr) == (2, True), stderr
    assert _kill_server_line(stderr) == [["tmux", "-S", str(_socket(record)), "kill-server"]]


def test_agy_kill_then_the_printed_kill_server_lets_resume_rerun_the_call_in_a_new_conversation(kits, agy):
    kit, _record = _agy_killed(kits)
    (first,) = _agy_held(agy)
    _code, _stdout, refused = _run(kit, "resume", _run_dir(kit).name)
    (command,) = _kill_server_line(refused)
    subprocess.run(command, check=True, timeout=10)
    _wait(lambda: _agy_left(kit) == ([], [], True), timeout=15)
    kit.plan({"item0": "ok", "serial": "converse"})

    code, _stdout, stderr = _run(kit, "resume", _run_dir(kit).name)
    contract = _argvs(kit, "item0")[-1]

    assert code == 0, stderr
    assert (kit.attempt_dir("item0").name, _committed(kit)) == (
        "attempt-2", ['"reviews/item0.md"', '"reviews/serial.md"'])
    assert _conversation_of(contract) != first          # the printed `resume` has no flag: headless, a new one


def test_agy_daemon_outlives_a_turn_ended_by_its_timeout_carrying_the_attempts_locator(kits, agy):
    """`daemon`, held by an attached terminal until the call's timeout: the hang-up ends the client's process group,
    its server and its status filter, not the stand-in's child in a session of its own, which still carries the
    attempt's result locator (the question plan task T5.8 answers from stage C): the scan `resume`'s refusal uses
    (`attempt_processes`) names its pid. The test ends it. Whether `resume` refuses is not asserted: the attempt failed
    (`provider_timeout`), and the refusal as built covers pending attempts only (reported for a ruling)."""
    from orchestrator.workflow.evaluated.attempt_processes import attempt_processes
    kit = _agy_serial_kit(kits, "daemon", timeout=10)
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _agy_turn_running(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        process.communicate(timeout=60)
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
            os.close(primary)
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    daemons = [pid for pid in call_processes(kit) if b"time.sleep(300)" in Path(f"/proc/{pid}/cmdline").read_bytes()]
    try:
        (record_path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json")
        attempt = record_path.parent.relative_to(_run_dir(kit)).as_posix()

        assert (process.returncode, _failed(kit), _turn_record(kit)["ended"]) == (1, ["provider_timeout"], "timeout")
        assert (len(daemons), _filters(kit), _no_server_left(kit)) == (1, [], True)
        assert attempt_processes(_run_dir(kit).name, [attempt]) == {attempt: daemons}
    finally:
        for pid in daemons:
            os.kill(pid, signal.SIGKILL)


def test_agy_typed_line_during_the_turn_is_a_further_turn_the_contract_waits_for(kits, agy):
    kit = _agy_serial_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _agy_turn_running(kit)
        _send(record, "go on with the review", "Enter")
        _wait(lambda: "\r" in _agy_keys(kit) or "\n" in _agy_keys(kit))
        kit.release("item0")
        _stdout, stderr = process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    labels = _agy_labels(agy, _agy_held(agy)[0])

    assert process.returncode == 0, stderr
    assert (labels.count("USER_INPUT"), labels[-1], len(_argvs(kit, "item0"))) == (2, "PLANNER_RESPONSE", 2)
    assert _turn_record(kit)["typed"] == 1


def test_agy_switch_by_a_typed_fork_with_a_read_write_client_attached_fails_only_once_it_detaches(kits, agy):
    kit = _agy_serial_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _agy_turn_running(kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _send(record, "/fork", "Enter")
        kit.release("item0")
        _wait(lambda: len(_agy_held(agy)) == 2)
        time.sleep(interactive_turns.QUIET_SEC + 1)
        assert (process.poll(), _server_alive(record)) == (None, True), "the turn ended under a read-write terminal"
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

    assert (process.returncode, _failed(kit), len(_argvs(kit, "item0"))) == (
        1, ["interactive_session_switched"], 1), stderr
    assert _turn_record(kit)["ended"] == "session_switched"
    assert _agy_left(kit) == ([], [], True)


@pytest.mark.parametrize("mode, timeout, ended", [("ok", 60, "idle"), ("block", 4, "timeout"),
                                                  ("exit_early", 60, "client_exited"),
                                                  ("exit_unstarted", 60, "not_taken"), ("trust", 60, "not_taken")])
def test_agy_record_names_how_the_turn_ended(kits, agy, mode, timeout, ended):
    """`signal` is read below, `session_switched` in the `/fork` tests above."""
    kit = _agy_serial_kit(kits, mode, timeout=timeout)
    _run(kit, *RUN, "--chat")

    assert _turn_record(kit)["ended"] == ended
    assert _agy_left(kit) == ([], [], True)


def test_agy_record_of_a_signal(kits, agy):
    kit = _agy_serial_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    _agy_turn_running(kit)
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=60)

    assert _turn_record(kit)["ended"] == "signal"


def test_agy_record_copies_the_full_transcript_at_hang_up_with_mode_0600_and_no_database(kits, agy):
    """`compacted` rewrites `transcript.jsonl` shorter and leaves `transcript_full.jsonl` whole: the copy is the
    latter."""
    kit = _agy_serial_kit(kits, "compacted")
    assert _run(kit, *RUN, "--chat")[0] == 0
    record = _turn_record(kit)
    logs = agy / "brain" / record["session_id"] / ".system_generated" / "logs"
    (copy,) = kit.ws.glob(".orchestrate/runs/*/effects/**/session.jsonl")

    assert (copy.read_bytes(), oct(copy.stat().st_mode & 0o777)) == ((logs / "transcript_full.jsonl").read_bytes(),
                                                                     "0o600")
    assert copy.read_bytes() != (logs / "transcript.jsonl").read_bytes()
    assert not [path for path in copy.parent.rglob("*") if path.suffix == ".db" or path.name.endswith(("-wal", "-shm"))]


def test_agy_record_holds_its_facts(kits, agy):
    kit = _agy_serial_kit(kits, "ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    record = _turn_record(kit)

    assert record == {"schema_version": "interactive_turn.v1", "ended": "idle", "session_id": _agy_held(agy)[0],
                      "typed": 0, "peer": 0, "models": ["stand-in"], "status": {"state": "done", "kind": None},
                      "index": {"status": "CASCADE_RUN_STATUS_IDLE", "not_fully_idle": 0}, "agy_version": "1.5.20"}


def test_agy_status_file_holds_the_statuses_and_no_other_pane_output(kits, agy):
    """Every line is a status the stand-in set (the pipe attaches after the start, so the first may be missed), in
    order, with nothing of the screen it drew."""
    kit = _agy_serial_kit(kits, "ok")
    assert _run(kit, *RUN, "--chat")[0] == 0
    (path,) = kit.ws.glob(".orchestrate/runs/*/effects/**/interactive-status.jsonl")
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    own = [row["status"] for row in _agy_log(kit) if "status" in row]

    assert all(sorted(line) == ["time", "value"] for line in lines)
    values = [line["value"] for line in lines]
    assert values and values == own[len(own) - len(values):]
    assert oct(path.stat().st_mode & 0o777) == "0o600"


# --- agy: the review's findings (F1 to F5) and its smaller items ----------------------------------------------------


def test_agy_reader_a_claimed_conversation_with_no_input_yet_counts_as_taken_once_the_client_ended(agy_live):
    """F1: the lock comes about half a second before the prompt is stored, and rows land up to 3 s late: a claimed
    conversation may hold the task, so the check before a headless run answers taken."""
    conversation = str(uuid.uuid4())
    (agy_live.home / "conversations" / f"{conversation}.db").write_text("{}\n")
    holder = agy_live.hold(conversation)
    agy_live.reader.read(holder.group)

    assert (agy_live.reader.session_id, agy_live.reader.taken(), agy_live.reader.taken_after_end()) == (
        conversation, False, True)


def test_agy_claimed_with_no_input_stored_fails_client_exited(kits, agy, monkeypatch, capsys, transport_root):
    """`no_prompt` holds its conversation's lock and stores no input: claimed, so the task may have reached the model,
    and the call does not run it again headless."""
    kit = _agy_kit(kits, "no_prompt")
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)

    assert _in_process(kit, monkeypatch, "--chat") == 1
    capsys.readouterr()
    assert (_failed(kit), len(_argvs(kit, "item0"))) == (["interactive_client_exited"], 1)


def test_agy_late_rows_client_ended_after_the_claim_before_its_input_landed_fails_client_exited(kits, agy):
    kit = _agy_kit(kits, "late_rows")
    process = start_cli(kit, *RUN, "--chat")
    try:
        _wait(lambda: _agy_held(agy) != [])
        time.sleep(1.5)         # claimed by now (a poll each 0.5 s); the input row lands 3 s after the lock
        (start,) = [row for row in _agy_log(kit) if "start" in row]
        os.kill(start["pid"], signal.SIGTERM)
        _stdout, stderr = process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)

    assert (process.returncode, _failed(kit), len(_argvs(kit, "item0"))) == (1, ["interactive_client_exited"], 1), \
        stderr
    assert not list(agy.glob("brain/*/.system_generated/logs/transcript.jsonl"))       # the input had not landed


def test_agy_check_before_a_headless_run_under_a_locked_index_fails_store_unreadable(kits, agy, monkeypatch, capsys,
                                                                                    transport_root):
    """F2: `no_lock` stores its input and holds no lock, so nothing is claimed; a writer then holds the index in
    exclusive locking mode, so the check cannot read the new conversation's row: the call fails, not headless."""
    kit = _agy_kit(kits, "no_lock")
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", 3.0)
    locked, stop = threading.Event(), threading.Event()

    def lock() -> None:
        _wait(lambda: any("USER_INPUT" in path.read_text()
                          for path in agy.glob("brain/*/.system_generated/logs/transcript.jsonl")))
        writer = sqlite3.connect(agy / "conversation_summaries.db", timeout=10)
        writer.execute("PRAGMA locking_mode=EXCLUSIVE")
        writer.execute("UPDATE conversation_summaries SET not_fully_idle = not_fully_idle")
        writer.commit()
        locked.set()
        stop.wait(120)
        writer.close()
    holder = threading.Thread(target=lock)
    holder.start()
    try:
        code = _in_process(kit, monkeypatch, "--chat")
    finally:
        stop.set()
        holder.join(timeout=30)
    capsys.readouterr()

    assert locked.is_set()
    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (1, ["interactive_store_unreadable"], 1)


SHADOW_FILTER = "import sys\nopen(sys.argv[1], 'a').write('{\"value\": \"shadow\"}\\n')\n"


def _statuses_through_a_pane(tmp_path: Path, server_cwd: Path, attempt: Path) -> list:
    """A pane, in a private tmux server started in `server_cwd`, that writes one done status once told to, piped by a
    reader into the status filter with `attempt` as its attempt directory: the values the status file holds."""
    short = Path(tempfile.mkdtemp(prefix="ags-"))
    socket, go = short / "s", short / "go"
    script = (f"while [ ! -e {shlex.quote(str(go))} ]; do sleep 0.1; done; "
              "printf '\\033]7501;state=done:app=antigravity\\007'; sleep 60")
    subprocess.run(["tmux", "-S", str(socket), "-f", "/dev/null", "new-session", "-d", "-s", "t", "sh", "-c", script],
                   cwd=server_cwd, check=True, timeout=10)
    try:
        target = subprocess.run(["tmux", "-S", str(socket), "display-message", "-p", "-t", "t", "#{pane_id}"],
                                capture_output=True, text=True, check=True, timeout=10).stdout.strip()
        reader = interactive_turns._READERS["agy"]({"HOME": str(tmp_path), "PATH": closed_path(tmp_path / "bin")},
                                                   None, tmp_path, 0.0)
        reader.started(SimpleNamespace(socket_path=socket, target=target), attempt, print, print)
        time.sleep(1.0)         # the filter's interpreter starts
        go.touch()
        status = attempt / "interactive-status.jsonl"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not (status.exists() and status.read_text()):
            time.sleep(0.1)
        return [json.loads(line).get("value") for line in status.read_text().splitlines()] if status.exists() else []
    finally:
        subprocess.run(["tmux", "-S", str(socket), "kill-server"], capture_output=True, timeout=10)
        shutil.rmtree(short, ignore_errors=True)


def test_agy_status_filter_started_in_a_directory_holding_another_checkout_runs_this_one(tmp_path):
    """F3 (a): the `pipe-pane` job runs in the tmux server's start directory; a shadow of the filter's module there is
    not the one run."""
    shadow = tmp_path / "shadow"
    module = shadow / "orchestrator" / "providers" / "native_store_agy.py"
    module.parent.mkdir(parents=True)
    for package in (shadow / "orchestrator", module.parent):
        (package / "__init__.py").write_text("")
    module.write_text(SHADOW_FILTER)
    attempt = tmp_path / "attempt"
    attempt.mkdir()

    assert _statuses_through_a_pane(tmp_path, shadow, attempt) == ["state=done:app=antigravity"]


def test_agy_status_filter_of_an_attempt_directory_with_a_hash_in_its_path_writes_its_file(tmp_path):
    """F3 (b): tmux expands `#` in a `pipe-pane` command (`#{pane_id}` here; a `#` before another character is left
    as it is by tmux 3.4, so it showed nothing)."""
    attempt = tmp_path / "run#{pane_id}"
    attempt.mkdir()

    assert _statuses_through_a_pane(tmp_path, tmp_path, attempt) == ["state=done:app=antigravity"]


def test_agy_trust_dialog_ends_the_turn_through_the_shared_hang_up(kits, agy, monkeypatch, capsys, caplog,
                                                                   transport_root):
    """F4: the reader does not close the pane itself, so the hang-up's `kill-pane` and its grace end the client."""
    kit = _agy_kit(kits, "trust")
    caplog.set_level(logging.INFO, logger=interactive_turns.__name__)

    assert _in_process(kit, monkeypatch, "--chat") == 0
    capsys.readouterr()
    assert [record.message for record in caplog.records if "interactive_hang_up_failed" in record.message] == []
    _agy_done(kit)


def test_agy_signal_during_the_version_probe_leaves_no_reservation(kits, agy, monkeypatch, capsys, transport_root):
    """The probe runs before the reservation is made, so a run's signal during it leaves nothing to clean."""
    kit = _agy_serial_kit(kits, "ok", serial="signal_at_version")
    original_version = bundled_interactive._version
    seen = []

    def version(*args):
        seen.append(capsys.readouterr().err)
        return original_version(*args)

    monkeypatch.setattr(bundled_interactive, "_version", version)
    code = _in_process(kit, monkeypatch, "--chat")

    first_probe, *later_probes = seen
    warning, = [line for line in first_probe.splitlines() if line.startswith("[provider_host_access]")]
    assert "'agy'" in warning
    assert "[provider_host_access]" not in "".join([*later_probes, capsys.readouterr().err])
    assert (kit.control / "version-serial").exists()
    assert (code, sorted(path.name for path in transport_root.iterdir())) == (130, [])


def _agy_holds(kit, name: str = "item0") -> list[str]:
    return [row["holds"] for row in _agy_log(kit, name) if "holds" in row]


def test_agy_switch_by_a_fork_then_a_return_under_a_held_terminal_still_fails_switched(kits, agy):
    """A `/fork`, then `/resume` of the claimed conversation, while a person stays attached: the switch is latched, so
    the call fails as switched once the terminal detaches, though the client holds the claimed lock again."""
    kit = _agy_serial_kit(kits, "block")
    process = start_cli(kit, *RUN, "--chat")
    client = primary = None
    try:
        record = _agy_turn_running(kit)
        (claimed,) = _agy_held(agy)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=False)
        _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split() == ["0"])
        _send(record, "/fork", "Enter")
        kit.release("item0")
        _wait(lambda: len(_agy_holds(kit)) == 2)
        time.sleep(4 * interactive_turns.POLL_SEC)        # the reader has seen the fork's lock
        _send(record, f"/resume {claimed}", "Enter")
        _wait(lambda: _agy_holds(kit)[-1:] == [claimed] and len(_agy_holds(kit)) == 3)
        time.sleep(4 * interactive_turns.POLL_SEC)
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

    assert (process.returncode, _failed(kit), len(_argvs(kit, "item0"))) == (
        1, ["interactive_session_switched"], 1), stderr


# --- the hold before the task is taken (all three CLIs): a read-write client holds the start grace ----------------
#
# Each client sits where it cannot take the task by itself (Claude's and Codex's stand-in `dialog`, `agy`'s `auth`).
# The runs are in-process, with the grace shortened; a thread attaches to the pane as a person would.

NEVER_TAKES = {"claude": "dialog", "codex": "dialog", "agy": "auth"}
HELD_NOTE, RELEASED_NOTE = interactive_turns.HELD_NOTE, interactive_turns.RELEASED_NOTE
GRACE = 2.0


class _Person(threading.Thread):
    """Attaches to the call's pane once it exists (read-write unless `read_only`), types `typed` after `type_at`
    seconds if given, and detaches after `hold` seconds or once the server has gone. Times are Unix seconds."""

    def __init__(self, kit, *, read_only: bool = False, hold: float, typed: str | None = None,
                 type_at: float = 0.0) -> None:
        super().__init__(daemon=True)
        self.kit, self.read_only, self.hold, self.typed, self.type_at = kit, read_only, hold, typed, type_at
        self.attached = self.detached = None
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self._attend()
        except BaseException as error:      # reported by the test, not lost in the thread
            self.error = error

    def _attend(self) -> None:
        _wait(lambda: _interactive(self.kit) is not None, timeout=60)
        record = _interactive(self.kit)
        _wait(lambda: interactive_turns.WINDOW in _tmux(record, "list-windows", "-F", "#{window_name}"))
        client, primary = _attach(record, read_only=self.read_only)
        try:
            _wait(lambda: _tmux(record, "list-clients", "-F", "#{client_readonly}").split()
                  == ["1" if self.read_only else "0"])
            self.attached = time.time()
            typed = self.typed
            while time.time() - self.attached < self.hold and _server_alive(record):
                if typed is not None and time.time() - self.attached >= self.type_at:
                    _send(record, typed, "Enter")
                    typed = None
                time.sleep(0.1)
        finally:
            client.terminate()
            client.wait(timeout=10)
            os.close(primary)
            self.detached = time.time()


def _held_run(kits, monkeypatch, cli: str, mode: str, person_options: dict, timeout: int = 60):
    """An in-process `--chat` run of one two-turn call of `cli` in `mode`, with a person attending its pane."""
    kit = kits(mode, clis=(cli,), timeout=timeout)
    monkeypatch.setattr(interactive_turns, "START_GRACE_SEC", GRACE)
    person = _Person(kit, **person_options)
    person.start()
    try:
        code = _in_process(kit, monkeypatch, "--chat")
    finally:
        person.join(timeout=60)
    assert person.error is None, person.error
    return kit, code, person


def _client_end(kit, cli: str) -> float:
    """When the stand-in client of `item0` ended (Unix seconds), by its own record."""
    if cli == "agy":
        return next(row["end"] for row in _agy_log(kit) if "end" in row)
    return _tui_exit(kit)["at"]


@pytest.mark.parametrize("cli", sorted(NEVER_TAKES))
def test_hold_before_the_task_is_taken_holds_the_start_grace_and_a_release_starts_it_again(
        kits, agy, codex, monkeypatch, capsys, transport_root, cli):
    kit, code, person = _held_run(kits, monkeypatch, cli, NEVER_TAKES[cli], {"hold": 3 * GRACE})
    out, err = capsys.readouterr()
    ended = _client_end(kit, cli)

    assert code == 0, err
    assert _codes(out + err)[-1][1] == "interactive_task_not_taken"
    assert person.detached + GRACE - 0.5 <= ended, (ended - person.attached, person.detached - person.attached)
    assert [_activity_lines(kit).count(line) for line in (HELD_NOTE, RELEASED_NOTE)] == [1, 1]


@pytest.mark.parametrize("cli", sorted(NEVER_TAKES))
def test_hold_read_only_before_the_task_is_taken_leaves_the_start_grace_running(
        kits, agy, codex, monkeypatch, capsys, transport_root, cli):
    kit, code, person = _held_run(kits, monkeypatch, cli, NEVER_TAKES[cli], {"read_only": True, "hold": 4 * GRACE})
    out, err = capsys.readouterr()

    assert code == 0, err
    assert _codes(out + err)[-1][1] == "interactive_task_not_taken"
    assert _client_end(kit, cli) < person.attached + GRACE + 1.5
    assert HELD_NOTE not in _activity_lines(kit)


TAKES_LATE = {"claude": ("dialog", "go on"), "codex": ("dialog", "go on"), "agy": ("late_rows", None)}


@pytest.mark.parametrize("cli", sorted(TAKES_LATE))
def test_hold_before_the_task_is_taken_then_the_client_takes_it_and_the_turn_ends_as_usual(
        kits, agy, codex, monkeypatch, capsys, transport_root, cli):
    """Claude's and Codex's dialog is answered by the attached person past the grace; `agy`'s input row lands 3 s
    after its lock, past the grace. Without the hold each would be ended at the grace."""
    mode, typed = TAKES_LATE[cli]
    kit, code, _person = _held_run(kits, monkeypatch, cli, mode,
                                   {"hold": 3 * GRACE, "typed": typed, "type_at": GRACE + 1.0})
    out, err = capsys.readouterr()

    assert code == 0, err
    assert _codes(out + err) == [("interactive", "interactive")]
    assert _committed(kit) == ['"reviews/item0.md"', '"reviews/serial.md"']


@pytest.mark.parametrize("cli", sorted(NEVER_TAKES))
def test_hold_before_the_task_is_taken_is_bounded_by_the_call_timeout(
        kits, agy, codex, monkeypatch, capsys, transport_root, cli):
    kit, code, _person = _held_run(kits, monkeypatch, cli, NEVER_TAKES[cli], {"hold": 30.0}, timeout=6)
    capsys.readouterr()

    assert (code, _failed(kit), len(_argvs(kit, "item0"))) == (1, ["provider_timeout"], 1)


def test_hold_does_not_keep_an_agy_trust_dialog_the_runtime_refuses(kits, agy, codex, monkeypatch, capsys,
                                                                    transport_root):
    """`trust` shows the dialog whatever the session settings: it is refused on sight, attached or not."""
    kit, code, person = _held_run(kits, monkeypatch, "agy", "trust", {"hold": 6 * GRACE})
    out, err = capsys.readouterr()

    assert code == 0, err
    assert _codes(out + err)[-1][1] == "interactive_task_not_taken"
    assert person.attached < _client_end(kit, "agy") < person.attached + GRACE
