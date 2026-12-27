"""The `agy` stand-in's TUI mode (`tests/fixtures/providers/fake_agy.py`; interactive provider calls plan T5.1).

Each test starts the stand-in as `agy --model M --effort E --dangerously-skip-permissions -i PROMPT` in a private
tmux server, as the one child of a `sh -c` wrapper, with no orchestrator. The pane's output is piped (`pipe-pane -O`)
into a file before the stand-in starts, so every OSC 7501 sequence it writes is seen. Every test's `HOME` is a scratch
directory and its `PATH` is `closed_path(...)`: no test reads the owner's store or reaches a real CLI. The values,
column names and key names checked are those of design `provider_interactive_calls`, "The `agy` Client" (*Live* and
*Measured (store)*).
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

import pytest

from orchestrator.providers import agy_fork
from tests.agent_session_shims import closed_path

ROOT = Path(__file__).resolve().parents[1]
FAKE_AGY = ROOT / "tests" / "fixtures" / "providers" / "fake_agy.py"

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="the stand-in's TUI runs in tmux")


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


AUTH = f"state=blocked:kind=auth:app=antigravity:msg={_b64('Sign in required')}"
IDLE = "state=idle:app=antigravity"
WORKING = "state=working:app=antigravity"
DONE = f"state=done:app=antigravity:msg={_b64('Task complete')}"
QUESTION = f"state=blocked:kind=question:app=antigravity:msg={_b64('Answer question')}"
RUNNING_ROW, IDLE_ROW = "CASCADE_RUN_STATUS_RUNNING", "CASCADE_RUN_STATUS_IDLE"
COLUMNS = ["conversation_id", "status", "not_fully_idle", "killed", "step_count", "last_user_input_step_index",
           "workspace_uris", "parent_conversation_id", "nesting_depth"]
ROW_KEYS = {"step_index", "type", "status", "source", "created_at"}
REPLY_KEYS = ROW_KEYS | {"model", "input_tokens", "output_tokens", "cache_read_tokens"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
OSC = re.compile(rb"\x1b\]7501;([^\x07\x1b]*)(?:\x07|\x1b\\)")
REPLY = "PLANNER_RESPONSE"      # a reply that calls no tool; a call is labelled `PLANNER_RESPONSE:<tool>`


def children(pid: int) -> list[int]:
    """The pids whose parent is `pid`, from `/proc/<n>/stat`."""
    found = []
    for entry in os.listdir("/proc"):
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
        except (OSError, ValueError):
            continue
        if entry.isdigit() and int(stat.rsplit(")", 1)[1].split()[1]) == pid:
            found.append(int(entry))
    return found


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def label(row: dict) -> str:
    calls = row.get("tool_calls")
    return f"{row['type']}:{','.join(call['name'] for call in calls)}" if calls else row["type"]


class Pane:
    """One stand-in TUI in its own tmux server, and the readers of what it shows and writes."""

    def __init__(self, root: Path, mode: str, *, status_on: bool = True, prompt: str = "T1",
                 trusted: str | None = "") -> None:
        """`trusted`: the directory the launch's `--settings` trusts for the session, the pane's own (`""`, as the
        runtime passes it) or another; None passes no `--settings`."""
        self.root, self.mode, self.prompt = root, mode, prompt
        self.trusted = trusted
        self.home, self.kit, self.bin, self.cwd = root / "home", root / "kit", root / "bin", root / "work dir"
        self.store = self.home / ".gemini" / "antigravity-cli"
        self.index = self.store / "conversation_summaries.db"
        self.socket_dir = Path(tempfile.mkdtemp(prefix="agy-", dir="/tmp"))
        self.socket = self.socket_dir / "s"
        self.pipe, self.exit_file, self.go = root / "pipe.bin", root / "exit-status", root / "go"
        self.env = {"PATH": closed_path(self.bin), "HOME": str(self.home), "LANG": "C.UTF-8",
                    "STAND_IN_KIT": str(self.kit), "STAND_IN_NAME": "call", "STAND_IN_MODE": mode}
        if status_on:
            self.env.update(AGY_CLI_OSC7501="on", AGY_CLI_OSC7501_MESSAGES="brief")
        self.seen: set[int] = set()

    def start(self) -> "Pane":
        for path in (self.home, self.kit, self.bin, self.cwd):
            path.mkdir(parents=True, exist_ok=True)
        (self.bin / "agy").write_text(f"#!{sys.executable}\n" + FAKE_AGY.read_text(), encoding="utf-8")
        (self.bin / "agy").chmod(0o700)
        settings = [] if self.trusted is None else [
            "--settings", json.dumps({"trustedWorkspaces": [self.trusted or os.path.realpath(self.cwd)]})]
        agy = shlex.join(["agy", "--model", "stand-in", "--effort", "low", "--dangerously-skip-permissions",
                          *settings, "-i", self.prompt])
        wrapper = (f"while [ ! -e {shlex.quote(str(self.go))} ]; do sleep 0.05; done; {agy}; "
                   f"echo $? > {shlex.quote(str(self.exit_file))}")
        self.tmux("new-session", "-d", "-x", "160", "-y", "45", "-s", "s", "-c", str(self.cwd), wrapper)
        self.tmux("pipe-pane", "-O", "-t", "s", f"cat >> {shlex.quote(str(self.pipe))}")
        self.wait(lambda: self.tmux("display", "-p", "-t", "s", "#{pane_pipe}").strip() == "1", "the pipe")
        self.go.touch()
        return self

    def tmux(self, *args: str) -> str:
        done = subprocess.run(["tmux", "-S", str(self.socket), "-f", "/dev/null", *args], env=self.env,
                              capture_output=True, text=True, check=False, timeout=10)
        assert done.returncode == 0, (args, done.stderr)
        return done.stdout

    def wait(self, predicate, what: str, timeout: float = 20.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(0.05)
        raise AssertionError(f"timed out waiting for {what}: statuses {self.statuses()}, screen {self.screen()[-6:]}")

    # ---- what the stand-in shows and writes ----

    def statuses(self) -> list[str]:
        data = self.pipe.read_bytes() if self.pipe.exists() else b""
        return [value.decode() for value in OSC.findall(data)]

    def own_statuses(self) -> list[str]:
        """The statuses the stand-in's own process wrote, from its log in the kit."""
        return [row["status"] for row in self.log() if "status" in row]

    def log(self) -> list[dict]:
        path = self.kit / "agy-tui-call.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def screen(self) -> list[str]:
        try:
            return self.tmux("capture-pane", "-p", "-J", "-t", "s").splitlines()
        except AssertionError:
            return []

    def pane_pid(self) -> int:
        return int(self.tmux("display", "-p", "-t", "s", "#{pane_pid}"))

    def cli(self) -> int:
        """The wrapper's one child: the stand-in's own process."""
        (pid,) = self.wait(lambda: [p for p in children(self.pane_pid()) if "agy" in self._cmdline(p)], "the CLI")
        self.seen.add(pid)
        return pid

    @staticmethod
    def _cmdline(pid: int) -> str:
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
        except OSError:
            return ""

    def held(self, pid: int) -> list[str]:
        """The conversation ids whose `presence/<id>.lock` the process `pid` holds open."""
        ids = []
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                target = Path(os.readlink(f"/proc/{pid}/fd/{fd}"))
            except OSError:
                continue
            if target.parent == self.store / "presence" and target.suffix == ".lock":
                ids.append(target.stem)
        return sorted(ids)

    def flock_holders(self, cid: str) -> set[int]:
        """The pids `/proc/locks` names as holders of an exclusive `flock` on `presence/<cid>.lock`."""
        inode = os.stat(self.store / "presence" / f"{cid}.lock").st_ino
        holders = set()
        for line in Path("/proc/locks").read_text().splitlines():
            fields = line.split()
            if "->" in fields or fields[1:4] != ["FLOCK", "ADVISORY", "WRITE"]:
                continue
            if int(fields[5].split(":")[2]) == inode:
                holders.add(int(fields[4]))
        return holders

    def conversations(self) -> list[str]:
        folder = self.store / "conversations"
        return sorted(path.stem for path in folder.glob("*.db")) if folder.exists() else []

    def conversation(self) -> str:
        return self.wait(lambda: (self.conversations() or [None])[0], "a conversation")

    def row(self, cid: str, index: Path | None = None) -> dict | None:
        if not (index or self.index).exists():
            return None
        connection = sqlite3.connect(f"file:{index or self.index}?mode=ro", uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            found = connection.execute("SELECT * FROM conversation_summaries WHERE conversation_id = ?",
                                       (cid,)).fetchone()
        except sqlite3.OperationalError as error:     # the file is created a moment before its table
            assert "no such table" in str(error), error
            return None
        finally:
            connection.close()
        return dict(found) if found else None

    def state(self, cid: str) -> tuple | None:
        row = self.row(cid)
        return None if row is None else (row["status"], row["not_fully_idle"])

    def rows(self, cid: str, name: str = "transcript.jsonl") -> list[dict]:
        path = self.store / "brain" / cid / ".system_generated" / "logs" / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.endswith("}")]

    def labels(self, cid: str) -> list[str]:
        return [label(row) for row in self.rows(cid)]

    def watch(self, cid: str, until, what: str, timeout: float = 30.0) -> list[dict]:
        """Samples every 0.1 s of the last status, the index row and the transcript's labels, until `until(sample)`."""
        samples: list[dict] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            statuses = self.statuses()
            samples.append({"t": time.monotonic(), "status": statuses[-1] if statuses else None,
                            "statuses": statuses, "row": self.state(cid), "labels": self.labels(cid)})
            if until(samples[-1]):
                return samples
            time.sleep(0.1)
        raise AssertionError(f"timed out waiting for {what}: {samples[-1] if samples else None}")

    def keys(self, *keys: str) -> None:
        self.tmux("send-keys", "-t", "s", *keys)

    def release(self) -> None:
        (self.kit / "release-call").touch()

    def exit_status(self) -> int | None:
        text = self.exit_file.read_text().strip() if self.exit_file.exists() else ""
        return int(text) if text else None

    def close(self) -> None:
        subprocess.run(["tmux", "-S", str(self.socket), "kill-server"], env=self.env, capture_output=True,
                       check=False, timeout=10)
        for pid in self.seen:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        shutil.rmtree(self.socket_dir, ignore_errors=True)


