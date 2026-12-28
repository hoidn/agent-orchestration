"""Managed Codex exercised through the evaluated writer and closed-PATH app-server."""

from pathlib import Path
import json
import socket
import sys
from uuid import uuid4

import pytest

from orchestrator.providers.types import Answer
from orchestrator.workflow.evaluated import live_profiles, live_routing, runtime
from orchestrator.workflow.evaluated.live_interaction import Steer
from tests.agent_session_shims import closed_path
from tests.test_live_scheduler import _run
from tests.workflow_lisp_closed_program_helpers import build


FIXTURE = Path(__file__).parent / "fixtures/providers/fake_live_codex.py"


def install_live_codex(root, monkeypatch):
    shim = root / "bin"
    shim.mkdir(exist_ok=True)
    executable = shim / "codex"
    executable.write_bytes(f"#!{sys.executable}\n".encode() + FIXTURE.read_bytes())
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(shim))
    monkeypatch.setenv("CODEX_HOME", str(root / "codex-home"))
    return executable


def live_codex_program(root, *, native=False, two=False, collision=False, model="gpt-6-luna", timeout=20):
    call = f'(provider-result worker :prompt (job) :model {json.dumps(model)} :effort "low" :timeout-sec {timeout})'
    if native:
        call = '(a (job))'
    body = f'(parallel ((work (expose {call}))) work)'
    if collision:
        body = f"""(parallel ((draft :workspace "draft" (expose {call}))
                               (check :workspace "check" (expose {call})))
                      (string/concat draft check))"""
    if two:
        body = f'(let* ((prior {body})) {call})'
    if native:
        body = f'(let* ((a (agent worker :model {json.dumps(model)} :effort "low"))) {body})'
    return build(root, f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule managed-codex) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      (defworkflow run () -> String {body}))''', providers={"worker": "codex"})


def launch(root, monkeypatch, *, plan, native=False, answer=False, steer=False,
           capabilities=None, two=False, steer_first=False, model="gpt-6-luna", steer_text="steer input", timeout=20):
    install_live_codex(root, monkeypatch)
    (root / ".orc-live-codex.json").write_text(json.dumps(plan))
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kw: run(*args, **kw, chat=True))
    open_question = live_routing.Routes.open_question

    def open_and_answer(routes, channel, question):
        decision = open_question(routes, channel, question)
        if decision.disposition != "open":
            return decision
        steer_action = Steer(f"steer-{question.target.native_turn}", steer_text)
        if steer and steer_first:
            routes.writer.offer_steer(question.target, steer_action)
        if answer:
            routes.writer.respond(question.target, question.id, 0, f"answer-{question.target.native_turn}-{question.id}",
                                  Answer((("pick", "yes"),)))
        if steer and not steer_first:
            routes.writer.offer_steer(question.target, steer_action)
        return decision

    monkeypatch.setattr(live_routing.Routes, "open_question", open_and_answer)
    factory = getattr(live_profiles, "IntegratedManagedAdapter", None)
    assert factory is not None, "the checked managed Codex adapter is missing"
    options = {} if capabilities is None else {"codex_capabilities": capabilities}
    return _run(root, monkeypatch,
                live_codex_program(root, native=native, two=two, model=model, timeout=timeout), factory(**options))


def requests(root):
    return [json.loads(line) for line in (root / "requests.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("native", [False, True])
def test_question_provenance(tmp_path, monkeypatch, native):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=native, answer=True, plan={
        "requests": ["item/tool/requestUserInput", "item/commandExecution/requestApproval", "other-tool", "ask"],
    })
    assert errors == [] and result == (0, "done")
    assert [key[1] for key in snapshot.live.requests] == ["call-4"]
    assert [action.disposition for action in snapshot.live.actions.values()] == ["acknowledged"]
    for row in [row for row in requests(tmp_path) if row["method"] == "reply"][:3]:
        assert "error" in row


@pytest.mark.parametrize("mode", ["cleanup", "wrong", "disconnect"])
def test_reply_evidence(tmp_path, monkeypatch, mode):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, plan={"requests": [mode]}, answer=True)
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert len(snapshot.pending_starts) == 1
    assert [action.disposition for action in snapshot.live.actions.values()] == ["uncertain"]
    assert not snapshot.active_commits


@pytest.mark.parametrize("steer_first", [False, True])
def test_expected_turn(tmp_path, monkeypatch, steer_first):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, plan={"requests": ["ask"], "steers": 1},
                                          answer=True, steer=True, steer_first=steer_first)
    assert errors == [] and result == (0, "done")
    sent = next(row for row in requests(tmp_path) if row["method"] == "turn/steer")
    target, = snapshot.live.bindings.values()
    state = next(action for action in snapshot.live.actions.values() if action.proposed.data["action"] == "steer")
    assert sent["expectedTurnId"] == target.native_turn
    assert sent["clientUserMessageId"] == state.decision.data["evidence"]["native_key"]
    assert state.disposition == "acknowledged"


@pytest.mark.parametrize("disabled", ["question", "reply", "steer"])
def test_capability_independent(tmp_path, monkeypatch, disabled):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, answer=True, steer=True,
        plan={"requests": ["ask"]}, capabilities={"question", "reply", "steer"} - {disabled})
    assert errors == [] and result == (0, "done")
    if disabled == "steer":
        assert len(snapshot.live.requests) == 1
    else:
        assert not snapshot.live.requests
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))


def test_same_callback_id_is_local_to_each_parallel_worker(tmp_path, monkeypatch):
    install_live_codex(tmp_path, monkeypatch)
    for name in ("draft", "check"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / ".orc-live-codex.json").write_text(json.dumps({"requests": ["ask"], "result": name}))
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kw: run(*args, **kw, chat=True))
    open_question = live_routing.Routes.open_question
    seen = []

    def answer_both(routes, channel, question):
        result = open_question(routes, channel, question)
        seen.append(question)
        if len(seen) == 2:
            for index, item in enumerate(seen):
                value = "yes" if "branch:draft" in item.target.activation else "no"
                assert routes.writer.respond(item.target, item.id, 0, f"nonce-{index}",
                                             Answer((("pick", value),))).disposition == "won"
        return result

    monkeypatch.setattr(live_routing.Routes, "open_question", answer_both)
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, live_codex_program(tmp_path, collision=True),
                                       live_profiles.IntegratedManagedAdapter())
    assert errors == [] and result == (0, "draftcheck")
    assert {question.id for question in seen} == {"call-1"}
    assert len({question.target.native_turn for question in seen}) == 2
    assert len(snapshot.live.requests) == 2
    for name, expected in [("draft", "yes"), ("check", "no")]:
        reply, = [row for row in requests(tmp_path / name) if row["method"] == "reply"]
        content = json.loads(reply["result"]["contentItems"][0]["text"])
        assert content["answers"] == [{"id": "pick", "value": expected}]


def test_codex_profile_pins_the_native_agent_and_meters_the_delta(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, two=True,
                                          plan={"requests": ["ask"], "steers": 1}, answer=True, steer=True)
    assert errors == [] and result == (0, "done")
    assert {row.data["profile"] for row in snapshot.live.turns.values()} == {"codex-managed-json.v1"}
    first, next_session = [row for row in requests(tmp_path) if row["method"].startswith("thread/")]
    assert first["method"] == "thread/start" and next_session["method"] == "thread/resume"
    assert first["thread"] == next_session["thread"]
    commits = [commit for commit in snapshot.active_commits.values() if commit.data["effect_class"] == "agent_turn"]
    assert commits[1].data["proof"]["predecessor"] == commits[0].data["identity"]
    usage = [read_usage(tmp_path, commit.data) for commit in commits]
    assert usage[0]["rows"] == usage[1]["rows"]
    assert usage[1]["source"] == "turn.completed.usage-baseline"


def read_usage(workspace, row):
    root = workspace / ".state" / "runs" / "run-1"
    return json.loads((root / Path(row["result_path"]).parent / "usage.json").read_text())


def test_interrupted_worker_retains_observed_usage(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, plan={"requests": ["disconnect"]}, answer=True)
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    pending, = snapshot.pending_starts.values()
    usage = read_usage(tmp_path, pending.data)
    assert usage["status"] == "reported" and usage["complete"] is False
    assert usage["rows"][0]["tokens"] == {"input": 10, "output": 3, "cache_read": 2, "cache_write": 0}


@pytest.mark.parametrize("scenario", [
    "limit", "crossed-error", "retrying", "null-retry", "missing", "crossed-terminal",
    "crossed-outer", "mismatched-error", "interrupted", "completed", "embedded-item", "late",
    "torn", "nonzero-exit", "hang", "live-descendant", "unanswered", "unacknowledged", "agent",
    "full", "summary", "null-view", "missing-items-view", "mixed-final", "start-response-items",
    "start-response-missing-items", "started-items", "wrong-key", "duplicate-user", "crossed-progress",
    "crossed-cleanup", "duplicate-error",
])
def test_managed_overload_requires_terminal_and_settled_interactions(tmp_path, monkeypatch, scenario):
    calls = {"unanswered": ["ask"], "unacknowledged": ["cleanup"]}.get(scenario, [])
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=scenario == "agent",
        answer=scenario == "unacknowledged", timeout=2 if scenario == "hang" else 20,
        plan={"failure": "overload" if scenario in {"agent", "unacknowledged"} else scenario, "requests": calls})
    assert result[0] != 0
    expected = {"agent": "agent_turn_unresolved", "unacknowledged": "live_delivery_uncertain"}
    assert errors[0].code == expected.get(scenario, "live_codex_unresolved")
    assert len(snapshot.pending_starts) == 1
    assert not snapshot.live.closes
    assert len([row for row in requests(tmp_path) if row["method"] == "turn/start"]) == 1


@pytest.mark.parametrize("cleanup_turn", ["absent", "matching", "foreign"])
def test_managed_overload_checks_answered_callback_cleanup(tmp_path, monkeypatch, cleanup_turn):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, answer=True,
        plan={"failure": "overload", "requests": ["ask"], "cleanup_turn": cleanup_turn})
    assert result[0] != 0
    assert [action.disposition for action in snapshot.live.actions.values()] == ["acknowledged"]
    assert sum(row["method"] == "turn/start" for row in requests(tmp_path)) == 1
    if cleanup_turn == "foreign":
        assert errors[0].code == "live_codex_unresolved" and not snapshot.live.closes
        pending, = snapshot.pending_starts.values()
        capture = (tmp_path / ".state/runs/run-1" / pending.data["result_path"]).with_name("stdout.txt")
        assert not any(json.loads(line)["type"] == "orc.failed" for line in capture.read_text().splitlines())
    else:
        assert errors[0].code == "provider_exit_nonzero" and len(snapshot.live.closes) == 1
        assert not snapshot.pending_starts


def test_managed_success_keeps_answer_proof_after_foreign_cleanup(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, answer=True,
        plan={"requests": ["ask"], "cleanup_turn": "foreign"})
    assert result == (0, "done") and errors == []
    assert [action.disposition for action in snapshot.live.actions.values()] == ["acknowledged"]


def test_closed_turn_cannot_drop_a_queued_question_from_overload_proof(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_interaction import ManagedChannel

    open_question = ManagedChannel.open_question
    outcomes = []

    def after_close(channel, question):
        assert channel.native_closed.wait(timeout=5)
        decision = open_question(channel, question)
        outcomes.append(decision.disposition)
        return decision

    monkeypatch.setattr(ManagedChannel, "open_question", after_close)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, plan={"failure": "unanswered", "requests": ["ask"]})
    assert outcomes == ["denied"] and not snapshot.live.requests
    assert result[0] != 0 and errors[0].code == "live_codex_unresolved"
    assert len(snapshot.pending_starts) == 1 and not snapshot.live.closes


@pytest.mark.parametrize(("stage", "field", "value"), [
    *[(stage, field, "unrelated-turn") for stage in ("response", "started", "failed")
      for field in ("clientTurnId", "rootTurnId")],
    ("response", "itemsView", False), ("started", "itemsView", None),
])
def test_managed_overload_requires_consistent_turn_lineage(tmp_path, monkeypatch, stage, field, value):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch,
        plan={"failure": "overload", "turn_overrides": {stage: {field: value}}})
    assert result[0] != 0 and errors[0].code == "live_codex_unresolved"
    assert len(snapshot.pending_starts) == 1 and not snapshot.live.closes


@pytest.mark.parametrize(("option", "fault"), [
    *[("user_start", fault) for fault in ("wrong-text", "wrong-id", "wrong-key", "unkeyed", "duplicate")],
    ("late_user_start", "unrelated"), ("late_user_start", "reused-key"),
    *[("steer_start", fault) for fault in ("wrong-text", "wrong-id", "duplicate", "unfinished")],
])
def test_managed_overload_requires_consistent_input_start(tmp_path, monkeypatch, option, fault):
    steer = option == "steer_start"
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, steer=steer, answer=steer,
        plan={option: fault, "failure": "overload", "requests": ["ask"] if steer else [], "steers": int(steer)})
    expected = "live_delivery_uncertain" if fault == "unfinished" else "live_codex_unresolved"
    assert result[0] != 0 and errors[0].code == expected
    pending, = snapshot.pending_starts.values()
    assert not snapshot.live.closes
    attempt = (tmp_path / ".state/runs/run-1" / pending.data["result_path"]).parent
    assert not any(json.loads(line)["type"] == "orc.failed" for line in (attempt / "stdout.txt").read_text().splitlines())
    if steer:
        dispositions = {action.proposed.data["action"]: action.disposition for action in snapshot.live.actions.values()}
        assert dispositions == {"reply": "acknowledged", "steer": "uncertain" if fault == "unfinished" else "acknowledged"}


@pytest.mark.parametrize("start", ["wrong-id", "wrong-text", "duplicate"])
def test_managed_success_accepts_existing_user_completion_evidence(tmp_path, monkeypatch, start):
    result, errors, _, _ = launch(tmp_path, monkeypatch, plan={"user_start": start,
        "turn_overrides": {"response": {"itemsView": None}, "started": {"rootTurnId": "unrelated-turn"}}})
    assert result == (0, "done") and errors == []


def _resume_interrupted_agent(root, monkeypatch):
    from tests.test_live_recovery import _resume_completed

    monkeypatch.setenv("CODEX_HOME", str(root / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(root / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    return _resume_completed(root)


@pytest.mark.parametrize("plan", [
    {"turn_overrides": {"response": {"status": "failed", "error": {"message": "failed"}}}},
    {"turn_overrides": {"response": {"turnId": "foreign"}}},
    {"turn_overrides": {"result": {"turnId": "foreign"}}, "response_order": "after-input"},
    {"turn_overrides": {"result": {"success": False}}},
    {"turn_overrides": {"response": {"error": {"message": "failed"}}}},
    {"response_order": "missing", "failure": "wrong-key", "cut": "eof"},
    {"response_order": "missing", "turn_overrides": {"started": {"turnId": "foreign"}}, "cut": "eof"},
    {"response_order": "missing", "turn_overrides": {"started": {"success": False}}, "cut": "eof"},
    *[{"cut": cut, "live_text": '"different"'} for cut in ("eof", "nonzero")],
    {"response_order": "missing", "live_text": '"different"', "cut": "eof"},
])
@pytest.mark.parametrize("keep_capture", [True, False])
def test_managed_contradictions_block_recovery(tmp_path, monkeypatch, plan, keep_capture):
    with monkeypatch.context() as patch:
        result, errors, _, snapshot = launch(tmp_path, patch, native=True, plan=plan)
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    pending, = snapshot.pending_starts.values()
    run = tmp_path / ".state/runs/run-1"
    capture = (run / pending.data["result_path"]).with_name("stdout.txt")
    if not keep_capture:
        capture.unlink()
    before = requests(tmp_path)
    result, errors = _resume_interrupted_agent(tmp_path, monkeypatch)
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    assert requests(tmp_path) == before and (run / "memo.jsonl").read_bytes() == snapshot.raw


@pytest.mark.parametrize("plan", [
    {"cut": "eof"}, {"cut": "nonzero"}, {"response_order": "missing", "cut": "eof"},
])
def test_managed_clean_interrupted_turn_recovers(tmp_path, monkeypatch, plan):
    with monkeypatch.context() as patch:
        result, errors, _, _ = launch(tmp_path, patch, native=True, plan=plan)
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    before = requests(tmp_path)
    result, errors = _resume_interrupted_agent(tmp_path, monkeypatch)
    assert result == (0, "done") and errors == [] and requests(tmp_path) == before


@pytest.mark.parametrize("order", ["after-input", "after-callback"])
def test_managed_notices_before_start_response_preserve_questions(tmp_path, monkeypatch, order):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, answer=True,
        plan={"response_order": order, "requests": ["ask"]})
    assert result == (0, "done") and errors == []
    assert [action.disposition for action in snapshot.live.actions.values()] == ["acknowledged"]


def test_managed_missing_response_grants_no_early_question(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, answer=True,
        plan={"response_order": "missing", "requests": ["ask"], "failure": "unanswered"})
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    assert not snapshot.live.bindings and not snapshot.live.requests
    assert not any(row["method"] == "reply" for row in requests(tmp_path))


def test_parent_eof_cannot_prove_a_confirmed_native_failure(capsys):
    from queue import Queue
    from types import SimpleNamespace

    from orchestrator.providers.bundled.live_codex import AppServerError, _ManagedTurn, _managed_dispatch

    turn = _ManagedTurn(None, SimpleNamespace(key="key", thread=None), "thread", "turn", {})
    turn.overload = {"codexErrorInfo": "serverOverloaded", "message": "private"}
    turn.complete = True
    events = Queue()
    events.put(("parent", None))
    _managed_dispatch(turn, events)
    with pytest.raises(AppServerError):
        turn.finish()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("fault", ["before-close", "duplicate", "late", "no-direct", "torn"])
def test_managed_private_failure_capture_requires_a_single_final_frame(fault):
    from threading import Event
    from types import SimpleNamespace

    from orchestrator.providers.control import ProviderExecutionControl
    from orchestrator.workflow.evaluated.live_codex import ManagedCodexIO

    io = ManagedCodexIO(SimpleNamespace(native_closed=Event()), direct=fault != "no-direct")
    control = ProviderExecutionControl()
    capture = io.capture_after(lambda _: None, control)
    failure = b'{"type": "orc.failed", "request_key": "key", "thread": "thread", "native_turn": "turn", "code": "serverOverloaded"}\n'
    if fault != "before-close":
        capture(b'{"type": "orc.closed"}\n')
    capture(failure.rstrip(b'\n') if fault == "torn" else failure)
    if fault in {"late", "duplicate"}:
        capture(failure if fault == "duplicate" else b'{"type": "turn.completed"}\n')
    assert control.cancellation_requested and io.capture_failed


@pytest.mark.parametrize("mutate", [None, "native", "capture", "capture-key", "capture-disposition", "capture-depth"])
def test_native_reply_reconciliation_requires_an_exact_witness(tmp_path, monkeypatch, mutate):
    from orchestrator.workflow.evaluated.live_codex import ManagedCodexIO
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import read_memo
    from tests.test_live_recovery import _resume_completed

    with monkeypatch.context() as patch:
        patch.setattr(ManagedCodexIO, "_settle", lambda *_: None)
        result, errors, _, snapshot = launch(tmp_path, patch, native=True, plan={"requests": ["ask"]}, answer=True)
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert [state.disposition for state in snapshot.live.actions.values()] == ["uncertain"]
    history, = (tmp_path / "codex-home" / "sessions").glob("rollout-*.jsonl")
    if mutate == "native":
        rows = [json.loads(line) for line in history.read_text().splitlines()]
        for row in rows:
            item = row["payload"].get("item", {})
            if item.get("type") == "DynamicToolCall":
                item["content_items"][0]["text"] = "unrelated action"
        history.write_text("".join(json.dumps(row) + "\n" for row in rows))
    else:
        pending, = snapshot.pending_starts.values()
        path = tmp_path / ".state/runs/run-1" / Path(pending.data["result_path"]).with_name("stdout.txt")
        frames = [json.loads(row) for row in path.read_text().splitlines()]
        retained = []
        for frame in frames:
            if frame["type"] == "orc.delivery":
                if mutate is None:
                    continue
                if mutate == "capture-key":
                    frame["key"] = []
                elif mutate == "capture-disposition":
                    frame["disposition"] = {}
                else:
                    frame["payload"]["answers"][0]["value"] = "crossed"
            retained.append(frame)
        capture = "".join(json.dumps(row) + "\n" for row in retained)
        if mutate == "capture-depth":
            capture = '{"type":"orc.delivery","payload":' + "[" * 10000 + "0" + "]" * 10000 + "}\n" + capture
        path.write_text(capture)
    original_calls = requests(tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    result, errors = _resume_completed(tmp_path)
    assert requests(tmp_path) == original_calls
    sites = site_classes(live_codex_program(tmp_path, native=True))
    root = tmp_path / ".state/runs/run-1"
    resumed = read_memo(root / "memo.jsonl", sites)
    assert resumed.raw.startswith(snapshot.raw)
    if mutate:
        assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
        assert resumed.pending_starts == snapshot.pending_starts
    else:
        assert errors == [] and result == (0, "done")
        assert [state.disposition for state in resumed.live.actions.values()] == ["acknowledged"]
        assert not resumed.pending_starts


def test_cleanup_before_offer_never_writes_the_reply(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch,
        plan={"requests": ["cleanup-before"], "pause": True})
    assert result[0] != 0 and errors[0].code == "live_codex_unresolved"
    request, = snapshot.live.requests.values()
    assert request.cancelled and not snapshot.live.actions
    assert not any(item["method"] == "reply" for item in requests(tmp_path))


@pytest.mark.parametrize("race_completion", [False, True])
def test_steer_is_independent_of_question_and_stops_at_completion(tmp_path, monkeypatch, race_completion):
    install_live_codex(tmp_path, monkeypatch)
    plan = {"pause": race_completion, "steers": 0 if race_completion else 1}
    (tmp_path / ".orc-live-codex.json").write_text(json.dumps(plan))
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kw: run(*args, **kw, chat=True))
    grant = live_routing.Routes.grant_selection

    def offer(routes, target):
        grant(routes, target)
        assert routes.writer.offer_steer(target, Steer("only-steer", "extra input")).disposition == "proposed"
        if race_completion:
            channel = routes._active(target)
            (tmp_path / "release").touch()
            assert channel.native_closed.wait(5)

    monkeypatch.setattr(live_routing.Routes, "grant_selection", offer)
    adapter = live_profiles.IntegratedManagedAdapter(codex_capabilities={"steer"})
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, live_codex_program(tmp_path), adapter)
    assert errors == [] and result == (0, "done")
    expected = "expired" if race_completion else "acknowledged"
    assert snapshot.live.actions["only-steer"].disposition == expected
    assert bool([row for row in requests(tmp_path) if row["method"] == "turn/steer"]) != race_completion


def test_managed_codex_has_no_owner_socket_or_api_environment(tmp_path, monkeypatch):
    address = f"orc-standin-{uuid4()}"
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setenv("CODEX_API_KEY", "synthetic")
    monkeypatch.setenv("OPENAI_BASE_URL", "synthetic")
    with socket.socket(socket.AF_UNIX) as owner, socket.socket(socket.AF_UNIX) as probe:
        owner.bind("\0" + address)
        owner.listen()
        probe.connect("\0" + address)
        connection, _ = owner.accept()
        connection.close()
        result, errors, _, _ = launch(tmp_path, monkeypatch, plan={"probe_socket": address})
    assert errors == [] and result == (0, "done")


def test_partial_managed_write_keeps_the_offered_action_pending(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import live_codex

    write = live_codex.write_frame

    def fail_after_bytes(pipe, frame):
        if frame.get("action") == "reply":
            pipe.write(b'{"action":')
            raise OSError("simulated partial write")
        return write(pipe, frame)

    monkeypatch.setattr(live_codex, "write_frame", fail_after_bytes)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, plan={"requests": ["ask"]}, answer=True)
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert [action.disposition for action in snapshot.live.actions.values()] == ["uncertain"]
    assert snapshot.pending_starts
    assert not any(row["method"] == "reply" for row in requests(tmp_path))


def test_stale_native_turn_cannot_receive_input_in_a_continuation(tmp_path, monkeypatch):
    open_question = live_routing.Routes.open_question
    targets = []

    def stale_input(routes, channel, question):
        if targets:
            assert routes.writer.offer_steer(targets[0], Steer("stale-attempt", "stale input")).disposition == "stale"
        targets.append(question.target)
        return open_question(routes, channel, question)

    monkeypatch.setattr(live_routing.Routes, "open_question", stale_input)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, two=True,
        plan={"requests": ["ask"]}, answer=True)
    assert errors == [] and result == (0, "done")
    assert len(targets) == 2 and targets[0].native_turn != targets[1].native_turn
    assert "stale-attempt" not in snapshot.live.actions
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))


def test_checked_direct_worker_replay_never_dispatches_again(tmp_path, monkeypatch):
    from tests.test_live_recovery import _resume_completed

    with monkeypatch.context() as patch:
        result, errors, _, _ = launch(tmp_path, patch, plan={"requests": ["ask"]}, answer=True)
    assert errors == [] and result == (0, "done")
    before = requests(tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    assert requests(tmp_path) == before


def test_proven_local_steer_refusal_recovers_without_redispatch(tmp_path, monkeypatch):
    from time import monotonic, sleep
    from orchestrator.workflow.evaluated.live_codex import ManagedCodexIO
    from tests.test_live_recovery import _resume_completed

    grant_selection = live_routing.Routes.grant_selection

    def steer_after_final(routes, target):
        grant_selection(routes, target)
        deadline = monotonic() + 5
        while not (tmp_path / "ready").is_file() and monotonic() < deadline:
            sleep(0.01)
        assert (tmp_path / "ready").is_file()
        assert routes.writer.offer_steer(target, Steer("late-steer", "too late")).disposition == "proposed"

    def lose_receipt(_io, event):
        assert event["disposition"] == "rejected"
        (tmp_path / "release").touch()

    with monkeypatch.context() as patch:
        patch.setattr(live_routing.Routes, "grant_selection", steer_after_final)
        patch.setattr(ManagedCodexIO, "_settle", lose_receipt)
        result, errors, _, snapshot = launch(tmp_path, patch, native=True, plan={"pause_terminal": True})
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert snapshot.live.actions["late-steer"].disposition == "uncertain"
    before = requests(tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    assert requests(tmp_path) == before
    assert not any(row["method"] == "turn/steer" for row in before)


@pytest.mark.parametrize("model", ["danger-full-access", "--sandbox=danger-full-access", "gpt-6-luna"])
def test_managed_model_and_feature_flags_cannot_change_launch_policy(tmp_path, monkeypatch, model):
    result, errors, _, _ = launch(tmp_path, monkeypatch, model=model,
        plan={"model": model, "check_hooks": model == "gpt-6-luna"})
    assert errors == [] and result == (0, "done")


def test_resume_uses_the_durably_pinned_worker_profile(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.parallel import ParallelPublicationError
    from tests.test_live_recovery import _resume_completed

    finish = runtime.finish_effect

    def cut(attempt, *args, **kwargs):
        value = finish(attempt, *args, **kwargs)
        if attempt.node["class"] == "agent_turn":
            raise ParallelPublicationError(RuntimeError("interruption after the first worker commit"))
        return value

    with monkeypatch.context() as patch:
        patch.setattr(runtime, "finish_effect", cut)
        result, errors, _, snapshot = launch(tmp_path, patch, native=True, two=True, plan={})
    assert result[0] != 0 and errors
    assert len(snapshot.live.outcomes) == 1
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    first, resumed = [row for row in requests(tmp_path) if row["method"].startswith("thread/")]
    assert first["method"] == "thread/start" and resumed["method"] == "thread/resume"
    assert first["thread"] == resumed["thread"]


MALFORMED_STEER_ENVELOPES = {
    "callback-result": {"method": "item/tool/requestUserInput", "params": {}, "result": {}},
    "callback-error": {"method": "item/tool/requestUserInput", "error": {}},
    "callback-nonstring-method": {"method": 3, "params": {}},
    "callback-missing-params": {"method": "item/tool/requestUserInput"},
    "callback-nonobject-params": {"method": "item/tool/requestUserInput", "params": []},
    "callback-bool-id": {"method": "item/tool/requestUserInput", "id": True, "params": {}},
    "notification-result": {"id": None, "method": "thread/status/changed", "params": {}, "result": {}},
    "response-both-fields": {"result": {}, "error": {}},
}


@pytest.mark.parametrize("changed", [None, "split", "extra-elements", "wire-elements", "crossed-terminal",
                                      "rpc-error", "rpc-malformed", *MALFORMED_STEER_ENVELOPES])
def test_managed_steer_recovery_requires_plain_exact_input_and_no_contradiction(tmp_path, monkeypatch, changed):
    from tests.test_live_recovery import _resume_completed

    response = {"rpc-error": "error", "rpc-malformed": "malformed"}.get(changed, "missing")
    malformed = MALFORMED_STEER_ENVELOPES.get(changed)
    with monkeypatch.context() as patch:
        result, errors, _, snapshot = launch(tmp_path, patch, native=True, answer=True, steer=True,
            steer_text="first\nsecond", plan={
                "requests": ["ask"], "steers": 1, "steer_response": response,
                "wire_steer_shape": "extra-elements" if changed == "wire-elements" else None,
                "crossed_terminal": changed == "crossed-terminal",
                **({"steer_frame": malformed} if malformed else {}),
            })
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert next(action for action in snapshot.live.actions.values()
                if action.proposed.data["action"] == "steer").disposition == "uncertain"
    before = requests(tmp_path)
    if changed in {"split", "extra-elements"}:
        history, = (tmp_path / "codex-home" / "sessions").glob("rollout-*.jsonl")
        written = next(row for row in before if row["method"] == "turn/steer")
        rows = [json.loads(line) for line in history.read_text().splitlines()]
        item, = [row["payload"]["item"] for row in rows if row["payload"].get("item", {}).get("client_id")
                 == written["clientUserMessageId"]]
        if changed == "split":
            item["content"] = [{"type": "text", "text": line, "text_elements": []} for line in ("first", "second")]
        else:
            item["content"][0]["text_elements"] = [{"byteRange": {"start": 0, "end": 1}, "placeholder": "!const"}]
        history.write_text("".join(json.dumps(row) + "\n" for row in rows))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: live_profiles.IntegratedManagedAdapter())
    result, errors = _resume_completed(tmp_path)
    assert requests(tmp_path) == before
    if changed:
        assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    else:
        assert result == (0, "done") and errors == []


def test_managed_codex_clears_mcp_and_environment_capabilities_on_fresh_and_resume(tmp_path, monkeypatch):
    config = {"mcp_servers": {"ambient": {"command": "untrusted-command", "env": {"SECRET": "private-fixture"}},
                              "other": {"enabled": False}}, "notify": None}
    result, errors, _, _ = launch(tmp_path, monkeypatch, native=True, two=True, plan={"ambient_config": config})
    assert errors == [] and result == (0, "done")
    assert [row["method"] for row in requests(tmp_path)].count("turn/start") == 2
    for captured in (tmp_path / ".state/runs/run-1").rglob("stdout.txt"):
        raw = captured.read_text()
        assert "private-fixture" not in raw and "untrusted-command" not in raw


@pytest.mark.parametrize("config", [{"notify": ["ambient-program"]}, {"mcp_servers": ["malformed"]}])
def test_managed_codex_refuses_untrusted_configuration_before_thread_start(tmp_path, monkeypatch, config):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, plan={"ambient_config": config})
    assert result[0] != 0 and errors[0].code == "live_codex_unresolved"
    assert not snapshot.live.bindings
    assert not (tmp_path / "requests.jsonl").exists()
    root = tmp_path / ".state/runs/run-1"
    stdout, = root.rglob("stdout.txt")
    assert "managed Codex" in stdout.read_text() and "ambient-program" not in stdout.read_text()


def test_managed_rpc_collisions_keep_typed_callback_and_response_namespaces(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, native=True, answer=True, steer=True,
        plan={"requests": ["ask"], "steers": 1, "collide_receipts": True})
    assert errors == [] and result == (0, "done")
    assert {action.disposition for action in snapshot.live.actions.values()} == {"acknowledged"}
    denied = [row["id"] for row in requests(tmp_path) if row["method"] == "reply" and "error" in row]
    assert denied == [4, "4"]


def test_valid_managed_callback_short_refusal_write_is_transport_loss():
    from io import BytesIO
    from types import SimpleNamespace
    from orchestrator.providers.bundled.live_codex import AppServerError, _ManagedTurn

    class ShortPipe(BytesIO):
        def write(self, data):
            return super().write(data[:-1])

    rpc = SimpleNamespace(process=SimpleNamespace(stdin=ShortPipe()))
    args = SimpleNamespace(key="initial", thread=None)
    turn = _ManagedTurn(rpc, args, "thread", "turn", {"questions": True})
    with pytest.raises(AppServerError) as failure:
        turn.server({"id": 4, "method": "item/tool/requestUserInput", "params": {}})
    assert type(failure.value) is AppServerError
