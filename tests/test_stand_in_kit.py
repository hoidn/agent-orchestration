"""The stand-in kit itself, through the public command line."""
from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import tempfile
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


# The Claude-shaped TUI (interactive provider calls plan T1.1), driven in a real private tmux server with no
# orchestrator: `claude` without `-p` runs `tests/fixtures/providers/fake_interactive_claude.py`.

# The keys of each row kind and of the registry file as Claude Code 2.1.333 wrote them in the registry probe
# (key names only); every key the stand-in writes is one of them.
LIVE_KEYS = {
    ("user", None): {"cwd", "dataFlowOn", "entrypoint", "gitBranch", "isSidechain", "message", "origin", "parentUuid",
                     "permissionMode", "promptId", "promptSource", "queueSkipAttachments", "rowSource", "sentAtMs",
                     "sessionId", "timestamp", "turnOrigin", "turnPosition", "turnPromptId", "type", "userType",
                     "uuid", "version"},
    ("assistant", None): {"advisorModel", "apiBlockIndex", "cwd", "dataFlowOn", "effort", "entrypoint", "gitBranch",
                          "isSidechain", "madeBy", "message", "parentUuid", "perTurnEffort", "promptCacheRequested",
                          "requestId", "requestRef", "requestedModel", "sessionId", "session_id", "timestamp",
                          "toolInputStreamMs", "type", "userType", "uuid", "version", "wireToolInputs"},
    ("system", "turn_duration"): {"cwd", "dataFlowOn", "durationMs", "entrypoint", "gitBranch", "isMeta",
                                  "isSidechain", "messageCount", "parentUuid", "sessionId", "subtype", "timestamp",
                                  "type", "userType", "uuid", "version"},
    ("queue-operation", None): {"commandUuid", "content", "deliveryId", "operation", "reason", "sessionId",
                                "timestamp", "type"},
    ("attachment", None): {"attachment", "cwd", "dataFlowOn", "entrypoint", "gitBranch", "isSidechain", "parentUuid",
                           "rendered", "renderedInHumanTurn", "renderedRole", "sessionId", "session_id", "timestamp",
                           "type", "userType", "uuid", "version"},
}
LIVE_MESSAGE_KEYS = {"container", "content", "context_management", "diagnostics", "id", "input_transformations",
                     "model", "role", "stop_details", "stop_reason", "stop_sequence", "type", "usage"}
LIVE_REGISTRY_KEYS = {"asksForConvertedSkills", "cwd", "entrypoint", "kind", "messagingSocketPath", "name",
                      "nameSince", "nameSource", "peerFeatures", "peerProtocol", "pid", "pidDomain", "procStart",
                      "sessionId", "startedAt", "status", "statusUpdatedAt", "tmux", "updatedAt", "version"}
END = ("system", "turn_duration")


def _kind(row: dict) -> tuple:
    return row.get("type"), row.get("subtype")


def _changes(values: list) -> list:
    """`values` without repeats in a row and without the leading Nones (no file yet)."""
    changed: list = []
    for value in values:
        if (changed[-1:] or [None]) != [value] and (changed or value is not None):
            changed.append(value)
    return changed