@pytest.fixture
def pane(tmp_path):
    made: list[Pane] = []

    def start(mode: str = "ok", **options) -> Pane:
        made.append(Pane(tmp_path / f"p{len(made)}", mode, **options))
        return made[-1].start()

    yield start
    for each in made:
        each.close()


def done_seen(p: Pane) -> bool:
    return DONE in p.statuses()


def after(samples: list[dict], start, stop) -> list[dict]:
    """The samples from the first that meets `start` up to, not including, the first later one that meets `stop`."""
    first = next(i for i, sample in enumerate(samples) if start(sample))
    last = next((i for i in range(first, len(samples)) if stop(samples[i])), len(samples))
    return samples[first:last]


# ---- the status --------------------------------------------------------------------------------------------------

def test_ok_writes_the_recorded_values_in_order(pane):
    """Blocked for sign-in at the start, idle at the prompt, working from the prompt on, done after the reply."""
    p = pane("ok")
    p.wait(lambda: done_seen(p), "done")
    time.sleep(0.5)
    assert p.statuses() == [AUTH, IDLE, WORKING, DONE]


def test_the_sign_in_status_stands_about_a_second(pane):
    p = pane("block")
    first = p.wait(lambda: p.statuses()[:1] == [AUTH] and time.monotonic(), "auth")
    idle = p.wait(lambda: IDLE in p.statuses() and time.monotonic(), "idle")
    assert 0.6 <= idle - first <= 2.5


