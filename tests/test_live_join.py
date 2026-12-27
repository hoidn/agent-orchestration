"""Terminal navigation and managed input through the public writer and dashboard."""

from contextlib import contextmanager
import html
import json
from pathlib import Path
import re
import shlex
import sys
from urllib.parse import quote

import pytest

from orchestrator.dashboard.commands import chat_state
from orchestrator.workflow.evaluated.live_sessions import project, resolve
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests import test_dashboard_terminal as terminals
from tests.test_dashboard_terminal import Pty, _calls, _refusal, _request, _spawn
from tests.test_dashboard_write_path import _fields, _post, request, serving
from tests.test_live_cli import (
    ARGS, DIRECT, LEAD, WORK, answer, finished, full_report, launch, poll, question,
    replay, rows, run_dir as _run_dir, send, setup, wait, worker,
)
from tests.test_live_codex import requests
from tests.test_live_pi import captures
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.test_workflow_evaluated_observer_cli import cli, command, environment

tmux_stand_in = terminals.tmux_stand_in


def run_dir(root):
    run = _run_dir(root)
    wait((run / "run.json").is_file)
    return run


@contextmanager
def joined(root, run, selection=None, *, pause_refresh=False, pause_output=False):
    args = ["join", run.name, "--state-dir", str(run.parent)]
    if selection is not None:
        args.extend(["--select", selection])
    argv = command(root, *args)
    if pause_refresh or pause_output:
        # Pause the actual CLI at the requested capture or output boundary.
        argv = [sys.executable, "-c", """
from pathlib import Path
from tests.test_live_cli import wait
from orchestrator.cli.commands import join
from orchestrator.cli.main import entry

inspect = join._inspection
def paused(*args, **kwargs):
    if Path("pause-refresh").exists():
        Path("refresh-started").touch()
        wait(Path("release-refresh").is_file)
    return inspect(*args, **kwargs)
join._inspection = paused
display = join._print
def paused_output(message):
    marker = Path("pause-output")
    if marker.exists() and "Predecessor" in message and marker.read_text() not in message:
        Path("output-started").touch()
        wait(Path("release-output").is_file)
    display(message)
join._print = paused_output
entry()
""", *args]
    operator = Pty(argv, cwd=root, env=environment(root))
    try:
        yield operator
    finally:
        operator.kill()


