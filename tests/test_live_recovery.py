"""Checked ownership and interrupted publication for managed turns."""

from contextlib import closing
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic, sleep

import pytest

from orchestrator.workflow.evaluated import effect_execution, live_interaction, runtime
from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.evaluated.live_profiles import PiRestricted
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import MemoError, append_record, read_memo, reduce_memo
from orchestrator.workflow.evaluated.views import load_evaluated_view
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.agent_session_shims import closed_path, install_agent_shims
from tests.test_live_routes import VALID, _RouteAdapter, _install_restricted_pi, _pi_program
from tests.test_live_scheduler import _Adapter, _program, _run
from tests.test_workflow_evaluated_command_lifecycle import _publish
from tests.test_workflow_lisp_live import source
from tests.workflow_lisp_closed_program_helpers import build


def _execute(authority, root, *, inputs=None, resume=False):
    errors = []
    run = runtime.execute_pure_resume if resume else runtime.execute_pure_run
    result = run(authority, inputs or {}, run_id="run-1", workspace=root, on_error=errors.append)
    return result, errors


def _rows_bytes(rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


@pytest.mark.parametrize("pick", [True, False])
def test_computed_scope_matches_the_reached_agent(tmp_path, monkeypatch, pick):
    program = build(tmp_path, source(
        "(let* ((a (agent provider)) (b (agent provider)) (lead (if pick a b))) (with-lead lead \"done\"))"
    ).replace("(defworkflow run ()", "(defworkflow run ((pick Bool))"), providers={"provider": "codex"})
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _Adapter(3))
    inputs = {"pick": pick}
    sites = site_classes(program)
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert _execute(authority, tmp_path, inputs=inputs) == ((0, "done"), [])
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        scope, = snapshot.live.scopes.values()
        agents = list(snapshot.active_commits)
        expected, other = agents if pick else agents[::-1]
        assert scope.data["agent"] == expected

        # Checked cache entries must never relax the standalone fold.
        with pytest.raises(MemoError, match="lexical allocation"):
            reduce_memo(snapshot.raw, sites)
        assert read_memo(authority.memo_path, sites, run_files=authority.run_files).live.scopes == snapshot.live.scopes
        header = authority.run_files.read("run.json")
        swapped = json.loads(header)
        swapped.update(bound_inputs={"pick": not pick}, input_digest=canonical_sha256({"pick": not pick}))
        authority.run_files.write_atomic("run.json", json.dumps(swapped).encode())
        with pytest.raises(MemoError, match="lexical Agent"):
            read_memo(authority.memo_path, sites, run_files=authority.run_files)
        authority.run_files.write_atomic("run.json", header)

        prefix = snapshot.raw[:scope.offset]
        authority.run_files.write_atomic("memo.jsonl", prefix)
        with pytest.raises(MemoError):
            append_record(authority.memo_path, {**scope.data, "agent": other},
                          run_files=authority.run_files, checked_authority=authority)
        assert authority.run_files.read("memo.jsonl") == prefix

        rows = [dict(entry.data) for entry in snapshot.entries]
        for row in rows:
            if row.get("effect_class") == "agent" and row["identity"] == expected:
                row["value"] = snapshot.active_commits[other].data["value"]
        authority.run_files.write_atomic("memo.jsonl", _rows_bytes(rows))
        result, errors = _execute(authority, tmp_path, inputs=inputs)
        assert result == (1, None) and errors[0].code == "memo_inconsistent"


def test_site_table_reader_rejects_an_escaped_scope_before_its_deciding_commit(tmp_path, monkeypatch):
    (tmp_path / "probe.py").write_text("pass\n")
    program = _program(tmp_path, """
      (let* ((lead (agent provider))
             (pick (command-result check :argv ("python" "probe.py") :returns Bool)))
        (if pick (with-lead lead "chosen") "skipped"))
    """)
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _Adapter(3))
    sites = site_classes(program)
    scope, = sites.authority.scope_origins

    def stop(row):
        if row["record"] == "started" and sites.get(row["identity"]) == "command":
            raise KeyboardInterrupt

    with _publish(tmp_path, program) as authority:
        with pytest.raises(KeyboardInterrupt):
            _execute(replace(authority, observer=stop), tmp_path)
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(snapshot.pending_starts) == 1
        agent, = snapshot.active_commits
        forged = {"record": "live_scope_entered", "scope": scope, "agent": agent}
        escaped = _rows_bytes([forged]).replace(b"live_scope_entered", br"live_scope_\u0065ntered")
        raw = snapshot.raw + escaped
        assert reduce_memo(raw, sites).live.scopes[scope].data == forged
        authority.run_files.write_atomic("memo.jsonl", raw)
        with pytest.raises(MemoError, match="lead evidence is unreachable"):
            read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert authority.run_files.read("memo.jsonl") == raw