def test_no_sequence_without_the_variable(pane):
    p = pane("ok", status_on=False)
    cid = p.conversation()
    p.wait(lambda: REPLY in p.labels(cid), "the reply")
    p.wait(lambda: DONE in p.own_statuses(), "stand-in settlement")
    time.sleep(0.5)  # Allow queued output through pipe-pane before checking for absent sequences.
    assert (p.statuses(), p.own_statuses()[-1:]) == ([], [DONE])


def test_no_status_mode_writes_none_with_the_variable(pane):
    p = pane("no_status")
    cid = p.conversation()
    p.wait(lambda: REPLY in p.labels(cid), "the reply")
    time.sleep(0.5)
    assert p.statuses() == []


def test_first_key_after_done_turns_idle_and_a_submitted_line_is_a_turn(pane):
    p = pane("ok")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    p.keys("x")
    p.wait(lambda: p.statuses()[-1:] == [IDLE], "idle after the key")
    p.keys("y")
    time.sleep(0.5)
    assert p.statuses() == [AUTH, IDLE, WORKING, DONE, IDLE]
    p.keys("Enter")
    p.wait(lambda: p.statuses().count(DONE) == 2, "the typed line's done")
    inputs = [row for row in p.rows(cid) if row["type"] == "USER_INPUT"]
    assert (p.statuses()[-2:], [row["content"].split("\n")[1] for row in inputs]) == ([WORKING, DONE], ["T1", "xy"])


