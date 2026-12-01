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
import subprocess
import time
from pathlib import Path

import pytest

from orchestrator.workflow.evaluated import interactive_turns
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import RUN, build_kit, call_processes, kill_call_processes, resume_args, start_cli

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is unavailable")

CALL = "(provider-result providers.{cli} :prompt prompts.item :inputs (task r.dir)"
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
def kits(tmp_path, homes):
    made = []

    def make(mode="ok", *, clis=("claude",), timeout=None, task=None, model=None, serial="converse"):
        kit = build_kit(tmp_path / f"kit{len(made)}", clis, timeout_sec=timeout)
        source = (kit.ws / "main.orc").read_text()
        for cli in clis:
            source = source.replace(CALL.format(cli=cli), CALL.format(cli=cli) + " :delivery :two-turn")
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


def _interactive(kit) -> dict | None:
    found = sorted(kit.ws.glob(".orchestrate/runs/*/effects/**/interactive.json"))
    return json.loads(found[-1].read_text()) if found else None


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


def test_launch_registry_idle_before_the_prompt_does_not_end_the_turn(kits, homes, monkeypatch):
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
def test_headless_when_the_client_does_not_take_the_task(kits, monkeypatch, mode):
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


def test_headless_lines_name_interactive_then_not_taken(kits, capsys, monkeypatch):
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


def _attach(record: dict, read_only: bool):
    primary, secondary = pty.openpty()
    argv = ["tmux", "-S", str(_socket(record)), "attach", *(["-r"] if read_only else []),
            "-t", f"{record['reservation']['namespace']}:{interactive_turns.WINDOW}"]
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
