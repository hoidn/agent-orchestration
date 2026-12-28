"""Volatile edit proposals across the real terminal, writer and scheduler."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
from time import monotonic
from uuid import uuid4

import pytest

from orchestrator.cli.commands.live_edit import proposal_lines
from orchestrator.providers.live_confinement import socket_scope_available, socket_scoped_command
from orchestrator.workflow.evaluated import live_control
from orchestrator.workflow.evaluated.live_sessions import _inspection, project
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.test_live_cli import ARGS, LEAD, WORK, answer, finished, launch, poll, rows, run_dir, send, setup, wait, worker
from tests.test_live_editor import _editor
from tests.test_live_join import joined
from tests.test_live_pi import captures
from tests.test_workflow_evaluated_run_ref import _public_fixture
from tests.test_workflow_evaluated_observer_cli import environment
from tests.test_workflow_evaluated_prompt_edit_continue import _fixture
from tests.workflow_evaluated_run_ref_helpers import _kill_own_group


def _arm_editor(root, monkeypatch):
    _editor(root, monkeypatch)
    (root / "original").write_bytes(b'"future"')
    (root / "saved").write_bytes(b'"replacement"')
    monkeypatch.setenv("TMPDIR", str(root.parent))


def _draft(root, run, operator, *, editor_open=None):
    selected, = [node for node in project(run, workspace=root).nodes if node.selected_bytes == b'"future"']
    operator.wait_for(b"> ")
    operator.write(b"expressions\n")
    operator.wait_for(selected.key.encode())
    operator.write(b"select " + selected.key.encode() + b"\n")
    operator.wait_for(b"Edit expression")
    operator.write(b"edit\n")
    if editor_open is not None:
        wait((root / "opened").is_file)
        editor_open()
    operator.wait_for(b"Private preview")


def _serial(root, monkeypatch):
    _fixture(root)
    (root / "main.orc").write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defprompt initial (:fills) -> String "first")
      (defprompt later (:fills) -> String "future")
      (defworkflow run () -> String
        (let* ((first (providers.review (initial))))
          (providers.review (later)))))''')
    shim = root / "bin/codex"
    shim.write_text(shim.read_text().replace('Path(os.environ', '''
if calls == 1:
    import time
    deadline = time.monotonic() + 10
    while not Path("release").exists() and time.monotonic() < deadline:
        time.sleep(.01)
Path(os.environ''').replace('{"ok": true}', '"ok"'))
    _arm_editor(root, monkeypatch)
    return ("run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json", "--editable")


@pytest.mark.parametrize("finish", ["cancel", "disconnect", "confirm"])
def test_serial_owner_holds_before_second_launch(tmp_path, monkeypatch, finish):
    root = tmp_path
    args = _serial(root, monkeypatch)
    source = (root / "main.orc").read_bytes()
    with launch(root, *args) as proc:
        run = run_dir(root)
        wait((root / "calls.log").is_file)
        with joined(root, run) as operator:
            _draft(root, run, operator)
            operator.write(b"propose\n")
            operator.wait_for(b"draining")
            (root / "release").touch()
            operator.wait_for(b"Final preview")
            token = re.search(rb"confirm (edit-[0-9a-f]{64})", operator.output)[1]
            assert len((root / "calls.log").read_text().splitlines()) == 1
            assert not any(row["record"] == "rebased" for row in rows(run))
            if finish == "disconnect":
                operator.kill()
            else:
                operator.write(b"cancel\n" if finish == "cancel" else b"confirm " + token + b"\n")
                operator.wait_for(b"cancelled" if finish == "cancel" else b"Edit applied")
                operator.write(b"quit\n")
                assert operator.finish() == 0
        finished(proc)
    assert len((root / "calls.log").read_text().splitlines()) == 2
    assert (root / "main.orc").read_bytes() == source
    assert sum(row["record"] == "rebased" for row in rows(run)) == (finish == "confirm")


def test_parallel_siblings_and_human_input_drain_before_hold(tmp_path, monkeypatch):
    root = tmp_path
    future = WORK.replace(":brief brief", ':brief "future"')
    setup(root, monkeypatch, f"""
      (let* ((joined (parallel ((a :workspace "a" (expose {WORK}))
                                (b :workspace "b" (expose {WORK}))) (string/concat a b))))
        (parallel ((next (expose {future}))) next))""")
    worker(root, result="future")
    worker(root / "a", requests=["ask"], result="a")
    worker(root / "b", wait_for="../release", result="b")
    _arm_editor(root, monkeypatch)
    with launch(root, *ARGS, "--editable") as proc:
        run = run_dir(root)
        state = poll(root, run, lambda live: live["requests"])
        with joined(root, run) as operator, joined(root, run) as competitor:
            _draft(root, run, operator)
            operator.write(b"propose\n")
            operator.wait_for(b"draining")
            _draft(root, run, competitor)
            competitor.write(b"propose\n")
            competitor.wait_for(b"busy")
            (root / "release").touch()
            wait(lambda: any(row.get("value") == "b" for row in rows(run)))
            assert not (root / "requests.jsonl").exists()
            request, = state["requests"]
            assert send(root, run, "answer", request["key"], answer())["disposition"] == "won"
            operator.wait_for(b"Final preview")
            assert {row.get("value") for row in rows(run) if row["record"] == "committed"} == {"a", "b"}
            assert not (root / "requests.jsonl").exists()
            operator.write(b"cancel\n")
            operator.wait_for(b"cancelled")
        finished(proc)
    assert (root / "requests.jsonl").exists()


def _selection(root, run, source=b'"future"'):
    with _inspection(run, root, edits=True) as (capture, view):
        rights = live_control._exchange(capture.files, frontier=capture.snapshot.complete_bytes)
    node, = [node for node in view.nodes if node.selected_bytes == source]
    return rights["generation"], node.key


def _await_preview(request):
    def ready():
        reply = request("status")
        assert reply["state"] in {"draining", "checking", "preview"}, reply
        return reply if reply["state"] == "preview" else None

    return wait(ready)


def _dispatch_workflow(root, monkeypatch, layout):
    future_work = WORK.replace(':brief brief', ':brief "future"')
    leading = f'(left :workspace "left" (with-lead lead {future_work}))'
    sibling = f'(right :workspace "right" {WORK})'
    turn = '(lead (draft-work :brief "future"))'
    timed = ('(checks (every (ctx left) :interval "1h" :max 1'
             ' (monitor (draft-work :brief "Review") :context ctx)))')
    map_work = ('(list/map-effect ((item (list "{directory}"))) :max 2 :parallel 2 :workspace item'
                ' (parallel ((actor {work})) actor))')
    future_map = map_work.format(directory="right", work=future_work)
    future = {
        "serial": f"(with-lead lead {turn})",
        "lead-first": f"(parallel ({leading} {sibling}) left)",
        "lead-last": f"(parallel ({sibling} {leading}) left)",
        "lead-closed": f'(parallel ((right :workspace "right" {future_work})) right)',
        "map-closed": f'(let* ((mapped {future_map})) "done")',
        "pure-completion": f'(if (= brief "future") "done" {WORK})',
        "timer": f"(parallel ({leading} {timed}) left)",
    }[layout]
    monitor = f"(monitor {LEAD})" if layout == "timer" else ""
    blocker = f'(parallel ((actor :workspace "before" {WORK})) actor)'
    if layout == "map-closed":
        blocker = map_work.format(directory="before", work=WORK)
    if layout in {"lead-closed", "map-closed"}:
        blocker = f"(with-lead lead {blocker})"
    setup(root, monkeypatch, f"(let* ((lead {LEAD}) {monitor} (before {blocker})) {future})")
    if layout == "timer":
        workflow = root / "live.orc"
        workflow.write_text(workflow.read_text().replace("(export run)", "(import std/timing :only (VisitOutcome)) (export run)"))
    worker(root / "before", pause=True, result="before")
    worker(root / "left", result="left")
    worker(root / "right", result="right")


@pytest.mark.parametrize(("layout", "launches"), [
    ("serial", 1), ("lead-first", 2), ("lead-last", 2), ("lead-closed", 1),
    ("map-closed", 1), ("pure-completion", 0), ("timer", 1),
])
def test_final_preview_names_dispatch_across_transitions(tmp_path, monkeypatch, layout, launches):
    _dispatch_workflow(tmp_path, monkeypatch, layout)
    closed = layout in {"lead-closed", "map-closed"}
    with launch(tmp_path, *ARGS, "--editable") as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "before/ready").is_file)
        wait(lambda: any(row["record"] == "live_turn_bound" for row in rows(run)))
        generation, key = _selection(tmp_path, run)
        replacement = '"Write a guide."' if layout == "pure-completion" else '"replacement"'
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", key, replacement)["state"] == "draining"
            (tmp_path / "before/release").touch()
            proof = _await_preview(request)
            retained = rows(run)
            assert not any(row["record"] == "rebased" for row in retained)
            assert sum(row["record"] == "live_scope_entered" for row in retained) == closed
            assert sum(row["record"] == "live_scope_closed" for row in retained) == closed
            assert not (tmp_path / "pi-launches.jsonl").exists()
            assert not any((tmp_path / branch / "requests.jsonl").exists() for branch in ("left", "right"))
            assert proof["preview"]["kept"] == [
                [row["identity"], row["attempt"]] for row in retained if row["record"] == "committed"
            ]
            assert request("confirm", payload=proof["token"])["state"] == "confirming"
            assert _confirmation_result(request)["state"] == "applied"
        finished(proc)

    history = rows(run)
    switch, = [index for index, row in enumerate(history) if row["record"] == "rebased"]
    assert history[:switch] == retained
    launched = [row["identity"] for row in history[switch + 1:] if row["record"] == "started"]
    assert len(launched) == launches
    dispatch, = [line for line in proposal_lines(proof) if line.startswith("Next dispatch")]
    assert ("pending transition" in dispatch) == (layout == "timer")
    assert ("no further dispatch" in dispatch) == (layout == "pure-completion")
    assert sorted(proof["preview"]["next"]) == sorted(launched)
    if layout == "serial":
        assert len(captures(tmp_path)) == 1
    else:
        assert not (tmp_path / "pi-launches.jsonl").exists()


@contextmanager
def _launch_hook(root, args, hook):
    code = hook + "\nfrom orchestrator.cli.main import entry\nentry()\n"
    with subprocess.Popen([sys.executable, "-c", code, *args], cwd=root, env=environment(root),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()


def _confirmation_result(request):
    def ready():
        reply = request("status")
        return reply if reply["state"] != "confirming" else None

    return wait(ready)


@pytest.mark.parametrize("tamper", ["config", "journal", "late-config"])
def test_confirmation_rechecks_external_configuration_and_prefix(tmp_path, monkeypatch, tamper):
    args = _serial(tmp_path, monkeypatch)
    hook = '''
from pathlib import Path
from orchestrator.workflow.evaluated import live_edit
check = live_edit.Hold._check_build
def tamper(*args, **kwargs):
    with Path("providers.json").open("a") as stream:
        stream.write("\\n")
    Path("late-change").touch()
    return check(*args, **kwargs)
live_edit.Hold._check_build = tamper
'''
    invocation = _launch_hook(tmp_path, args, hook) if tamper == "late-config" else launch(tmp_path, *args)
    with invocation as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            final = _await_preview(request)
            if tamper == "config":
                with (tmp_path / "providers.json").open("a") as stream:
                    stream.write("\n")
            elif tamper == "journal":
                memo = run / "memo.jsonl"
                raw = memo.read_bytes()
                updated = re.sub(rb'"time":([0-9]+)\.[0-9]+', rb'"time":\1.0', raw, count=1)
                assert updated != raw
                memo.write_bytes(updated)
            assert request("confirm", payload=final["token"])["state"] == "confirming"
            reply = _confirmation_result(request)
            assert reply["state"] == "refused", reply
            if tamper == "journal":
                assert reply["code"] == "live_edit_stale"
            if tamper == "late-config":
                assert (tmp_path / "late-change").is_file()
        finished(proc)
    assert not any(row["record"] == "rebased" for row in rows(run))


def test_forged_holds_and_confirmations_do_not_take_over(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    with launch(tmp_path, *args) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        nonce = uuid4().hex
        with closing(WorkspaceFiles(run)) as files:
            for frame in (struct.pack("!I", live_control.MAX_BYTES + 1), struct.pack("!I", 2) + b"[]"):
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(2)
                    client.connect(live_control._address(files))
                    client.sendall(frame)
                    assert client.recv(1) == b""
        with live_control.edit_client(run, generation, nonce) as forged:
            refused = forged("hold", "sel-" + "0" * 64, '"replacement"')
            assert refused["state"] in {"denied", "stale"}, refused
        with live_control.edit_client(run, generation, nonce) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            final = _await_preview(request)
            with live_control.edit_client(run, generation, nonce) as other:
                assert other("confirm", payload=final["token"])["state"] == "denied"
            assert request("status")["token"] == final["token"]
            assert request("cancel")["state"] == "cancelled"
        finished(proc)
    assert not any(row["record"] == "rebased" for row in rows(run))


@pytest.mark.parametrize(("end", "stalled"), [("stale", False), ("cancelled", False), ("stale", True)])
def test_next_edit_owner_can_attach_during_terminal_send_cleanup(tmp_path, monkeypatch, end, stalled):
    args = _serial(tmp_path, monkeypatch)
    if stalled:
        (tmp_path / "stall-cleanup").touch()
    hook = '''
from pathlib import Path
from threading import Thread
from tests.test_live_cli import wait
from orchestrator.workflow.evaluated import live_control

send = live_control._send
def gate(client, response):
    if response.get("nonce") == "first" and response.get("state") in {"stale", "cancelled"}:
        Path("terminal-ready").touch()
        wait(Path("send-terminal").is_file)
        send(client, response)
        Path("terminal-sent").touch()
        wait(Path("release-cleanup").is_file)
    else:
        send(client, response)
live_control._send = gate

join = Thread.join
def release_join(thread, *args, **kwargs):
    if (thread.name == "live-edit-owner" and Path("first-detached").exists()
            and not Path("stall-cleanup").exists()):
        Path("release-cleanup").touch()
    return join(thread, *args, **kwargs)
Thread.join = release_join
'''
    with _launch_hook(tmp_path, args, hook) as proc, ThreadPoolExecutor(1) as pool:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        try:
            with closing(WorkspaceFiles(run)) as files, live_control._connected(files) as (connection, pid):
                def first(action, target="", payload=""):
                    command = live_control.Control(generation, "first", action, target, payload)
                    return live_control._call(connection, files, pid, edit=asdict(command))

                if end == "cancelled":
                    assert first("hold", selection, '"replacement"')["state"] == "draining"
                    prior = pool.submit(first, "cancel")
                else:
                    prior = pool.submit(first, "hold", "sel-" + "0" * 64, '"replacement"')
                try:
                    wait((tmp_path / "terminal-ready").is_file)
                    connection.shutdown(socket.SHUT_WR)
                    with live_control.edit_client(run, generation, "competing") as competing:
                        assert competing("hold", selection, '"other"')["state"] == "busy"
                finally:
                    (tmp_path / "send-terminal").touch()
                assert prior.result(timeout=6)["state"] == end
            wait((tmp_path / "terminal-sent").is_file)
            (tmp_path / "first-detached").touch()
            with live_control.edit_client(run, generation, "second") as second:
                assert second("hold", selection, '"another"')["state"] == ("busy" if stalled else "draining")
                if not stalled:
                    assert second("cancel")["state"] == "cancelled"
        finally:
            (tmp_path / "release-cleanup").touch()
            (tmp_path / "release").touch()
        finished(proc)
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 2
    assert not any(row["record"] == "rebased" for row in rows(run))


def test_restricted_worker_cannot_reach_edit_actions(tmp_path, monkeypatch):
    if not socket_scope_available():
        pytest.skip("kernel does not support abstract Unix socket scopes")
    args = _serial(tmp_path, monkeypatch)
    code = '''
import errno, socket, struct, sys
for packet in sys.argv[2:]:
    payload = packet.encode()
    with socket.socket(socket.AF_UNIX) as client:
        result = client.connect_ex("\\0" + sys.argv[1])
        if result == 0:
            client.sendall(struct.pack("!I", len(payload)) + payload)
        assert result == errno.EPERM
'''
    with launch(tmp_path, *args) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        nonce = uuid4().hex
        commands = (live_control.Control(generation, nonce, "hold", selection, '"replacement"'),
                    live_control.Control(generation, nonce, "confirm", "", "edit-" + "0" * 64))
        with closing(WorkspaceFiles(run)) as files:
            messages = [json.dumps(dict(run=live_control._run(files), challenge=uuid4().hex, edit=asdict(c)))
                        for c in commands]
            subprocess.run(socket_scoped_command([sys.executable, "-c", code, live_control._address(files)[1:],
                                                  *messages]), cwd=tmp_path, env=environment(tmp_path),
                           check=True, timeout=5)
        (tmp_path / "release").touch()
        finished(proc)
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 2


def test_hold_expires_sixty_seconds_after_final_preview(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    code = '''
from pathlib import Path
from orchestrator.cli.main import entry
from orchestrator.workflow.evaluated import live_edit
live_edit.monotonic = lambda: float(Path("clock").read_text())
entry()
'''
    clock = tmp_path / "clock"
    scratch = clock.with_suffix(".next")

    def set_time(value):
        scratch.write_text(str(value))
        scratch.replace(clock)

    set_time(1)
    with subprocess.Popen([sys.executable, "-c", code, *args], cwd=tmp_path, env=environment(tmp_path),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            run = run_dir(tmp_path)
            wait((tmp_path / "calls.log").is_file)
            generation, selection = _selection(tmp_path, run)
            with live_control.edit_client(run, generation, uuid4().hex) as request:
                assert request("hold", selection, '"replacement"')["state"] == "draining"
                set_time(100)
                assert request("status")["state"] == "draining"
                (tmp_path / "release").touch()
                _await_preview(request)
                set_time(159.99)
                assert request("status")["state"] == "preview"
                assert len((tmp_path / "calls.log").read_text().splitlines()) == 1
                set_time(160)
                finished(proc)
        finally:
            if proc.poll() is None:
                proc.kill()
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 2


def test_idle_lead_is_frozen_at_the_proven_predecessor(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, f"""(let* ((lead {LEAD}))
      (with-lead lead (let* ((first (lead (draft-work :brief brief))) (worker {WORK}))
        (lead (draft-work :brief "future")))))""")
    worker(tmp_path, pause=True)
    with launch(tmp_path, *ARGS, "--editable") as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        wait(lambda: any(row["record"] == "live_turn_bound" and row["turn"]["activation"].endswith(" / worker")
                         for row in rows(run)))
        generation, selection = _selection(tmp_path, run)
        scope, = poll(tmp_path, run, lambda state: state["scopes"][0]["actions"])["scopes"]
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            request("hold", selection, '"replacement"')
            state = poll(tmp_path, run, lambda state: not state["scopes"][0]["actions"])
            assert state["scopes"][0]["predecessor"] == scope["predecessor"]
            assert send(tmp_path, run, "converse", scope["key"], "Deferred")["disposition"] != "queued"
            (tmp_path / "release").touch()
            proof = _await_preview(request)
            binding, = proof["preview"]["leads"]
            program_turn, = [row["identity"] for row in rows(run)
                             if row["record"] == "committed" and row["effect_class"] == "agent_turn"]
            assert binding[:2] == [scope["scope"], program_turn]
            assert request("cancel")["state"] == "cancelled"
        finished(proc)
    assert sum(row["record"] == "live_scope_entered" for row in rows(run)) == 1
    assert sum(row["record"] == "live_scope_closed" for row in rows(run)) == 1


def test_hold_drains_retry_before_final_preview(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    monkeypatch.setenv("SHIM_FAIL_CALL", "1")
    with launch(tmp_path, *args, "--max-retries", "1", "--retry-delay", "2500") as proc:
        run = run_dir(tmp_path)
        wait(lambda: any(row.get("retry_at") for row in rows(run)))
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            assert len((tmp_path / "calls.log").read_text().splitlines()) == 1
            final = _await_preview(request)
            assert [attempt for _, attempt in final["preview"]["kept"]] == [2]
            assert len((tmp_path / "calls.log").read_text().splitlines()) == 2
            assert request("cancel")["state"] == "cancelled"
        finished(proc)
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 3


def test_terminal_can_win_during_drain(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    source = tmp_path / "main.orc"
    source.write_text(source.read_text().replace('(defprompt later (:fills) -> String "future")', '')
                      .replace('(providers.review (later))', '(string/concat first "future")'))
    with launch(tmp_path, *args) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            finished(proc)
            with pytest.raises((OSError, ValueError)):
                request("status")
    assert [row['value'] for row in rows(run) if row['record'] == "terminal"] == ["okfuture"]


def test_owner_receives_the_first_retained_conflict(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    with launch(tmp_path, *args) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run, b'"first"')
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()

            def refused():
                reply = request("status")
                assert reply["state"] in {"draining", "checking", "refused"}, reply
                return reply if reply["state"] == "refused" else None

            reply = wait(refused)
            assert reply["identity"] == "workflow:main::run / first"
            assert reply["uses"]
        finished(proc)
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 2
    assert not any(row["record"] == "rebased" for row in rows(run))


def test_fatal_control_while_held_prevents_the_next_start(tmp_path, monkeypatch):
    args = _serial(tmp_path, monkeypatch)
    hook = '''
from pathlib import Path
from orchestrator.workflow.evaluated import live_control
handle = live_control.Listener.handle
def lose_writer(listener, value, deadline, ready):
    if Path("fail-control").exists():
        raise OSError("forced writer failure")
    return handle(listener, value, deadline, ready)
live_control.Listener.handle = lose_writer
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            _await_preview(request)
            (tmp_path / "fail-control").touch()
            with pytest.raises((OSError, ValueError)):
                request("status")
            _, diagnostic = proc.communicate(timeout=7)
            assert proc.returncode != 0 and "forced writer failure" in diagnostic
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 1
    assert sum(row["record"] == "started" for row in rows(run)) == 1


def _two_blocked_serial(root, monkeypatch):
    args = _serial(root, monkeypatch)
    source = root / "main.orc"
    source.write_text(source.read_text().replace('(defworkflow run',
        '(defprompt second (:fills) -> String "middle") (defworkflow run').replace('((first (providers.review (initial))))',
        '((first (providers.review (initial))) (middle (providers.review (second))))'))
    shim = root / "bin/codex"
    shim.write_text(shim.read_text().replace('if calls == 1:', 'if calls < 3:').replace(
        'Path("release").exists()', 'Path("release" if calls == 1 else "release-middle").exists()'))
    return args


def test_expired_socket_does_not_block_another_hold(tmp_path, monkeypatch):
    args = _two_blocked_serial(tmp_path, monkeypatch)
    clock = tmp_path / "clock"
    clock.write_text("1")
    hook = '''
from pathlib import Path
from orchestrator.workflow.evaluated import live_edit
live_edit.monotonic = lambda: float(Path("clock").read_text())
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        calls = tmp_path / "calls.log"
        wait(calls.is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as old_request:
            assert old_request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            _await_preview(old_request)
            next_clock = clock.with_suffix(".next")
            next_clock.write_text("61")
            next_clock.replace(clock)
            wait(lambda: len(calls.read_text().splitlines()) == 2)

            def new_client_can_hold():
                with live_control.edit_client(run, generation, uuid4().hex) as request:
                    reply = request("hold", selection, '"revised again"')
                    if reply["state"] == "busy":
                        return False
                    assert reply["state"] == "draining", reply
                    assert request("cancel")["state"] == "cancelled"
                    return True

            wait(new_client_can_hold)
        (tmp_path / "release-middle").touch()
        finished(proc)
    assert len(calls.read_text().splitlines()) == 3


@pytest.mark.parametrize("stage", ["drain", "publish", "timeout"])
def test_edit_status_while_writer_is_publishing(tmp_path, monkeypatch, stage):
    args = _serial(tmp_path, monkeypatch)
    hook = '''
from pathlib import Path
from queue import Queue
from threading import Event
from time import sleep
from tests.test_live_cli import wait
from orchestrator.workflow.evaluated import live_control, live_edit, rebase, runtime

stage = "STAGE"
blocked = Event()
polled = Event()
enqueue = Queue.put_nowait
def observe(queue, item):
    enqueue(queue, item)
    if blocked.is_set() and type(item) is tuple and item[:1] == ("operator",):
        value = item[1][0]
        if type(value) is live_control._EditMessage and value.command.action == "status":
            if polled.is_set():
                Path("duplicate-poll").touch()
            polled.set()
Queue.put_nowait = observe

module, name = (rebase, "_write") if stage == "publish" else (runtime, "_append_effect_commit")
publish = getattr(module, name)
def gate(*args, **kwargs):
    if not polled.is_set():
        blocked.set()
        Path("publication-started").touch()
        assert polled.wait(5)
        extra = live_control._FRAME_TIMEOUT + .15 if stage == "timeout" else .2
        sleep(live_control._QUEUE_TIMEOUT + extra)
        blocked.clear()
    return publish(*args, **kwargs)
setattr(module, name, gate)

submit = live_edit.Hold.submit
def stall(hold, command, peer, snapshot):
    if stage == "timeout" and polled.is_set() and command.action == "status":
        Path("status-admitted").touch()
        wait(Path("release-status").is_file)
    return submit(hold, command, peer, snapshot)
live_edit.Hold.submit = stall
'''
    with _launch_hook(tmp_path, args, hook.replace("STAGE", stage)) as proc:
        run = run_dir(tmp_path)
        calls = tmp_path / "calls.log"
        wait(calls.is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            if stage == "publish":
                preview = _await_preview(request)
                assert request("confirm", payload=preview["token"])["state"] == "confirming"
            wait((tmp_path / "publication-started").is_file)
            if stage == "timeout":
                try:
                    begun = monotonic()
                    with pytest.raises(ValueError):
                        request("status")
                    assert (tmp_path / "status-admitted").is_file()
                    assert monotonic() - begun >= live_control._QUEUE_TIMEOUT + live_control._COMMAND_TIMEOUT
                finally:
                    (tmp_path / "release-status").touch()
            elif stage == "publish":
                assert request("status")["state"] == "applied"
            else:
                _await_preview(request)
                assert request("cancel")["state"] == "cancelled"
        finished(proc)
    assert not (tmp_path / "duplicate-poll").exists()
    assert len(calls.read_text().splitlines()) == 2
    history = rows(run)
    starts = [row["identity"] for row in history if row["record"] == "started"]
    assert len(starts) == len(set(starts)) == 2
    assert sum(row["record"] == "rebased" for row in history) == (stage == "publish")


@pytest.mark.parametrize("action", ["finish", "cancel"])
def test_slow_confirmation_keeps_poll_and_cancel_available(tmp_path, monkeypatch, action):
    args = _serial(tmp_path, monkeypatch)
    hook = '''
from pathlib import Path
from time import monotonic, sleep
from orchestrator.workflow.evaluated import live_edit
build = live_edit.Hold._build
def gate(hold, proposal):
    if proposal.proof is not None:
        Path("confirmation-started").touch()
        deadline = monotonic() + 2
        while not Path("finish-confirmation").exists() and monotonic() < deadline:
            sleep(.01)
    return build(hold, proposal)
live_edit.Hold._build = gate
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        calls = tmp_path / "calls.log"
        wait(calls.is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            final = _await_preview(request)
            assert request("confirm", payload=final["token"])["state"] == "confirming"
            wait((tmp_path / "confirmation-started").is_file)
            assert request("status")["state"] == "confirming"
            if action == "cancel":
                assert request("cancel")["state"] == "cancelled"
                wait(lambda: len(calls.read_text().splitlines()) == 2)
            (tmp_path / "finish-confirmation").touch()
            if action == "finish":
                assert _confirmation_result(request)["state"] == "applied"
        finished(proc)
    assert sum(row["record"] == "rebased" for row in rows(run)) == (action == "finish")


@pytest.mark.parametrize("action", ["finish", "cancel"])
def test_final_acceptance_proof_keeps_poll_and_cancel_available(tmp_path, monkeypatch, action):
    args = _serial(tmp_path, monkeypatch)
    hook = '''
from pathlib import Path
from tests.test_live_cli import wait
from orchestrator.workflow.evaluated import rebase
compute = rebase.compute_plan
full_proofs = 0
def gate(authority, *args, **kwargs):
    global full_proofs
    plan = compute(authority, *args, **kwargs)
    if kwargs.get("full_reuse"):
        full_proofs += 1
        if full_proofs == 3:
            Path("final-proof-started").touch()
            wait(Path("release-final-proof").is_file)
            assert authority.run_files.read("run.json")
            Path("final-proof-returned").touch()
    return plan
rebase.compute_plan = gate
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "calls.log").is_file)
        generation, selection = _selection(tmp_path, run)
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            try:
                assert request("hold", selection, '"replacement"')["state"] == "draining"
                (tmp_path / "release").touch()
                preview = _await_preview(request)
                assert request("confirm", payload=preview["token"])["state"] == "confirming"
                wait((tmp_path / "final-proof-started").is_file)
                assert request("status")["state"] == "confirming"
                if action == "cancel":
                    assert request("cancel")["state"] == "cancelled"
                    wait(lambda: any(row["record"] == "terminal" for row in rows(run)))
                    assert not (tmp_path / "final-proof-returned").exists()
            finally:
                (tmp_path / "release-final-proof").touch()
            if action == "finish":
                assert _confirmation_result(request)["state"] == "applied"
        finished(proc)
    assert (tmp_path / "final-proof-returned").is_file()
    assert sum(row["record"] == "rebased" for row in rows(run)) == (action == "finish")


def _legacy_source_roundtrip(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_source import source_artifact_name

    args = _two_blocked_serial(tmp_path, monkeypatch)
    hook = '''
from dataclasses import replace
from orchestrator.workflow.evaluated import live_source

source, index = live_source.publish_source, live_source.publish_edit_index
def initial_bundle(files, bundle):
    return bundle if files.exists("run.json") else replace(bundle, program_digest=None)
def legacy_source(files, bundle):
    return source(files, initial_bundle(files, bundle))
def legacy_index(files, bundle, built):
    return index(files, initial_bundle(files, bundle), built)
live_source.publish_source, live_source.publish_edit_index = legacy_source, legacy_index
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        header = json.loads((run / "run.json").read_bytes())
        calls = tmp_path / "calls.log"
        for count, old, new, release in (
            (1, b'"future"', '"replacement"', "release"),
            (2, b'"replacement"', '"future"', "release-middle"),
        ):
            wait(lambda: calls.is_file() and len(calls.read_text().splitlines()) == count)
            generation, selection = _selection(tmp_path, run, old)
            with live_control.edit_client(run, generation, uuid4().hex) as request:
                assert request("hold", selection, new)["state"] == "draining"
                (tmp_path / release).touch()
                preview = _await_preview(request)
                if count == 2:
                    assert preview["preview"]["revision"] == header["source_revision"]
                assert request("confirm", payload=preview["token"])["state"] == "confirming"
                assert _confirmation_result(request)["state"] == "applied"
        finished(proc)
    first, second = [row for row in rows(run) if row["record"] == "rebased"]
    assert first["source_revision"] == second["parent_source_revision"] != second["source_revision"]
    assert second["source_revision"] == header["source_revision"]
    assert second["program_digest"] == header["program_digest"]
    original, intermediate = [json.loads((run / source_artifact_name(revision)).read_bytes())
                              for revision in (header["source_revision"], first["source_revision"])]
    assert "program_digest" not in original
    assert intermediate["program_digest"] == first["program_digest"]
    assert len(calls.read_text().splitlines()) == 3
    return run


def test_live_edit_returns_to_exact_legacy_source_pair(tmp_path, monkeypatch):
    _legacy_source_roundtrip(tmp_path, monkeypatch)


@pytest.mark.parametrize("barrier", ["child", "setup"])
def test_editable_serial_run_ref_handles_parent_only_interrupt(tmp_path, barrier):
    parent, source, refs = _public_fixture(tmp_path,
        body=lambda call: f"(let* ((attempt {call})) (if attempt.value true false))")
    child_marker = tmp_path / "child-info"
    unexpected = tmp_path / "forwarded-term"
    shim = tmp_path / "child-launcher"
    shim.write_text(f"#!{sys.executable}\n" + f'''
import os, signal, sys
from pathlib import Path
signal.signal(signal.SIGTERM, lambda *_: Path({str(unexpected)!r}).touch())
Path({str(child_marker)!r}).write_text(f"{{os.getpid()}} {{os.getpgrp()}}")
signal.pause()
''')
    shim.chmod(0o700)
    hook = ""
    if barrier == "child":
        hook = f'''
from types import SimpleNamespace
from orchestrator.workflow.run_ref import runtime
runtime.sys = SimpleNamespace(executable={str(shim)!r})
'''
    else:
        source.write_text(source.read_text().replace(":setup ()", f':setup ((:argv ("{shim}")))'))
    hook += '''
from orchestrator.cli.main import entry
entry()
'''
    argv = [sys.executable, "-c", hook, "run", str(source), "--source-root", ".", "--editable",
            "--run-ref-root", str(refs)]
    proc = subprocess.Popen(argv, cwd=parent, env=environment(parent),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        run = run_dir(parent)
        info = wait(lambda: child_marker.read_text().split() if child_marker.exists() else None)
        pid, pgid = map(int, info)
        assert pgid == proc.pid
        generation, selection = _selection(parent, run, b"true")
        with live_control.edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, "false")["state"] == "draining"
            os.kill(proc.pid, signal.SIGTERM)
            assert proc.wait(timeout=3) == 128 + signal.SIGTERM
        assert not unexpected.exists()
        assert not os.path.exists(f"/proc/{pid}")
        assert [row["record"] for row in rows(run)] == ["started"]
    finally:
        _kill_own_group(proc, proc.pid)