def test_unknown_state_after_the_reply(pane):
    p = pane("unknown_state")
    cid = p.conversation()
    p.wait(lambda: REPLY in p.labels(cid) and len(p.statuses()) == 4, "the fourth status")
    state = dict(field.split("=", 1) for field in p.statuses()[-1].split(":"))["state"]
    assert (p.statuses()[:3], state not in {"working", "idle", "done", "blocked"}) == ([AUTH, IDLE, WORKING], True)


def test_bg_never_stays_working(pane):
    p = pane("bg_never")
    cid = p.conversation()
    p.wait(lambda: REPLY in p.labels(cid), "the reply")
    time.sleep(6)
    assert (p.statuses(), p.state(cid)) == ([AUTH, IDLE, WORKING], (IDLE_ROW, 1))


def test_written_done_comes_from_another_process_during_a_tool_step(pane):
    """A done value reaches the pipe while the transcript ends on a tool call and the CLI's own status is working."""
    p = pane("written_done")
    cid = p.conversation()
    samples = p.watch(cid, lambda s: DONE in s["statuses"], "the written done")
    own = p.own_statuses()
    assert (samples[-1]["labels"][-1], own[-1]) == ("PLANNER_RESPONSE:run_command", WORKING)
    p.wait(lambda: p.own_statuses()[-1:] == [DONE], "the CLI's own done")
    assert (p.statuses(), p.labels(cid)[-1]) == ([AUTH, IDLE, WORKING, DONE, DONE], REPLY)


# ---- the lock ----------------------------------------------------------------------------------------------------

def test_the_lock_is_held_by_the_cli_process_itself(pane):
    p = pane("ok")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    pid = p.cli()
    assert (UUID.fullmatch(cid) is not None, p.held(pid), p.flock_holders(cid)) == (True, [cid], {pid})


def test_no_lock_holds_none(pane):
    p = pane("no_lock")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    assert (p.held(p.cli()), p.labels(cid)) == ([], ["USER_INPUT", REPLY])


def test_child_lock_a_child_holds_another_conversations_lock(pane):
    p = pane("child_lock")
    p.wait(lambda: done_seen(p), "done")
    (cid,) = [c for c in p.conversations() if p.rows(c)]
    pid = p.cli()
    holder = p.wait(lambda: [c for c in children(pid) if p.held(c)], "the child holding a lock")
    (other,) = p.held(holder[0])
    assert (p.held(pid), other != cid, other in p.conversations(), p.flock_holders(other)) == (
        [], True, True, set(holder))


def test_fork_moves_the_lock_to_the_new_conversation(pane):
    p = pane("ok")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    pid = p.cli()
    p.keys("-l", "/fork")
    p.keys("Enter")
    (fork,) = p.wait(lambda: [c for c in p.held(pid) if c != cid], "the fork's lock")
    assert (p.held(pid), p.flock_holders(cid), fork in p.conversations(), p.statuses()[-1]) == (
        [fork], set(), True, IDLE)