def _resume_completed(root):
    run_root = root / ".state" / "runs" / "run-1"
    with closing(WorkspaceFiles(run_root)) as files:
        return _execute(load_run_authority(run_root, run_files=files), root, resume=True)


def test_failed_lead_body_resumes_inside_scope_with_committed_sibling(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.test_live_codex import install_live_codex
    from tests.test_live_pi import captures, install_live_pi

    install_live_codex(tmp_path, monkeypatch)
    install_live_pi(tmp_path, monkeypatch)
    (tmp_path / "draft").mkdir()
    (tmp_path / "checks").mkdir()
    (tmp_path / "draft" / ".orc-live-pi.json").write_text('{"stop_after_header": true}')
    (tmp_path / "checks" / ".orc-live-codex.json").write_text('{"result": "sibling"}')
    program = build(tmp_path, '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule incomplete-lead) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      (defworkflow run () -> String
        (parallel
          ((draft :workspace "draft"
             (let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
                 (with-lead lead
                     (let* ((first (parallel
                                    ((initial (lead (job))) (marker "nested")) initial))
                            (second (lead (job)))) second))))
           (checks :workspace "checks"
             (provider-result worker :prompt (job) :model "gpt-6-luna" :effort "low")))
          (string/concat draft checks))))''', providers={"worker": "codex", "responder": "pi"})

    result, errors, _, before = _run(tmp_path, monkeypatch, program, IntegratedManagedAdapter())
    assert result[0] != 0 and errors[0].code == "provider_exit_nonzero"
    scope, = before.live.scopes
    assert scope not in before.live.scope_closes
    lead_agent = before.live.scopes[scope].data["agent"]
    first, = [commit for commit in before.active_commits.values()
              if commit.data["effect_class"] == "agent_turn" and commit.data["proof"]["agent"] == lead_agent]
    failed, = [row for row in before.entries if row.data["record"] == "failed"
               and row.data["identity"] != first.data["identity"]]
    assert failed.data["attempt"] == 1 and not before.pending_starts
    assert any(commit.data["effect_class"] == "provider" for commit in before.active_commits.values())
    assert len(captures(tmp_path)) == 2

    (tmp_path / "draft" / ".orc-live-pi.json").write_text("{}")
    resumed, resume_errors = _resume_completed(tmp_path)
    assert (resumed, resume_errors) == ((0, "lead resultsibling"), [])
    after = read_memo(tmp_path / ".state/runs/run-1/memo.jsonl", site_classes(program))
    assert before.raw == after.raw[:len(before.raw)]
    assert after.active_commits[first.data["identity"]].data == first.data
    assert len([row for row in after.entries if row.data["record"] == "live_scope_closed"
                and row.data["scope"] == scope]) == 1
    second, = [commit for commit in after.active_commits.values()
               if commit.data["effect_class"] == "agent_turn" and commit.data["proof"]["agent"] == lead_agent
               and commit.data["identity"] != first.data["identity"]]
    assert second.data["proof"]["predecessor"] == first.data["identity"]
    assert second.data["attempt"] == 2
    assert [(row.data["record"], row.data["attempt"]) for row in after.entries
            if row.data.get("identity") == second.data["identity"]
            and row.data["record"] in {"failed", "committed"}] == [("failed", 1), ("committed", 2)]
    assert len(captures(tmp_path)) == 3

    settled = after.raw
    launches = captures(tmp_path)
    assert _resume_completed(tmp_path) == ((0, "lead resultsibling"), [])
    assert read_memo(tmp_path / ".state/runs/run-1/memo.jsonl", site_classes(program)).raw == settled
    assert captures(tmp_path) == launches


def test_leave_failure_uses_standard_exception_precedence(monkeypatch):
    from threading import get_ident
    from types import SimpleNamespace
    from orchestrator.workflow.evaluated import parallel

    body_error = RuntimeError("body failed first")
    fatal = RuntimeError("fatal leave failed later")

    class Machine:
        lead_route = ()

        @staticmethod
        def _lead_binding(*_):
            return "scope", object()

    class Local:
        @staticmethod
        def _body(*_):
            raise body_error

    coordinator = object.__new__(parallel.ParallelCoordinator)
    coordinator.thread = get_ident()
    coordinator.fatal = None
    coordinator.replay_edit = None
    coordinator.live = SimpleNamespace(closing=set(), services={})
    coordinator.services = {}

    def request(kind, *_):
        if kind == "leave_scope":
            raise fatal

    coordinator.request = request
    with monkeypatch.context() as patch:
        patch.setattr(parallel, "replace", lambda *_args, **_kwargs: Local())
        with pytest.raises(RuntimeError) as raised:
            coordinator.lead_scope(Machine(), {"body": object()}, {}, None, None, None)
    assert raised.value is fatal


def _live_scope_writer(monkeypatch, *, closed=False):
    from threading import get_ident
    from types import SimpleNamespace
    scope = "workflow:closed::run / lead-scope:lead"
    scope_row = SimpleNamespace(data={"record": "live_scope_entered", "scope": scope, "agent": "agent"})
    turn_identity = "workflow:closed::run / lead-scope:lead / body / first"
    turn = SimpleNamespace(data={"anchor": None})
    commit = SimpleNamespace(data={"effect_class": "agent_turn", "proof": {"agent": "agent"},
                                  "identity": turn_identity, "attempt": 1}, offset=1)
    snapshot = SimpleNamespace(live=SimpleNamespace(
        scopes={scope: scope_row}, scope_closes={scope: object()} if closed else {}, actions={},
        turns={(turn_identity, 1): turn}),
        active_commits={turn_identity: commit}, settlements={(turn_identity, 1)})
    coordinator = SimpleNamespace(
        thread=get_ident(), _snapshot=lambda: snapshot,
        checked_sites=SimpleNamespace(get=lambda _: {"class": "lead_scope"}),
        authority=SimpleNamespace(header={"run_id": "run-1"}), context={"chat": True})
    writer = live_interaction.LiveWriter(coordinator)
    monkeypatch.setattr("orchestrator.workflow.evaluated.agent_sessions.resolve_agent_reference",
        lambda *_args, **_kwargs: SimpleNamespace(identity="agent"))
    monkeypatch.setattr(writer, "_check_profile", lambda *_args, **_kwargs: None)
    return coordinator, writer, scope, turn_identity


@pytest.mark.parametrize("failure", ["drain", "shutdown"])
def test_coordinator_close_expires_queued_conversation_after_initial_fatal(monkeypatch, failure):
    from collections import deque
    from threading import Event
    from types import SimpleNamespace
    from orchestrator.workflow.evaluated import parallel

    coordinator, writer, scope, turn = _live_scope_writer(monkeypatch)
    reference = SimpleNamespace(json_value=lambda: {"identity": "agent"})
    writer.enter_scope(scope, reference, ())
    assert writer.converse(scope, turn, "queued", "Continue").disposition == "queued"
    fatal = RuntimeError("original publication failure")

    active = object.__new__(parallel.ParallelCoordinator)
    active.managed, active.live = True, writer
    active.thread, active.fatal = coordinator.thread, fatal
    active.stopping, active.controls, active.deferred = Event(), {}, deque()
    def shutdown(**_):
        if failure == "shutdown":
            raise fatal

    active.service_pool = SimpleNamespace(shutdown=shutdown)
    active.services = {object(): scope}
    active._snapshot = coordinator._snapshot
    active._stop = parallel.ParallelCoordinator._stop.__get__(active)
    def drain(_):
        if failure == "drain":
            raise fatal

    active._drain = drain
    writer.coordinator = active
    appended = []
    writer.append = lambda row: appended.append(row)

    with pytest.raises(RuntimeError) as raised:
        active.close()
    assert raised.value is fatal
    assert scope not in writer.scopes and not writer.closing
    assert not writer.routes.operators
    assert writer.routes.operator_nonces["queued"][1] == "expired"
    assert appended == []


def test_replayed_closed_scope_rejects_new_operator_conversation(monkeypatch):
    from types import SimpleNamespace

    _, writer, scope, turn = _live_scope_writer(monkeypatch, closed=True)
    writer.enter_scope(scope, SimpleNamespace(json_value=lambda: {"identity": "agent"}), ())
    assert scope in writer.scopes and scope in writer.closing
    assert writer.converse(scope, turn, "fresh-nonce", "Continue").disposition == "stale"
    assert not writer.routes.operators


def test_completed_restricted_turns_replay_from_the_pinned_profile(tmp_path, monkeypatch):
    _install_restricted_pi(tmp_path, monkeypatch)
    program = _pi_program(tmp_path)
    assert _run(tmp_path, monkeypatch, program, PiRestricted())[:2] == ((0, "checked"), [])
    assert _resume_completed(tmp_path) == ((0, "checked"), [])
    assert len((tmp_path / "pi-launches.jsonl").read_text().splitlines()) == 2


def test_completed_service_history_replays_without_redispatch(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": VALID}, {"result": "later"}]})
    program = _program(tmp_path, """
      (let* ((lead (agent provider)))
        (with-lead lead
          (let* ((worker (provider (job)))) (lead (job)))))
    """)
    monkeypatch.setattr(live_interaction, "monotonic", lambda: 100.0)
    adapter = _RouteAdapter(tmp_path)
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    assert (result, errors) == ((0, "later"), [])
    assert len(snapshot.live.services) == 1
    calls = (tmp_path / "bin" / ".codex.calls").read_bytes()
    assert _resume_completed(tmp_path) == ((0, "later"), [])
    assert (tmp_path / "bin" / ".codex.calls").read_bytes() == calls
    view = load_evaluated_view(tmp_path / ".state" / "runs" / "run-1")
    service, _ = next(iter(snapshot.live.services.values()))
    assert view["steps"][service]["status"] == "completed"


_CUT_DRIVER = r'''import os
from pathlib import Path
from dataclasses import replace
from orchestrator.workflow.evaluated import runtime
from tests.test_live_recovery import _DeliveryAdapter, _delivery_program, _provider_program, _scoped_delivery_program
from tests.test_workflow_evaluated_command_lifecycle import _publish

