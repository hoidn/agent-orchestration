"""Open input, the default of `run` and `resume` (design dashboard_chat I1, I2, I4, O2): through the public command
line, over the stand-in kit with its `converse` stand-in as `claude` and `agy`. A plain call of
`claude_unrestricted_workspace` or `agy` keeps its input open; every other call, and every call of an invocation with
`--no-chat`, launches with its input closed."""
from __future__ import annotations

import json
import signal
import stat
from pathlib import Path

import pytest

from orchestrator.cli.commands.evaluated import chat_flags
from orchestrator.cli.main import create_parser
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, resume_args, start_cli

INPUT_FLAGS = ["--input-format", "stream-json", "--replay-user-messages"]
AGY_INPUT_FLAGS = ["--input-format", "stream-json"]
CLAUDE_CALLS = ("item0", "serial")


@pytest.fixture
def kit(tmp_path):
    kit = build_kit(tmp_path)
    yield kit
    for name in ("item0", "item1", "item2", "serial"):
        kit.release(name)
    kill_call_processes(kit)


def _run(kit, *arguments: str, code: int = 0) -> str:
    process = start_cli(kit, *arguments)
    _, stderr = process.communicate(timeout=120)
    assert process.returncode == code, stderr
    return stderr


def _argv(kit, name: str) -> list[str]:
    """The stand-in's arguments, an argv prompt (`agy -p PROMPT`, which names the run's result path) left out."""
    argv = json.loads((kit.control / f"argv-{name}.json").read_text())
    return [token for index, token in enumerate(argv) if index == 0 or argv[index - 1] != "-p"]


def _runs(kit) -> list[Path]:
    return sorted(kit.ws.glob(".orchestrate/runs/*"), key=lambda run: json.loads(
        (run / "run.json").read_text())["started_at"])


def _record(run: Path) -> dict:
    """What `--chat` must not change: the program and input digests of the run, each committed value and the parts of
    its step's input digest, the attempt files but `messages/`, and each attempt's `prompt.txt`. A prompt names the
    run's result path, so the prompt part of a step's input digest and the run id in `prompt.txt` differ between
    any two runs and are left out."""
    header = json.loads((run / "run.json").read_text())
    memo = [json.loads(line) for line in (run / "memo.jsonl").read_text().splitlines()]
    parts = {row["identity"]: {key: value for key, value in row["input_parts"].items() if key != "prompt"}
             for row in memo if row["record"] == "started"}
    files = sorted(str(path.relative_to(run)) for path in (run / "effects").rglob("*")
                   if "messages" not in path.relative_to(run).parts)
    return {"digests": (header["program_digest"], header["input_digest"]),
            "commits": sorted((row["identity"], json.dumps(parts[row["identity"]], sort_keys=True),
                               json.dumps(row["value"])) for row in memo if row["record"] == "committed"),
            "files": files,
            "prompts": sorted((path.parent.parent.name, path.read_bytes().replace(run.name.encode(), b"RUN"))
                              for path in run.rglob("prompt.txt"))}


def _messages(kit, name: str) -> Path:
    return kit.attempt_dir(name) / "messages"


@pytest.mark.parametrize("command", [["run", "w.orc"], ["py", "run", "w.py"], ["resume", "RUN"]])
@pytest.mark.parametrize(("flags", "wanted"), [([], (True, False)), (["--chat"], (True, True)),
                                              (["--no-chat"], (False, False))])
def test_open_input_is_the_default_and_interactive_turns_need_chat(command, flags, wanted):
    """(open input, interactive task turns) for each of the three states of `run`, `py run` and `resume`."""
    assert chat_flags(create_parser().parse_args([*command, *flags]).chat) == wanted


def test_a_caller_that_sets_no_chat_value_gets_neither():
    assert chat_flags(False) == (False, False)


def test_chat_launches_claude_calls_with_input_flags_and_the_prompt_as_the_first_input_line(kit):
    kit.plan({name: "converse" for name in CLAUDE_CALLS})
    _run(kit, *RUN, "--chat")

    for name in CLAUDE_CALLS:
        first = json.loads((kit.control / f"received-{name}.jsonl").read_text().splitlines()[0])
        assert _argv(kit, name)[-3:] == INPUT_FLAGS
        assert (first["message"]["content"].encode(), bool(first["uuid"])) == (
            (kit.attempt_dir(name) / "prompt.txt").read_bytes(), True)
        assert stat.S_IMODE(_messages(kit, name).stat().st_mode) == 0o700