def test_no_prompt_creates_the_conversation_and_its_lock_and_no_input(pane):
    p = pane("no_prompt")
    cid = p.conversation()
    pid = p.cli()
    p.wait(lambda: p.held(pid), "the lock")
    time.sleep(1.5)
    assert (p.held(pid), p.rows(cid), WORKING in p.statuses()) == ([cid], [], False)


# ---- the store and the index -------------------------------------------------------------------------------------

def test_index_row_reads_running_during_the_turn_and_idle_after(pane):
    p = pane("block")
    cid = p.conversation()
    running = p.wait(lambda: p.row(cid), "the index row")
    pid = p.cli()
    open_files = [os.readlink(f"/proc/{pid}/fd/{fd}") for fd in os.listdir(f"/proc/{pid}/fd")]
    p.release()
    p.wait(lambda: done_seen(p), "done")
    idle = p.row(cid)
    connection = sqlite3.connect(f"file:{p.index}?mode=ro", uri=True)
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(conversation_summaries)")]
        journal = connection.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        connection.close()
    assert (columns, journal, str(p.index) in open_files) == (COLUMNS, "wal", False)
    assert ((running["status"], running["not_fully_idle"], running["last_user_input_step_index"]),
            (idle["status"], idle["not_fully_idle"], idle["last_user_input_step_index"]),
            json.loads(idle["workspace_uris"]), idle["nesting_depth"], idle["parent_conversation_id"]) == (
        (RUNNING_ROW, 1, -1), (IDLE_ROW, 0, -1), ["file://" + quote(str(p.cwd))], 0, None)


def test_transcript_pair_holds_the_measured_keys(pane):
    p = pane("ok", prompt="Remember the word")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    rows, full = p.rows(cid), p.rows(cid, "transcript_full.jsonl")
    first = rows[0]
    assert (rows == full, [label(row) for row in rows], set(first) - {"content"}, set(rows[1]) == REPLY_KEYS) == (
        True, ["USER_INPUT", REPLY], ROW_KEYS, True)
    assert (first["content"].startswith("<USER_REQUEST>\nRemember the word"),
            len(first["content"]) > len("<USER_REQUEST>\nRemember the word"),
            (first["source"], first["status"]), json.loads((p.store / "conversations" / f"{cid}.db")
                                                           .read_text().splitlines()[0])) == (
        True, True, ("USER_EXPLICIT", "DONE"), {"workspace": str(p.cwd)})


def test_no_row_writes_no_index_row(pane):
    p = pane("no_row")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    assert (p.row(cid), p.labels(cid)) == (None, ["USER_INPUT", REPLY])


def test_compacted_rewrites_the_transcript_shorter_then_appends(pane):
    p = pane("compacted")
    cid = p.conversation()
    path = p.store / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
    inode = p.wait(lambda: path.exists() and os.stat(path).st_ino, "the transcript")
    p.wait(lambda: done_seen(p), "done")
    labels = p.labels(cid)
    assert (os.stat(path).st_ino != inode, labels[0], labels[-1], len(labels) < len(p.rows(cid, "transcript_full.jsonl"))
            ) == (True, "CHECKPOINT", REPLY, True)


def test_index_replaced_leaves_the_old_file_idle_and_the_new_one_running(pane):
    """A coherent replacement: the old file's `-wal` and `-shm` are removed by name with it, so a reader that held a
    read-only connection to the old file (which keeps that log in place) reads the new file's row once it opens the
    path again."""
    p = pane("index_replaced")
    cid = p.conversation()
    p.wait(lambda: p.row(cid), "the index row")
    old = p.root / "old-index.db"
    os.link(p.index, old)
    inode = os.stat(old).st_ino
    held = sqlite3.connect(f"file:{p.index}?mode=ro", uri=True, timeout=5)
    try:
        held.execute("SELECT count(*) FROM conversation_summaries").fetchall()
        p.wait(lambda: os.stat(p.index).st_ino != inode, "the replacement")
        assert (p.statuses()[-1], p.state(cid)) == (DONE, (RUNNING_ROW, 1))
    finally:
        held.close()
    assert p.row(cid, old)["status"] == IDLE_ROW
    p.wait(lambda: p.statuses().count(DONE) == 2, "the turn of its own")
    assert (p.statuses(), p.state(cid), p.labels(cid)[-2:]) == (
        [AUTH, IDLE, WORKING, DONE, WORKING, DONE], (IDLE_ROW, 0), ["SYSTEM_MESSAGE", REPLY])


