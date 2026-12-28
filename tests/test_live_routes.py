"""Live ingress through the actual coordinator with closed-PATH native stand-ins."""

import json
from dataclasses import replace

import pytest

from orchestrator.providers import types
from orchestrator.workflow.evaluated import effect_execution, live_interaction, runtime
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import MemoError, reduce_memo
from tests.agent_session_shims import install_agent_shims
from tests.test_live_scheduler import _Adapter, _program, _run


PASS = {"variant": "Pass"}
INVALID = {"variant": "Answer", "answers": [{"id": "pick", "value": "missing"}]}
VALID = {"variant": "Answer", "answers": [{"id": "pick", "value": "yes"}]}


class _RouteAdapter(_Adapter):
    """Ordinary worker runs in-process while lead turns use native receipts."""

    def __init__(self, root):
        super().__init__(3)
        self.root = root
        self.seen = []

    def capabilities(self, attempt):
        return {"question", "reply"}

    def perform(self, attempt, channel):
        if attempt.node["class"] == "agent_turn":
            outcome = self._service(attempt, channel)
            if attempt.node.get("service") == "responder":
                scopes = channel.call(lambda writer: writer.snapshot().live.turns[
                    (attempt.identity, attempt.ordinal)].data["anchor"])
                if scopes["generation"] == 2:
                    channel.call(self._takeover, scopes)
            return outcome
        target = channel.register(1, "worker")
        question = types.Question(target, "request", (types.QuestionItem("pick", "Choose", ("yes", "no")),),
                                  {"excerpt": "approved evidence"}, 230.0)
        self.seen.append(channel.open_question(question))
        delivery = channel.next_delivery(timeout=5)
        assert channel.begin_delivery(delivery)
        self.seen.append(delivery.payload)
        channel.finish_delivery(delivery, "acknowledged", {"native_reply": "sent"})
        attempt.attempt_files.write_atomic("result.json", b'"completed"')
        return effect_execution.ExternalOutcome(
            result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

    def _takeover(self, writer, anchor):
        target = live_interaction.TurnKey(**anchor["turn"])
        # Unknown choice and a revoked generation cannot settle the request.
        assert writer.respond(target, "request", 2, "bad", types.Answer((("pick", "other"),))).disposition == "invalid"
        assert writer.respond(target, "request", 1, "old", types.Pass()).disposition == "stale"
        answer = types.Answer((("pick", "yes"),))
        assert writer.respond(target, "request", 2, "human", answer).disposition == "won"
        assert writer.respond(target, "request", 2, "human", answer).disposition == "won"
        assert writer.respond(target, "request", 2, "human", types.Answer((("pick", "no"),))).disposition == "nonce_conflict"


def test_routing(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home",
        plan={"codex": [{"result": PASS}, {"result": INVALID}, {"result": VALID}, {"result": "later"}]})
    program = _program(tmp_path, """(let* ((outer (agent provider)) (mid (agent provider)) (inner (agent provider)))
        (with-lead outer (let* ((value (with-lead mid (with-lead inner (provider (job))))))
          (let* ((later (outer (job)))) value))))""")
    now = 100.0
    monkeypatch.setattr(live_interaction, "monotonic", lambda: now, raising=False)
    monkeypatch.setattr(live_interaction, "time", lambda: 10_000.0, raising=False)
    adapter = _RouteAdapter(tmp_path)
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, chat=True))
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, adapter)

    assert errors == []
    assert result == (0, "completed")
    request = next(iter(snapshot.live.requests.values()))
    assert request.opened.data["deadline"] - 10_000 == min(300, 230 - now)
    assert [row.data["reason"] for row in snapshot.entries if row.data["record"] == "live_handoff"] == ["pass", "invalid"]
    winners = [nonce for nonce, action in snapshot.live.actions.items() if action.disposition == "acknowledged"]
    assert winners == ["human"]
    last_service = snapshot.live.services[next(key for key in snapshot.live.services if key[2] == 2)]
    assert last_service in snapshot.live.outcomes
    assert snapshot.live.outcomes[last_service].data["value"] == VALID
    successor = next(commit for commit in snapshot.active_commits.values() if commit.data.get("value") == "later")
    assert successor.data["proof"]["predecessor"] == last_service[0]
    assert adapter.seen[1] == VALID