def test_the_default_changes_no_argv_digest_value_attempt_file_or_prompt_of_a_no_chat_run(kit):
    _run(kit, *RUN, "--no-chat")
    plain = {name: _argv(kit, name) for name in ("item0", "item1", "item2", "serial")}
    assert not any(_messages(kit, name).exists() for name in ("item0", "item1", "item2"))
    kit.plan({name: "converse" for name in CLAUDE_CALLS})
    _run(kit, *RUN)
    chat = {name: _argv(kit, name) for name in ("item0", "item1", "item2", "serial")}

    assert chat == {**plain, **{name: plain[name] + INPUT_FLAGS for name in CLAUDE_CALLS},
                    "item2": [*plain["item2"][:-1], *AGY_INPUT_FLAGS, "-p"]}
    without, with_chat = map(_record, _runs(kit))
    assert without == with_chat


def test_chat_launches_the_codex_item_as_before(kit):
    kit.plan({name: "converse" for name in CLAUDE_CALLS})
    _run(kit, *RUN, "--chat")

    assert [_messages(kit, name).exists() for name in ("item0", "item1", "item2")] == [True, False, True]
    assert not any(flag in _argv(kit, "item1") for flag in INPUT_FLAGS[::2])


def test_chat_launches_an_agy_call_with_input_flags_and_the_prompt_as_the_first_input_line(kit):
    """Ruling A: `-p ""` in place of the prompt, which is the first input line; `messages/` is created."""
    _run(kit, *RUN, "--chat")
    argv = json.loads((kit.control / "argv-item2.json").read_text())
    first = json.loads((kit.control / "received-item2.jsonl").read_text().splitlines()[0])

    assert argv[-4:] == [*AGY_INPUT_FLAGS, "-p", ""]
    assert first["message"]["content"].encode() == (kit.attempt_dir("item2") / "prompt.txt").read_bytes()
    assert stat.S_IMODE(_messages(kit, "item2").stat().st_mode) == 0o700


def test_chat_launches_an_explicit_agy_metered_name_as_before(tmp_path):
    kit = build_kit(tmp_path, ("agy",), metered=True)
    try:
        _run(kit, *RUN, "--chat")
        assert (_messages(kit, "item0").exists(), AGY_INPUT_FLAGS[0] in _argv(kit, "item0")) == (False, False)
    finally:
        kill_call_processes(kit)


def test_a_run_started_with_no_chat_resumes_with_open_input_by_default(kit):
    kit.plan({"item0": "fail"})
    stderr = _run(kit, *RUN, "--no-chat", code=1)
    assert not _messages(kit, "item0").exists()
    kit.plan({name: "converse" for name in CLAUDE_CALLS})

    _run(kit, *resume_args(stderr))

    assert (_messages(kit, "item0").is_dir(), _argv(kit, "item0")[-3:]) == (True, INPUT_FLAGS)


def test_a_run_started_with_chat_resumes_under_no_chat(kit):
    kit.plan({"item0": "converse_exit_early", "serial": "converse"})
    stderr = _run(kit, *RUN, "--chat", code=1)
    assert _messages(kit, "item0").is_dir()
    kit.plan({})

    _run(kit, *resume_args(stderr), "--no-chat")

    assert (_messages(kit, "item0").exists(), INPUT_FLAGS[0] in _argv(kit, "item0")) == (False, False)


@pytest.mark.parametrize(("mode", "code", "timeout"), [
    ("converse", 0, None), ("converse_exit_early", 1, None), ("converse_block", 1, 2), ("converse_garbled", 0, None)])
def test_closed_exists_after_commit_failure_timeout_and_an_unreadable_stream(tmp_path, mode, code, timeout):
    kit = build_kit(tmp_path, ("claude",), timeout_sec=timeout)
    kit.plan({"item0": mode, "serial": "converse"})
    try:
        _run(kit, *RUN, "--chat", code=code)
        assert (_messages(kit, "item0") / "closed").is_file()
    finally:
        kit.release("item0")
        kill_call_processes(kit)


def test_a_failure_to_create_closed_after_a_failed_call_does_not_replace_its_error(tmp_path, monkeypatch):
    """The attempt's `failed` row names the call's own error when `closed` cannot be created in the launch's
    cleanup (the writer's closing look created it first, as it does on every path)."""
    from orchestrator.cli.main import main
    from orchestrator.workflow.evaluated import operator_messages

    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "converse_exit_early"})
    calls, create = [], operator_messages.create_closed

    def create_once(messages):
        calls.append(messages)
        if len(calls) > 1:
            raise OSError("closed cannot be created")
        create(messages)

    monkeypatch.setattr(operator_messages, "create_closed", create_once)
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    try:
        assert main([*RUN, "--chat", "--quiet"]) == 1
    finally:
        kill_call_processes(kit)
    (run,) = _runs(kit)
    failed = [json.loads(line) for line in (run / "memo.jsonl").read_text().splitlines()
              if json.loads(line)["record"] == "failed"]
    assert (len(calls), [row["code"] for row in failed]) == (2, ["provider_exit_nonzero"])