# ---- the screens -------------------------------------------------------------------------------------------------

def test_screens_ready_prompt_and_turn_status_lines(pane):
    p = pane("block")
    p.conversation()
    busy = p.wait(lambda: [row for row in p.screen() if row.startswith("esc to cancel")], "the busy status line")
    p.release()
    p.wait(lambda: done_seen(p), "done")
    look = agy_fork._Look(agy_fork._rows("\n".join(p.screen())), "running", None)
    assert (len(busy), agy_fork._Screen("x", None, p.cwd).ready(look)) == (1, True)


def test_trust_shows_the_dialog_and_writes_nothing(pane):
    p = pane("trust")
    p.wait(lambda: any(agy_fork.TRUST in row for row in p.screen()), "the dialog")
    time.sleep(1.5)
    assert (list(p.store.rglob("*")) if p.store.exists() else [], WORKING in p.statuses()) == ([], False)


@pytest.mark.parametrize("trusted", [None, "/elsewhere"], ids=["no_settings", "another_directory"])
def test_untrusted_directory_shows_the_dialog_unless_the_session_settings_trust_it(pane, trusted):
    """As the real CLI (E11): every scratch directory is one it never trusted."""
    p = pane("ok", trusted=trusted)
    p.wait(lambda: any(agy_fork.TRUST in row for row in p.screen()), "the dialog")
    time.sleep(1.5)
    assert (list(p.store.rglob("*.db")) if p.store.exists() else [], WORKING in p.statuses()) == ([], False)


def test_session_settings_that_trust_the_directory_show_no_dialog_and_write_no_settings(pane, tmp_path):
    settings = tmp_path / "p0" / "home" / ".gemini" / "antigravity-cli" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"trustedWorkspaces": ["/somewhere"]}\n')
    before = (settings.read_bytes(), settings.stat().st_mtime_ns)
    p = pane("ok")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    assert (any(agy_fork.TRUST in row for row in p.screen()), p.labels(cid)[:1]) == (False, ["USER_INPUT"])
    assert (settings.read_bytes(), settings.stat().st_mtime_ns) == before


def test_quote_trust_prints_the_sentence_after_the_conversation_exists(pane):
    p = pane("quote_trust")
    cid = p.conversation()
    p.wait(lambda: any(agy_fork.TRUST in row for row in p.screen()), "the quoted sentence")
    assert (p.labels(cid), p.held(p.cli())) == (["USER_INPUT", REPLY], [cid])


def test_auth_stays_blocked_and_makes_no_conversation(pane):
    p = pane("auth")
    p.wait(lambda: p.statuses(), "a status")
    time.sleep(3)
    assert (p.statuses(), p.conversations()) == ([AUTH], [])


def test_exit_unstarted_exits_1_before_any_write(pane):
    p = pane("exit_unstarted")
    status = p.wait(lambda: p.exit_status() is not None and p.exit_status() + 1, "the exit") - 1
    assert (status, p.store.exists(), p.statuses()) == (1, False, [])


def test_exit_early_exits_3_mid_turn(pane):
    p = pane("exit_early")
    cid = p.conversation()
    status = p.wait(lambda: p.exit_status() is not None and p.exit_status() + 1, "the exit") - 1
    assert (status, p.labels(cid)) == (3, ["USER_INPUT"])


# ---- the terminal ------------------------------------------------------------------------------------------------

def test_a_line_typed_during_a_turn_runs_as_its_own_turn_after_it(pane):
    p = pane("block")
    cid = p.conversation()
    p.wait(lambda: p.labels(cid) == ["USER_INPUT"], "the first input")
    p.keys("-l", "next")
    p.keys("Enter")
    time.sleep(0.5)
    assert p.labels(cid) == ["USER_INPUT"]
    p.release()
    p.wait(lambda: p.labels(cid).count(REPLY) == 2 and done_seen(p), "the queued line's turn")
    assert (p.labels(cid), p.rows(cid)[2]["content"].split("\n")[1], p.statuses()) == (
        ["USER_INPUT", REPLY, "USER_INPUT", REPLY], "next", [AUTH, IDLE, WORKING, DONE])


