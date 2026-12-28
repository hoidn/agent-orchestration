"""Public managed workflow controls through real CLI processes and closed-PATH stand-ins."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated import live_control, runtime
from orchestrator.workflow.evaluated.live_control import Control, submit
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.test_live_codex import install_live_codex, live_codex_program, requests
from tests.test_live_pi import captures, install_live_pi
from tests.test_workflow_evaluated_command_lifecycle import _publish
from tests.test_workflow_evaluated_observer_cli import cli, command, environment

WORK = '(provider-result worker :prompt (draft-work :brief brief) :model "gpt-6-luna" :effort "low")'
LEAD = '(agent responder :model "gpt-6-luna" :effort "low")'
PROGRAM = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule live) (export run)
  (defrecord Result (draft String) (checks String))
  (defprompt draft-work (:fills (brief :text)) -> String "{{brief}}")
  (defworkflow run ((brief String)) -> Result
    (let* ((outer {LEAD}) (inner {LEAD})
           (result
             (with-lead outer
               (with-lead inner
                 (parallel
                   ((draft :workspace "draft" (expose {WORK}))
                    (checks :workspace "checks" {WORK}))
                   (record Result :draft draft :checks checks))))))
      result)))
'''
DIRECT = f'(parallel ((work (expose {WORK}))) work)'
ARGS = ("run", "live.orc", "--source-root", ".", "--input", "brief=Write a guide.")


def answer(question="pick", value="yes"):
    return {"variant": "Answer", "answers": [{"id": question, "value": value}]}


def worker(root, **plan):
    root.mkdir(exist_ok=True)
    (root / ".orc-live-codex.json").write_text(json.dumps(plan))


def setup(root, monkeypatch, body=None, **pi):
    install_live_codex(root, monkeypatch)
    install_live_pi(root, monkeypatch)
    source = PROGRAM
    if body is not None:
        source = source[:source.index("-> Result")] + f"-> String {body}))"
    (root / "live.orc").write_text(source)
    (root / "providers.json").write_text(json.dumps({"worker": "codex", "responder": "pi"}))
    (root / ".orc-live-pi.json").write_text(json.dumps(pi))


def wait(check):
    deadline = monotonic() + 7
    while monotonic() < deadline:
        if value := check():
            return value
        sleep(.015)
    pytest.fail(f"timed out waiting for {check}")


def run_dir(root, state_dir=".orchestrate/runs"):
    return wait(lambda: next((header.parent for header in (root / state_dir).glob("*/run.json")), None))


@pytest.mark.parametrize("state_dir", [".orchestrate/runs", "../runs"])
def test_run_dir_waits_for_published_header(tmp_path, monkeypatch, state_dir):
    root = tmp_path / "workspace"
    root.mkdir()
    run = root / state_dir / "new"
    run.mkdir(parents=True)
    monkeypatch.setattr("tests.test_live_cli.sleep", lambda _: (run / "run.json").write_text("{}"))
    assert run_dir(root, state_dir) == run
    assert (run / "run.json").is_file()


@contextmanager
def launch(root, *args):
    proc = subprocess.Popen(command(root, *(args or ARGS)), cwd=root, env=environment(root),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        yield proc
    except BaseException:
        if proc.poll() is not None and proc.returncode != 0:
            _, stderr = proc.communicate(timeout=5)
            print(stderr)
        raise
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.communicate(timeout=10)


def finished(proc):
    _, stderr = proc.communicate(timeout=12)
    assert proc.returncode == 0, stderr


def full_report(root, run):
    result = cli(root, "report", "--run-id", run.name, "--format", "json", "--runs-root", os.path.relpath(run.parent, root))
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def report(root, run):
    return full_report(root, run)["run"]


def poll(root, run, condition):
    def ready():
        data = report(root, run).get("live")
        return data if data and condition(data) else None
    return wait(ready)


def send(root, run, action, key, payload, nonce=None):
    args = ["live", action, run.name, key, "--stdin", "--state-dir", os.path.relpath(run.parent, root)]
    if nonce:
        args.extend(["--nonce", nonce])
    text = json.dumps(payload) if action == "answer" else payload
    result = subprocess.run(command(root, *args), cwd=root, env=environment(root), capture_output=True,
                            text=True, input=text, timeout=6)
    assert result.returncode in (0, 2), result.stderr
    assert result.stdout, result.stderr
    return json.loads(result.stdout)


def replay(root, run, *directories):
    before = (run / "memo.jsonl").read_bytes()
    prior_calls = [requests(path) for path in directories]
    prior_pi = captures(root) if (root / "pi-launches.jsonl").exists() else []
    prior_outputs = report(root, run)["workflow_outputs"]
    assert prior_outputs is not None
    resumed = cli(root, "resume", run.name)
    assert resumed.returncode == 0, resumed.stderr
    assert (run / "memo.jsonl").read_bytes() == before
    assert prior_calls and [requests(path) for path in directories] == prior_calls
    assert (captures(root) if prior_pi else []) == prior_pi
    assert report(root, run)["workflow_outputs"] == prior_outputs


def rows(run):
    return [json.loads(line) for line in (run / "memo.jsonl").read_text().splitlines()]


def question(name):
    return {"questions": [{"id": name, "prompt": "Pick an option.", "options": ["yes", "no"], "free_text": False}]}


@pytest.mark.parametrize("policy", ["retry", "human", "budget", "cap"])
def test_public_retry_after_confirmed_managed_codex_failure(tmp_path, monkeypatch, policy):
    scoped = policy == "retry"
    setup(tmp_path, monkeypatch,
          f"(let* ((lead {LEAD})) (with-lead lead {DIRECT}))" if scoped else DIRECT,
          responders={"pick": {"fresh": {"terminal": answer(), "count": int(scoped)}}})
    asked = policy in {"retry", "human"}
    worker(tmp_path, requests=["ask"] if asked else [], steers=int(scoped),
           user_start="paired", steer_start="paired", failure="overload", pause_terminal=True)
    flags = ("--max-cost-usd", "1") if policy == "cap" else ()
    with launch(tmp_path, *ARGS, "--max-retries", "0" if policy == "budget" else "1", "--retry-delay", "0",
                *flags) as proc:
        run = run_dir(tmp_path)
        if policy == "human":
            request, = poll(tmp_path, run, lambda live: live["requests"])["requests"]
            assert send(tmp_path, run, "answer", request["key"], answer())["disposition"] == "won"
        wait((tmp_path / "ready").is_file)
        if asked:
            wait(lambda: any(row.get("record") == "live_decision" and row.get("disposition") == "acknowledged"
                             for row in rows(run)))
        if scoped:
            worker(tmp_path)
        (tmp_path / "release").touch()
        _, stderr = proc.communicate(timeout=12)
        assert (proc.returncode == 0) == scoped, stderr

    journal = rows(run)
    wire = requests(tmp_path)
    starts = [row for row in wire if row["method"] == "turn/start"]
    first, = [row["turn"] for row in journal if row["record"] == "live_turn_bound"
              and row["turn"]["native_turn"] == starts[0]["turn"]]
    failed, = [row for row in journal if row["record"] == "failed" and row["identity"] == first["activation"]]
    closed, = [row for row in journal if row["record"] == "live_turn_closed"
               and (row["activation"], row["attempt"]) == (first["activation"], first["attempt"])]
    assert failed["code"] == "provider_exit_nonzero" and journal.index(closed) < journal.index(failed)
    assert failed["exit_info"]["error"] == {"type": "serverOverloaded"}
    if asked:
        _assert_managed_inputs_before_failure(journal, first, closed, scoped)
    assert len(starts) == (2 if scoped else 1)
    if scoped:
        _assert_fresh_managed_retry(journal, first, failed, wire, starts)
        replay(tmp_path, run, tmp_path)
    else:
        assert "retry_at" not in failed
    _assert_managed_failure_artifacts(run, journal, failed, wire)


def _assert_managed_inputs_before_failure(journal, first, closed, scoped):
    acknowledged = {row["nonce"]: row for row in journal if row["record"] == "live_decision"
                    and row["turn"] == first and row["disposition"] == "acknowledged"}
    proposals = [row for row in journal if row["record"] == "live_proposed" and row["nonce"] in acknowledged]
    assert sorted(row["action"] for row in proposals) == (["reply", "steer"] if scoped else ["reply"])
    assert all((row["scope"] is not None) == scoped for row in proposals)
    assert all(journal.index(row) < journal.index(closed) for row in acknowledged.values())


def _assert_fresh_managed_retry(journal, first, failed, wire, starts):
    retry, = [row for row in journal if row["record"] == "live_turn_bound"
              and row["turn"]["activation"] == first["activation"] and row["turn"]["attempt"] == 2]
    assert isinstance(failed["retry_at"], (float, int)) and journal.index(failed) < journal.index(retry)
    assert retry["turn"]["native_turn"] == starts[1]["turn"] != first["native_turn"]
    assert starts[0]["key"] != starts[1]["key"]
    assert len({row["thread"] for row in wire if row["method"] == "thread/start"}) == 2
    assert len([row for row in wire if row["method"] == "reply"]) == 1
    steer, = [row for row in wire if row["method"] == "turn/steer"]
    assert steer["expectedTurnId"] == first["native_turn"]


def _assert_managed_failure_artifacts(run, journal, failed, wire):
    started, = [row for row in journal if row["record"] == "started" and row["identity"] == failed["identity"]
                and row["attempt"] == 1]
    attempt = (run / started["result_path"]).parent
    usage = json.loads((attempt / "usage.json").read_text())
    assert usage["status"] == "reported" and usage["complete"] is False
    assert usage["rows"][0]["tokens"] == {"input": 10, "output": 3, "cache_read": 2, "cache_write": 0}
    stdout = (attempt / "stdout.txt").read_text()
    first_thread = next(row["thread"] for row in wire if row["method"] == "thread/start")
    first_start = next(row for row in wire if row["method"] == "turn/start")
    receipt, = [row for line in stdout.splitlines() if (row := json.loads(line))["type"] == "orc.failed"]
    assert receipt == {"type": "orc.failed", "request_key": first_start["key"], "thread": first_thread,
                       "native_turn": first_start["turn"], "code": "serverOverloaded"}
    assert "private overload detail" not in stdout
    assert "private overload detail" not in json.dumps(failed)


def test_resume_cannot_infer_settled_failure_from_managed_codex_capture(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], failure="unanswered")
    result = cli(tmp_path, *ARGS, "--max-retries", "1", "--retry-delay", "0")
    assert result.returncode != 0 and "[live_codex_unresolved]" in result.stderr
    run = run_dir(tmp_path)
    records = rows(run)
    started, = [row for row in records if row["record"] == "started"]
    assert not any(row["record"] in {"live_turn_closed", "failed"} for row in records)
    stdout = (run / started["result_path"]).parent / "stdout.txt"
    assert any(json.loads(line)["type"] == "orc.failed" for line in stdout.read_bytes().splitlines())
    before = requests(tmp_path)
    worker(tmp_path)
    resume = cli(tmp_path, "resume", run.name, "--max-retries", "1")
    assert resume.returncode != 0 and "[live_recovery_pending]" in resume.stderr
    assert requests(tmp_path) == before


def setup_slice(root, monkeypatch):
    setup(root, monkeypatch, responders={
        "pick": {"fresh": {"wait_for": "release-draft"}},
        "review": {
            "continued": {"terminal": {"variant": "Pass"}, "wait_for": "release-inner", "ready": "inner-ready"},
            "fresh": {"terminal": answer("review"), "count": 0, "wait_for": "release-outer", "ready": "outer-ready"},
        },
    })
    worker(root / "draft", requests=["ask", "item/commandExecution/requestApproval"], arguments=question("pick"), pause_reply=True,
           result="draft result")
    worker(root / "checks", requests=["ask"], arguments=question("review"), wait_for="../pi-ready",
           result="check result")


@pytest.mark.parametrize("human_first", [True, False])
def test_first_slice(tmp_path, monkeypatch, human_first):
    root = tmp_path
    setup_slice(root, monkeypatch)
    with launch(root) as proc:
        wait(lambda: proc.poll() is not None or (root / "pi-ready").is_file())
        if proc.poll() is not None:
            finished(proc)
        run = run_dir(root)
        opened = poll(root, run, lambda live: len(live["requests"]) == 2)
        draft, checks = opened["requests"]
        assert draft["key"] != checks["key"]
        assert draft["questions"] == question("pick")["questions"]
        assert checks["questions"] == question("review")["questions"]
        assert draft["route"] == checks["route"] and len(draft["route"]) == 2
        assert all("answer" in request["actions"] for request in (draft, checks))
        assert all(request["deadline"] > 0 for request in (draft, checks))
        assert "call-1" not in json.dumps(opened)
        (root / "release-draft").touch()
        wait((root / "draft/ready").is_file)
        wait((root / "inner-ready").is_file)
        poll(root, run, lambda live: any(row["action"] == "steer" and row["disposition"] == "acknowledged"
                                        for row in live["deliveries"]))
        (root / "draft/release").touch()
        poll(root, run, lambda live: any(turn["key"] == draft["target"] and not turn["actions"]
                                         for turn in live["turns"]))
        (root / "release-inner").touch()
        wait((root / "outer-ready").is_file)
        passed = poll(root, run, lambda live: live["requests"][1]["generation"] == 1)["requests"][1]
        assert passed["key"] != checks["key"] and passed["responder"] == checks["route"][1]
        assert send(root, run, "answer", checks["key"], answer("review", "no"))["disposition"] == "stale"
        if not human_first:
            (root / "release-outer").touch()
            poll(root, run, lambda live: live["requests"][1]["delivery"] == "acknowledged")
        decision = send(root, run, "answer", passed["key"], answer("review", "no"))
        assert decision["disposition"] == ("won" if human_first else "stale")
        (root / "release-outer").touch()
        finished(proc)
    evidence = rows(run)
    opened_rows = [row for row in evidence if row["record"] == "live_request_opened"]
    assert [row["request_id"] for row in opened_rows] == ["call-1", "call-1"]
    first_winner = next(i for i, row in enumerate(evidence) if row.get("disposition") == "won")
    assert sum(row["record"] == "live_request_opened" for row in evidence[:first_winner]) == 2
    draft_calls, check_calls = requests(root / "draft"), requests(root / "checks")
    assert [len([row for row in calls if row["method"] == "reply" and "result" in row])
            for calls in (draft_calls, check_calls)] == [1, 1]
    assert [row["id"] for row in draft_calls if row["method"] == "reply" and "error" in row] == [2]
    exposed_turn = opened_rows[0]["turn"]["native_turn"]
    assert [row["expectedTurnId"] for row in draft_calls if row["method"] == "turn/steer"] == [exposed_turn]
    assert not any(row["method"] == "turn/steer" for row in check_calls)
    inner, delayed, outer = captures(root)
    assert inner["path"] == delayed["path"] != outer["path"]
    assert inner["steering_targets"] == delayed["steering_targets"] and not outer["steering_targets"]
    assert outer["questions"] == question("review")["questions"]
    visible = json.dumps(report(root, run))
    assert all(value not in visible for value in (exposed_turn, inner["path"], outer["path"]))
    assert report(root, run)["workflow_outputs"] == {"draft": "draft result", "checks": "check result"}
    replay(root, run, root / "draft", root / "checks")


def pending(root, run):
    live = poll(root, run, lambda state: state["requests"] and state["generation"])
    (request,) = live["requests"]
    return Control(live["generation"], uuid4().hex, "answer", request["target"], answer(), request=request["key"])


def raw_packet(run, command):
    with closing(WorkspaceFiles(run)) as files:
        packet = dict(challenge=uuid4().hex, run=live_control._run(files), command=asdict(command))
        return json.dumps(packet).encode()


def raw_submit(run, frame, *, declared=None):
    with closing(WorkspaceFiles(run)) as files, socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(3)
        conn.connect(live_control._address(files))
        conn.sendall(struct.pack("!I", len(frame) if declared is None else declared) + frame)
        conn.shutdown(socket.SHUT_WR)
        first = conn.recv(4)
        if not first:
            return None
        size, = struct.unpack("!I", first)
        return json.loads(conn.recv(size))


def test_frame_limit(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        command = pending(tmp_path, run)
        body = raw_packet(run, command).ljust(65536)
        assert raw_submit(run, b"", declared=65537) is None
        for malformed in (b"\xff", b'{"run":null,"run":null}', body[:-1], b'{"value":NaN}'):
            assert raw_submit(run, malformed, declared=65536 if malformed == body[:-1] else None) is None
        assert raw_submit(run, body.replace(b'"command":', b'"event":  ')) is None
        oversized_writes = sum(row["record"] == "live_proposed" for row in rows(run))
        accepted = raw_submit(run, body)
        accepted_bytes = len(body) if accepted["disposition"] == "won" else 0
        assert accepted_bytes == 65536 and oversized_writes == 0
        finished(proc)


@pytest.mark.parametrize(("stalled", "hide_global_lock_row"),
                         [(False, False), (True, False), (False, True)],
                         ids=["slow", "stalled", "fdinfo-fallback"])
def test_admitted_answer_commit(tmp_path, monkeypatch, stalled, hide_global_lock_row):
    install_live_codex(tmp_path, monkeypatch)
    worker(tmp_path, requests=["ask"], pause_terminal=True)
    if hide_global_lock_row:
        from io import StringIO

        real_open = open

        def without_global_lock_row(path, *args, **kwargs):
            if os.fspath(path) == "/proc/locks":
                return StringIO("")
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(live_control, "open", without_global_lock_row, raising=False)
    append = runtime.append_record
    release = Event()

    def slow_append(path, row, **kwargs):
        if row["record"] == "live_proposed":
            if stalled:
                assert release.wait(5)
            else:
                sleep(1.2)
        return append(path, row, **kwargs)

    monkeypatch.setattr(runtime, "append_record", slow_append)
    if stalled:
        monkeypatch.setattr(live_control, "_COMMAND_TIMEOUT", .2)
    with _publish(tmp_path, live_codex_program(tmp_path)) as authority, ThreadPoolExecutor(1) as pool:
        run = authority.run_root
        result = pool.submit(runtime.execute_pure_run, authority, {}, run_id=run.name, workspace=tmp_path,
                             chat=True, public_live=True)
        try:
            command = pending(tmp_path, run)
            if stalled:
                with pytest.raises(ValueError, match="incomplete live control frame"):
                    submit(run, command)
            else:
                first = submit(run, command)
                assert first.disposition == "won"
                wait((tmp_path / "ready").is_file)
                assert submit(run, command) == first
        finally:
            release.set()
            (tmp_path / "release").touch()
        assert result.result(timeout=8) == (0, "done")
    assert sum(row["record"] == "live_proposed" for row in rows(run)) == 1
    assert sum(row["method"] == "reply" for row in requests(tmp_path)) == 1


def test_expired_queued_control_has_no_effect(tmp_path):
    from queue import Queue
    from types import SimpleNamespace

    from orchestrator.run_lock import run_writer_lock

    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        queue = Queue()
        coordinator = SimpleNamespace(authority=SimpleNamespace(run_files=files, source_bundle=None),
                                      context={"workspace": tmp_path}, queue=queue)
        listener = live_control.Listener(coordinator)
        try:
            command = Control(listener.generation, "late", "steer", "target", "note")
            with pytest.raises(ValueError, match="incomplete live control frame"):
                live_control._exchange(files, command=asdict(command))
            kind, args, done = queue.get_nowait()
            assert kind == "operator" and queue.empty()
            assert listener.handle(*args) == {}
            done.set_result({})
        finally:
            listener.close()


def test_status_reply_completed_after_its_deadline_is_discarded(monkeypatch):
    from types import SimpleNamespace

    current_time = 0

    def enqueue(request):
        nonlocal current_time
        _, (_, deadline, _), done = request
        current_time = deadline + .01
        done.set_result({"nonce": "late", "state": "draining"})

    monkeypatch.setattr(live_control, "monotonic", lambda: current_time)
    queue = SimpleNamespace(put_nowait=enqueue)
    listener = SimpleNamespace(coordinator=SimpleNamespace(queue=queue))
    status = live_control._EditMessage(Control("generation", "late", "status", "", ""), None)
    with pytest.raises(TimeoutError):
        live_control.Listener._dispatch(listener, status)


def test_fdinfo_fallback_reads_only_run_lock_descriptors(tmp_path, monkeypatch):
    from io import StringIO

    from orchestrator.run_lock import run_writer_lock

    pid = os.getpid()
    real_open = open
    read_fds = set()
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        info = os.stat("run.lock", dir_fd=files.root_fd, follow_symlinks=False)
        lock_fds = set()
        with os.scandir(f"/proc/{pid}/fd") as entries:
            for entry in entries:
                target = os.stat(entry.path)
                if (target.st_dev, target.st_ino) == (info.st_dev, info.st_ino):
                    lock_fds.add(entry.name)
        assert lock_fds

        def only_open_lock_fdinfo(path, *args, **kwargs):
            path = os.fspath(path)
            if path == "/proc/locks":
                return StringIO("")
            if path.startswith(f"/proc/{pid}/fdinfo/"):
                fd = path.rsplit("/", 1)[1]
                assert fd in lock_fds
                read_fds.add(fd)
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(live_control, "open", only_open_lock_fdinfo, raising=False)
        assert live_control._owns_lock(files, os.getpid())
        assert read_fds and read_fds <= lock_fds


def test_lock_ownership_rejects_another_pid_and_an_unlocked_file(tmp_path, monkeypatch):
    from io import StringIO

    from orchestrator.run_lock import run_writer_lock

    real_open = open
    monkeypatch.setattr(live_control, "open",
                        lambda path, *args, **kwargs: StringIO("") if os.fspath(path) == "/proc/locks"
                        else real_open(path, *args, **kwargs), raising=False)
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        assert not live_control._owns_lock(files, 2_147_483_647)

    unlocked = tmp_path / "unlocked"
    unlocked.mkdir()
    with (unlocked / "run.lock").open("w"):
        with closing(WorkspaceFiles(unlocked)) as files:
            assert not live_control._owns_lock(files, os.getpid())


def test_lock_ownership_rechecks_lock_file_after_fdinfo_scan(tmp_path, monkeypatch):
    from io import StringIO

    from orchestrator.run_lock import run_writer_lock

    pid = os.getpid()
    real_open = open
    replaced = False
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        def replace_lock_during_scan(path, *args, **kwargs):
            nonlocal replaced
            path = os.fspath(path)
            if path == "/proc/locks":
                return StringIO("")
            if path.startswith(f"/proc/{pid}/fdinfo/") and not replaced:
                (tmp_path / "run.lock").unlink()
                (tmp_path / "run.lock").touch()
                replaced = True
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(live_control, "open", replace_lock_during_scan, raising=False)
        assert not live_control._owns_lock(files, pid)
        assert replaced


@pytest.mark.parametrize("lock_line", [
    "lock: 1: FLOCK ADVISORY READ {pid} {identity} 0 EOF\n",
    "lock: 1: FLOCK ADVISORY WRITE {other_pid} {identity} 0 EOF\n",
    "lock: 1: FLOCK ADVISORY WRITE {pid} 00:00:1 0 EOF\n",
    "lock: 1: FLOCK ADVISORY WRITE\n",
    "lock: 1: FLOCK ADVISORY WRITE {pid} {identity} 0 EOF",
])
def test_lock_ownership_ignores_invalid_fdinfo_records(tmp_path, monkeypatch, lock_line):
    from io import StringIO

    from orchestrator.run_lock import run_writer_lock

    pid = os.getpid()
    real_open = open
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        info = os.stat("run.lock", dir_fd=files.root_fd, follow_symlinks=False)
        identity = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
        invalid = lock_line.format(pid=pid, other_pid=pid + 1, identity=identity)

        def invalid_records(path, *args, **kwargs):
            path = os.fspath(path)
            if path == "/proc/locks":
                return StringIO("")
            if path.startswith(f"/proc/{pid}/fdinfo/"):
                return StringIO(invalid)
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(live_control, "open", invalid_records, raising=False)
        assert not live_control._owns_lock(files, pid)


def test_lock_ownership_rejects_a_record_beyond_the_fdinfo_byte_limit(tmp_path, monkeypatch):
    from io import StringIO

    from orchestrator.run_lock import run_writer_lock

    pid = os.getpid()
    real_open = open
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files:
        info = os.stat("run.lock", dir_fd=files.root_fd, follow_symlinks=False)
        identity = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
        exact = f"lock: 1: FLOCK ADVISORY WRITE {pid} {identity} 0 EOF\n"
        record = ("unrelated: " + "x" * 48 + "\n") * 200 + exact

        def oversized_fdinfo(path, *args, **kwargs):
            path = os.fspath(path)
            if path == "/proc/locks":
                return StringIO("")
            if path.startswith(f"/proc/{pid}/fdinfo/"):
                return StringIO(record)
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(live_control, "open", oversized_fdinfo, raising=False)
        assert not live_control._owns_lock(files, pid)


def test_silent_control_endpoint_is_not_retried(tmp_path, monkeypatch):
    from orchestrator.run_lock import run_writer_lock

    monkeypatch.setattr(live_control, "_COMMAND_TIMEOUT", .1)
    with run_writer_lock(tmp_path), closing(WorkspaceFiles(tmp_path)) as files, socket.socket(socket.AF_UNIX) as server:
        server.bind(live_control._address(files))
        server.listen()
        command = Control("generation", "once", "steer", "target", "note")
        with pytest.raises(TimeoutError):
            live_control._exchange(files, command=asdict(command))
        server.setblocking(False)
        with server.accept()[0] as conn:
            assert live_control._receive(conn)["command"] == asdict(command)
        with pytest.raises(BlockingIOError):
            server.accept()


def test_control_frame_timeout(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], pause_terminal=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        command = pending(tmp_path, run)
        with closing(WorkspaceFiles(run)) as files, socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(2)
            conn.connect(live_control._address(files))
            conn.sendall(struct.pack("!I", 65536))
            assert conn.recv(1) == b""
        assert submit(run, command).disposition == "won"
        (tmp_path / "release").touch()
        finished(proc)
    assert sum(row["record"] == "live_proposed" for row in rows(run)) == 1


def test_control_replay(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], pause_terminal=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        command = pending(tmp_path, run)
        first = submit(run, command)
        wait((tmp_path / "ready").is_file)
        repeated = submit(run, command)
        conflict = submit(run, replace(command, payload=answer(value="no")))
        assert first == repeated and first.disposition == "won" and conflict.disposition == "rejected"
        assert submit(run, replace(command, generation=uuid4().hex)).disposition == "stale"
        assert submit(run, replace(command, nonce="new", target="not-a-target")).disposition == "stale"
        (tmp_path / "release").touch()
        finished(proc)
    assert sum(row["record"] == "live_proposed" for row in rows(run)) == 1
    replay(tmp_path, run, tmp_path)


def test_closed_policy_and_restricted_child(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], wait_for="probe", probe_file="address", pause=True)
    with launch(tmp_path, *ARGS, "--no-chat"):
        run = run_dir(tmp_path)
        with closing(WorkspaceFiles(run)) as files:
            (tmp_path / "address").write_text(live_control._address(files)[1:])
        (tmp_path / "probe").touch()
        wait((tmp_path / "ready").is_file)
        command = pending(tmp_path, run)
        assert not report(tmp_path, run)["live"]["requests"][0]["actions"]
        assert raw_submit(run, raw_packet(run, command))["disposition"] == "denied"
        assert send(tmp_path, run, "answer", command.request, answer())["disposition"] == "denied"
        assert submit(run, replace(command, action="steer", payload="text", request=None)).disposition == "denied"
        child_controls_accepted = any(row["accepted"] for row in requests(tmp_path) if row["method"] == "probe")
        assert not child_controls_accepted and any(row["method"] == "probe" for row in requests(tmp_path))
        assert not any(row["record"] == "live_proposed" for row in rows(run))


def test_untrusted_input_and_legacy_mailbox(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        command = pending(tmp_path, run)
        view = report(tmp_path, run)
        turn, = view["live"]["turns"]
        assert turn["selection"] != turn["key"]
        record = next(row for row in rows(run) if row["record"] == "started")
        mailbox = run / Path(record["result_path"]).parent / "messages"
        mailbox.mkdir()
        (mailbox / "0001.json").write_text(json.dumps({"record": "live_proposed", "nonce": "forged"}))
        legacy = cli(tmp_path, "message", run.name, "old", "--step", turn["activation"])
        assert legacy.returncode == 1 and "no_open_input" in legacy.stderr
        assert raw_submit(run, raw_packet(run, command).replace(b'"action": "answer"', b'"action": "reply"')) is None
        assert raw_submit(run, raw_packet(run, command).replace(b'"run": ', b'"run": "wrong", "x": ')) is None
        assert submit(run, replace(command, payload=answer(value="wrong"))).disposition == "invalid"
        assert send(tmp_path, run, "answer", command.request, answer())["disposition"] == "won"
        finished(proc)
    assert [row["action"] for row in rows(run) if row["record"] == "live_proposed"] == ["reply"]


def test_map_activation(tmp_path, monkeypatch):
    body = f'''(list/map-effect ((dir (list "one" "two"))) :max 2 :parallel 2 :workspace dir
        (parallel ((draft (expose {WORK}))) draft))'''
    setup(tmp_path, monkeypatch, body)
    path = tmp_path / "live.orc"
    path.write_text(path.read_text().replace("-> String (list/map-effect", "-> List[String] (list/map-effect"))
    for name in ("one", "two"):
        worker(tmp_path / name, requests=["ask"], steers=1, result=name)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda data: len(data["requests"]) == 2 and data["generation"])
        turns = sorted(live["turns"], key=lambda turn: turn["activation"])
        draft_keys = [turn["key"] for turn in turns]
        assert draft_keys[0] != draft_keys[1]
        for turn, name in zip(turns, ("one", "two")):
            assert send(tmp_path, run, "steer", turn["key"], name)["disposition"] == "proposed"
            request = next(row for row in live["requests"] if row["target"] == turn["key"])
            assert send(tmp_path, run, "answer", request["key"], answer())["disposition"] == "won"
        finished(proc)
    misdirected_writes = [row for name in ("one", "two") for row in requests(tmp_path / name)
                          if row["method"] == "turn/steer" and row["input"][0]["text"] != name]
    assert misdirected_writes == []
    assert report(tmp_path, run)["workflow_outputs"] == ["one", "two"]
    replay(tmp_path, run, tmp_path / "one", tmp_path / "two")


def test_idle_lead_conversation(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda data: data["scopes"] and data["scopes"][0]["actions"])
        scope, = live["scopes"]
        initial = send(tmp_path, run, "converse", scope["key"], "Follow up", "first")
        assert initial["disposition"] == "queued"
        next_view = poll(tmp_path, run, lambda data: data["scopes"][0]["predecessor"] != scope["predecessor"])
        assert next_view["scopes"][0]["key"] != scope["key"]
        before = captures(tmp_path)
        assert send(tmp_path, run, "converse", scope["key"], "Follow up", "first") == initial
        assert send(tmp_path, run, "converse", scope["key"], "Changed", "first")["disposition"] == "rejected"
        assert send(tmp_path, run, "converse", next_view["scopes"][0]["key"], "Follow up",
                    "first")["disposition"] == "rejected"
        assert send(tmp_path, run, "converse", scope["key"], "Stale")["disposition"] == "stale"
        assert captures(tmp_path) == before
        (tmp_path / "release").touch()
        finished(proc)
    service, = [row["service_input"] for row in rows(run) if row.get("service_input")]
    assert service["payload"]["writer_generation"] == live["generation"]
    assert report(tmp_path, run)["workflow_outputs"] == "lead result"
    replay(tmp_path, run, tmp_path)


def test_headless_answer_survives_unrelated_journal_advance(tmp_path, monkeypatch):
    from argparse import Namespace

    from orchestrator.cli.commands.live import _command

    root = tmp_path / "workspace"
    root.mkdir()
    setup(root, monkeypatch, DIRECT)
    worker(root, requests=["ask"], steers=1, pause_terminal=True)
    monkeypatch.chdir(root)
    with launch(root, *ARGS, "--state-dir", "../runs") as proc:
        run = run_dir(root, "../runs")
        live = poll(root, run, lambda state: state["requests"] and state["requests"][0]["actions"])
        question, = live["requests"]
        frontier = (run / "memo.jsonl").stat().st_size
        connect = live_control._connected

        def advance(files):
            monkeypatch.setattr(live_control, "_connected", connect)
            assert send(root, run, "steer", question["target"], "Context", "earlier")["disposition"] == "proposed"
            later = poll(root, run, lambda state: any(
                row.get("nonce") == "earlier" and row["disposition"] == "acknowledged" for row in state["deliveries"]))
            assert later["requests"] == live["requests"] and later["generation"] == live["generation"]
            assert (run / "memo.jsonl").stat().st_size > frontier
            assert live_control._exchange(files, frontier=frontier) == {}
            return connect(files)

        monkeypatch.setattr(live_control, "_connected", advance)
        args = Namespace(nonce="headless-answer", live_action="answer", key=question["key"])
        result = _command(args, run, answer())
        assert result.disposition == "won"
        wait((root / "ready").is_file)
        assert _command(args, run, answer()) == result
        assert _command(args, run, answer(value="no")).disposition == "rejected"

        sibling = tmp_path / "sibling"
        sibling.mkdir()
        with monkeypatch.context() as different:
            different.chdir(sibling)
            assert _command(args, run, answer()).disposition == "stale"
        (root / "release").touch()
        finished(proc)
    assert sum(row.get("nonce") == args.nonce and row["record"] == "live_proposed" for row in rows(run)) == 1
    assert sum(row["method"] == "reply" for row in requests(root)) == 1


@pytest.mark.parametrize("action", ["answer", "steer"])
def test_public_retry_after_turn_closes(tmp_path, monkeypatch, action):
    setup(tmp_path, monkeypatch, f'(let* ((first {DIRECT}) (second {DIRECT})) first)')
    worker(tmp_path, requests=["ask"], steers=int(action == "steer"))
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda d: d["requests"] and d["requests"][0]["actions"])
        first, = live["requests"]
        # The next worker reads its own plan after the first turn closes.
        worker(tmp_path, requests=["ask"], steers=int(action == "steer"), pause_terminal=True)
        key = first["key"] if action == "answer" else first["target"]
        payload = answer() if action == "answer" else "first"
        initial = send(tmp_path, run, action, key, payload, "first")
        assert initial["disposition"] == ("won" if action == "answer" else "proposed")
        if action == "steer":
            assert send(tmp_path, run, "answer", first["key"], answer())["disposition"] == "won"
        live = poll(tmp_path, run, lambda d: len(d["requests"]) == 2 and d["requests"][1]["actions"])
        second = live["requests"][1]
        assert send(tmp_path, run, action, key, payload, "first") == initial
        other = second["key"] if action == "answer" else second["target"]
        assert send(tmp_path, run, action, other, payload, "first")["disposition"] == "rejected"
        assert send(tmp_path, run, action, key, payload, "new")["disposition"] == "stale"
        if action == "steer":
            assert send(tmp_path, run, "steer", other, "second")["disposition"] == "proposed"
        assert send(tmp_path, run, "answer", second["key"], answer())["disposition"] == "won"
        (tmp_path / "release").touch()
        finished(proc)
    assert sum(row.get("nonce") == "first" and row["record"] == "live_proposed" for row in rows(run)) == 1
    replay(tmp_path, run, tmp_path)


@pytest.mark.parametrize("interrupt", [False, True])
def test_converse_during_sequential_command(tmp_path, monkeypatch, interrupt):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief)))
          (result (command-result gate :argv ("python" "wait.py") :returns String))) initial)))'''
    setup(tmp_path, monkeypatch, body)
    (tmp_path / "commands.json").write_text(json.dumps(
        {"gate": {"stable_command": ["python", "wait.py"], "closure": []}}))
    (tmp_path / "wait.py").write_text("""import os, json, time