# Two-turn calls (ruling F): under `--chat` the task launch keeps its input open; the contract launch does not.

TWO_TURN_IDS = {"claude": ("--resume", "00000000-0000-4000-8000-00000000c0de"),
                "agy": ("--conversation", "stand-in-conversation-c0de")}


def _two_turn_kit(tmp_path, cli: str, task: str | None = None):
    """The kit with one map item, `cli`, delivered in two turns; its stand-in converses. `task` replaces the input
    every call's prompt carries."""
    kit = build_kit(tmp_path, (cli,))
    if task is not None:
        inputs = json.loads((kit.ws / "inputs.json").read_text())
        (kit.ws / "inputs.json").write_text(json.dumps({**inputs, "task": task}))
    call = f"(provider-result providers.{cli} :prompt prompts.item :inputs (task r.dir)"
    (kit.ws / "main.orc").write_text((kit.ws / "main.orc").read_text().replace(call, f"{call} :delivery :two-turn"))
    kit.plan({"item0": "converse", "serial": "converse"})
    return kit


@pytest.mark.parametrize("cli", ["claude", "agy"])
def test_chat_opens_the_task_launch_of_a_two_turn_call_and_the_contract_launch_resumes_its_session(tmp_path, cli):
    """A Claude call runs its task turn interactive when it can (interactive provider calls design N1); a task too
    long for tmux makes it fall back to this open-input task launch."""
    kit = _two_turn_kit(tmp_path, cli, task="x" * 17_000 if cli == "claude" else None)
    try:
        _run(kit, *RUN, "--chat")
        contract = json.loads((kit.control / "argv-item0.json").read_text())
        flag, printed = TWO_TURN_IDS[cli]

        assert len((kit.control / "received-item0.jsonl").read_text().splitlines()) == 1
        assert ((_messages(kit, "item0") / "closed").is_file(),
                (kit.control / "closed-at-start-item0").read_text()) == (True, "yes")
        assert (contract[contract.index(flag) + 1], "--input-format" in contract) == (printed, False)
    finally:
        kill_call_processes(kit)


def test_a_default_run_opens_a_two_turn_claude_task_launch_headless(tmp_path):
    """Neither flag: the task launch keeps its input open and no interactive turn is attempted (no terminal record,
    no console line); `--chat` given explicitly is what asks for one (design dashboard_chat I1)."""
    from tests.test_workflow_evaluated_interactive_turn import _codes
    kit = _two_turn_kit(tmp_path, "claude")
    try:
        stderr = _run(kit, *RUN)
        attempt = kit.attempt_dir("item0")
        assert (len((kit.control / "received-item0.jsonl").read_text().splitlines()),
                (attempt / "messages" / "closed").is_file(), (attempt / "interactive.json").exists(),
                (attempt / "interactive-turn.json").exists(), _codes(stderr)) == (1, True, False, False, [])
    finally:
        kill_call_processes(kit)


def test_a_default_run_opens_the_task_launch_of_a_two_turn_agy_call(tmp_path):
    kit = _two_turn_kit(tmp_path, "agy")
    try:
        _run(kit, *RUN)
        contract = json.loads((kit.control / "argv-item0.json").read_text())
        flag, printed = TWO_TURN_IDS["agy"]
        assert (len((kit.control / "received-item0.jsonl").read_text().splitlines()),
                (_messages(kit, "item0") / "closed").is_file(), contract[contract.index(flag) + 1],
                "--input-format" in contract) == (1, True, printed, False)
    finally:
        kill_call_processes(kit)


def test_a_default_two_turn_claude_run_interrupted_in_its_open_task_launch_resumes_attempt_two(tmp_path):
    kit = _two_turn_kit(tmp_path, "claude")
    kit.plan({"item0": "converse_block", "serial": "converse"})
    try:
        process = start_cli(kit, *RUN)
        kit.wait_started("item0", process=process)
        opened = _messages(kit, "item0").is_dir()
        process.send_signal(signal.SIGINT)
        _, stderr = process.communicate(timeout=60)
        kit.plan({"item0": "converse", "serial": "converse"})
        kit.forget_starts()
        resumed = _run(kit, *resume_args(stderr))
        assert (opened, process.returncode, "attempt 2" in resumed,
                (_messages(kit, "item0") / "closed").is_file()) == (True, 130, True, True), stderr
    finally:
        kit.release("item0")
        kill_call_processes(kit)


@pytest.mark.parametrize("cli", ["claude", "agy"])
def test_a_two_turn_call_under_no_chat_opens_no_input(tmp_path, cli):
    kit = _two_turn_kit(tmp_path, cli)
    try:
        _run(kit, *RUN, "--no-chat")
        assert (_messages(kit, "item0").exists(), (kit.control / "received-item0.jsonl").exists()) == (False, False)
    finally:
        kill_call_processes(kit)