root = Path.cwd()
cut = os.environ["ORC_TEST_LIVE_CUT"]

def stop(row):
    if row.get("nonce") != "action":
        return
    if cut.endswith("before-offer") and row["record"] == "live_proposed":
        os._exit(75)
    if cut.endswith("acknowledged") and row.get("disposition") == "acknowledged":
        os._exit(75)

runtime.managed_adapter = lambda authority: _DeliveryAdapter(root, cut)
program = (_provider_program(root) if cut.startswith("provider-") else
           _scoped_delivery_program(root) if cut.startswith("scope-") else _delivery_program(root))
with _publish(root, program) as authority:
    runtime.execute_pure_run(replace(authority, observer=stop), {},
        run_id="run-1", workspace=root, chat=True)
'''


def _delivery_program(root):
    return _program(root, """(parallel
      ((draft :workspace "draft" (let* ((a (agent provider))) (let* ((first (a (job)))) (a (job)))))
       (checks :workspace "checks" (provider (job)))) (string/concat draft checks))""")


def _scoped_delivery_program(root):
    return _program(root, """(let* ((lead (agent provider)))
      (with-lead lead
        (parallel
          ((draft :workspace "draft" (let* ((a (agent provider))) (let* ((first (a (job)))) (a (job)))))
           (checks :workspace "checks" (provider (job))))
          (string/concat draft checks))))""")


def _provider_program(root):
    return _program(root, "(parallel ((worker (provider (job)))) worker)")


class _DeliveryAdapter(_Adapter):
    def __init__(self, root, cut="sent"):
        super().__init__(3)
        self.root, self.cut = root, cut

    def capabilities(self, attempt):
        return {"steer", "question", "reply"}

    def perform(self, attempt, channel):
        if attempt.node["class"] == "provider":
            channel.register(1, "sibling")
            if self.cut.startswith("provider-"):
                self._send(attempt, channel)
            attempt.attempt_files.write_atomic("result.json", b'"saved"')
            return effect_execution.ExternalOutcome(
                result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())
        outcome = self._service(attempt, channel)
        if attempt.resolved.predecessor is None:
            return outcome
        self._wait_for_sibling(channel)
        self._send(attempt, channel)
        return outcome

    def _send(self, attempt, channel):
        target = channel.key
        self._propose(channel, target)
        delivery = channel.next_delivery(timeout=5)
        assert channel.begin_delivery(delivery)
        with (self.root / "sent").open("ab") as sent:
            sent.write(b"sent\n")
        attempt.attempt_files.write_atomic("delivery.json", json.dumps({
            "target": asdict(target), "nonce": delivery.nonce, "native_key": delivery.native_key,
            "request_id": delivery.request_id, "generation": delivery.generation,
        }).encode())
        if self.cut.endswith("sent"):
            os._exit(75)
        assert channel.finish_delivery(delivery, "acknowledged", {"turn": target.native_turn}).disposition == "acknowledged"

    def _propose(self, channel, target):
        from orchestrator.providers.types import Answer, Question, QuestionItem

        if self.cut.startswith("reply-"):
            question = Question(target, "request", (QuestionItem("pick", "Choose", ("yes",)),), {}, monotonic() + 30)
            channel.open_question(question)
            answer = Answer((("pick", "yes"),))
            decide = channel.call(lambda writer: writer.respond(target, "request", 0, "action", answer))
            assert decide.disposition == "won"
        else:
            steer = live_interaction.Steer("action", "guidance")
            assert channel.call(lambda writer: writer.offer_steer(target, steer)).disposition == "proposed"

    @staticmethod
    def _wait_for_sibling(channel):
        end = monotonic() + 5
        while monotonic() < end:
            if channel.call(lambda writer: any(
                    row.data.get("value") == "saved" for row in writer.snapshot().active_commits.values())):
                return
            sleep(.01)
        raise AssertionError("sibling did not publish")

    def reconcile_delivery(self, delivery, *, attempt):
        from orchestrator.workflow.evaluated.live_protocol import DeliveryProof

        if not attempt.attempt_files.exists("delivery.json"):
            return None
        proof = json.loads(attempt.attempt_files.read("delivery.json"))
        proof["target"] = live_interaction.TurnKey(**proof["target"])
        return DeliveryProof(**proof, disposition="acknowledged", receipt={"turn": proof["target"].native_turn})


def _stop_run(root, script, cut):
    child = subprocess.run([sys.executable, "-c", script], cwd=root, check=False, capture_output=True,
        env={**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
             "ORC_TEST_LIVE_CUT": cut}, timeout=15)
    assert child.returncode == 75, child.stderr.decode()


@pytest.mark.parametrize("kind,cut", [
    ("steer", "before-offer"), ("steer", "sent"), ("steer", "acknowledged"),
    ("steer", "missing"), ("steer", "crossed"), ("steer", "invalid-result"),
    ("reply", "before-offer"), ("reply", "sent"), ("reply", "crossed"),
])
def test_delivery_cut(tmp_path, monkeypatch, kind, cut):
    for directory in ("draft", "checks"):
        (tmp_path / directory).mkdir()
    continuation = {"invalid": True} if cut == "invalid-result" else "continued"
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "first"}, {"result": continuation}]})
    stage = "sent" if cut in {"missing", "crossed", "invalid-result"} else cut
    _stop_run(tmp_path, _CUT_DRIVER, f"{kind}-{stage}")
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _DeliveryAdapter(tmp_path))
    root = tmp_path / ".state" / "runs" / "run-1"
    program = _delivery_program(tmp_path)
    before = read_memo(root / "memo.jsonl", site_classes(program))
    pending, = before.pending_starts.values()
    proof = root / Path(pending.data["result_path"]).parent / "delivery.json"
    if cut == "missing":
        proof.unlink()
    if cut == "crossed":
        crossed = json.loads(proof.read_text())
        if kind == "reply":
            crossed["generation"] = 1
        else:
            crossed["nonce"] = "different"
        proof.write_text(json.dumps(crossed))
    calls = (tmp_path / "bin" / ".codex.calls").read_bytes()
    sent = tmp_path / "sent"
    assert sent.exists() == (cut != "before-offer")

    result, errors = _resume_completed(tmp_path)
    after = read_memo(root / "memo.jsonl", site_classes(program))
    assert before.raw == after.raw[:len(before.raw)]
    assert not sent.exists() or sent.read_bytes() == b"sent\n"
    assert (tmp_path / "bin" / ".codex.calls").read_bytes() == calls
    assert any(row.data["value"] == "saved" for row in after.active_commits.values())
    if cut in {"missing", "crossed"}:
        assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
        assert after.terminal is None and pending.data["identity"] in after.pending_starts
        assert after.live.actions["action"].disposition == "uncertain"
        assert load_evaluated_view(root)["status"] != "completed"
        assert _resume_completed(tmp_path)[0][0] != 0
        assert (root / "memo.jsonl").read_bytes() == after.raw
    elif kind == "reply" and cut == "before-offer":
        assert result[0] != 0 and errors[0].code == "live_recovery_pending"
        assert after.live.actions["action"].disposition == "expired"
        request, = after.live.requests.values()
        assert request.cancelled and after.terminal is None
    elif cut == "invalid-result":
        assert result[0] != 0 and errors[0].code == "agent_turn_result_invalid"
        assert after.pending_starts == {} and after.terminal is None
        assert load_evaluated_view(root)["status"] != "completed"
        assert _resume_completed(tmp_path)[1][0].code == "agent_turn_result_invalid"
        assert (root / "memo.jsonl").read_bytes() == after.raw
    else:
        assert (result, errors) == ((0, "continuedsaved"), [])
        assert after.active_commits[pending.data["identity"]].data["attempt"] == 1
        assert after.live.actions["action"].disposition == ("expired" if cut == "before-offer" else "acknowledged")
        assert _resume_completed(tmp_path) == ((0, "continuedsaved"), [])
        assert (root / "memo.jsonl").read_bytes() == after.raw


def test_ambiguous_action_keeps_incomplete_scope_blocked(tmp_path, monkeypatch):
    for directory in ("draft", "checks"):
        (tmp_path / directory).mkdir()
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "first"}, {"result": "continued"}]})
    _stop_run(tmp_path, _CUT_DRIVER, "scope-steer-sent")
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _DeliveryAdapter(tmp_path))
    root = tmp_path / ".state" / "runs" / "run-1"
    program = _scoped_delivery_program(tmp_path)
    before = read_memo(root / "memo.jsonl", site_classes(program))
    scope, = before.live.scopes
    assert scope not in before.live.scope_closes
    pending, = before.pending_starts.values()
    proof = root / Path(pending.data["result_path"]).parent / "delivery.json"
    proof.unlink()
    calls = (tmp_path / "bin" / ".codex.calls").read_bytes()

    result, errors = _resume_completed(tmp_path)
    after = read_memo(root / "memo.jsonl", site_classes(program))
    assert result[0] != 0 and errors[0].code == "live_delivery_uncertain"
    assert before.raw == after.raw[:len(before.raw)]
    assert after.live.actions["action"].disposition == "uncertain"
    assert scope not in after.live.scope_closes and after.terminal is None
    assert (tmp_path / "bin" / ".codex.calls").read_bytes() == calls
    assert _resume_completed(tmp_path)[1][0].code == "live_delivery_uncertain"
    assert (root / "memo.jsonl").read_bytes() == after.raw


def test_ordinary_provider_can_prove_an_action_separately_from_its_completion(tmp_path, monkeypatch):
    _stop_run(tmp_path, _CUT_DRIVER, "provider-sent")
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _DeliveryAdapter(tmp_path))
    root = tmp_path / ".state" / "runs" / "run-1"
    sites = site_classes(_provider_program(tmp_path))
    before = read_memo(root / "memo.jsonl", sites)
    assert before.live.actions["action"].disposition == "offered"

    result, errors = _resume_completed(tmp_path)
    assert result[0] != 0 and errors[0].code == "live_recovery_pending"
    after = read_memo(root / "memo.jsonl", sites)
    assert after.live.actions["action"].disposition == "acknowledged"
    assert after.pending_starts == before.pending_starts
    assert after.terminal is None and (tmp_path / "sent").read_bytes() == b"sent\n"


_CUT_SERVICE = r'''import os
from dataclasses import replace
from pathlib import Path
from orchestrator.workflow.evaluated import runtime
from tests.test_live_recovery import _ConversationAdapter, _service_program
from tests.test_workflow_evaluated_command_lifecycle import _publish