def test_terminal_only(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    result = cli(tmp_path, *ARGS)
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    before = _tree_bytes(run)
    assert cli(tmp_path, "join", run.name).returncode == 2
    with joined(tmp_path, run, "missing") as refused:
        assert refused.finish() == 2
    with joined(tmp_path, run) as operator:
        selection = next(n.key for n in project(run).nodes if n.kind == "attempt")
        operator.wait_for(selection.encode())
        operator.write(b"list\nselect " + selection.encode() + b"\nexchange\nquit\n")
        assert operator.finish() == 0
        assert b"Exchange verified" in operator.output
    assert _tree_bytes(run) == before


def dashboard_join(root, run, identity):
    with serving(root, write=True) as server:
        path = f"/runs/w0/{quote(run.name)}?step={quote(identity, safe='')}&tab=chat"
        status, _, body = request(server.server_address[1], "GET", path, secret=server.app.write.secret)
    assert status == 200
    assert b"<form " not in body and b"tmux " not in body
    lines = re.findall(r"<pre>(.*?)</pre>", body.decode(), re.S)
    command, = [shlex.split(html.unescape(line)) for line in lines if "orchestrator join " in line]
    assert command[:5] == ["cd", str(root), "&&", "orchestrator", "join"]
    return command[-1]


def test_retry_during_steer(tmp_path, monkeypatch):
    root = tmp_path / "quoted ' & <workspace>"
    root.mkdir()
    body = f'''(parallel ((draft :workspace "draft" (expose {WORK}))
                          (checks :workspace "checks" {WORK}))
                         (string/concat draft checks))'''
    setup(root, monkeypatch, body)
    draft, checks = root / "draft", root / "checks"
    worker(draft, requests=["ask"], steers=1, result={"wrong": "type"})
    worker(checks, wait_for="release", result="sibling")
    with launch(root) as proc:
        run = run_dir(root)
        live = poll(root, run, lambda state: any(t["actions"] for t in state["turns"]) and state["requests"])
        request_row, = live["requests"]
        turn = next(t for t in live["turns"] if t["key"] == request_row["target"])
        selected = resolve(run, turn["selection"], "inspect")
        assert "steer" in selected.actions
        dashboard_key = dashboard_join(root, run, selected.identity)
        with joined(root, run, selected.key) as operator:
            operator.wait_for(selected.key.encode())
            operator.write(b"steer first\n")
            wait(lambda: any(r.get("disposition") == "acknowledged" for r in rows(run)))
            wait(lambda: b"steer TEXT" in operator.output.rsplit(selected.key.encode(), 1)[-1]
                 and b"acknowledged" in operator.output.rsplit(selected.key.encode(), 1)[-1])
            operator.write(b"steer second")
            operator.wait_for(b"steer second")
            (checks / "release").touch()
            wait(lambda: any(r.get("value") == "sibling" for r in rows(run)))
            sibling_progress_key = resolve(run, selected.key, "steer").key
            assert sibling_progress_key == selected.key == dashboard_key
            assert send(root, run, "answer", request_row["key"], answer())["disposition"] == "won"
            _, stderr = proc.communicate(timeout=12)
            assert proc.returncode != 0, stderr
            worker(draft, requests=["ask"], result="recovered")
            with launch(root, "resume", run.name) as retry:
                retry_live = poll(root, run, lambda state: any(t["attempt"] == 2 and t["actions"] for t in state["turns"]))
                retried = next(t for t in retry_live["turns"] if t["attempt"] == 2)
                assert retried["selection"] != selected.key
                operator.write(b"\n")
                operator.wait_for(b"stale", timeout=7)
                stale_refused = b"stale" in operator.output
                operator.write(b"quit\n")
                assert operator.finish() == 0
                new_request = next(q for q in retry_live["requests"] if q["target"] == retried["key"])
                assert send(root, run, "answer", new_request["key"], answer())["disposition"] == "won"
                finished(retry)
    final = full_report(root, run)["run"]["live"]
    by_key = {t["key"]: t["selection"] for t in final["turns"]}
    acknowledgements = [by_key[d["target"]] for d in final["deliveries"]
                        if d["action"] == "steer" and d["disposition"] == "acknowledged"]
    sibling_inputs = [r for r in requests(checks) if r["method"] == "turn/steer"]
    writes_to_retry = [r for r in requests(draft) if r["method"] == "turn/steer" and r["input"][0]["text"] != "first"]
    assert acknowledgements == [selected.key] and sibling_inputs == []
    assert stale_refused and writes_to_retry == []
    replay(root, run, draft, checks)


def test_managed_routes(tmp_path, monkeypatch, tmux_stand_in):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["requests"] and state["generation"])
        turn, = live["turns"]
        identity = turn["activation"]
        payload = load_evaluated_view(run)["steps"][identity]
        attempt = run / Path(payload["result_path"]).parent
        mailbox = attempt / "messages"
        assert not mailbox.exists()
        mailbox.mkdir()
        with serving(tmp_path, write=True) as server:
            status, headers, _ = _post(server, run, _fields(server, run, identity))
        assert status == 303 and "refused=no_open_input" in dict(headers)["Location"]
        posted_messages = list(mailbox.iterdir())
        wrapper = _spawn([tmp_path], _request(run, identity), tmux_stand_in, cwd=tmp_path)
        assert _refusal(wrapper) == (2, [b"managed"])
        launched_terminals = _calls(tmux_stand_in[1])
        assert not posted_messages and not launched_terminals
        assert cli(tmp_path, "message", run.name, "forged", "--step", identity).returncode == 1
        assert dashboard_join(tmp_path, run, identity) == turn["selection"]
        step, = full_report(tmp_path, run)["steps"]
        assert "terminal" not in step and "operator_messages" not in step
        md = cli(tmp_path, "report", "--run-id", run.name, "--format", "md")
        assert md.returncode == 0 and "tmux" not in md.stdout
        assert send(tmp_path, run, "answer", live["requests"][0]["key"], answer())["disposition"] == "won"
        finished(proc)
    payload = load_evaluated_view(run)["steps"][identity]
    reason, commands = chat_state(tmp_path, run, payload, live=False)
    assert reason == "managed" and [c.argv[-1] for c in commands] == [turn["selection"]]
    assert dashboard_join(tmp_path, run, identity) == turn["selection"]