def test_stays_alive_until_hung_up(pane):
    p = pane("ok")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    pid = p.cli()
    time.sleep(2)
    assert alive(pid)
    p.tmux("kill-pane", "-t", "s")
    p.wait(lambda: not alive(pid), "the end after the hang-up", timeout=3)
    assert p.flock_holders(cid) == set()


def test_ignore_hup_outlives_the_hang_up(pane):
    p = pane("ignore_hup")
    p.conversation()
    p.wait(lambda: done_seen(p), "done")
    pid = p.cli()
    p.tmux("kill-pane", "-t", "s")
    time.sleep(2)
    assert alive(pid)


def test_question_ended_from_outside_appends_a_canceled_result(pane):
    p = pane("question")
    cid = p.conversation()
    p.wait(lambda: QUESTION in p.statuses(), "the question")
    before = p.labels(cid)
    p.tmux("kill-server")
    p.wait(lambda: p.rows(cid)[-1]["status"] == "CANCELED" and p.state(cid) == (IDLE_ROW, 0), "the canceled row",
           timeout=5)
    assert (p.statuses(), before[-1].startswith("PLANNER_RESPONSE:"), p.labels(cid)[-1], p.state(cid)) == (
        [AUTH, IDLE, WORKING, QUESTION], True, "GENERIC", (IDLE_ROW, 0))


# ---- the turn's end, held or not ---------------------------------------------------------------------------------

def _waits_then_runs_a_turn_of_its_own(p: Pane, cid: str) -> list[dict]:
    """Measure outstanding work from the index transition, which follows the reply."""
    samples = p.watch(cid, lambda s: s["status"] == DONE and s["row"] == (IDLE_ROW, 0), "the final done")
    wait = after(samples, lambda s: REPLY in s["labels"] and s["row"] == (IDLE_ROW, 1),
                 lambda s: "SYSTEM_MESSAGE" in s["labels"])
    assert (wait[-1]["t"] - wait[0]["t"] >= 4, p.labels(cid)[-2:], samples[-1]["statuses"]) == (
        True, ["SYSTEM_MESSAGE", REPLY], [AUTH, IDLE, WORKING, DONE])
    return wait


def test_bg_after_end_stays_working_with_the_row_not_fully_idle(pane):
    p = pane("bg_after_end")
    cid = p.conversation()
    pid = p.cli()
    p.wait(lambda: REPLY in p.labels(cid), "the reply")
    background = p.wait(lambda: children(pid), "the background command")
    sessions = {os.getsid(child) for child in background} - {os.getsid(pid)}
    task_line = p.wait(lambda: [row for row in p.screen() if "1 task(s)" in row], "the task line")
    wait = _waits_then_runs_a_turn_of_its_own(p, cid)
    assert ({(s["status"], s["row"]) for s in wait}, len(sessions), task_line[0].startswith("? for shortcuts")) == (
        {(WORKING, (IDLE_ROW, 1))}, 1, True)


def test_reconciled_row_reads_fully_idle_while_the_status_stays_working(pane):
    p = pane("reconciled")
    cid = p.conversation()
    wait = _waits_then_runs_a_turn_of_its_own(p, cid)
    assert ({s["status"] for s in wait}, (IDLE_ROW, 0) in {s["row"] for s in wait}) == ({WORKING}, True)


def test_timer_waits_with_no_process_of_its_own(pane):
    p = pane("timer")
    cid = p.conversation()
    pid = p.cli()
    p.wait(lambda: REPLY in p.labels(cid), "the reply")
    time.sleep(1)
    started = children(pid)
    wait = _waits_then_runs_a_turn_of_its_own(p, cid)
    assert ({(s["status"], s["row"]) for s in wait}, started, "PLANNER_RESPONSE:schedule" in p.labels(cid)) == (
        {(WORKING, (IDLE_ROW, 1))}, [], True)


