"""Evidence for optional native actions through closed-PATH managed sessions."""

from hashlib import sha256
from contextlib import suppress
import json
import os
from pathlib import Path
import signal
import shutil
import termios

import pytest

from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo_reducer import MemoError
from tests.test_live_cli import DIRECT, answer, cli, finished, launch, poll, report, run_dir, setup, worker
from tests.test_live_codex import requests
from tests.test_live_join import joined
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.test_live_pi import captures, install_live_pi
from tests.test_workflow_evaluated_memo_incremental import _fresh

PROGRAM = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule trial) (export run)
  (defprompt draft (:fills) -> String "Remember the word amethyst.")
  (defworkflow run () -> String
    (parallel
      ((drafting (let* ((author (agent reviewer :model "gpt-6-luna" :effort "low")))
                     (provider-result author :prompt (draft) :timeout-sec 120))))
      drafting)))"""


@pytest.fixture
def completed(tmp_path, monkeypatch, request):
    shim = install_live_pi(tmp_path, monkeypatch)
    fake = Path(__file__).parent / "fixtures/providers/fake_pi_session_clone.py"
    shim.write_text(shim.read_text().replace("    sys.exit(main())", f"""    if "--fork" in sys.argv:
        import runpy
        runpy.run_path({str(fake)!r})["main"]()
    else:
        sys.exit(main())"""))
    (tmp_path / "providers.json").write_text('{"reviewer":"pi"}')
    program = PROGRAM
    case = getattr(request, "param", None)
    if case in {"continued", "rewritten"}:
        turn = "(provider-result author :prompt (draft) :timeout-sec 120)"
        program = program.replace(turn, f"(let* ((first {turn}) (second {turn})) second)")
    edits = {"omitted-lf": 'prompt.removesuffix("\\n")', "extra-lf": 'prompt + "\\n"',
             "neighbor": 'prompt.removesuffix("\\n")[:-1]', "space": 'prompt.removesuffix("\\n") + " "'}
    if case in edits:
        shim.write_text(shim.read_text().replace('"text": prompt}]', f'"text": {edits[case]}}}]'))
    if case == "rewritten":
        shim.write_text(shim.read_text().replace("self.path.read_text().splitlines()",
                                                'self.path.read_text().replace("amethyst", "emeralds").splitlines()'))
    (tmp_path / "trial.orc").write_text(program)
    (tmp_path / ".orc-live-pi.json").write_text('{"terminal":"violet"}')
    result = cli(tmp_path, "run", "trial.orc", "--source-root", ".", "--max-retries", "0",
                 "--max-cost-usd", "0.01")
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    return run, Path(captures(tmp_path)[-1]["path"])


def selected(run):
    from orchestrator.workflow.evaluated.live_sessions import project

    turns = [n for n in project(run).nodes if n.effect_class == "agent_turn"]
    return turns[-1]


def committed_turn(rows):
    turn, = [row for row in rows if row["record"] == "committed" and row["effect_class"] == "agent_turn"]
    return turn


def test_checked_completion_binds_whole_file(completed):
    run, path = completed
    memo = run / "memo.jsonl"
    before = memo.read_bytes()
    proof = committed_turn(map(json.loads, before.splitlines()))["proof"]
    raw = path.read_bytes()
    assert proof["checkpoint"]["digest"] == "sha256:" + sha256(raw).hexdigest()
    assert proof["checkpoint"]["size"] == len(raw)
    assert proof["position"]["end_line"] == len(raw.splitlines())
    assert str(path) not in json.dumps(proof)
    path.unlink()
    assert cli(run.parents[2], "resume", run.name).returncode == 0
    assert memo.read_bytes() == before and len(captures(run.parents[2])) == 1


@pytest.mark.parametrize("change", [{"size": True}, {"size": 0}, {"digest": "unverified"},
                                    {"location": "path"}, {"extra": 1}, None])
def test_checkpoint_requires_exact_schema(completed, change):
    run, _ = completed
    rows = list(map(json.loads, (run / "memo.jsonl").read_bytes().splitlines()))
    proof = committed_turn(rows)["proof"]
    if change is None:
        proof["checkpoint"] = None
    else:
        proof["checkpoint"].update(change)
    forged = "".join(json.dumps(row) + "\n" for row in rows).encode()
    with pytest.raises(MemoError):
        _fresh(forged, site_classes(load_run_authority(run).program))


def test_native_actions(completed):
    from dataclasses import replace
    from orchestrator.workflow.evaluated.live_sessions import native_actions

    run, path = completed
    turn = selected(run)
    assert native_actions(turn) == frozenset({"fork"})
    assert not native_actions(replace(turn, status="running", actions=frozenset({"steer", "answer"})))
    assert not native_actions(replace(turn, status="invalidated"))
    assert not native_actions(replace(turn, effect_class="provider"))
    assert str(path) not in repr(turn) and path.stem not in repr(turn)
    assert len(captures(run.parents[2])) == 1


@pytest.mark.parametrize("change", ["missing", "ambiguous", "symlink", "hardlink", "moved", "replaced", "header",
                                    "earlier", "advanced", "old", "exchange", "result"])
def test_no_action_without_exact_evidence(completed, change):
    from orchestrator.workflow.evaluated.live_sessions import native_actions, resolve, SelectionError

    run, path = completed
    raw = path.read_bytes()
    turn = selected(run)
    alternate = path.with_name("alternate_" + path.name)
    if change in {"missing", "symlink", "replaced"}:
        path.unlink()
    if change == "ambiguous":
        alternate.write_bytes(raw)
    elif change == "symlink":
        alternate.write_bytes(raw)
        path.symlink_to(alternate)
    elif change == "hardlink":
        path.with_suffix(".bak").hardlink_to(path)
    elif change == "moved":
        path.rename(alternate)
    elif change == "replaced":
        path.write_bytes(raw)
    elif change == "header":
        path.write_bytes(raw.replace(b'"version": 3', b'"version": 3, "cwd": "elsewhere"'))
    elif change == "earlier":
        path.write_bytes(raw.replace(b"amethyst", b"emeralds"))
    elif change == "advanced":
        path.write_bytes(raw + b'{"type":"message","role":"user"}\n')
    elif change == "old":
        journal = run / "memo.jsonl"
        rows = list(map(json.loads, journal.read_bytes().splitlines()))
        del committed_turn(rows)["proof"]["checkpoint"]
        journal.write_text("".join(json.dumps(row) + "\n" for row in rows))
    elif change in {"exchange", "result"}:
        (run / turn.result_path).with_name("exchange.txt" if change == "exchange" else "result.json").unlink()
    assert not native_actions(selected(run))
    with pytest.raises(SelectionError):
        resolve(run, turn.key, "fork")
    assert len(captures(run.parents[2])) == 1


def test_changed_prompt_file_refuses(completed):
    from orchestrator.workflow.evaluated.live_sessions import native_actions, checked_fork, SelectionError

    run, _ = completed
    turn = selected(run)
    prompt = (run / turn.result_path).with_name("prompt.txt")
    prompt.write_bytes(prompt.read_bytes().replace(b"amethyst", b"emeralds"))
    assert not native_actions(selected(run))
    with pytest.raises(SelectionError):
        checked_fork(run, run.parents[2], turn)


def test_two_clients_one_answer_without_completion_hold(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_sessions import native_actions

    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["requests"] and state["requests"][0]["actions"])
        turn, = live["turns"]
        with joined(tmp_path, run, turn["selection"]) as first, joined(tmp_path, run, turn["selection"]) as second:
            for client in (first, second):
                client.wait_for(b"answer 1 CHOICE")
                client.wait_for(b"> ")
            assert not native_actions(selected_worker(run))
            first.write(b"answer 1 2")
            first.wait_for(b"answer 1 2")
            second.write(b"answer 1 1\n")
            second.wait_for(b"won")
            finished(proc)
            first.write(b"\n")
            first.wait_for(b"stale")
            for client in (first, second):
                client.write(b"quit\n")
                assert client.finish() == 0
    reply, = [r for r in requests(tmp_path) if r["method"] == "reply"]
    assert json.loads(reply["result"]["contentItems"][0]["text"])["answers"] == answer()["answers"]


def selected_worker(run):
    from orchestrator.workflow.evaluated.live_sessions import project

    return next(n for n in project(run).nodes if n.effect_class == "provider")


def fork_pty(run, turn):
    return joined(run.parents[2], run, turn.key)


@pytest.mark.parametrize("completed", ["ordinary", "omitted-lf", "continued", "patch"], indirect=True)
def test_confirmation_and_unchanged_replay(completed, request):
    run, path = completed
    root = run.parents[2]
    turn = selected(run)
    original = path.read_bytes()
    prior_calls = captures(root)
    if request.node.callspec.params["completed"] == "patch":
        (root / "fault").write_text("patch")
    before = _tree_bytes(run)
    with fork_pty(run, turn) as client:
        client.wait_for(b"> ")
        client.write(b"fork\n")
        client.wait_for(b"confirm> ", timeout=4)
        assert not (root / "fork-log.jsonl").exists()
        client.write(b"confirm\n")
        client.wait_for(b"fork> ", timeout=4)
        client.write(b"Recall the word.\n")
        client.wait_for(b"amethyst reply", timeout=5)
        client.write(b"quit\n")
        assert client.finish() == 0
        assert path.stem.encode() not in client.output
    events = clone_log(root)
    prompts = [event for event in events if event.get("type") == "prompt"]
    assert [event["message"] for event in prompts] == ["Recall the word."]
    assert {event["type"] for event in events} >= {"get_state", "get_entries", "get_messages", "get_commands"}
    assert _tree_bytes(run) == before and path.read_bytes() == original
    assert report(root, run)["workflow_outputs"] == "violet"
    assert cli(root, "resume", run.name).returncode == 0
    assert (run / "memo.jsonl").read_bytes() == before["memo.jsonl"][1]
    assert captures(root) == prior_calls and clone_log(root) == events


def clone_log(root):
    return list(map(json.loads, (root / "fork-log.jsonl").read_text().splitlines()))


def test_sigterm_unwinds_idle_clone(completed):
    run, path = completed
    root = run.parents[2]
    before = _tree_bytes(run)
    with fork_pty(run, selected(run)) as client:
        client.wait_for(b"> ")
        client.write(b"fork\n")
        client.wait_for(b"confirm> ")
        client.write(b"confirm\n")
        client.wait_for(b"fork> ")
        launch = clone_log(root)[0]
        group = launch["pid"]
        private = Path(launch["cwd"]).parent
        try:
            assert not termios.tcgetattr(client.master)[3] & termios.ICANON
            client.process.terminate()
            assert client.process.wait(timeout=5) == 0
            assert termios.tcgetattr(client.master)[3] & termios.ICANON
            assert not private.exists()
            with pytest.raises(ProcessLookupError):
                os.killpg(group, 0)
        finally:
            with suppress(ProcessLookupError):
                os.killpg(group, signal.SIGKILL)
            shutil.rmtree(private, ignore_errors=True)
    assert not any(event["type"] == "prompt" for event in clone_log(root))
    assert _tree_bytes(run) == before and path.is_file()


@pytest.mark.parametrize("fault", ["same-id", "parent", "cwd", "bytes", "symlink", "busy", "pending", "ancestry",
                                   "messages", "commands"])
def test_bad_clone_never_reaches_prompt(completed, fault):
    run, path = completed
    root = run.parents[2]
    (root / "fault").write_text(fault)
    prior = path.read_bytes()
    before = _tree_bytes(run)
    with fork_pty(run, selected(run)) as client:
        client.wait_for(b"> ")
        client.write(b"fork\n")
        client.wait_for(b"confirm> ", timeout=4)
        client.write(b"confirm\n")
        client.wait_for(b"invalid", timeout=4)
        client.write(b"quit\n")
        assert client.finish() == 0
    events = clone_log(root)
    assert not any(e["type"] == "prompt" for e in events)
    assert not Path(events[0]["cwd"]).exists()
    assert path.read_bytes() == prior and _tree_bytes(run) == before


@pytest.mark.parametrize("action", ["decline", "stale", "queued", "confirmed-queued", "slash", "control", "drift"])
def test_no_prompt_without_fresh_plain_input(completed, action):
    run, path = completed
    root = run.parents[2]
    with fork_pty(run, selected(run)) as client:
        client.wait_for(b"> ")
        if action == "queued":
            client.write(b"fork\nconfirm\nunintended\n")
        else:
            client.write(b"fork\n")
            client.wait_for(b"confirm> ", timeout=4)
            if action == "decline":
                client.write(b"no\n")
            elif action == "stale":
                path.write_bytes(path.read_bytes().replace(b"amethyst", b"emeralds"))
                client.write(b"confirm\n")
            elif action == "confirmed-queued":
                client.write(b"confirm\nunintended\n")
            else:
                client.write(b"confirm\n")
                client.wait_for(b"fork> ", timeout=4)
                if action == "drift":
                    path.write_bytes(path.read_bytes() + b"{}\n")
                client.write({"slash": b" /quit\n", "control": b"\x1b[31m\n", "drift": b"fresh\n"}[action])
        client.wait_for(b"declined" if action == "decline" else b"invalid", timeout=4)
        client.write(b"quit\n")
        assert client.finish() == 0
    if action in {"decline", "stale", "queued", "confirmed-queued"}:
        assert not (root / "fork-log.jsonl").exists()
    else:
        assert not any(e["type"] == "prompt" for e in clone_log(root))


@pytest.mark.parametrize("completed", ["continued"], indirect=True)
def test_advanced_managed_head_has_no_earlier_fork(completed):
    from orchestrator.workflow.evaluated.live_sessions import exchange, native_actions, project

    run, path = completed
    earlier, later = [node for node in project(run).nodes if node.effect_class == "agent_turn"]
    assert not native_actions(earlier) and native_actions(later) == frozenset({"fork"})
    assert exchange(run, earlier.key).status == "verified"
    assert len(captures(run.parents[2])) == 2
    assert path.read_bytes().count(b"amethyst") == 2


@pytest.mark.parametrize(("completed", "eligible"), [
    ("omitted-lf", True), ("extra-lf", False), ("neighbor", False), ("space", False),
], indirect=["completed"])
def test_native_prompt_boundary(completed, eligible):
    from orchestrator.workflow.evaluated.live_sessions import native_actions

    run, path = completed
    turn = selected(run)
    prompt = (run / turn.result_path).with_name("prompt.txt").read_bytes()
    assert prompt.endswith(b"\n")
    if eligible:
        user = next(row["message"] for row in map(json.loads, path.read_bytes().splitlines())
                    if row.get("message", {}).get("role") == "user")
        assert user["content"][0]["text"].encode() == prompt[:-1]
    assert ("fork" in native_actions(turn)) == eligible


@pytest.mark.parametrize("completed", ["rewritten"], indirect=True)
def test_rewritten_predecessor_cannot_gain_a_checkpoint(completed):
    from orchestrator.workflow.evaluated.live_sessions import native_actions

    run, path = completed
    assert path.read_bytes().count(b"emeralds") == 1
    rows = map(json.loads, (run / "memo.jsonl").read_bytes().splitlines())
    first, second = [row["proof"] for row in rows if row["record"] == "committed"
                     and row["effect_class"] == "agent_turn"]
    assert "checkpoint" in first and "checkpoint" not in second
    assert not native_actions(selected(run))
    assert report(run.parents[2], run)["workflow_outputs"] == "violet"


def test_ordinary_agy_continuation_is_not_a_clone(tmp_path):
    from tests import test_provider_fork_session as sessions
    from orchestrator.workflow.evaluated.live_sessions import native_actions, project

    root = sessions.workspace(tmp_path / "w", sessions.APPEND, "agy_metered")
    result = sessions.run(root, sessions.AGY_ID)
    assert result.returncode == 0, result.stderr
    turn, = [node for node in project(run_dir(root)).nodes if node.effect_class == "provider"]
    assert native_actions(turn) == frozenset()
    assert sessions.appends(root) == 1


def test_recovery_cannot_backfill_checkpoint(tmp_path, monkeypatch):
    from tests.test_live_recovery import _CUT_PI, _install_restricted_pi, _resume_completed, _stop_run
    from orchestrator.workflow.evaluated import runtime
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted
    from orchestrator.workflow.evaluated.live_sessions import native_actions, project

    _install_restricted_pi(tmp_path, monkeypatch)
    _stop_run(tmp_path, _CUT_PI, "receipt")
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: PiRestricted())
    assert _resume_completed(tmp_path) == ((0, "checked"), [])
    run = tmp_path / ".state/runs/run-1"
    turns = [n for n in project(run, workspace=tmp_path).nodes if n.effect_class == "agent_turn"]
    assert not native_actions(turns[0])
    rows = list(map(json.loads, (run / "memo.jsonl").read_bytes().splitlines()))
    original = next(row for row in rows if row["record"] == "committed" and row["effect_class"] == "agent_turn")
    assert "checkpoint" not in original["proof"]


@pytest.mark.parametrize("fault", ["aborted", "usage", "tool", "identity", "unbound", "broken-block",
                                   "patch-extra", "patch-dir", "patch-time", "patch-late", "patch-twice",
                                   "patch-start", "patch-native", "patch-user"])
def test_failed_separate_turn_stops_without_replay(completed, fault):
    run, path = completed
    root = run.parents[2]
    (root / "fault").write_text(fault)
    before, original = _tree_bytes(run), path.read_bytes()
    with fork_pty(run, selected(run)) as client:
        client.wait_for(b"> ")
        client.write(b"fork\n")
        client.wait_for(b"confirm> ", timeout=4)
        client.write(b"confirm\n")
        client.wait_for(b"fork> ", timeout=4)
        client.write(b"Recall the word.\n")
        client.wait_for(b"invalid", timeout=4)
        client.write(b"quit\n")
        assert client.finish() == 0
        assert b"amethyst reply" not in client.output
    events = clone_log(root)
    assert len([event for event in events if event.get("type") == "prompt"]) == 1
    assert _tree_bytes(run) == before and path.read_bytes() == original