root = Path.cwd()
cut = os.environ["ORC_TEST_LIVE_CUT"]
runtime.managed_adapter = lambda authority: _ConversationAdapter(root)

def stop(row):
    identity = row.get("identity", row.get("activation", row.get("turn", {}).get("activation", "")))
    if row["record"] == cut and " / operator[" in identity:
        os._exit(75)

with _publish(root, _service_program(root)) as authority:
    runtime.execute_pure_run(replace(authority, observer=stop), {},
        run_id="run-1", workspace=root, chat=True)
'''


def _service_program(root):
    return _program(root, """(let* ((lead (agent provider)))
        (with-lead lead (let* ((initial (lead (job)))) (provider (job)))))""")


class _ConversationAdapter(_Adapter):
    def __init__(self, root):
        super().__init__(3)
        self.root = root

    def perform(self, attempt, channel):
        if attempt.node["class"] == "agent_turn":
            return self._service(attempt, channel)
        channel.register(1, "ordinary")
        channel.call(self._queue)
        attempt.attempt_files.write_atomic("result.json", b'"ordinary"')
        return effect_execution.ExternalOutcome(
            result_path=(attempt.authority.run_root / attempt.result_path).relative_to(self.root).as_posix())

    @staticmethod
    def _queue(writer):
        scope, = writer.scopes
        previous, = [row.data["identity"] for row in writer.snapshot().active_commits.values()
                     if row.data["effect_class"] == "agent_turn"]
        assert writer.converse(scope, previous, "operator", "Continue").disposition == "queued"
        writer.routes.poll()


@pytest.mark.parametrize("cut", ["live_turn_reserved", "started", "live_turn_bound", "live_turn_closed", "committed"])
def test_service_turn_cut(tmp_path, monkeypatch, cut):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "initial"}, {"result": "operator"}]})
    _stop_run(tmp_path, _CUT_SERVICE, cut)
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: _ConversationAdapter(tmp_path))
    root = tmp_path / ".state" / "runs" / "run-1"
    sites = site_classes(_service_program(tmp_path))
    before = read_memo(root / "memo.jsonl", sites)
    service, = [key for key, row in before.live.turns.items() if row.data["anchor"] is not None]
    calls = (tmp_path / "bin" / ".codex.calls").read_bytes()

    # The ordinary worker fixture has no pending native receipt. Its own
    # ambiguous cut may block completion, but the service can still reconcile.
    result, errors = _resume_completed(tmp_path)
    after = read_memo(root / "memo.jsonl", sites)
    assert before.raw == after.raw[:len(before.raw)]
    assert (tmp_path / "bin" / ".codex.calls").read_bytes() == calls
    assert service in after.live.outcomes
    if cut in {"live_turn_reserved", "started"}:
        assert after.live.outcomes[service].data["code"] == "provider_preparation_failed"
    else:
        assert after.active_commits[service[0]].data["value"] == "operator"
        assert service in after.settlements
    assert result == (0, "ordinary") or errors[0].code == "live_recovery_pending"
    assert len([row for row in after.entries if row.data.get("identity") == service[0]
                and row.data["record"] in {"failed", "committed"}]) == 1


_CUT_PI = r'''import os
from pathlib import Path
from orchestrator.workflow.evaluated import agent_turns, runtime
from orchestrator.workflow.evaluated.live_profiles import PiRestricted
from tests.test_live_routes import _pi_program
from tests.test_workflow_evaluated_command_lifecycle import _publish