def test_subagent_has_its_own_conversation_and_no_presence_file(pane):
    p = pane("subagent")
    cid = p.conversation()
    pid = p.cli()
    sub = p.wait(lambda: [c for c in p.conversations() if c != cid], "the subagent's conversation")[0]
    wait = _waits_then_runs_a_turn_of_its_own(p, cid)
    row = p.row(sub)
    assert ({(s["status"], s["row"]) for s in wait}, (row["parent_conversation_id"], row["nesting_depth"]),
            (p.store / "presence" / f"{sub}.lock").exists(), p.held(pid), p.labels(sub)[0]) == (
        {(WORKING, (IDLE_ROW, 1))}, (cid, 1), False, [cid], "SYSTEM_MESSAGE")


def test_daemon_is_done_and_fully_idle_while_its_child_runs_and_outlives_it(pane):
    p = pane("daemon")
    cid = p.conversation()
    pid = p.cli()
    p.wait(lambda: done_seen(p), "done")
    (daemon,) = children(pid)
    p.seen.add(daemon)
    time.sleep(1)
    assert (p.statuses()[-1], p.state(cid), os.getsid(daemon) != os.getsid(pid)) == (DONE, (IDLE_ROW, 0), True)
    p.tmux("kill-pane", "-t", "s")
    p.wait(lambda: not alive(pid), "the CLI's end", timeout=3)
    assert alive(daemon)


def test_early_done_reads_done_while_the_row_objects_then_a_turn_of_its_own(pane):
    p = pane("early_done")
    cid = p.conversation()
    samples = p.watch(cid, lambda s: s["statuses"].count(DONE) == 2 and s["row"] == (IDLE_ROW, 0), "the final done")
    early = after(samples, lambda s: s["status"] == DONE, lambda s: s["status"] != DONE)
    early = [s for s in early if s["t"] - early[0]["t"] >= 0.5]
    assert ({s["row"] for s in early}, early[-1]["t"] - early[0]["t"] >= 3, samples[-1]["statuses"],
            p.labels(cid)[-2:]) == ({(IDLE_ROW, 1)}, True, [AUTH, IDLE, WORKING, DONE, WORKING, DONE],
                                    ["SYSTEM_MESSAGE", REPLY])


def test_queued_reads_done_for_a_second_between_the_turns(pane):
    p = pane("queued")
    cid = p.conversation()
    p.wait(lambda: p.statuses().count(DONE) == 1, "the first done")
    first = time.monotonic()
    p.wait(lambda: p.statuses().count(WORKING) == 2, "the queued line's turn")
    gap = time.monotonic() - first
    p.wait(lambda: p.statuses().count(DONE) == 2, "the second done")
    assert (0.7 <= gap <= 2.5, p.statuses(), p.labels(cid)) == (
        True, [AUTH, IDLE, WORKING, DONE, WORKING, DONE], ["USER_INPUT", REPLY, "USER_INPUT", REPLY])


def test_question_ends_its_turn_on_the_ask_call(pane):
    p = pane("question")
    cid = p.conversation()
    p.wait(lambda: QUESTION in p.statuses(), "the question")
    time.sleep(1)
    assert (p.statuses(), p.labels(cid)[-1].startswith("PLANNER_RESPONSE:")) == (
        [AUTH, IDLE, WORKING, QUESTION], True)


def test_finish_ends_on_the_finish_call_and_its_done_result(pane):
    p = pane("finish")
    cid = p.conversation()
    p.wait(lambda: done_seen(p), "done")
    rows = p.rows(cid)
    assert ([label(row) for row in rows[-2:]], rows[-1]["status"], p.statuses()) == (
        ["PLANNER_RESPONSE:finish", "GENERIC"], "DONE", [AUTH, IDLE, WORKING, DONE])


def test_block_waits_for_the_release(pane):
    p = pane("block")
    cid = p.conversation()
    p.wait(lambda: p.labels(cid) == ["USER_INPUT"], "the input")
    time.sleep(1.5)
    assert (p.labels(cid), p.statuses()) == (["USER_INPUT"], [AUTH, IDLE, WORKING])
    p.release()
    p.wait(lambda: done_seen(p), "done")
    assert p.labels(cid) == ["USER_INPUT", REPLY]