def test_missing_managed_profile_precedes_prior_provider_launch(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "prior"}]})
    program = _program(tmp_path, """(let* ((prior (provider (job))) (lead (agent provider)))
        (with-lead lead (provider (job))))""")
    _, errors, _, snapshot = _run(tmp_path, monkeypatch, program, None)
    assert [error.code for error in errors] == ["live_runtime_unavailable"]
    assert snapshot.pending_starts == {} and snapshot.active_commits == {}
    assert not (tmp_path / "bin" / ".codex.calls").exists()


def _install_restricted_pi(root, monkeypatch, *, mismatch=False, terminal='"checked"'):
    import sys
    from tests.agent_session_shims import closed_path
    from tests.test_provider_pi_sessions import STANDIN

    bin_dir = root / "bin"
    bin_dir.mkdir()
    executable = bin_dir / "pi"
    body = STANDIN.replace('native(message)\nemit', (
        'native(dict(message, content=[{"type": "text", "text": "different"}]))\nemit'
        if mismatch else 'native(message)\nemit'))
    body = body.replace('"text": "done"', '"text": ' + json.dumps(terminal))
    body = body.replace('if not step.get("no_result"):',
        'assert "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in os.environ\n'
        'assert {"--no-tools", "--no-mcp", "--no-themes", "--offline", "--no-context-files"} <= set(argv)\n'
        'if False:')
    executable.write_text(f"#!{sys.executable}\n" + body)
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(root / "pi-agent"))
    monkeypatch.setenv("PI_LOG", str(root / "pi-launches.jsonl"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)


def _pi_program(root, result_type="String"):
    from tests.workflow_lisp_closed_program_helpers import build

    return build(root, f"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule restricted) (export run)
      (defprompt task (:fills) -> {result_type} "Consider the supplied evidence.")
      (defworkflow run () -> {result_type}
        (let* ((lead (agent provider :model "test-model"))) (with-lead lead
          (let* ((first (lead (task)))) (lead (task)))))))""", providers={"provider": "pi"})


@pytest.mark.parametrize(("result_type", "expected"), [("String", "checked"), ("Bool", False)])
def test_restricted_result(tmp_path, monkeypatch, result_type, expected):
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted

    terminal = json.dumps(expected)
    _install_restricted_pi(tmp_path, monkeypatch, terminal=terminal)
    program = _pi_program(tmp_path, result_type)
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, PiRestricted())
    assert errors == []
    assert result == (0, expected)
    first, second = [row for row in snapshot.active_commits.values() if row.data["effect_class"] == "agent_turn"]
    assert second.data["proof"]["predecessor"] == first.data["identity"]
    assert {row.data["profile"] for row in snapshot.live.turns.values()} == {"pi-restricted-json.v1"}
    rows = [json.loads(row) for row in (tmp_path / "pi-launches.jsonl").read_text().splitlines()]
    assert len(rows) == 2 and rows[0]["sid"] == rows[1]["sid"]
    result_path = tmp_path / ".state" / "runs" / "run-1" / second.data["result_path"]
    assert result_path.read_bytes() == terminal.encode()
    assert sorted(path.name for path in tmp_path.iterdir() if path.is_file()) == ["pi-launches.jsonl", "restricted.orc"]


def test_restricted_result_refuses_crossed_native_reply(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted

    _install_restricted_pi(tmp_path, monkeypatch, mismatch=True)
    _, errors, _, snapshot = _run(tmp_path, monkeypatch, _pi_program(tmp_path), PiRestricted())
    assert "restricted terminal reply differs" in str(errors[0])
    assert len(snapshot.pending_starts) == 1
    assert not snapshot.live.outcomes
    assert len((tmp_path / "pi-launches.jsonl").read_text().splitlines()) == 1


class _ScopedAdapter(_RouteAdapter):
    def __init__(self, root):
        super().__init__(root)
        self.visible = []
        self.directed = []
        self.selection = None
        self.target = None

    def capabilities(self, attempt):
        return {"question", "reply", "steer", "scoped_steer"}

    def perform(self, attempt, channel):
        if attempt.node["class"] == "agent_turn":
            outcome = self._service(attempt, channel)
            self._check_grant(channel)
            return outcome
        self.target = target = channel.register(1, "worker-draft")
        question = types.Question(target, "request", (types.QuestionItem("pick", "Choose", ("yes",)),),
                                  {}, live_interaction.monotonic() + 30)
        assert channel.open_question(question).disposition == "open"
        while True:
            delivery = channel.next_delivery(timeout=5)
            if delivery.action == "reply":
                assert channel.begin_delivery(delivery)
                channel.finish_delivery(delivery, "acknowledged", {"native_reply": "sent"})
                break
            self.directed.append(delivery)
        attempt.attempt_files.write_atomic("result.json", b'"draft"')
        return effect_execution.ExternalOutcome(
            result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

    def _check_grant(self, channel):
        visible = channel.selections()
        self.visible.append(tuple(visible.values()))
        if self.selection is None:
            self.selection, = visible
            action = live_interaction.Steer("directed", "bounded instruction")
            assert channel.steer(self.selection, action).disposition == "proposed"
            assert channel.steer(self.selection, action).disposition == "proposed"
            assert channel.steer(self.selection, live_interaction.Steer("directed", "changed")).disposition == "nonce_conflict"
        else:
            assert channel.open_question(types.Question(self.target, "forged", (), {}, 1.0)).disposition == "denied"
            assert channel.steer(self.selection, live_interaction.Steer("outside", "wrong scope")).disposition == "denied"


def test_scoped_grants(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": PASS}, {"result": VALID}]})
    program = _program(tmp_path, """(let* ((outer (agent provider)) (inner (agent provider)))
        (with-lead outer
          (with-lead inner
            (with-lead inner
              (parallel ((draft (expose (provider (job))))) draft)))))""")
    adapter = _ScopedAdapter(tmp_path)
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    assert errors == []
    assert result == (0, "draft")
    assert adapter.visible == [(adapter.target.activation,), ()]
    assert [delivery.nonce for delivery in adapter.directed] == ["directed"]
    assert snapshot.live.actions["directed"].disposition == "expired"
    assert "outside" not in snapshot.live.actions
    scope_agents = [row.data["agent"] for row in snapshot.live.scopes.values()]
    assert scope_agents[1] == scope_agents[2] != scope_agents[0]
    assert len(snapshot.live.services) == 2


def test_restricted_launcher_scopes_child_and_descendant():
    import socket
    import subprocess
    import sys
    from uuid import uuid4

    from orchestrator.providers.live_confinement import socket_scoped_command, socket_scope_available
    from tests.agent_session_shims import closed_path

    if not socket_scope_available():
        pytest.skip("kernel does not support abstract Unix socket scopes")
    source = """import errno, socket, subprocess, sys
with socket.socket(socket.AF_UNIX) as client:
    assert client.connect_ex('\\0' + sys.argv[1]) == errno.EPERM
if sys.argv[-1] != 'child':
    subprocess.run([sys.executable, '-c', sys.argv[2], sys.argv[1], sys.argv[2], 'child'], check=True)
"""
    name = uuid4().hex
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind("\0" + name)
        listener.listen()
        subprocess.run(socket_scoped_command([sys.executable, "-c", source, name, source]),
                       env={"PATH": closed_path()}, check=True, timeout=5)
        with socket.socket(socket.AF_UNIX) as owner:
            owner.connect("\0" + name)


class _Clock:
    value = 100.0

    def __call__(self):
        return self.value


def test_busy_lead_and_question_expiry(tmp_path, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(live_interaction, "monotonic", clock)

    class BusyAdapter(_RouteAdapter):
        def __init__(self, root):
            super().__init__(root)
            self.capacity = 1

        def perform(self, attempt, channel):
            assert attempt.node["class"] == "provider"
            target = channel.register(1, "paused")
            question = types.Question(target, "request", (types.QuestionItem("pick", "Choose", ("yes",)),), {}, 120.0)
            assert channel.open_question(question).disposition == "open"

            def advance(writer, now):
                clock.value = now
                writer.poll_deadlines()

            channel.call(advance, 110.0)
            assert not channel.cancelled.is_set()
            channel.call(advance, 120.0)
            assert channel.cancelled.is_set()
            return effect_execution.ExternalOutcome()

    program = _program(tmp_path, "(let* ((lead (agent provider))) (with-lead lead (provider (job))))")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, BusyAdapter(tmp_path))
    assert result[0] != 0 and errors[0].code == "live_question_cancelled"
    assert [row.data["reason"] for row in snapshot.entries if row.data["record"] == "live_handoff"] == ["busy"]
    assert [row.data["reason"] for row in snapshot.entries if row.data["record"] == "live_request_cancelled"] == [
        "interaction_deadline"]
    assert snapshot.live.services == {}


def test_offered_steer_without_proof_keeps_exact_attempt_pending(tmp_path, monkeypatch):
    class LostAcknowledgement(_RouteAdapter):
        def capabilities(self, attempt):
            return {"steer"}

        def perform(self, attempt, channel):
            target = channel.register(1, "steered")
            payload = live_interaction.Steer("steer", "instruction")
            decision = channel.call(lambda writer: writer.offer_steer(target, payload))
            assert decision.disposition == "proposed"
            delivery = channel.next_delivery(timeout=5)
            assert channel.begin_delivery(delivery)
            assert not channel.begin_delivery(delivery)
            return effect_execution.ExternalOutcome()

    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, chat=True))
    program = _program(tmp_path, "(parallel ((branch (provider (job)))) branch)")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, LostAcknowledgement(tmp_path))
    assert result[0] == 1 and "delivery cannot be proved" in str(errors[0])
    action = snapshot.live.actions["steer"]
    assert action.disposition == "uncertain"
    assert list(snapshot.pending_starts) == [action.proposed.data["turn"]["activation"]]
    assert snapshot.live.closes == {}


def test_conversation_checks_latest_program_predecessor(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "initial"}, {"result": "operator"}]})

    class ConversationAdapter(_RouteAdapter):
        def perform(self, attempt, channel):
            if attempt.node["class"] == "agent_turn":
                return self._service(attempt, channel)
            channel.register(1, attempt.identity)
            channel.call(self._converse)
            attempt.attempt_files.write_atomic("result.json", b'"ordinary"')
            return effect_execution.ExternalOutcome(
                result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

        def _converse(self, writer):
            snapshot = writer.snapshot()
            scope, = writer.scopes
            turns = [entry.data for entry in snapshot.active_commits.values()
                     if entry.data["effect_class"] == "agent_turn"]
            if not turns:
                assert writer.converse(scope, "uninitialized", "early", "First").disposition == "stale"
                return
            predecessor = turns[-1]["identity"]
            assert writer.converse(scope, "superseded", "late", "Ignore").disposition == "stale"
            assert writer.converse(scope, predecessor, "operator", "Continue").disposition == "queued"
            assert writer.converse(scope, predecessor, "operator", "Continue").disposition == "queued"
            assert writer.converse(scope, predecessor, "operator", "Different").disposition == "nonce_conflict"
            assert writer.converse(scope, predecessor, "second", "Another").disposition == "busy"

    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *a, **kw: run(*a, **kw, chat=True))
    program = _program(tmp_path, """(let* ((lead (agent provider))) (with-lead lead
        (let* ((prior (provider (job))) (initial (lead (job)))) (provider (job)))))""")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, ConversationAdapter(tmp_path))
    assert errors == [] and result == (0, "ordinary")
    first, second = [row for row in snapshot.active_commits.values() if row.data["effect_class"] == "agent_turn"]
    reservation = snapshot.live.turns[(second.data["identity"], second.data["attempt"])]
    assert reservation.data["service_input"]["payload"]["expected_predecessor"] == first.data["identity"]
    assert second.data["proof"]["predecessor"] == first.data["identity"]
    assert second.data["value"] == "operator"

    _check_operator_replay(site_classes(program), snapshot, reservation, second)
    generation = reservation.data["service_input"]["payload"]["writer_generation"]
    assert len(generation) == 64 and set(generation) <= set("0123456789abcdef")


def _check_operator_replay(sites, snapshot, reservation, second):
    service = reservation.data["service_input"]
    payload = service["payload"]
    legacy = {key: value for key, value in payload.items() if key != "writer_generation"}
    prefix = snapshot.raw[:reservation.offset]

    def replay(fields, table, *, started=False):
        row = {**reservation.data, "service_input": {**service, "payload": fields}}
        if fields is None:
            del row["service_input"]
        suffix = snapshot.raw[reservation.end:] if started else b""
        return reduce_memo(prefix + json.dumps(row).encode() + b"\n" + suffix, table)

    assert replay(payload, sites, started=True).active_commits[second.data["identity"]].data == second.data
    with pytest.raises(MemoError, match="lacks checked service input"):
        replay(None, sites)
    for value in (None, 0, "a" * 63, "a" * 65, "A" * 64, "g" * 64):
        with pytest.raises(MemoError, match="writer generation"):
            replay({**legacy, "writer_generation": value}, sites)
    with pytest.raises(MemoError, match="writer generation"):
        replay(legacy, sites)
    with pytest.raises(MemoError, match="bind its checked service input"):
        replay({**payload, "writer_generation": "b" * 64}, sites, started=True)
    prior = live_interaction.LiveSiteClasses(sites, replace(sites.authority, operator_generation=False))
    assert replay(legacy, prior).live.turns
    with pytest.raises(MemoError):
        replay(payload, prior)


def test_dry_run_refuses_unavailable_managed_provider(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_invalidate import _cli

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={})
    _program(tmp_path, "(let* ((lead (agent provider))) (with-lead lead (provider (job))))")
    (tmp_path / "providers.json").write_text(json.dumps({"provider": "codex"}))
    result = _cli(tmp_path, "run", "managed.orc", "--source-root", str(tmp_path),
                  "--provider-externs-file", "providers.json", "--dry-run")
    assert result.returncode == 2 and "[live_profile_unsupported]" in result.stderr
    assert not (tmp_path / "bin" / ".codex.calls").exists()


def test_checked_lead_profile_cannot_be_dropped_after_scope_exit(tmp_path, monkeypatch):

    from orchestrator.workflow.evaluated.live_profiles import PiRestricted
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo_reducer import MemoError
    from tests.test_workflow_evaluated_memo_incremental import _fresh

    _install_restricted_pi(tmp_path, monkeypatch)
    from tests.workflow_lisp_closed_program_helpers import build
    program = build(tmp_path, """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule restricted) (export run)
      (defprompt task (:fills) -> String "Consider the supplied evidence.")
      (defworkflow run () -> String
        (let* ((lead (agent provider :model "test-model")) (first (with-lead lead (lead (task)))))
          (lead (task)))))""", providers={"provider": "pi"})
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, PiRestricted())
    assert errors == [] and result == (0, "checked")
    last, = [row for row in snapshot.live.turns.values()
             if " / body / " not in row.data["activation"]]
    assert last.data["profile"] == "pi-restricted-json.v1"
    start = snapshot.latest_starts[last.data["activation"]]
    rows = [row.data for row in snapshot.entries if row.offset < start.offset and row.offset != last.offset]
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    parts = {key: value for key, value in start.data["input_parts"].items() if key != "live_profile"}
    rows.append({**start.data, "input_parts": parts, "input_digest": canonical_sha256(parts)})
    forged = "".join(json.dumps(row) + "\n" for row in rows).encode()
    with pytest.raises(MemoError, match="restricted"):
        _fresh(forged, site_classes(program))


def test_expired_steer_does_not_follow_managed_retry(tmp_path, monkeypatch):
    from dataclasses import replace
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError

    class RetryAdapter(_RouteAdapter):
        def capabilities(self, attempt):
            return {"steer"}

        def perform(self, attempt, channel):
            target = channel.register(1, f"try-{attempt.ordinal}")
            if attempt.ordinal == 1:
                self.target = target
                payload = live_interaction.Steer("steer-1", "First attempt only")
                assert channel.call(lambda writer: writer.offer_steer(target, payload)).disposition == "proposed"
                self.delivery = channel.next_delivery(timeout=5)
                raise ProviderPerformerError("provider_timeout", "first process ended")
            assert target.attempt != self.target.attempt
            assert not channel.begin_delivery(self.delivery)
            assert channel.call(lambda writer: writer.offer_steer(
                self.target, live_interaction.Steer("steer-2", "Stale target"))).disposition == "stale"
            assert channel.deliveries.empty()
            attempt.attempt_files.write_atomic("result.json", b'"retry"')
            return effect_execution.ExternalOutcome(
                result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda authority, *a, **kw:
        run(replace(authority, max_retries=1, retry_delay_ms=0), *a, **kw, chat=True))
    program = _program(tmp_path, "(parallel ((branch (provider (job)))) branch)")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, RetryAdapter(tmp_path))
    assert errors == [] and result == (0, "retry")
    assert set(snapshot.live.actions) == {"steer-1"}
    assert snapshot.live.actions["steer-1"].disposition == "expired"
    assert len(snapshot.live.outcomes) == 2


def test_acknowledged_owner_input_blocks_automatic_retry(tmp_path, monkeypatch):
    from dataclasses import replace
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError

    class AttendedAdapter(_RouteAdapter):
        def capabilities(self, attempt):
            return {"steer"}

        def perform(self, attempt, channel):
            assert attempt.ordinal == 1
            target = channel.register(1, "attended")
            payload = live_interaction.Steer("steer", "Owner instruction")
            assert channel.call(lambda writer: writer.offer_steer(target, payload)).disposition == "proposed"
            delivery = channel.next_delivery(timeout=5)
            assert channel.begin_delivery(delivery)
            channel.finish_delivery(delivery, "acknowledged", {"native_receipt": delivery.native_key})
            raise ProviderPerformerError("provider_timeout", "attended process ended")

    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda authority, *a, **kw:
        run(replace(authority, max_retries=1, retry_delay_ms=0), *a, **kw, chat=True))
    program = _program(tmp_path, "(parallel ((branch (provider (job)))) branch)")
    _, errors, _, snapshot = _run(tmp_path, monkeypatch, program, AttendedAdapter(tmp_path))
    assert [error.code for error in errors] == ["provider_timeout"]
    assert len(snapshot.live.turns) == 1
    assert snapshot.live.actions["steer"].disposition == "acknowledged"


def test_restricted_profile_preflight_refuses_required_agent_file_output(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_profiles import PiRestricted
    from tests.workflow_lisp_closed_program_helpers import build

    _install_restricted_pi(tmp_path, monkeypatch)
    program = build(tmp_path, """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule restricted) (export run)
      (defpath Report :kind relpath :under "artifacts" :must-exist false)
      (defprompt task (:fills (report :path :out Report)) -> String "Report {report}")
      (defworkflow run ((report Report)) -> String
        (let* ((lead (agent provider :model "test-model")))
          (with-lead lead (lead (task :report report))))))""", providers={"provider": "pi"})
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import read_memo
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    monkeypatch.setattr(runtime, "managed_adapter", lambda authority: PiRestricted())
    inputs = {"report": "artifacts/report.txt"}
    with _publish(tmp_path, program, inputs=inputs) as authority:
        errors = []
        runtime.execute_pure_run(authority, inputs, workspace=tmp_path, run_id="run-1", on_error=errors.append)
        snapshot = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
    assert [error.code for error in errors] == ["live_result_channel_unavailable"]
    assert snapshot.pending_starts == {} and snapshot.active_commits == {}
    assert not (tmp_path / "pi-launches.jsonl").exists()


@pytest.mark.parametrize("action", ["steer", "reply"])
def test_native_completion_during_durable_proposal(tmp_path, monkeypatch, action):
    from threading import Event, Thread
    from orchestrator.workflow.evaluated.live_interaction import LiveWriter

    published = Event()
    decisions = []

    class ClosingAdapter(_RouteAdapter):
        def capabilities(self, attempt):
            return {"question", "reply", "steer"}

        def perform(self, attempt, channel):
            self.active = channel
            target = channel.register(1, "closing")
            if action == "reply":
                question = types.Question(target, "request", (types.QuestionItem("pick", "Choose", ("yes",)),),
                                          {}, live_interaction.monotonic() + 30)
                assert channel.open_question(question).disposition == "open"
            self.owner = Thread(target=self.submit, args=(channel, target))
            self.owner.start()
            assert published.wait(5)
            attempt.attempt_files.write_atomic("result.json", b'"done"')
            return effect_execution.ExternalOutcome(
                result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

        def submit(self, channel, target):
            def command(writer):
                if action == "steer":
                    return writer.offer_steer(target, live_interaction.Steer("racing", "instruction"))
                return writer.respond(target, "request", 0, "racing", types.Answer((("pick", "yes"),)))

            try:
                decisions.append(channel.call(command))
            except Exception as exc:
                decisions.append(exc)

    adapter = ClosingAdapter(tmp_path)
    append = LiveWriter.append

    def publish(writer, row):
        result = append(writer, row)
        mark = "live_proposed" if action == "steer" else "live_decision"
        if row.get("nonce") == "racing" and row["record"] == mark and not published.is_set():
            published.set()
            assert adapter.active.native_closed.wait(5)
        return result

    monkeypatch.setattr(LiveWriter, "append", publish)
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kwargs: run(*args, **kwargs, chat=True))
    program = _program(tmp_path, "(parallel ((branch (provider (job)))) branch)")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    adapter.owner.join(5)
    assert len(decisions) == 1 and isinstance(decisions[0], live_interaction.Decision)
    assert snapshot.live.actions["racing"].disposition == "expired"
    assert not any(row.data.get("disposition") == "offered" for row in snapshot.entries)
    if action == "steer":
        assert result == (0, "done") and errors == []
    else:
        assert result[0] == 1 and [error.code for error in errors] == ["live_question_cancelled"]


def test_scope_exit_expires_queued_conversation_for_reused_lead(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_interaction import LiveWriter
    from orchestrator.workflow.evaluated.parallel import ParallelCoordinator

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "initial"}, {"result": "operator"}]})
    entered = []
    decisions = []
    enter_scope = LiveWriter.enter_scope
    schedule = ParallelCoordinator._schedule_service

    def enter(writer, scope, reference, enclosing):
        enter_scope(writer, scope, reference, enclosing)
        entered.append(scope)
        if len(entered) == 1:
            return
        initial, = [row.data["identity"] for row in writer.snapshot().active_commits.values()
                    if row.data["effect_class"] == "agent_turn"]
        if len(entered) == 3:
            decisions.append(writer.converse(entered[1], initial, "prior", "First scope"))
        nonce, prompt = ("prior", "First scope") if len(entered) == 2 else ("next", "New scope")
        decisions.append(writer.converse(scope, initial, nonce, prompt))

    def schedule_when_available(coordinator, scope, *args):
        if scope == entered[1]:
            return False
        return schedule(coordinator, scope, *args)

    monkeypatch.setattr(LiveWriter, "enter_scope", enter)
    monkeypatch.setattr(ParallelCoordinator, "_schedule_service", schedule_when_available)
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kwargs: run(*args, **kwargs, chat=True))
    program = _program(tmp_path, """(let* ((lead (agent provider))
        (initial (with-lead lead (lead (job))))
        (closed (with-lead lead "old scope")))
        (with-lead lead "new scope"))""")
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, _RouteAdapter(tmp_path))

    assert errors == [] and result == (0, "new scope")
    assert [decision.disposition for decision in decisions] == ["queued", "expired", "queued"]
    operator, = [row.data for row in snapshot.live.turns.values() if row.data["anchor"] is not None]
    assert operator["anchor"]["scope"] == entered[2]
    assert operator["service_input"]["payload"]["nonce"] == "next"