from pathlib import Path
Path("ready").write_text(str(os.getpid()))
deadline = time.monotonic() + 18
while not Path("release").exists():
    assert time.monotonic() < deadline
    time.sleep(.02)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps("ok"))
""")
    with launch(tmp_path) as proc:
        try:
            run = run_dir(tmp_path)
            wait((tmp_path / "ready").is_file)
            live = report(tmp_path, run)["live"]
            scope, = live["scopes"]
            assert live["generation"] and scope["actions"] == ["converse"]
            assert send(tmp_path, run, "converse", scope["key"], "Follow up")["disposition"] == "queued"
            poll(tmp_path, run, lambda d: d["scopes"][0]["predecessor"] != scope["predecessor"])
            assert len(captures(tmp_path)) == 2
            assert not any(row.get("effect_class") == "command" for row in rows(run))
            if interrupt:
                pid = int((tmp_path / "ready").read_text())
                proc.terminate()
                assert proc.wait(timeout=6) == 143
                with pytest.raises(ProcessLookupError):
                    os.kill(pid, 0)
                assert not any(row.get("effect_class") == "command" for row in rows(run))
                return
        finally:
            (tmp_path / "release").touch()
        finished(proc)
    assert report(tmp_path, run)["workflow_outputs"] == "lead result"
    assert sum(row.get("effect_class") == "command" for row in rows(run)) == 1
    before = (run / "memo.jsonl").read_bytes(), captures(tmp_path)
    assert cli(tmp_path, "resume", run.name).returncode == 0
    assert before == ((run / "memo.jsonl").read_bytes(), captures(tmp_path))


def test_run_signal_to_other_thread_interrupts_idle_writer(tmp_path, monkeypatch):
    from contextlib import suppress
    import signal
    import sys

    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    worker_pid = tmp_path / "worker-pid"
    shim = tmp_path / "bin/codex"
    shim.write_text(shim.read_text().replace(
        'def request_log(row):', 'def request_log(row):\n    Path("worker-pid").write_text(str(os.getpid()))', 1))
    hook = """