class _Tui:
    """The kit's `claude` stand-in as a TUI in a private tmux server: socket under a short private directory, the
    config home `home`, and a `sh -c` wrapper that writes the client's exit status to `exit` (a hang-up ends the
    wrapper first, so it writes none then)."""

    def __init__(self, kit, short: Path, home: Path, mode: str) -> None:
        kit.plan({"serial": mode})
        self.kit, self.home, self.sid = kit, home, str(uuid.uuid4())
        self.socket, self.exit, self.samples, self.t0 = short / "s", short / "exit", [], time.monotonic()
        self.env = {"PATH": closed_path(kit.bin), "HOME": str(home.parent), "CLAUDE_CONFIG_DIR": str(home),
                    "STAND_IN_KIT": str(kit.control), "LANG": "C.UTF-8"}
        argv = ["claude", "--model", "stand-in-model", "--effort", "low", "--permission-mode", "bypassPermissions",
                "--session-id", self.sid, "the task"]
        self.tmux("new-session", "-d", "-s", "t", "-x", "120", "-y", "30", "-c", str(kit.ws),
                  "sh", "-c", '"$@"; echo $? > "$0"', str(self.exit), *argv)
        self.group = int(self.tmux("display-message", "-p", "-t", "t", "#{pane_pid}"))

    def tmux(self, *args: str) -> str:
        return subprocess.run(["tmux", "-S", str(self.socket), "-f", "/dev/null", *args], env=self.env, check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def type(self, line: str) -> None:
        self.tmux("send-keys", "-t", "t", "-l", line)
        self.tmux("send-keys", "-t", "t", "Enter")

    def registry(self) -> tuple[Path, dict] | None:
        for path in (self.home / "sessions").glob("*.json"):
            try:
                return path, json.loads(path.read_text())
            except (OSError, ValueError):
                return None
        return None

    def transcript(self, sid: str | None = None) -> tuple[list[dict], bool]:
        """The complete rows of the transcript of `sid` (the pinned id), and whether its last line is torn."""
        found = list(self.home.glob(f"projects/*/{sid or self.sid}.jsonl"))
        data = found[0].read_bytes() if found else b""
        return [json.loads(line) for line in data.split(b"\n")[:-1]], not data.endswith(b"\n") and bool(data)

    def watch(self, until, timeout: float = 20) -> dict:
        """Sample the registry and the transcript every 50 ms until `until(sample)`; returns the last sample."""
        deadline = time.monotonic() + timeout
        while True:
            entry = self.registry()
            rows, torn = self.transcript()
            sample = {"t": time.monotonic() - self.t0, "status": entry and entry[1].get("status"), "rows": rows,
                      "torn": torn, "registry": entry}
            self.samples.append(sample)
            if until(sample):
                return sample
            assert time.monotonic() < deadline, f"condition not reached; last sample {sample}"
            time.sleep(0.05)

    def statuses(self) -> list:
        return _changes([sample["status"] for sample in self.samples])

    def exit_status(self, timeout: float = 10) -> str:
        deadline = time.monotonic() + timeout
        while not self.exit.exists() or not self.exit.read_text().strip():
            assert time.monotonic() < deadline, "the client did not exit"
            time.sleep(0.05)
        return self.exit.read_text().strip()

    def close(self) -> None:
        try:
            os.killpg(self.group, signal.SIGKILL)
        except ProcessLookupError:
            pass
        subprocess.run(["tmux", "-S", str(self.socket), "kill-server"], env=self.env, capture_output=True, timeout=10)


needs_tmux = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is unavailable")


@pytest.fixture
def tui(tmp_path):
    started: list[_Tui] = []
    short = Path(tempfile.mkdtemp(prefix="tui-"))

    def start(mode: str) -> _Tui:
        started.append(_Tui(build_kit(tmp_path / mode), short, tmp_path / mode / "home" / ".claude", mode))
        return started[-1]

    yield start
    for each in started:
        each.close()
    shutil.rmtree(short, ignore_errors=True)


def _wait_gone(pid: int, timeout: float = 5) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < deadline, f"{pid} is still alive"
        time.sleep(0.05)


def _ended(count: int = 1):
    return lambda sample: sum(_kind(row) == END for row in sample["rows"]) >= count


def _shapes_are_live(rows: list[dict], registry: dict) -> None:
    for row in rows:
        assert set(row) <= LIVE_KEYS[(row["type"], row.get("subtype"))], row
        if row["type"] == "assistant":
            assert set(row["message"]) <= LIVE_MESSAGE_KEYS
    assert set(registry) <= LIVE_REGISTRY_KEYS


@needs_tmux
def test_interactive_ok_moves_the_registry_and_writes_one_turn_per_submitted_line(tui):
    client = tui("ok")
    ended = client.watch(_ended())
    path, registry = ended["registry"]

    assert client.statuses() == ["idle", "busy", "idle"]
    before = client.samples[:[sample["status"] for sample in client.samples].index("busy")]
    assert "idle" in [sample["status"] for sample in before] and not any(sample["rows"] for sample in before)
    assert [_kind(row) for row in ended["rows"]] == [("user", None), ("assistant", None), ("assistant", None), END]
    user, first, last = ended["rows"][:3]
    assert (user["message"]["content"], user["turnOrigin"], user["sessionId"]) == ("the task", "human", client.sid)
    assert first["message"]["id"] == last["message"]["id"] and first["message"]["usage"] == last["message"]["usage"]
    assert {first["message"]["model"], last["message"]["stop_reason"]} == {"stand-in-model", "end_turn"}
    assert registry == {"pid": int(path.stem), "sessionId": client.sid, "status": "idle"}
    _shapes_are_live(ended["rows"], registry)
    assert json.loads((client.kit.control / "argv-serial.json").read_text())[-3:] == ["--session-id", client.sid,
                                                                                   "the task"]

    client.type("a typed line")
    again = client.watch(_ended(2))
    assert [row["message"]["content"] for row in again["rows"] if row["type"] == "user"] == ["the task",
                                                                                             "a typed line"]
    client.tmux("kill-pane", "-t", "t")
    _wait_gone(int(path.stem))
    assert client.registry() is None, "the hang-up ended it, removing its registry file"


@needs_tmux
def test_interactive_block_waits_for_the_release_before_answering(tui):
    client = tui("block")
    client.watch(lambda sample: sample["rows"])
    time.sleep(1)
    assert [_kind(row) for row in client.transcript()[0]] == [("user", None)]
    assert client.registry()[1]["status"] == "busy"

    client.kit.release("serial")
    client.watch(_ended())


@needs_tmux
def test_interactive_dialog_writes_no_file_until_a_line_is_typed(tui):
    client = tui("dialog")
    time.sleep(1.5)
    assert (client.registry(), client.transcript()[0]) == (None, [])

    client.type("1")
    client.watch(_ended())


@needs_tmux
def test_interactive_exit_unstarted_exits_1_before_any_file(tui):
    client = tui("exit_unstarted")

    assert client.exit_status() == "1"
    assert not client.home.exists()


@needs_tmux
def test_interactive_interrupted_ends_with_a_marker_and_no_turn_duration(tui):
    client = tui("interrupted")
    last = client.watch(lambda sample: sample["rows"] and sample["rows"][-1]["type"] == "user"
                        and len(sample["rows"]) > 1 and sample["status"] == "idle")
    time.sleep(0.5)
    rows = client.transcript()[0]

    assert rows[-1]["message"]["content"][0]["text"].startswith("[Request interrupted")
    assert END not in [_kind(row) for row in rows] and last["status"] == "idle"


@needs_tmux
def test_interactive_bg_after_end_reads_shell_until_its_report_turn_ends(tui):
    client = tui("bg_after_end")
    first = client.watch(_ended())
    assert first["status"] == "shell"
    client.watch(_ended(2), timeout=30)

    assert client.statuses() == ["idle", "busy", "shell", "busy", "idle"]
    shell = [sample["t"] for sample in client.samples if sample["status"] == "shell"]
    assert shell[-1] - shell[0] >= 4
    rows = client.samples[-1]["rows"]
    kinds = [_kind(row) for row in rows]
    report = next(row for row in rows if row.get("turnOrigin") == "task_notification")
    assert kinds.index(END) < rows.index(report) and "<task-notification>" in report["message"]["content"]
    assert [row["operation"] for row in rows if row["type"] == "queue-operation"] == ["enqueue", "dequeue"]
    _shapes_are_live(rows, client.samples[-1]["registry"][1])


@needs_tmux
def test_interactive_bg_during_turn_stays_busy_through_its_report_and_ends_once(tui):
    client = tui("bg_during_turn")
    client.watch(_ended())
    time.sleep(1)
    rows = client.transcript()[0]

    assert client.statuses() == ["idle", "busy", "idle"]
    assert [_kind(row) for row in rows].count(END) == 1
    assert [row["operation"] for row in rows if row["type"] == "queue-operation"] == ["enqueue", "remove"]
    assert [row["attachment"]["type"] for row in rows if row["type"] == "attachment"] == ["queued_command"]
    _shapes_are_live(rows, client.registry()[1])


@needs_tmux
@pytest.mark.parametrize(("mode", "status"), [("bg_never", "shell"), ("unknown_status", "stand-in-unknown")])
def test_interactive_status_after_the_end_stays_off_idle(tui, mode, status):
    client = tui(mode)
    client.watch(_ended())
    time.sleep(2)

    assert client.registry()[1]["status"] == status
    assert client.statuses()[-1] == status and "idle" not in client.statuses()[2:]


@needs_tmux
def test_interactive_no_registry_writes_the_transcript_only(tui):
    client = tui("no_registry")
    client.watch(_ended())

    assert not (client.home / "sessions").exists()


@needs_tmux
def test_interactive_peer_writes_a_peer_row_inside_the_turn(tui):
    client = tui("peer")
    rows = client.watch(_ended())["rows"]
    origins = [row.get("turnOrigin") for row in rows if row["type"] == "user"]

    assert origins == ["human", "peer"] and _kind(rows[-1]) == END


@needs_tmux
def test_interactive_switch_moves_to_a_new_session_on_a_typed_clear(tui):
    client = tui("switch")
    client.watch(_ended())
    client.type("/clear")
    moved = client.watch(lambda sample: sample["registry"] and sample["registry"][1]["sessionId"] != client.sid)
    new = moved["registry"][1]["sessionId"]

    assert client.transcript(new)[0] and moved["status"] == "idle"


@needs_tmux
def test_interactive_exit_early_exits_3_before_any_turn_duration(tui):
    client = tui("exit_early")

    assert client.exit_status() == "3"
    assert client.transcript()[0] and END not in [_kind(row) for row in client.transcript()[0]]
    assert client.registry() is None


@needs_tmux
def test_interactive_ignore_hup_outlives_a_hang_up(tui):
    client = tui("ignore_hup")
    path, _registry = client.watch(_ended())["registry"]
    client.tmux("kill-pane", "-t", "t")
    time.sleep(2)

    os.kill(int(path.stem), 0)      # still alive: ProcessLookupError otherwise
    assert not client.exit.exists()


@needs_tmux
def test_interactive_torn_writes_its_last_line_in_two_parts(tui):
    client = tui("torn")
    client.watch(lambda sample: sample["torn"])
    complete = client.watch(_ended())

    assert not complete["torn"] and _kind(complete["rows"][-1]) == END


def test_interactive_claude_with_p_keeps_the_stream_stand_in_and_names_a_resumed_session(tmp_path):
    kit = build_kit(tmp_path)
    env = {"PATH": closed_path(kit.bin), "STAND_IN_KIT": str(kit.control),
           "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(tmp_path / "result.json")}
    session = str(uuid.uuid4())

    done = subprocess.run([str(kit.bin / "claude"), "-p", "--resume", session], cwd=kit.ws, env=env, input="task",
                          capture_output=True, text=True, timeout=30)

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[0])["session_id"] == session
    assert json.loads((tmp_path / "result.json").read_text()) == "reviews/serial.md"
