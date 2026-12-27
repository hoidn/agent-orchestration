"""Restricted Pi proposals through the evaluated writer and a closed PATH."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from time import monotonic, sleep
from uuid import uuid4

import pytest

from orchestrator.providers.types import Answer
from orchestrator.workflow.evaluated import live_routing, runtime
from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
from tests.agent_session_shims import closed_path
from tests.test_live_codex import install_live_codex, read_usage, requests
from tests.test_live_recovery import _resume_completed
from tests.test_live_scheduler import _run
from tests.workflow_lisp_closed_program_helpers import build


FIXTURE = Path(__file__).parent / "fixtures/providers/fake_live_pi.py"
VALID = {"variant": "Answer", "answers": [{"id": "pick", "value": "yes"}]}


def install_live_pi(root, monkeypatch):
    shim = root / "bin"
    shim.mkdir(exist_ok=True)
    executable = shim / "pi"
    executable.write_bytes(f"#!{sys.executable}\n".encode() + FIXTURE.read_bytes())
    executable.chmod(0o700)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(root / "pi-agent"))
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(root / "pi-sessions"))
    monkeypatch.setenv("ORC_LIVE_PI_LOG", str(root / "pi-launches.jsonl"))
    monkeypatch.setenv("PATH", closed_path(shim))
    return executable


def live_program(root, *, exposed=True, continued=False, sibling=False, native=False):
    worker = '(provider-result worker :prompt (job) :model "gpt-6-luna" :effort "low" :timeout-sec 14)'
    if native:
        worker = '(let* ((target (agent worker :model "gpt-6-luna" :effort "low"))) (expose (target (job))))'
    elif exposed:
        worker = f"(expose {worker})"
    branches = f'((work {worker}))'
    if sibling:
        draft = '(provider-result worker :prompt (job) :model "gpt-6-luna" :effort "low" :timeout-sec 14)'
        branches = f'((draft :workspace "draft" (expose {draft})) (work :workspace "work" {worker}))'
    body = f'(with-lead lead (parallel {branches} work))'
    if continued:
        body = f'(let* ((before (lead (job))) (result {body}) (after (lead (job)))) result)'
    return build(root, f'''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule scoped-pi) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      (defworkflow run () -> String
        (let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
          {body})))''', providers={"worker": "codex", "responder": "pi"})


def launch(root, monkeypatch, *, codex_plan=None, options=None, **plan):
    install_live_codex(root, monkeypatch)
    install_live_pi(root, monkeypatch)
    (root / ".orc-live-pi.json").write_text(json.dumps(plan))
    (root / ".orc-live-codex.json").write_text(json.dumps(
        {"requests": ["ask"]} if codex_plan is None else codex_plan))
    return _run(root, monkeypatch, live_program(root, **(options or {})), IntegratedManagedAdapter())


def captures(root):
    return [json.loads(line) for line in (root / "pi-launches.jsonl").read_text().splitlines()]


def test_verified_pi_proposal_reaches_the_open_worker(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch)
    assert errors == [] and result == (0, "done")
    services = list(snapshot.live.services.values())
    assert len(services) == 1
    service = snapshot.live.turns[services[0]].data
    assert service["profile"] == "pi-scoped-lead-json.v1"
    target, = [key for key in snapshot.live.bindings.values() if key.activation != service["activation"]]
    attempt, = captures(tmp_path)
    selection, = attempt["steering_targets"]
    frozen = service["service_input"]["payload"]
    assert frozen["steering_targets"] == {selection: target.activation}
    assert frozen["evidence"] == {}
    sent, = [row for row in requests(tmp_path) if row["method"] == "turn/steer"]
    assert sent["expectedTurnId"] == target.native_turn
    steer = next(state for state in snapshot.live.actions.values() if state.proposed.data["action"] == "steer")
    assert steer.disposition == "acknowledged"
    assert sent["input"][0]["text"] == "use option yes"
    outcome = snapshot.live.outcomes[services[0]].data
    assert outcome["value"] == VALID
    assert snapshot.live.bindings[services[0]].native_turn == outcome["proof"]["position"]["turn_id"]
    usage = read_usage(tmp_path, outcome)
    assert usage["complete"] is True
    assert usage["rows"][0]["tokens"] == {"input": 6, "output": 2, "cache_read": 4, "cache_write": 0}
    memo = tmp_path / ".state/runs/run-1/memo.jsonl"
    before = memo.read_bytes()
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    assert memo.read_bytes() == before and len(captures(tmp_path)) == 1


def test_replay_rejects_a_frozen_selection_without_its_native_grant(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo_reducer import MemoError
    from tests.test_workflow_evaluated_memo_incremental import _fresh

    program = live_program(tmp_path)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch)
    assert errors == [] and result == (0, "done")
    rows = [json.loads(json.dumps(entry.data)) for entry in snapshot.entries]
    service, = [row for row in rows if row["record"] == "live_turn_reserved" and row.get("anchor")]
    frozen = service["service_input"]["payload"]["steering_targets"]
    activation, = frozen.values()
    frozen.clear()
    frozen["false-key"] = activation
    forged = "".join(json.dumps(row) + "\n" for row in rows).encode()
    with pytest.raises(MemoError, match="frozen steering target lacks a checked exposure"):
        _fresh(forged, site_classes(program))


@pytest.mark.parametrize("case", ["crossed-native", "missing-execution", "aborted",
                                      "foreign-declaration", "extension-unloaded", "interrupted",
                                      "duplicate-ready", "truncated-ready", "foreign-ready"])
def test_unproven_pi_cycle_never_dispatches(tmp_path, monkeypatch, case):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, case=case)
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    assert snapshot.pending_starts
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))
    assert not snapshot.live.actions


@pytest.mark.parametrize(("exposed", "selection"), [(False, "no-grant"), (True, "prior-grant")])
def test_pi_proposal_cannot_use_an_unlisted_key(tmp_path, monkeypatch, exposed, selection):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, options={"exposed": exposed}, selection=selection)
    assert errors == [] and result == (0, "done")
    assert bool(captures(tmp_path)[0]["steering_targets"]) is exposed
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))
    assert {state.proposed.data["action"] for state in snapshot.live.actions.values()} == {"reply"}


def test_scoped_profile_refuses_absent_extension_before_launch(tmp_path, monkeypatch):
    from orchestrator.providers.pi import adapter

    monkeypatch.setattr(adapter, "_STEER_EXTENSION", tmp_path / "absent.mjs", raising=False)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch)
    assert result[0] != 0 and errors[0].code == "live_profile_unsupported"
    assert not snapshot.pending_starts and not (tmp_path / "pi-launches.jsonl").exists()
    assert not (tmp_path / "requests.jsonl").exists()


def test_restricted_scope_pins_turns_and_keeps_startup_receipt_private(tmp_path, monkeypatch, capsys):
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, stream_output=True))
    owner_socket = "orc-pi-test-" + uuid4().hex
    with socket.socket(socket.AF_UNIX) as owner:
        owner.bind("\0" + owner_socket)
        owner.listen()
        result, errors, _, snapshot = launch(tmp_path, monkeypatch,
            options={"continued": True}, probe_socket=owner_socket)
    assert errors == [] and result == (0, "done")
    first, responder, last = captures(tmp_path)
    assert [bool(call["steering_targets"]) for call in (first, responder, last)] == [False, True, False]
    assert first["path"] == responder["path"] == last["path"]
    assert "--session" not in first["argv"]
    assert all("--session" in turn["argv"] for turn in (responder, last))
    assert {scope.data["profile"] for scope in snapshot.live.scopes.values()} == {"pi-scoped-lead-json.v1"}
    assert [row.data["profile"] for row in snapshot.live.turns.values()].count("pi-scoped-lead-json.v1") == 3
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    assert len(captures(tmp_path)) == 3
    assert "orc.pi_scoped_lead" not in capsys.readouterr().err
    service, = snapshot.live.services.values()
    result_path = snapshot.live.outcomes[service].data["result_path"]
    evidence = tmp_path / ".state/runs/run-1" / Path(result_path).with_name("stderr.txt")
    assert json.loads(evidence.read_bytes()) == {"type": "orc.pi_scoped_lead", "version": 1}


def test_resume_reconciles_the_codex_offer_without_resending_pi_proposal(tmp_path, monkeypatch):
    result, errors, _, snapshot = launch(tmp_path, monkeypatch, options={"native": True},
        codex_plan={"requests": ["ask"], "steers": 1, "steer_response": "missing"})
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert next(action for action in snapshot.live.actions.values()
                if action.proposed.data["action"] == "steer").disposition == "uncertain"
    before = requests(tmp_path)
    assert len([row for row in before if row["method"] == "turn/steer"]) == 1
    assert _resume_completed(tmp_path) == ((0, "done"), [])
    assert requests(tmp_path) == before and len(captures(tmp_path)) == 1


def test_takeover_revokes_a_frozen_pi_grant(tmp_path, monkeypatch):
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, chat=True))
    propose = live_routing.Routes.steer_from

    def take_over(routes, sender, selection, steer):
        request, = routes.requests
        target, _ = request
        assert routes._active(target) is not None
        answer = Answer((("pick", "no"),))
        assert routes.respond(*request, 0, "owner", answer).disposition == "won"
        return propose(routes, sender, selection, steer)

    monkeypatch.setattr(live_routing.Routes, "steer_from", take_over)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch)
    assert errors == [] and result == (0, "done")
    assert captures(tmp_path)[0]["steering_targets"]
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))
    reply, = snapshot.live.actions.values()
    assert reply.disposition == "acknowledged" and reply.proposed.data["scope"] is None


def wait_until(path):
    deadline = monotonic() + 8
    while not path.is_file():
        assert monotonic() < deadline, f"stand-in did not create {path.name}"
        sleep(0.01)


def test_a_worker_closing_after_the_frozen_view_receives_no_steer(tmp_path, monkeypatch):
    for name in ("draft", "work"):
        (tmp_path / name).mkdir()
    (tmp_path / "draft/.orc-live-codex.json").write_text('{"pause": true, "result": "draft"}')
    (tmp_path / "work/.orc-live-codex.json").write_text('{"requests": ["ask"]}')
    start = live_routing.Routes._start_response
    complete = live_routing.Routes.complete

    def offer_when_both_bound(routes, key, request):
        if routes._scope_selections(request.responder):
            start(routes, key, request)

    def release_pi(routes, channel, error):
        disposition = complete(routes, channel, error)
        if channel.key is not None and "branch:draft" in channel.key.activation:
            (tmp_path / "pi-release").touch()
        return disposition

    def release_worker():
        wait_until(tmp_path / "pi-ready")
        (tmp_path / "draft/release").touch()

    monkeypatch.setattr(live_routing.Routes, "_start_response", offer_when_both_bound)
    monkeypatch.setattr(live_routing.Routes, "complete", release_pi)
    with ThreadPoolExecutor(max_workers=1) as control:
        worker = control.submit(release_worker)
        result, errors, _, snapshot = launch(tmp_path, monkeypatch,
            options={"exposed": False, "sibling": True}, wait_for="pi-release")
        worker.result()
    assert errors == [] and result == (0, "done")
    target, = captures(tmp_path)[0]["steering_targets"].values()
    assert "branch:draft" in target
    assert not any(row["method"] == "turn/steer" for row in requests(tmp_path / "draft"))
    assert {state.proposed.data["action"] for state in snapshot.live.actions.values()} == {"reply"}


@pytest.mark.parametrize("witness", ["exact", "duplicated", "absent", "truncated"])
def test_recovery_checks_the_retained_pi_startup_witness(tmp_path, monkeypatch, witness):
    install_live_pi(tmp_path, monkeypatch)
    plan = tmp_path / ".orc-live-pi.json"
    plan.write_text(json.dumps({"case": "interrupted", "program_tool": True}))
    program = build(tmp_path, '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule recover-pi) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      (defworkflow run () -> String
        (let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
          (with-lead lead (lead (job))))))''', providers={"responder": "pi"})
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, IntegratedManagedAdapter())
    assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    before = captures(tmp_path)
    pending, = snapshot.pending_starts.values()
    stderr = tmp_path / ".state/runs/run-1" / Path(pending.data["result_path"]).with_name("stderr.txt")
    evidence = stderr.read_bytes()
    assert json.loads(evidence) == {"type": "orc.pi_scoped_lead", "version": 1}
    if witness != "exact":
        stderr.write_bytes({"duplicated": evidence * 2, "absent": b"", "truncated": evidence[:-1]}[witness])
    result, errors = _resume_completed(tmp_path)
    if witness == "exact":
        assert result == (0, "lead result") and errors == []
    else:
        assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
    assert captures(tmp_path) == before


def test_packaged_extension_reports_a_proposal_under_the_exact_allowlist(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node unavailable")
    from importlib.resources import files

    extension = files("orchestrator.providers.pi") / "pi_steer_extension.mjs"
    script = """
      import assert from "node:assert/strict";
      const {default: install} = await import(process.argv[1]);
      let tool, active;
      const handlers = {};
      const registered = [];
      install({
        registerTool: (value) => { tool = value; registered.push(value); },
        on: (event, fn) => { handlers[event] = fn; },
        getActiveTools: () => active,
        getAllTools: () => registered,
        setActiveTools: (tools) => active = tools,
      });
      assert.equal(tool.name, "orc_steer");
      active = [tool.name, "read"];
      handlers.session_start();
      assert.deepEqual(active, []);
      assert.deepEqual(handlers.cache_warming_decision({action: "warm"}), {action: "stop"});
      active = [tool.name];
      handlers.session_start();
      const args = {selection: "frozen", text: "🍌"};
      const result = await tool.execute("call-id", args);
      assert.deepEqual(Object.keys(result).sort(), ["content", "details"]);
      assert.deepEqual(result.details, {status: "proposed"});
      for (const invalid of [{...args, text: "é".repeat(4097)}, {...args, text: "\\u0000"},
                             {...args, file: "unexpected"}]) {
        await assert.rejects(tool.execute("call-id", invalid));
      }
      await assert.rejects(tool.execute("call-id", args, AbortSignal.abort()));
    """
    run = subprocess.run([node, "--input-type=module", "-e", script, str(extension)],
                         cwd=tmp_path, env={"PATH": closed_path(tmp_path)}, timeout=10, capture_output=True)
    assert run.returncode == 0, run.stderr.decode()
    assert run.stdout == b""
    assert [json.loads(line) for line in run.stderr.splitlines()] == [{"type": "orc.pi_scoped_lead", "version": 1}]
    assert list(tmp_path.iterdir()) == []


def delay_steer_until_anchor_ack(monkeypatch, anchor):
    from threading import Event
    from orchestrator.workflow.evaluated.live_interaction import ManagedChannel

    finish_delivery = live_routing.Routes.finish_delivery
    begin_delivery = ManagedChannel.begin_delivery
    acknowledged = Event()

    def after_reply(routes, channel, delivery, result, evidence):
        decision = finish_delivery(routes, channel, delivery, result, evidence)
        if delivery.target == anchor["request"][0] and delivery.action == "reply":
            assert decision.disposition == "acknowledged"
            acknowledged.set()
        return decision

    def after_anchor_ack(channel, delivery):
        if delivery.action == "steer":
            assert acknowledged.wait(timeout=6)
        return begin_delivery(channel, delivery)

    monkeypatch.setattr(live_routing.Routes, "finish_delivery", after_reply)
    monkeypatch.setattr(ManagedChannel, "begin_delivery", after_anchor_ack)


@pytest.mark.parametrize(("settlement", "disposition"),
                         [("owner", "expired"), ("lead", "acknowledged"), ("deadline", "expired")])
def test_queued_pi_steer_rechecks_the_responder_generation_at_offer(tmp_path, monkeypatch, settlement, disposition):
    for branch in ("draft", "work"):
        (tmp_path / branch).mkdir()
        (tmp_path / branch / ".orc-live-codex.json").write_text('{"requests":["ask"]}')
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, chat=True))
    open_question = live_routing.Routes.open_question
    start_response = live_routing.Routes._start_response
    propose = live_routing.Routes.steer_from
    route_offer = live_routing.Routes.begin_delivery
    anchor, sibling = {}, {}
    delay_steer_until_anchor_ack(monkeypatch, anchor)

    def opened(routes, worker, question):
        decision = open_question(routes, worker, question)
        if decision.disposition == "open":
            key = question.target, question.id
            if "branch:draft" in worker.key.activation:
                sibling["request"] = key
                routes._handoff(key, routes.writer.snapshot().live.requests[key], "unavailable")
            else:
                anchor["request"] = key
        return decision

    def start_when_sibling_is_waiting(routes, key, request):
        if sibling:
            start_response(routes, key, request)

    def after_enqueue(routes, channel, selection, steer):
        decision = propose(routes, channel, selection, steer)
        assert decision.disposition == "proposed"
        if settlement == "owner":
            answer = Answer((("pick", "no"),))
            assert routes.respond(*anchor["request"], 0, "owner", answer).disposition == "won"
        return decision

    def release_sibling(routes, channel, delivery):
        if delivery.action != "steer":
            return route_offer(routes, channel, delivery)
        with monkeypatch.context() as clock:
            if settlement == "deadline":
                expires_at = routes.slices[anchor["request"]]
                assert expires_at < channel.deadline
                clock.setattr(routes, "_now", lambda: expires_at)
            offered = route_offer(routes, channel, delivery)
        assert routes.respond(*sibling["request"], 1, "sibling-answer",
                              Answer((("pick", "yes"),))).disposition == "won"
        return offered

    monkeypatch.setattr(live_routing.Routes, "open_question", opened)
    monkeypatch.setattr(live_routing.Routes, "_start_response", start_when_sibling_is_waiting)
    monkeypatch.setattr(live_routing.Routes, "steer_from", after_enqueue)
    monkeypatch.setattr(live_routing.Routes, "begin_delivery", release_sibling)
    result, errors, _, snapshot = launch(tmp_path, monkeypatch,
        options={"exposed": False, "sibling": True}, target_branch="branch:draft")
    assert result == (0, "done") and errors == []
    steer, = [action for action in snapshot.live.actions.values() if action.proposed.data["action"] == "steer"]
    assert steer.disposition == disposition
    native_offers = [row for row in requests(tmp_path / "draft") if row["method"] == "turn/steer"]
    expected = [sibling["request"][0].native_turn] if settlement == "lead" else []
    assert [row["expectedTurnId"] for row in native_offers] == expected


def continued_pi_program(root):
    return build(root, '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule pi-continuation) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      (defworkflow run () -> String
        (let* ((lead (agent responder :model "gpt-6-luna" :effort "low"))
               (first (with-lead lead (lead (job)))))
          (lead (job)))))''', providers={"responder": "pi"})


@pytest.mark.parametrize("scoped", [False, True])
@pytest.mark.parametrize("exit_code", [0, 1])
def test_restricted_pi_never_retries_stdout_in_conflict_with_the_prior_head(tmp_path, monkeypatch, scoped, exit_code):
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted

    install_live_pi(tmp_path, monkeypatch)
    plan = tmp_path / ".orc-live-pi.json"
    plan.write_text(json.dumps({"wire_only_exit": exit_code, "program_tool": scoped}))
    adapter = IntegratedManagedAdapter() if scoped else PiRestricted()
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, continued_pi_program(tmp_path), adapter)
    assert result[0] != 0
    first_attempts = captures(tmp_path)
    assert len(first_attempts) == 2
    plan.write_text("{}")
    resumed, resume_errors = _resume_completed(tmp_path)
    assert resumed[0] != 0 and resume_errors[0].code == "agent_turn_unresolved"
    assert errors[0].code == "agent_turn_unresolved" and len(snapshot.pending_starts) == 1
    assert captures(tmp_path) == first_attempts


@pytest.mark.parametrize("scoped", [False, True])
def test_restricted_pi_recovers_from_a_proven_failure_before_its_turn(tmp_path, monkeypatch, scoped):
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted

    install_live_pi(tmp_path, monkeypatch)
    plan = tmp_path / ".orc-live-pi.json"
    plan.write_text('{"stop_after_header": true}')
    adapter = IntegratedManagedAdapter() if scoped else PiRestricted()
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, continued_pi_program(tmp_path), adapter)
    assert result[0] != 0 and errors[0].code == "provider_exit_nonzero"
    assert not snapshot.pending_starts
    calls = captures(tmp_path)
    assert len(calls) == 2
    plan.write_text("{}")
    assert _resume_completed(tmp_path) == ((0, "lead result"), [])
    assert len(captures(tmp_path)) == 3