from pathlib import Path
from queue import Queue
import signal
from threading import Event, Thread, get_ident
from orchestrator.workflow.evaluated import live_interaction, parallel
from tests.test_live_cli import wait

scheduled = Event()
waiting = Event()
call_at = live_interaction.LiveWriter.call_at
def arm(writer, *args):
    call_at(writer, *args)
    scheduled.set()
live_interaction.LiveWriter.call_at = arm

class ObservedQueue(Queue):
    def __init__(self):
        super().__init__()
        block = self.not_empty.wait
        def observed_wait(timeout=None):
            if scheduled.is_set():
                waiting.set()
            return block(timeout)
        self.not_empty.wait = observed_wait
        Thread(target=self.interrupt, daemon=True).start()

    def interrupt(self):
        assert waiting.wait(10)
        wait(Path("send-signal").is_file)
        with self.not_empty:
            signal.pthread_kill(get_ident(), signal.SIGTERM)
        Path("signal-sent").touch()

parallel.Queue = ObservedQueue
from orchestrator.cli.main import entry
entry()
"""
    with subprocess.Popen([sys.executable, "-c", hook, *ARGS, "--editable"], cwd=tmp_path,
                          env=environment(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            run = run_dir(tmp_path)
            wait(lambda: any(row["record"] == "live_request_opened" for row in rows(run)))
            before = rows(run)
            pid = int(worker_pid.read_text())
            os.kill(pid, 0)
            (tmp_path / "send-signal").touch()
            wait(lambda: (tmp_path / "signal-sent").is_file() or proc.poll() is not None)
            _, stderr = proc.communicate(timeout=3)
            assert proc.returncode == 128 + signal.SIGTERM, stderr
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
            assert rows(run) == before
            assert before[-1]["record"] == "live_request_opened"
        finally:
            if proc.poll() is None:
                with suppress(OSError, ValueError):
                    pid = int(worker_pid.read_text())
                    argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                    if os.fsencode(shim) in argv:
                        os.kill(pid, signal.SIGKILL)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                proc.communicate(timeout=5)


@pytest.mark.parametrize("flag", ["--dry-run", "--chat"])
def test_public_preflight(tmp_path, monkeypatch, flag):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    checked = cli(tmp_path, *ARGS, flag)
    assert checked.returncode == (0 if flag == "--dry-run" else 2), checked.stderr
    assert not (tmp_path / "requests.jsonl").exists()
    assert not (tmp_path / ".orchestrate/runs").exists()
    (tmp_path / "bin/codex").unlink()
    unsupported = cli(tmp_path, *ARGS, "--dry-run")
    assert unsupported.returncode == 2 and "[live_profile_unsupported]" in unsupported.stderr


def test_writer_replacement(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD}) (first (parallel ((draft (expose {WORK}))) draft)))
      (with-lead lead
        (let* ((initial (lead (draft-work :brief first)))
               (second (lead (draft-work :brief initial)))) second)))'''
    setup(tmp_path, monkeypatch, body, stop_after_header=True)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        old = pending(tmp_path, run)
        assert submit(run, old).disposition == "won"
        _, stderr = proc.communicate(timeout=10)
        assert proc.returncode != 0 and "provider_exit_nonzero" in stderr
    before = report(tmp_path, run)
    assert before["live"]["generation"] is None
    assert len(captures(tmp_path)) == 2
    (tmp_path / ".orc-live-pi.json").write_text(json.dumps({"wait_for": "release"}))
    with launch(tmp_path, "resume", run.name) as proc:
        wait((tmp_path / "pi-ready").is_file)
        after = poll(tmp_path, run, lambda state: state["generation"])
        assert after["generation"] != old.generation
        assert submit(run, old).disposition == "stale"
        assert send(tmp_path, run, "answer", old.request, old.payload)["disposition"] == "stale"
        assert submit(run, replace(old, generation=after["generation"], nonce=uuid4().hex)).disposition == "stale"
        assert after["turns"][0]["selection"] == before["live"]["turns"][0]["selection"]
        (tmp_path / "release").touch()
        finished(proc)
    assert [row["attempt"] for row in rows(run) if row["record"] == "committed"
            and row.get("effect_class") == "agent_turn"] == [1, 2]
    assert len([row for row in requests(tmp_path) if row["method"] == "reply"]) == 1
    replay(tmp_path, run, tmp_path)


@pytest.mark.parametrize("action", ["reply", "steer"])
def test_lost_writer_after_send(tmp_path, monkeypatch, action):
    body = f'''(parallel ((draft :workspace "draft" (expose {WORK}))
                          (checks :workspace "checks" {WORK}))
                         (string/concat draft checks))'''
    setup(tmp_path, monkeypatch, body)
    draft, checks = tmp_path / "draft", tmp_path / "checks"
    worker(draft, requests=["ask"], **{"pause_" + action: True})
    worker(checks, result="saved")
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        control = pending(tmp_path, run)
        wait(lambda: any(row.get("value") == "saved" for row in rows(run)))
        if action == "steer":
            control = replace(control, action="steer", payload="steer", request=None)
        assert submit(run, control).disposition in {"won", "proposed"}
        wait((draft / "ready").is_file)
        proc.kill()
        proc.wait(timeout=3)
        (draft / "release").touch()
    original = requests(draft), requests(checks)
    stopped = report(tmp_path, run)
    assert stopped["live"]["generation"] is None
    assert stopped["live"]["deliveries"][0]["disposition"] == "offered"
    assert not stopped["live"]["requests"][0]["actions"]
    assert stopped["workflow_outputs"] is None
    assert submit(run, control).disposition == "stale"
    resumed = cli(tmp_path, "resume", run.name)
    assert resumed.returncode != 0, resumed.stderr
    assert "live_delivery_uncertain" in resumed.stderr and "fresh run" in resumed.stderr
    refreshed = report(tmp_path, run)
    assert refreshed["live"]["deliveries"][0]["disposition"] == "uncertain"
    assert "fresh run" in refreshed["live"]["recovery"]
    assert refreshed["workflow_outputs"] is None
    assert (requests(draft), requests(checks)) == original
    assert sum(row.get("value") == "saved" for row in rows(run)) == 1
    assert cli(tmp_path, "resume", run.name).returncode != 0
    assert (requests(draft), requests(checks)) == original


def test_nested_helper_without_operator(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, f"(let* ((lead {LEAD})) (with-lead lead (helper brief)))")
    path = tmp_path / "live.orc"
    path.write_text(path.read_text().replace("(defworkflow run", f"""
      (defproc helper ((brief String)) -> String {DIRECT})
      (defworkflow run"""))
    worker(tmp_path, requests=["ask"], steers=1)
    result = cli(tmp_path, *ARGS, "--no-chat")
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    live = report(tmp_path, run)["live"]
    assert live["requests"][0]["delivery"] == "acknowledged"
    assert [row["disposition"] for row in live["deliveries"]] == ["acknowledged", "acknowledged"]
    replay(tmp_path, run, tmp_path)


@pytest.mark.parametrize("variant", ["inline", "helper", "computed", "mixed"])
def test_checked_lead_candidates(tmp_path, monkeypatch, variant):
    body = f"(let* ((lead {LEAD})) (with-lead lead {DIRECT}))"
    if variant == "helper":
        body = f"(let* ((lead {LEAD})) (helper lead brief))"
    if variant in {"computed", "mixed"}:
        other = LEAD if variant == "computed" else LEAD.replace("responder", "worker")
        body = f"(let* ((a {LEAD}) (b {other}) (lead (if pick a b))) (with-lead lead {DIRECT}))"
    setup(tmp_path, monkeypatch, body)
    path = tmp_path / "live.orc"
    args = ARGS
    if variant == "helper":
        path.write_text(path.read_text().replace("(defworkflow run", f"""
          (defproc helper ((lead Agent) (brief String)) -> String (with-lead lead {DIRECT}))
          (defworkflow run"""))
    if variant in {"computed", "mixed"}:
        path.write_text(path.read_text().replace("((brief String))", "((brief String) (pick Bool))"))
        args += ("--input", "pick=true")
    worker(tmp_path, requests=["ask"], steers=1)
    result = cli(tmp_path, *args, "--no-chat")
    if variant == "mixed":
        assert result.returncode == 2 and "[live_profile_unsupported]" in result.stderr
        assert not (tmp_path / "requests.jsonl").exists() and not (tmp_path / "pi-launches.jsonl").exists()
        return
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    live = report(tmp_path, run)["live"]
    assert live["requests"][0]["delivery"] == "acknowledged"
    assert [row["disposition"] for row in live["deliveries"]] == ["acknowledged", "acknowledged"]
    replay(tmp_path, run, tmp_path)


@pytest.mark.parametrize("delivery", ["composed", "two-turn"])
@pytest.mark.parametrize("hidden", [False, True])
def test_sequential_managed_delivery(tmp_path, monkeypatch, delivery, hidden):
    call = WORK[:-1] + f" :delivery :{delivery})"
    body = f"(let* ((lead {LEAD})) (with-lead lead {'(helper brief)' if hidden else call}))"
    setup(tmp_path, monkeypatch, body)
    path = tmp_path / "live.orc"
    if hidden:
        path.write_text(path.read_text().replace("(defworkflow run", f"""
          (defproc helper ((brief String)) -> String {call})
          (defworkflow run"""))
    worker(tmp_path)
    for flags in [("--dry-run",), ("--no-chat",)]:
        result = cli(tmp_path, *ARGS, *flags)
        assert result.returncode == (0 if delivery == "composed" else 2), result.stderr
    assert (tmp_path / "requests.jsonl").exists() == (delivery == "composed")
    assert not (tmp_path / "pi-launches.jsonl").exists()
    if delivery == "composed":
        replay(tmp_path, run_dir(tmp_path), tmp_path)


@pytest.mark.parametrize("provider", ["worker", "responder"])
def test_preflight_managed_agent_policy(tmp_path, monkeypatch, provider):
    body = f'(let* ((a (agent {provider} :model "gpt-6-luna"))) (parallel ((draft (a (draft-work :brief brief)))) draft))'
    setup(tmp_path, monkeypatch, body)
    refused = cli(tmp_path, *ARGS, "--dry-run")
    assert refused.returncode == 2 and "[live_profile_unsupported]" in refused.stderr
    assert not (tmp_path / ".orchestrate/runs").exists()
    assert not (tmp_path / "requests.jsonl").exists() and not (tmp_path / "pi-launches.jsonl").exists()


def test_report_omits_credentials_and_native_locators(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    data = question("pick")
    data["questions"][0].update(prompt="Choose. token=private-fixture", options=["yes", "sk-fake-secret"])
    worker(tmp_path, requests=["ask"], arguments=data)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        control = pending(tmp_path, run)
        visible = json.dumps(report(tmp_path, run))
        turn = next(row["turn"] for row in requests(tmp_path) if row["method"] == "turn/start")
        assert all(value not in visible for value in ("private-fixture", "sk-fake-secret", turn, "call-1"))
        assert submit(run, control).disposition == "won"
        finished(proc)


def test_external_state_dir_control(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_sessions import resolve

    root = tmp_path / "workspace"
    root.mkdir()
    setup(root, monkeypatch, DIRECT)
    worker(root, requests=["ask"], pause_terminal=True)
    with launch(root, *ARGS, "--state-dir", "../runs") as proc:
        run = run_dir(root, "../runs")
        live = poll(root, run, lambda state: state["requests"] and state["generation"])
        request, = live["requests"]
        assert request["actions"] == ["answer"]
        sibling = tmp_path / "sibling"
        sibling.mkdir()
        for other in (tmp_path, sibling):
            refused = subprocess.run(command(other, "live", "answer", run.name, request["key"],
                                             "--state-dir", os.path.relpath(run.parent, other), "--stdin"),
                                     cwd=other, env=environment(root), input=json.dumps(answer()),
                                     capture_output=True, text=True, timeout=6)
            assert refused.returncode == 2
            assert not any(row["record"] == "live_proposed" for row in rows(run))
        assert send(root, run, "answer", request["key"], answer())["disposition"] == "won"
        (root / "release").touch()
        finished(proc)
    turn, = live["turns"]
    assert resolve(run, turn["selection"], "inspect", workspace=root).identity == turn["activation"]


@pytest.mark.parametrize("identifier", ["pick", "a&b"])
def test_literal_json_choices(tmp_path, monkeypatch, identifier):
    setup(tmp_path, monkeypatch, DIRECT)
    data = question(identifier)
    data["questions"][0]["options"] = ["red&blue", "red&amp;blue", "<green>"]
    worker(tmp_path, requests=["ask"], arguments=data)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["requests"] and state["generation"])
        request, = live["requests"]
        choice, = request["questions"]
        selected = answer(choice["id"], choice["options"][0])
        assert send(tmp_path, run, "answer", request["key"], selected)["disposition"] == "won"
        finished(proc)
    reply, = [row for row in requests(tmp_path) if row["method"] == "reply"]
    content = json.loads(reply["result"]["contentItems"][0]["text"])
    assert content["answers"] == answer(identifier, "red&blue")["answers"]
    assert choice == data["questions"][0]


def test_responder_answer_is_private_in_full_report(tmp_path, monkeypatch):
    body = f"(let* ((lead {LEAD})) (with-lead lead {DIRECT}))"
    setup(tmp_path, monkeypatch, body, count=0, terminal=answer(value="sk-fake-secret"))
    data = question("pick")
    data["questions"][0].update(prompt="Choose. token=private-fixture",
                                 options=["[redacted]", "sk-fake-secret"])
    worker(tmp_path, requests=["ask"], arguments=data, result="public result")
    result = cli(tmp_path, *ARGS)
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    snapshot = full_report(tmp_path, run)
    visible = json.dumps(snapshot)
    assert "private-fixture" not in visible and "sk-fake-secret" not in visible
    request, = snapshot["run"]["live"]["requests"]
    assert request["questions"][0]["options"] == ["[redacted]", None]
    assert request["delivery"] == "acknowledged"
    assert snapshot["run"]["workflow_outputs"] == "public result"
    worker_step, = [step for step in snapshot["steps"] if step["effect_class"] == "provider"]
    assert worker_step["value"] == "public result"
    responder, = [step for step in snapshot["steps"] if step["effect_class"] == "agent_turn"]
    assert responder["status"] == "completed" and "value" not in responder
    replay(tmp_path, run, tmp_path)
