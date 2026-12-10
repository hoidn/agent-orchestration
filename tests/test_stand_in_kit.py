"""The stand-in kit itself, through the public command line."""
from __future__ import annotations

import datetime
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


def test_fail_first_fails_the_first_launches_and_then_succeeds(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"serial": "fail_first:2"})
    env = {**os.environ, "PATH": closed_path(kit.bin), "STAND_IN_KIT": str(kit.control),
           "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(kit.root / "result.json")}

    codes = [subprocess.run([str(kit.bin / "claude")], cwd=kit.ws, env=env, input="", capture_output=True,
                            timeout=60).returncode for _ in range(3)]

    assert (codes, kit.launches("serial")) == ([3, 3, 0], 3)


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


# The Codex-shaped TUI (interactive provider calls plan T3.1), driven in a real private tmux server with no
# orchestrator: `codex` whose first argument is not `exec` runs `tests/fixtures/providers/fake_interactive_codex.py`.

# The design's table "Codex Rollout Lines" (docs/design/provider_interactive_calls.md): for each kind, where its name
# sits, whether it has `turn_id`, and the other payload keys the table names. Every line the stand-in writes has its
# kind's envelope and no key the table does not name.
CODEX_LINE_KEYS = {"timestamp", "ordinal", "type", "payload", "metadata"}
CODEX_TABLE = {
    "session_meta": ("type", False, {"id", "session_id", "cwd", "timestamp", "source", "originator", "thread_source",
                                     "cli_version", "history_mode", "parent_thread_id"}),
    "turn_context": ("type", True, {"model", "effort", "cwd", "approval_policy", "sandbox_policy"}),
    "response_item": ("type", False, {"type", "role", "phase"}),
    "token_usage_record": ("type", True, {"thread_id", "session_id", "usage", "turn_token_usage",
                                          "thread_token_usage"}),
    "inter_agent_communication_metadata": ("type", False, {"trigger_turn"}),
    "world_state": ("type", False, {"full", "state"}),
    "task_started": ("payload.type", True, {"turn_attribution", "root_turn_id", "started_at"}),
    "task_complete": ("payload.type", True, {"root_turn_id", "completed_at", "last_agent_message"}),
    "turn_aborted": ("payload.type", True, {"reason", "root_turn_id", "completed_at"}),
    "item_completed": ("payload.type", True, {"thread_id", "item"}),
    "token_count": ("payload.type", False, {"info", "rate_limits"}),
    "thread_settings_applied": ("payload.type", False, {"thread_id", "thread_settings"}),
    "thread_goal_updated": ("payload.type", False, {"threadId", "goal"}),
}
# The keys the table names inside a payload value ("`item` (with `id` and `type`)", the item kinds' own keys, ...),
# and the usage figures the design's *Store* paragraph names for `total_token_usage` and `last_token_usage`.
CODEX_NESTED = {"item": {"id", "type", "phase", "agent_thread_id", "kind", "content"},
                "turn_attribution": {"turn_trigger"},
                "info": {"total_token_usage", "last_token_usage"}}
CODEX_USAGE_KEYS = {"input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
                    "reasoning_output_tokens", "total_tokens"}
CODEX_ARGV = ["codex", "--no-daemon", "--dangerously-bypass-approvals-and-sandbox", "--model", "stand-in-model",
              "--config", "model_reasoning_effort=low", "--config", "check_for_update_on_startup=false", "the task"]
FIRST_TURN = ["task_started", "response_item/message/user", "world_state", "turn_context", "thread_settings_applied",
              "response_item/message/user", "UserMessage", "response_item/reasoning", "token_count", "AgentMessage",
              "task_complete"]
ENDS = {"task_complete", "turn_aborted"}


def _codex_kind(row) -> str:
    """The kind's name where the table puts it; an item by its `item.type`, a `response_item` with its type and
    role; `garbled` for a line that is not JSON."""
    if not isinstance(row, dict):
        return "garbled"
    payload = row["payload"]
    if row["type"] == "event_msg":
        return payload["item"]["type"] if payload["type"] == "item_completed" else payload["type"]
    if row["type"] == "response_item":
        return "/".join(filter(None, ("response_item", payload["type"], payload.get("role"))))
    return row["type"]


def _codex_line_is_tabled(row: dict, thread_id: str) -> None:
    assert {"timestamp", "ordinal", "type", "payload"} <= set(row) <= CODEX_LINE_KEYS, row
    payload = row["payload"]
    named = payload["type"] if row["type"] == "event_msg" else row["type"]
    place, has_turn, keys = CODEX_TABLE[named]
    assert place == ("payload.type" if row["type"] == "event_msg" else "type"), row
    own = set(payload) - ({"type"} if place == "payload.type" else set())
    assert ("turn_id" in own) == has_turn and own - {"turn_id"} <= keys, row
    for key, allowed in CODEX_NESTED.items():
        assert key not in payload or set(payload[key]) <= allowed, row
    for usage in (payload.get("info") or {}).values():
        assert set(usage) <= CODEX_USAGE_KEYS, row
    if named == "item_completed":
        assert payload["thread_id"] == thread_id, row
    if isinstance(payload.get("source"), dict):
        assert payload["source"] == {"subagent": {"thread_spawn": {"parent_thread_id": payload["parent_thread_id"]}}}


def _codex_stat(pid: int) -> list[str]:
    """`/proc/<pid>/stat` after the command: state, ppid, pgrp, session, tty_nr, ..."""
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()


def _pids() -> list[int]:
    return [int(entry.name) for entry in Path("/proc").iterdir() if entry.name.isdigit()]


def _holders(path: Path) -> dict[int, list[str]]:
    """The live processes that have `path` open, each with its stat fields."""
    found = {}
    for pid in _pids():
        try:
            if any(os.path.realpath(link) == str(path.resolve()) for link in
                   (os.readlink(fd) for fd in Path(f"/proc/{pid}/fd").iterdir())):
                found[pid] = _codex_stat(pid)
        except OSError:
            continue
    return found


class _CodexTui:
    """The kit's `codex` stand-in as a TUI in a private tmux server, with `HOME` and `CODEX_HOME` scratch
    directories and a `sh -c` wrapper that writes the client's exit status to `exit`."""

    def __init__(self, kit, short: Path, home: Path, mode: str) -> None:
        kit.plan({"serial": mode})
        self.kit, self.home, self.samples = kit, home, []
        short.mkdir(mode=0o700)
        self.socket, self.exit = short / "s", short / "exit"
        self.env = {"PATH": closed_path(kit.bin), "HOME": str(home.parent), "CODEX_HOME": str(home),
                    "STAND_IN_KIT": str(kit.control), "LANG": "C.UTF-8"}
        self.tmux("new-session", "-d", "-s", "t", "-x", "120", "-y", "30", "-c", str(kit.ws),
                  "sh", "-c", '"$@"; echo $? > "$0"', str(self.exit), *CODEX_ARGV)
        self.session = int(self.tmux("display-message", "-p", "-t", "t", "#{pane_pid}"))

    def tmux(self, *args: str) -> str:
        return subprocess.run(["tmux", "-S", str(self.socket), "-f", "/dev/null", *args], env=self.env, check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def type(self, line: str) -> None:
        self.tmux("send-keys", "-t", "t", "-l", line)
        self.tmux("send-keys", "-t", "t", "Enter")

    @property
    def pid(self) -> int:
        """The TUI's pid, which the kit records before it runs the TUI in its own process."""
        marker = self.kit.control / "tui-serial"
        deadline = time.monotonic() + 10
        while not marker.exists():
            assert time.monotonic() < deadline, "the TUI did not start"
            time.sleep(0.02)
        return int(marker.read_text())

    def rollouts(self) -> dict[Path, list]:
        """Each rollout under `sessions/` and its complete lines (a line that is not JSON as its text)."""
        found = {}
        for path in sorted((self.home / "sessions").rglob("rollout-*.jsonl")):
            rows = []
            for raw in path.read_bytes().split(b"\n")[:-1]:
                try:
                    rows.append(json.loads(raw))
                except ValueError:
                    rows.append(raw.decode())
            found[path] = rows
        return found

    def thread(self, rows: list) -> str:
        return rows[0]["payload"]["id"]

    def root(self) -> tuple[Path, list]:
        """The one root rollout this TUI holds."""
        held = [(path, rows) for path, rows in self.rollouts().items() if rows and _holders(path)
                and rows[0]["payload"]["id"] == rows[0]["payload"]["session_id"]]
        assert len(held) == 1, held
        return held[0]

    def watch(self, until, timeout: float = 20) -> dict:
        """Sample the rollouts every 20 ms until `until(sample)`; returns the last sample."""
        deadline = time.monotonic() + timeout
        while True:
            sample = {"at": time.time(), "files": self.rollouts()}
            self.samples.append(sample)
            if until(sample):
                return sample
            assert time.monotonic() < deadline, f"condition not reached; last sample {sample}"
            time.sleep(0.02)

    def exit_status(self, timeout: float = 10) -> str:
        deadline = time.monotonic() + timeout
        while not self.exit.exists() or not self.exit.read_text().strip():
            assert time.monotonic() < deadline, "the client did not exit"
            time.sleep(0.05)
        return self.exit.read_text().strip()

    def processes(self) -> list[int]:
        """Every live process the kit started here: their environment names this kit."""
        needle = f"STAND_IN_KIT={self.kit.control}".encode()
        found = []
        for pid in _pids():
            try:
                if needle in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
                    found.append(pid)
            except OSError:
                continue
        return found

    def close(self) -> None:
        for pid in self.processes():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        subprocess.run(["tmux", "-S", str(self.socket), "kill-server"], env=self.env, capture_output=True, timeout=10)


@pytest.fixture
def codex_tui(tmp_path):
    started: list[_CodexTui] = []
    short = Path(tempfile.mkdtemp(prefix="ctui-"))

    def start(mode: str) -> _CodexTui:
        root = tmp_path / f"{mode}{len(started)}"
        started.append(_CodexTui(build_kit(root), short / str(len(started)), root / "home" / ".codex", mode))
        return started[-1]

    yield start
    for each in started:
        each.close()
    shutil.rmtree(short, ignore_errors=True)


def _codex_rows(sample: dict) -> list:
    """The lines of the sample's first root rollout (by file name), else none."""
    return next((rows for rows in sample["files"].values() if rows and isinstance(rows[0], dict)
                 and rows[0]["payload"]["id"] == rows[0]["payload"]["session_id"]), [])


def _codex_ended(count: int = 1, kinds=ENDS):
    return lambda sample: sum(_codex_kind(row) in kinds for row in _codex_rows(sample)) >= count


def _codex_tabled(files: dict) -> None:
    for rows in files.values():
        for row in rows:
            _codex_line_is_tabled(row, rows[0]["payload"]["id"])


def _utc(text: str) -> float:
    assert text.endswith("Z"), text
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def _at(row: dict) -> float:
    return _utc(row["timestamp"])


def _wait_quiet(client: _CodexTui, seconds: float) -> dict:
    """The rollouts after `seconds` more."""
    time.sleep(seconds)
    return client.rollouts()


@needs_tmux
def test_codex_ok_writes_its_first_turn_in_the_order_and_envelopes_of_the_design(codex_tui):
    client = codex_tui("ok")
    rows = _codex_rows(client.watch(_codex_ended()))
    meta = rows[0]["payload"]
    path, _rows = client.root()
    started, ended = rows[1]["payload"], rows[-1]["payload"]

    assert [_codex_kind(row) for row in rows] == ["session_meta", *FIRST_TURN]
    assert (meta["session_id"], meta["cwd"], meta["source"], meta["originator"], meta["history_mode"]) == (
        meta["id"], str(client.kit.ws), "cli", "codex-tui", "paginated")
    created = time.localtime(_utc(meta["timestamp"]))
    assert path.relative_to(client.home / "sessions") == Path(
        time.strftime("%Y/%m/%d", created), f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S', created)}-{meta['id']}.jsonl")
    assert str(uuid.UUID(meta["id"])) == meta["id"]
    assert (started["turn_attribution"], ended["turn_id"]) == ({"turn_trigger": "user"}, started["turn_id"])
    context = next(row["payload"] for row in rows if row["type"] == "turn_context")
    assert (context["turn_id"], context["model"], context["effort"], context["cwd"]) == (
        started["turn_id"], "stand-in-model", "low", str(client.kit.ws))
    usage = next(row["payload"]["info"] for row in rows if _codex_kind(row) == "token_count")
    assert usage["total_token_usage"]["total_tokens"] > 0
    _codex_tabled(client.rollouts())
    assert json.loads((client.kit.control / "argv-serial.json").read_text()) == CODEX_ARGV[1:]


@needs_tmux
def test_codex_a_line_typed_at_rest_starts_a_turn_and_model_names_the_next_turns_model(codex_tui):
    client = codex_tui("ok")
    client.watch(_codex_ended())
    client.type("/model other-model")
    client.type("a typed line")
    rows = _codex_rows(client.watch(_codex_ended(2)))
    first_end = [_codex_kind(row) for row in rows].index("task_complete")
    later = [_codex_kind(row) for row in rows[first_end + 1:]]

    assert later[:3] == ["thread_settings_applied", "thread_settings_applied", "task_started"]
    assert [row["payload"]["model"] for row in rows if row["type"] == "turn_context"] == ["stand-in-model",
                                                                                         "other-model"]
    totals = [row["payload"]["info"]["total_token_usage"]["total_tokens"] for row in rows
              if _codex_kind(row) == "token_count"]
    assert totals[1] > totals[0], "total_token_usage is cumulative"
    _codex_tabled(client.rollouts())


@needs_tmux
def test_codex_creates_no_rollout_before_half_a_second_after_its_start(codex_tui):
    client = codex_tui("ok")
    client.watch(lambda sample: sample["files"])
    start = (client.kit.control / "argv-serial.json").stat().st_mtime    # written as the stand-in starts
    early = [sample for sample in client.samples if sample["at"] < start + 0.5]

    assert early and not any(sample["files"] for sample in early)
    assert _at(_codex_rows(client.samples[-1])[0]) >= start + 0.5


@needs_tmux
def test_codex_the_tui_process_holds_its_rollout_open_and_exits_0_with_its_ends_on_a_hang_up(codex_tui):
    client = codex_tui("ok")
    sample = client.watch(_codex_ended())
    (path,) = sample["files"]
    time.sleep(0.5)

    assert list(_holders(path)) == [client.pid]
    pid = client.pid
    client.tmux("kill-pane", "-t", "t")
    _wait_gone(pid)
    exit_record = json.loads((client.kit.control / "tui-exit-serial.json").read_text())
    assert exit_record["ends"] == 1 and exit_record["at"] > _at(_codex_rows(sample)[-1])


@needs_tmux
def test_codex_block_takes_a_line_typed_during_its_turn_as_a_further_user_message(codex_tui):
    client = codex_tui("block")
    client.watch(lambda sample: "UserMessage" in map(_codex_kind, _codex_rows(sample)))
    time.sleep(1)
    client.type("joined")
    client.watch(lambda sample: list(map(_codex_kind, _codex_rows(sample))).count("UserMessage") == 2)
    assert not any(_codex_kind(row) in ENDS for row in _codex_rows(client.samples[-1]))

    client.kit.release("serial")
    rows = _codex_rows(client.watch(_codex_ended()))
    assert [_codex_kind(row) for row in rows].count("task_started") == 1
    _codex_tabled(client.rollouts())


@needs_tmux
def test_codex_dialog_writes_no_file_until_a_line_is_typed(codex_tui):
    client = codex_tui("dialog")
    time.sleep(1.5)
    assert not (client.home / "sessions").exists()

    client.type("1")
    client.watch(_codex_ended())


@needs_tmux
def test_codex_exit_unstarted_exits_1_before_any_file(codex_tui):
    client = codex_tui("exit_unstarted")

    assert client.exit_status() == "1"
    assert not client.home.exists()


@needs_tmux
def test_codex_exit_early_exits_3_after_its_user_message_before_any_end(codex_tui):
    client = codex_tui("exit_early")

    assert client.exit_status() == "3"
    kinds = [_codex_kind(row) for row in _codex_rows({"files": client.rollouts()})]
    assert "UserMessage" in kinds and not ENDS & set(kinds)


@needs_tmux
def test_codex_abort_ends_its_turn_with_turn_aborted_and_no_task_complete(codex_tui):
    client = codex_tui("abort")
    client.watch(_codex_ended())
    rows = _codex_rows({"files": _wait_quiet(client, 0.5)})

    assert [_codex_kind(row) for row in rows if _codex_kind(row) in ENDS] == ["turn_aborted"]
    assert rows[-1]["payload"]["turn_id"] == rows[1]["payload"]["turn_id"]
    _codex_tabled(client.rollouts())


@needs_tmux
def test_codex_self_start_starts_a_goal_turn_a_second_after_its_end_and_ends_it_2_s_later(codex_tui):
    client = codex_tui("self_start")
    rows = _codex_rows(client.watch(_codex_ended(2), timeout=30))
    ends = [row for row in rows if _codex_kind(row) in ENDS]
    second = [row for row in rows if _codex_kind(row) == "task_started"][1]
    between = rows[rows.index(ends[0]) + 1:rows.index(ends[1])]

    assert second["payload"]["turn_attribution"] == {"turn_trigger": "goal"}
    assert "UserMessage" not in map(_codex_kind, between) and _codex_kind(between[0]) == "task_started"
    assert 0.9 <= _at(second) - _at(ends[0]) <= 1.6 and 1.9 <= _at(ends[1]) - _at(second) <= 2.6
    assert ends[1]["payload"]["turn_id"] == second["payload"]["turn_id"]
    _codex_tabled(client.rollouts())


@needs_tmux
@pytest.mark.parametrize(("mode", "after"), [("late_item", "CommandExecution"),
                                             ("settings_only", "thread_settings_applied"),
                                             ("unknown_after_end", "stand_in_unknown"),
                                             ("work_after_end", "response_item/reasoning")])
def test_codex_a_line_a_second_after_its_end_and_then_nothing(codex_tui, mode, after):
    client = codex_tui(mode)
    rows = _codex_rows(client.watch(_codex_ended()))
    end = rows[-1]
    rows = _codex_rows({"files": _wait_quiet(client, 3)})
    tail = rows[rows.index(end) + 1:]

    expected = {"work_after_end": ["response_item/reasoning", "token_count"]}.get(mode, [after])
    assert [_codex_kind(row) for row in tail] == expected
    assert 0.9 <= _at(tail[0]) - _at(end) <= 1.6
    if mode == "late_item":
        assert tail[0]["payload"]["turn_id"] == end["payload"]["turn_id"]
    _codex_tabled({path: [row for row in lines if _codex_kind(row) != "stand_in_unknown"]
                   for path, lines in client.rollouts().items()})


def _subagent(client: _CodexTui) -> tuple[str, list, list | None]:
    """The root's id, its rows, and the rows of the sub-agent thread its `SubAgentActivity` item names."""
    path, rows = client.root()
    (item,) = [row["payload"]["item"] for row in rows if _codex_kind(row) == "SubAgentActivity"]
    threads = [lines for lines in client.rollouts().values() if lines[0]["payload"]["id"] == item["agent_thread_id"]]
    return client.thread(rows), rows, (threads or [None])[0]


@needs_tmux
def test_codex_subagent_holds_a_thread_rollout_from_its_turn_and_ends_the_thread_4_s_after_the_root(codex_tui):
    client = codex_tui("subagent")
    client.watch(_codex_ended())
    root, rows, thread = _subagent(client)
    (item,) = [row for row in rows if _codex_kind(row) == "SubAgentActivity"]
    assert item["payload"]["item"]["kind"] == "started" and rows.index(item) < len(rows) - 1
    meta = thread[0]["payload"]
    assert (meta["session_id"], meta["parent_thread_id"]) == (root, root) and meta["id"] != root
    assert list(_holders(next(path for path, lines in client.rollouts().items() if lines == thread))) == [client.pid]

    done = client.watch(lambda sample: any(sum(_codex_kind(row) in ENDS for row in lines) and
                                           lines[0]["payload"]["id"] == meta["id"]
                                           for lines in sample["files"].values()), timeout=15)
    thread = next(lines for lines in done["files"].values() if lines[0]["payload"]["id"] == meta["id"])
    assert 3.9 <= _at(thread[-1]) - _at(rows[-1]) <= 4.8
    _codex_tabled(done["files"])


@needs_tmux
def test_codex_subagent_late_creates_the_thread_rollout_5_s_after_the_root_end_and_ends_it_2_s_later(codex_tui):
    client = codex_tui("subagent_late")
    client.watch(_codex_ended())
    root, rows, thread = _subagent(client)
    assert thread is None
    name = next(row for row in rows if _codex_kind(row) == "SubAgentActivity")["payload"]["item"]["agent_thread_id"]

    def thread_ended(sample):
        return any(lines[0]["payload"]["id"] == name and ENDS & set(map(_codex_kind, lines))
                   for lines in sample["files"].values())
    done = client.watch(thread_ended, timeout=15)
    created = min(sample["at"] for sample in client.samples if len(sample["files"]) > 1)
    thread = next(lines for lines in done["files"].values() if lines[0]["payload"]["id"] == name)
    assert 4.9 <= created - _at(rows[-1]) <= 5.8 and 1.9 <= _at(thread[-1]) - _at(thread[0]) <= 2.6
    assert thread[0]["payload"]["session_id"] == root


@needs_tmux
def test_codex_subagent_never_leaves_the_thread_turn_open(codex_tui):
    client = codex_tui("subagent_never")
    client.watch(_codex_ended())
    time.sleep(6)
    _root, _rows, thread = _subagent(client)

    assert [_codex_kind(row) for row in thread] == ["session_meta", "task_started"]


@needs_tmux
def test_codex_foreign_thread_holds_a_rollout_of_no_thread_of_its_session(codex_tui):
    client = codex_tui("foreign_thread")
    client.watch(_codex_ended())
    root = client.thread(client.root()[1])
    (foreign,) = [path for path, lines in client.rollouts().items() if client.thread(lines) != root]
    meta = client.rollouts()[foreign][0]["payload"]

    assert len({meta["id"], meta["session_id"], meta["parent_thread_id"], root}) == 4
    assert list(_holders(foreign)) == [client.pid]


@needs_tmux
def test_codex_switch_opens_a_second_root_rollout_on_new_and_a_line(codex_tui):
    client = codex_tui("switch")
    client.watch(_codex_ended())
    first = client.root()[0]
    client.type("/new")
    time.sleep(1)
    assert list(client.rollouts()) == [first]

    client.type("the next task")
    done = client.watch(lambda sample: len(sample["files"]) == 2 and all(
        ENDS & set(map(_codex_kind, lines)) for lines in sample["files"].values()))
    (second,) = [path for path in done["files"] if path != first]
    rows = done["files"][second]
    assert rows[0]["payload"]["id"] == rows[0]["payload"]["session_id"] != client.thread(done["files"][first])
    assert [_codex_kind(row) for row in rows] == ["session_meta", *FIRST_TURN]
    assert client.pid in _holders(second)
    _codex_tabled(done["files"])


@needs_tmux
def test_codex_decoy_writes_and_closes_a_later_root_rollout_before_its_own(codex_tui):
    client = codex_tui("decoy")
    done = client.watch(lambda sample: len(sample["files"]) == 2 and all(
        ENDS & set(map(_codex_kind, lines)) for lines in sample["files"].values()))
    own, own_rows = client.root()
    (decoy,) = [path for path in done["files"] if path != own]
    decoy_rows = done["files"][decoy]

    assert not _holders(decoy)
    assert decoy_rows[0]["payload"]["cwd"] == own_rows[0]["payload"]["cwd"]
    assert _utc(decoy_rows[0]["payload"]["timestamp"]) > _utc(own_rows[0]["payload"]["timestamp"])
    assert all(ENDS & set(map(_codex_kind, sample["files"].get(decoy, []))) for sample in client.samples
               if own in sample["files"]), "the decoy is complete before its own rollout exists"
    user = [[row["payload"]["item"]["type"] for row in rows if _codex_kind(row) == "UserMessage"][:1]
            for rows in (decoy_rows, own_rows)]
    assert user[0] == user[1] == ["UserMessage"]
    _codex_tabled(done["files"])


@needs_tmux
@pytest.mark.parametrize("mode", ["child_writer", "handed_off"])
def test_codex_a_child_writes_and_holds_the_rollout_and_exits_with_the_tui(codex_tui, mode):
    client = codex_tui(mode)
    sample = client.watch(_codex_ended())
    (path,) = sample["files"]
    holders = _holders(path)
    (writer,) = holders
    _state, _ppid, group, session, tty = holders[writer][:5]

    assert writer != client.pid and client.pid not in holders
    if mode == "child_writer":
        assert int(session) == client.session and int(group) == writer != client.session
    else:
        assert int(session) == writer and int(tty) == 0 and int(session) != client.session
    client.type("a typed line")
    client.watch(_codex_ended(2))
    client.tmux("kill-pane", "-t", "t")
    _wait_gone(writer)
    _wait_gone(client.pid)


@needs_tmux
def test_codex_ignore_hup_outlives_a_hang_up(codex_tui):
    client = codex_tui("ignore_hup")
    client.watch(_codex_ended())
    pid = client.pid
    client.tmux("kill-pane", "-t", "t")
    time.sleep(2)

    os.kill(pid, 0)     # still alive: ProcessLookupError otherwise
    assert not client.exit.exists()


@needs_tmux
def test_codex_torn_writes_its_task_complete_in_two_parts(codex_tui):
    client = codex_tui("torn")
    path = next(iter(client.watch(lambda sample: sample["files"])["files"]))
    client.watch(lambda sample: path.read_bytes() and not path.read_bytes().endswith(b"\n"))
    rows = _codex_rows(client.watch(_codex_ended()))

    assert _codex_kind(rows[-1]) == "task_complete" and path.read_bytes().endswith(b"\n")


@needs_tmux
def test_codex_garbled_writes_a_line_that_is_not_json(codex_tui):
    client = codex_tui("garbled")
    rows = _codex_rows(client.watch(_codex_ended()))

    assert "garbled" in map(_codex_kind, rows) and _codex_kind(rows[0]) == "session_meta"


# The kit's `codex exec --json`: a Codex-shaped stream (the two-turn tests' stand-in, tests/test_provider_two_turn.py)

def _codex_exec(kit, *arguments: str) -> list[dict]:
    env = {"PATH": closed_path(kit.bin), "STAND_IN_KIT": str(kit.control),
           "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(kit.root / "result.json")}
    done = subprocess.run([str(kit.bin / "codex"), "exec", *arguments], cwd=kit.ws, env=env, input="the contract",
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines()]


def test_codex_exec_streams_a_new_thread_or_the_resumed_one_with_usage_cumulative_over_its_launches(tmp_path):
    kit = build_kit(tmp_path)
    fresh = _codex_exec(kit, "--json", "--model", "m")
    thread = fresh[0]["thread_id"]
    resumed = _codex_exec(kit, "resume", thread, "-", "--json", "--model", "m")

    assert [event["type"] for event in fresh] == ["thread.started", "turn.started", "item.completed",
                                                  "turn.completed"]
    assert fresh[2]["item"]["type"] == "agent_message" and str(uuid.UUID(thread)) == thread
    assert resumed[0] == {"type": "thread.started", "thread_id": thread}
    assert {key: 2 * value for key, value in fresh[-1]["usage"].items()} == resumed[-1]["usage"]
    assert json.loads((tmp_path / "result.json").read_text()) == "reviews/serial.md"
    assert _codex_exec(kit, "--json")[0]["thread_id"] != thread


def test_codex_exec_after_the_calls_tui_streams_in_a_tui_mode(tmp_path):
    kit = build_kit(tmp_path)
    kit.plan({"serial": "block"})
    (kit.control / "tui-serial").write_text("1")
    thread = str(uuid.uuid4())

    assert _codex_exec(kit, "resume", thread, "-", "--json")[0]["thread_id"] == thread


# The kit's `agy` (interactive provider calls plan T5.5): `-i` without `--conversation` runs the TUI of
# `tests/fixtures/providers/fake_agy.py` by `exec`, so it is the pane wrapper's one child; `--version` is answered by
# the same file; a `-p` launch keeps its stream behaviour, and after the call's TUI ran it converses on the
# conversation it resumes.

AGY_ARGV = ["agy", "--model", "m", "--effort", "low", "--dangerously-skip-permissions", "-i", "the task here"]


def _agy_env(kit, home: Path) -> dict[str, str]:
    return {"PATH": closed_path(kit.bin), "HOME": str(home), "STAND_IN_KIT": str(kit.control), "LANG": "C.UTF-8",
            "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(kit.root / "result.json")}


@needs_tmux
def test_agy_dash_i_runs_the_tui_as_the_wrappers_one_child(tmp_path):
    kit = build_kit(tmp_path / "k")
    home = tmp_path / "home"
    home.mkdir()
    short = Path(tempfile.mkdtemp(prefix="atui-"))
    env = _agy_env(kit, home)
    tmux = ["tmux", "-S", str(short / "s"), "-f", "/dev/null"]
    try:
        subprocess.run([*tmux, "new-session", "-d", "-s", "t", "-x", "120", "-y", "30", "-c", str(kit.ws), "sh", "-c",
                        '"$@"; echo $? > "$0"', str(short / "exit"), *AGY_ARGV], env=env, check=True, timeout=10)
        wrapper = int(subprocess.run([*tmux, "display-message", "-p", "-t", "t", "#{pane_pid}"], env=env,
                                     capture_output=True, text=True, check=True, timeout=10).stdout)
        log = kit.control / "agy-tui-serial.jsonl"
        deadline = time.monotonic() + 30
        while not (log.exists() and any("status" in json.loads(line) for line in log.read_text().splitlines())):
            assert time.monotonic() < deadline, "the TUI did not start"
            time.sleep(0.05)
        (start, *_rest) = [json.loads(line) for line in log.read_text().splitlines()]
        tui = int((kit.control / "tui-serial").read_text())

        assert (start["argv"], start["pid"], tui) == (AGY_ARGV[1:], tui, tui)
        assert int(Path(f"/proc/{tui}/stat").read_text().rsplit(")", 1)[1].split()[1]) == wrapper
        assert start["env"]["STAND_IN_MODE"] == "ok"
    finally:
        subprocess.run([*tmux, "kill-server"], env=env, capture_output=True, timeout=10)
        shutil.rmtree(short, ignore_errors=True)


def test_agy_version_is_answered_by_the_stand_in_with_no_log(tmp_path):
    kit = build_kit(tmp_path)
    done = subprocess.run([str(kit.bin / "agy"), "--version"], cwd=kit.ws, env=_agy_env(kit, tmp_path),
                          capture_output=True, text=True, timeout=30)

    assert (done.returncode, done.stdout.strip()) == (0, "1.5.20")
    assert not (kit.control / "argvs-serial.jsonl").exists()


@pytest.mark.parametrize("tui_ran", [False, True])
def test_agy_p_keeps_its_stream_and_after_the_tui_converses_on_the_resumed_conversation(tmp_path, tui_ran):
    kit = build_kit(tmp_path)
    kit.plan({"serial": "timer"})       # a mode only the `agy` TUI has
    if tui_ran:
        (kit.control / "tui-serial").write_text("1")
    conversation = str(uuid.uuid4())
    done = subprocess.run([str(kit.bin / "agy"), "--output-format", "stream-json", "--conversation", conversation,
                           "-p", "the contract"], cwd=kit.ws, env=_agy_env(kit, tmp_path), capture_output=True,
                          text=True, timeout=30)

    assert done.returncode == 0, done.stderr
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    assert ([line.get("conversation_id") for line in lines[:1]] == [conversation]) is tui_ran
