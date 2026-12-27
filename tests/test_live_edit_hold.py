"""Volatile edit proposals across the real terminal, writer and scheduler."""

from contextlib import closing
from dataclasses import asdict
import json
import re
import socket
import struct
import subprocess
import sys
from uuid import uuid4

import pytest

from orchestrator.providers.live_confinement import socket_scope_available, socket_scoped_command
from orchestrator.workflow.evaluated import live_control
from orchestrator.workflow.evaluated.live_sessions import _inspection, project
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.test_live_cli import ARGS, LEAD, WORK, answer, finished, launch, poll, rows, run_dir, send, setup, wait, worker
from tests.test_live_editor import _editor
from tests.test_live_join import joined
from tests.test_workflow_evaluated_observer_cli import environment
from tests.test_workflow_evaluated_prompt_edit_continue import _fixture


def _arm_editor(root, monkeypatch):
    _editor(root, monkeypatch)
    (root / "original").write_bytes(b'"future"')
    (root / "saved").write_bytes(b'"replacement"')
    monkeypatch.setenv("TMPDIR", str(root.parent))


def _draft(root, run, operator):
    selected, = [node for node in project(run, workspace=root).nodes if node.selected_bytes == b'"future"']
    operator.wait_for(b"> ")
    operator.write(b"expressions\n")
    operator.wait_for(selected.key.encode())
    operator.write(b"select " + selected.key.encode() + b"\n")
    operator.wait_for(b"Edit expression")
    operator.write(b"edit\n")
    operator.wait_for(b"Private preview")


def _serial(root, monkeypatch):
    _fixture(root)
    (root / "main.orc").write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule main) (export run)
      (defworkflow run () -> String
        (let* ((first (providers.review "first")))
          (providers.review "future"))))''')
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
                operator.wait_for(b"cancelled" if finish == "cancel" else b"installation unavailable")
                operator.write(b"quit\n")
                assert operator.finish() == 0
        finished(proc)
    assert len((root / "calls.log").read_text().splitlines()) == 2
    assert (root / "main.orc").read_bytes() == source
    assert not any(row["record"] == "rebased" for row in rows(run))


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


@pytest.mark.parametrize("tamper", ["config", "journal"])
def test_confirmation_rechecks_external_configuration_and_prefix(tmp_path, monkeypatch, tamper):
    args = _serial(tmp_path, monkeypatch)
    with launch(tmp_path, *args) as proc:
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
            else:
                memo = run / "memo.jsonl"
                raw = memo.read_bytes()
                updated = re.sub(rb'"time":([0-9]+)\.[0-9]+', rb'"time":\1.0', raw, count=1)
                assert updated != raw
                memo.write_bytes(updated)
            reply = request("confirm", payload=final["token"])
            assert reply["state"] == "refused", reply
            if tamper == "journal":
                assert reply["code"] == "live_edit_stale"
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
    source.write_text(source.read_text().replace('(providers.review "future")', '(string/concat first "future")'))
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