root = Path.cwd()
runtime.managed_adapter = lambda authority: PiRestricted()
write_receipt = agent_turns.write_receipt

def stop(files, receipt):
    write_receipt(files, receipt)
    if receipt.completion == "completed":
        os._exit(75)

agent_turns.write_receipt = stop
with _publish(root, _pi_program(root)) as authority:
    runtime.execute_pure_run(authority, {}, run_id="run-1", workspace=root)
'''


def test_resume_between_ordinary_reservation_and_start(tmp_path, monkeypatch):
    _install_restricted_pi(tmp_path, monkeypatch)
    cut = _CUT_PI[:_CUT_PI.index("write_receipt =")] + """
agent_turns.allocate_attempt = lambda *args, **kwargs: os._exit(75)
""" + _CUT_PI[_CUT_PI.index("with _publish"):]
    _stop_run(tmp_path, cut, "reservation")
    memo = tmp_path / ".state/runs/run-1/memo.jsonl"
    before = memo.read_bytes()
    reservation = json.loads(before.splitlines()[-1])
    assert reservation["record"] == "live_turn_reserved" and reservation["anchor"] is None
    assert not (tmp_path / "pi-launches.jsonl").exists()
    # Bound the resume itself so a self-wait fails the test instead of hanging the suite.
    resume = subprocess.run([sys.executable, "-c", """
from pathlib import Path
from tests.test_live_recovery import _resume_completed, runtime, PiRestricted
runtime.managed_adapter = lambda _: PiRestricted()
assert _resume_completed(Path.cwd()) == ((0, "checked"), [])
"""], cwd=tmp_path, capture_output=True, timeout=8,
        env={**os.environ, "PATH": closed_path(tmp_path / "bin"), "PYTHONPATH": str(Path.cwd())})
    assert resume.returncode == 0, resume.stderr.decode()
    assert memo.read_bytes().startswith(before)
    after = read_memo(memo, site_classes(_pi_program(tmp_path)))
    assert len(after.live.turns) == len(after.live.bindings) == 2
    assert len((tmp_path / "pi-launches.jsonl").read_text().splitlines()) == 2
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: PiRestricted())
    assert _resume_completed(tmp_path) == ((0, "checked"), [])
    assert memo.read_bytes() == after.raw
    assert len((tmp_path / "pi-launches.jsonl").read_text().splitlines()) == 2


@pytest.mark.parametrize("crossed", [False, True])
def test_restricted_pending_requires_agreeing_terminal_and_native_reply(tmp_path, monkeypatch, crossed):
    _install_restricted_pi(tmp_path, monkeypatch)
    _stop_run(tmp_path, _CUT_PI, "receipt")
    monkeypatch.setattr(runtime, "managed_adapter", lambda _: PiRestricted())
    root = tmp_path / ".state" / "runs" / "run-1"
    sites = site_classes(_pi_program(tmp_path))
    before = read_memo(root / "memo.jsonl", sites)
    pending, = before.pending_starts.values()
    identity = pending.data["identity"]
    assert (identity, 1) not in before.live.bindings
    if crossed:
        captured = root / Path(pending.data["result_path"]).parent / "stdout.txt"
        captured.write_bytes(captured.read_bytes().replace(b"checked", b"crossed"))
    result, errors = _resume_completed(tmp_path)
    after = read_memo(root / "memo.jsonl", sites)
    if crossed:
        assert result[0] != 0 and errors[0].code == "agent_turn_unresolved"
        assert before.raw == after.raw and after.terminal is None
    else:
        assert (result, errors) == ((0, "checked"), [])
        assert after.active_commits[identity].data["attempt"] == 1
        assert len(after.live.bindings) == 2
    assert len((tmp_path / "pi-launches.jsonl").read_text().splitlines()) == (1 if crossed else 2)


@pytest.mark.parametrize("delivery_state", ["acknowledged", "offered"])
def test_superseded_invalid_responder_blocks_the_join(tmp_path, monkeypatch, delivery_state):
    from orchestrator.providers.types import Answer

    boundary = Event()
    finish = live_interaction.ManagedChannel.finish_delivery

    def finish_delivery(channel, delivery, disposition, evidence):
        if delivery_state == "offered":
            # The worker has offered the reply. Let the bad continuation stop
            # the writer before the worker can report an acknowledgement.
            boundary.set()
            assert channel.stopping.wait(5)
        decision = finish(channel, delivery, disposition, evidence)
        assert decision.disposition == "acknowledged"
        boundary.set()
        return decision

    monkeypatch.setattr(live_interaction.ManagedChannel, "finish_delivery", finish_delivery)

    class Takeover(_RouteAdapter):
        def perform(self, attempt, channel):
            if attempt.node.get("service") != "responder":
                return super().perform(attempt, channel)
            outcome = self._service(attempt, channel)

            def takeover(writer):
                reservation = writer.snapshot().live.turns[(attempt.identity, attempt.ordinal)].data
                anchor = reservation["anchor"]
                decision = writer.respond(live_interaction.TurnKey(**anchor["turn"]),
                    anchor["request_id"], anchor["generation"], "takeover", Answer((("pick", "yes"),)))
                assert decision.disposition == "won"

            channel.call(takeover)
            assert boundary.wait(5)
            return outcome

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
        claude_home=tmp_path / "claude-home", plan={"codex": [{"result": "initial"}, {"result": "invalid union"}]})
    monkeypatch.setattr(live_interaction, "monotonic", lambda: 100.0)
    run = runtime.execute_pure_run
    monkeypatch.setattr(runtime, "execute_pure_run", lambda *args, **kwargs: run(*args, **kwargs, chat=True))
    result, errors, _, snapshot = _run(tmp_path, monkeypatch, _service_program(tmp_path), Takeover(tmp_path))
    assert result[0] != 0 and errors[0].code == "agent_turn_result_invalid"
    action = snapshot.live.actions["takeover"]
    assert action.disposition == delivery_state
    request, = snapshot.live.requests.values()
    assert request.winner == "takeover"
    service, = snapshot.live.services.values()
    failure = snapshot.live.outcomes[service]
    assert failure.data["code"] == "agent_turn_result_invalid"
    assert action.decision.offset < failure.offset
    if delivery_state == "offered":
        assert action.decision.data["evidence"] is None
    else:
        assert action.decision.data["evidence"]["receipt"] == {"native_reply": "sent"}
    assert not snapshot.terminal or snapshot.terminal.data["outcome"] != "completed"
    resumed, errors = _resume_completed(tmp_path)
    assert resumed[0] != 0 and errors[0].code == "agent_turn_result_invalid"
    assert (tmp_path / ".state/runs/run-1/memo.jsonl").read_bytes() == snapshot.raw