def test_external_state_and_literal_choices(tmp_path, monkeypatch):
    root = tmp_path / "work 'foo'"
    root.mkdir()
    setup(root, monkeypatch, DIRECT)
    data = question("a&b")
    data["questions"][0].update(options=["red&blue", "red&amp;blue", "<green>", "sk-secret"])
    worker(root, requests=["ask"], arguments=data)
    state_dir = tmp_path / "runs 'other'"
    with launch(root, *ARGS, "--state-dir", str(state_dir)) as proc:
        run = wait(lambda: next(state_dir.iterdir(), None) if state_dir.exists() else None)
        wait((run / "run.json").is_file)
        live = poll(root, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        state = load_evaluated_view(run, describe=True)
        step, = state["steps"].values()
        assert step["selection"] == turn["selection"]
        _, commands = chat_state(root, run, step, live=True)
        link, = [c for c in commands if c.argv[:2] == ["orchestrator", "join"]]
        assert shlex.split(link.shell_text) == ["cd", str(root), "&&", *link.argv]
        assert link.argv[-4:] == ["--state-dir", str(state_dir), "--select", turn["selection"]]
        with joined(root, run, step["selection"]) as operator:
            operator.wait_for(b"red&amp;blue")
            assert b"sk-secret" not in operator.output
            operator.write(b"answer 1 4\n")
            operator.wait_for(b"invalid")
            assert not any(row["record"] == "live_proposed" for row in rows(run))
            operator.write(b"answer 1 1\n")
            finished(proc)
            operator.write(b"\x03")
            assert operator.finish() == 0
    reply, = [r for r in requests(root) if r["method"] == "reply"]
    content = json.loads(reply["result"]["contentItems"][0]["text"])
    assert content["answers"] == answer("a&b", "red&blue")["answers"]


def test_closed_input_and_sensitive_activity(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path, *ARGS, "--no-chat") as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        selected = resolve(run, turn["selection"], "inspect")
        can_inspect = "inspect" in selected.actions
        can_write = bool(selected.actions & {"steer", "answer"})
        assert can_inspect and not can_write
        activity = run / Path(selected.result_path).with_name("activity.txt")
        with joined(tmp_path, run, selected.key) as operator:
            operator.wait_for(selected.key.encode())
            activity.write_bytes(b"x" * 20000 + b"\x1b[2J<safe>\n")
            operator.wait_for(b"<safe>")
            assert b"\x1b[2J" not in operator.output and b"x" * 10000 not in operator.output
            operator.write(b"steer blocked\n")
            operator.wait_for(b"refresh")
            operator.write(b"\x04")
            assert operator.finish() == 0
        assert not any(row["record"] == "live_proposed" for row in rows(run))
        assert proc.poll() is None


@pytest.mark.parametrize("question_id, options", [
    ("sk-private", ["yes", "no"]),
    ("pick", ["sk-private", "sk-other"]),
])
def test_omitted_answers_are_unavailable(tmp_path, monkeypatch, question_id, options):
    setup(tmp_path, monkeypatch, DIRECT)
    data = question(question_id)
    data["questions"][0]["options"] = options
    worker(tmp_path, requests=["ask"], arguments=data)
    with launch(tmp_path):
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        assert not live["requests"][0]["actions"]
        with joined(tmp_path, run, turn["selection"]) as operator:
            operator.wait_for(b"[omitted]")
            operator.write(b"answer 1 1\n")
            operator.wait_for(b"action_unavailable")
            assert b"sk-private" not in operator.output and b"sk-other" not in operator.output
            operator.write(b"quit\n")
            assert operator.finish() == 0
        assert not any(row["record"] == "live_proposed" for row in rows(run))


def test_writer_loss_preserves_inspection(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], pause_steer=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        with joined(tmp_path, run, turn["selection"]) as operator:
            operator.wait_for(turn["selection"].encode())
            operator.write(b"steer first\n")
            wait((tmp_path / "ready").is_file)
            proc.kill()
            proc.wait(timeout=3)
            (tmp_path / "release").touch()
            operator.wait_for(b"interrupted")
            operator.write(b"quit\n")
            assert operator.finish() == 0
    before = _tree_bytes(run)
    with joined(tmp_path, run, turn["selection"]) as operator:
        operator.wait_for(b"offered")
        assert "steer" not in resolve(run, turn["selection"], "inspect").actions
        operator.write(b"steer second\n")
        operator.wait_for(b"action_unavailable")
        operator.write(b"quit\n")
        assert operator.finish() == 0
    assert _tree_bytes(run) == before
    assert len([r for r in requests(tmp_path) if r["method"] == "turn/steer"]) == 1


def test_lead_status(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD})) (with-lead lead (let* ((work {WORK})) (lead (draft-work :brief work)))))'''
    setup(tmp_path, monkeypatch, body, wait_for="release-lead")
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["generation"])
        scope, = live["scopes"]
        with joined(tmp_path, run, scope["selection"]) as operator:
            operator.wait_for(b"unopened")
            (tmp_path / "release").touch()
            wait((tmp_path / "pi-ready").is_file)
            operator.wait_for(b"busy")
            (tmp_path / "release-lead").touch()
            finished(proc)
            operator.wait_for(b"closed")
            operator.write(b"quit\n")
            assert operator.finish() == 0
    assert len(captures(tmp_path)) == 1


def test_handoff_does_not_retarget_an_answer(tmp_path, monkeypatch):
    body = f"(let* ((lead {LEAD})) (with-lead lead {DIRECT}))"
    setup(tmp_path, monkeypatch, body, terminal={"variant": "Pass"}, count=0, wait_for="pass")
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "pi-ready").is_file)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"][0]["actions"])
        old, = live["requests"]
        turn, = live["turns"]
        with joined(tmp_path, run, turn["selection"]) as operator:
            operator.wait_for(b"answer 1 CHOICE")
            operator.write(b"answer 1 2")
            operator.wait_for(b"answer 1 2")
            (tmp_path / "pass").touch()
            next_live = poll(tmp_path, run, lambda state: state["requests"][0]["generation"] == 1)
            assert next_live["requests"][0]["key"] != old["key"]
            operator.write(b"\n")
            operator.wait_for(b"stale", timeout=7)
            assert not any(row["record"] == "live_proposed" and row["scope"] is None for row in rows(run))
            operator.wait_for(b"generation 1")
            number = re.findall(rb"Request (\d+) .*?generation 1", operator.output)[-1]
            operator.write(b"answer " + number + b" 1\n")
            finished(proc)
            operator.write(b"quit\n")
            assert operator.finish() == 0
    reply, = [r for r in requests(tmp_path) if r["method"] == "reply"]
    assert json.loads(reply["result"]["contentItems"][0]["text"])["answers"] == answer()["answers"]


@pytest.mark.parametrize("queued", [b"", b"refresh\n", b"refresh\nconverse discarded\n"])
def test_draft_queued_during_refresh(tmp_path, monkeypatch, queued):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        with joined(tmp_path, run, scope["selection"], pause_refresh=True) as operator:
            operator.wait_for(scope["predecessor"].encode())
            (tmp_path / "pause-refresh").touch()
            operator.write(queued)
            wait((tmp_path / "refresh-started").is_file)
            if not queued.endswith(b"discarded\n"):
                operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            assert send(tmp_path, run, "converse", scope["key"], "advance")["disposition"] == "queued"
            advanced = poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != scope["predecessor"])
            (tmp_path / "release-refresh").touch()
            if not queued.endswith(b"discarded\n"):
                operator.write(b"\n")
            operator.wait_for(b"stale", timeout=5)
            operator.wait_for(advanced["scopes"][0]["predecessor"].encode())
            operator.write(b"quit\n")
            assert operator.finish() == 0
        (tmp_path / "release").touch()
        finished(proc)
    assert len(captures(tmp_path)) == 2


@pytest.mark.parametrize("first_render", [False, True])
def test_draft_queued_during_output(tmp_path, monkeypatch, first_render):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        marker = tmp_path / "pause-output"
        if first_render:
            marker.write_text("before first display")
        with joined(tmp_path, run, scope["selection"], pause_output=True) as operator:
            if not first_render:
                operator.wait_for(scope["predecessor"].encode())
                marker.write_text(scope["predecessor"])
                assert send(tmp_path, run, "converse", scope["key"], "advance")["disposition"] == "queued"
                poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != scope["predecessor"])
            wait((tmp_path / "output-started").is_file)
            operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            (tmp_path / "release-output").touch()
            operator.write(b"\n")
            operator.wait_for(b"invalid" if first_render else b"stale", timeout=5)
            operator.write(b"quit\n")
            assert operator.finish() == 0
        (tmp_path / "release").touch()
        finished(proc)
    assert len(captures(tmp_path)) == (1 if first_render else 2)


def test_lead_and_earlier_exchange(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        lead, = [n for n in project(run).nodes if n.kind == "lead"]
        assert lead.status == "idle" and lead.predecessor == scope["predecessor"]
        with joined(tmp_path, run, lead.key) as operator:
            operator.wait_for(lead.key.encode())
            operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            assert send(tmp_path, run, "converse", scope["key"], "follow up")["disposition"] == "queued"
            wait(lambda: len(captures(tmp_path)) == 2)
            advanced = poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != lead.predecessor)
            assert advanced["scopes"][0]["key"] != scope["key"]
            operator.write(b"\n")
            operator.wait_for(b"stale", timeout=7)
            operator.wait_for(advanced["scopes"][0]["predecessor"].encode())
            operator.write(b"converse final\n")
            wait(lambda: len(captures(tmp_path)) == 3)
            (tmp_path / "release").touch()
            finished(proc)
            operator.wait_for(b"closed")
            operator.write(b"converse closed\n")
            operator.write(b"quit\n")
            assert operator.finish() == 0
        assert len(captures(tmp_path)) == 3
    before = _tree_bytes(run)
    with joined(tmp_path, run, lead.predecessor) as operator:
        operator.wait_for(lead.predecessor.encode())
        operator.write(b"exchange\n")
        operator.wait_for(b"lead result")
        assert b"follow up" not in operator.output and b"final" not in operator.output
        operator.write(b"quit\n")
        assert operator.finish() == 0
    assert _tree_bytes(run) == before
    replay(tmp_path, run, tmp_path)
