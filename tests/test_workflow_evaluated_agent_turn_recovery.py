"""Unresolved turns keep `started` pending; resume commits a completed native turn at the same ordinal with zero redispatch."""
from __future__ import annotations

import json
import os
import signal
import shutil
import subprocess
import sys
from uuid import uuid4
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow.evaluated.memo_reducer_agents import DISPATCHED_FAILURE_CODES
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.test_workflow_evaluated_agent_turns import BROKEN_PROJECT, BROKEN_VERIFY, PLAN, SOURCE, fixture, memo_of, turns
from tests.test_workflow_evaluated_invalidate import _cli
from tests.workflow_evaluated_consumer_sources import ROOT

# Kill-point drivers. Every module that appends a memo record is patched (attempts: `started`; runtime: `committed`,
# `failed`, `terminal`; agent_turns: `settled`, bootstrap `failed`), following tests/workflow_evaluated_recovery_helpers.py:124.
# Receipt stops patch `agent_turns.write_receipt`, the name the coordinator calls (`agent_sessions.write_receipt` is the
# definition, not the call site). STOP_AT_COMPLETION may also be `proof` (= the `result_digest` write, M12) or `abandoned`.
STOP_AFTER_RECEIPT = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns
write = agent_turns.write_receipt
def stop(files, receipt):
    write(files, receipt)
    wanted = os.environ["STOP_AT_COMPLETION"]
    hit = (receipt.result_digest is not None) if wanted == "proof" else (receipt.completion == wanted and receipt.result_digest is None)
    if hit and os.environ["STOP_TURN"] in receipt.turn:
        os._exit(75)
agent_turns.write_receipt = stop
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''

STOP_AFTER_RECORD = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns, attempts, runtime
append = runtime.append_record
def stop(path, record, **kwargs):
    entry = append(path, record, **kwargs)
    if record["record"] == os.environ["STOP_RECORD"] and os.environ["STOP_TURN"] in record.get("identity", ""):
        os._exit(75)
    return entry
attempts.append_record = runtime.append_record = agent_turns.append_record = stop
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''

# The orchestrator dies while the CLI is still running: the shim's `orphan` mode forks a grandchild at startup (stdio on
# /dev/null, pid in `.codex.orphan`), completes the native turn, writes `.codex.done` and waits for its parent to die.
STOP_WHEN_ORPHANED = r'''import os, sys, threading, time
from pathlib import Path
marks = [Path(os.environ["ORPHAN_DIR"]) / name for name in (".codex.orphan", ".codex.done")]
def watch():
    while not all(mark.exists() for mark in marks):
        time.sleep(0.02)
    os._exit(75)
threading.Thread(target=watch, daemon=True).start()
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


# `_stopped` runs every driver (here and in the modules importing it) with the file-only observation fake: a driver
# killed by `os._exit` skips the runtime's cleanup and would otherwise leak a real tmux server.
_FAKE_OBSERVATION = ("from orchestrator.workflow.evaluated import runtime\n"
                     "from tests.test_provider_observation import _FakeObservationBackend\n"
                     "runtime.observation_backend = _FakeObservationBackend\n")


def _stopped(root, script, env, *argv):
    done = subprocess.run([sys.executable, "-c", _FAKE_OBSERVATION + script, *argv], cwd=root, check=False, capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", **env})
    assert done.returncode == 75, done.stderr
    return done


def _install(tmp_path, monkeypatch, plan=PLAN):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=plan)


def _receipt(run_root, start) -> dict:
    return json.loads((run_root / Path(start.data["result_path"]).parent / "receipt.json").read_text())


# 5 s, not 2: `complete-then-hang` must finish its store and result writes before the timeout on a loaded host.
SHORT = SOURCE.replace(":prompt (revise :text a1.text :notes b1.notes) :timeout-sec 60", ":prompt (revise :text a1.text :notes b1.notes) :timeout-sec 5")


@pytest.mark.parametrize("plan_mode", ["interrupted", "nonzero", "complete-then-hang"])
def test_uncertain_or_advanced_transport_failure_keeps_started_pending_without_failed_or_terminal(tmp_path, monkeypatch, plan_mode) -> None:
    plan = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": plan_mode, "result": {"text": "d2"}}], "codex": PLAN["codex"]}
    _install(tmp_path, monkeypatch, plan)
    run = _cli(tmp_path, "run", *fixture(tmp_path, SHORT))
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr
    _root, _authority, classes, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts
    assert pending.endswith("/ a2") and memo.terminal is None
    assert not any(e.data["record"] == "failed" for e in memo.entries)
    assert set(turns(memo, classes)) == {"a1", "b1"}
    assert len(shim_requests(tmp_path)) == 3


def test_timeout_before_any_append_is_an_ordinary_failure_and_resume_retries(tmp_path, monkeypatch) -> None:
    """Design row 4: the adapter proves the predecessor head unchanged, so the next attempt is allowed."""
    plan = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": "timeout", "result": {}}, {"mode": "success", "result": {"text": "d2"}}], "codex": PLAN["codex"]}
    _install(tmp_path, monkeypatch, plan)
    assert _cli(tmp_path, "run", *fixture(tmp_path, SHORT)).returncode == 1
    run_root, _a, classes, memo = memo_of(tmp_path)
    (failed,) = [e.data for e in memo.entries if e.data["record"] == "failed"]       # closed `failed`, not kept pending
    assert failed["identity"].endswith("/ a2") and memo.terminal.data["outcome"] == "failed"
    assert _receipt(run_root, memo.latest_starts[failed["identity"]])["completion"] == "not_dispatched"
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["a2"]["attempt"] == 2
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude", "codex", "claude", "codex"]   # the timed-out call logged nothing


def test_timeout_after_adapter_confirmed_completion_recovers_the_same_ordinal_without_redispatch(tmp_path, monkeypatch) -> None:
    """Design verification: transport timeout, completed store, intact result -> start pending; resume commits ordinal 1, zero redispatch."""
    plan = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": "complete-then-hang", "result": {"text": "d2"}}], "codex": PLAN["codex"]}
    _install(tmp_path, monkeypatch, plan)
    assert _cli(tmp_path, "run", *fixture(tmp_path, SHORT)).returncode == 1
    run_root, _a, classes, memo = memo_of(tmp_path)
    assert next(iter(memo.pending_starts)).endswith("/ a2") and memo.terminal is None
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["a2"]["attempt"] == 1 and after.terminal.data["outcome"] == "completed"
    assert len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("tool, turn", [("claude", "/ a2"), ("codex", "/ b2")])
def test_completed_missing_result_fails_same_ordinal_on_resume_without_redispatch(tmp_path, monkeypatch, tool, turn) -> None:
    plan = {name: [dict(step) for step in steps] for name, steps in PLAN.items()}
    plan[tool][1] = {**plan[tool][1], "mode": "missing-result"}
    _install(tmp_path, monkeypatch, plan)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "completed", "STOP_TURN": turn}, "run", *fixture(tmp_path))
    run_root, _authority, classes, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    attempt = run_root / Path(pending.data["result_path"]).parent
    assert pending.data["identity"].endswith(turn)
    assert json.loads((attempt / "receipt.json").read_text())["completion"] == "completed"
    assert not (attempt / "result.json").exists()
    dispatched = len(shim_requests(tmp_path))

    resumed = _cli(tmp_path, "resume", run_root.name)

    assert resumed.returncode == 1 and "agent_turn_result_invalid" in resumed.stderr, resumed.stderr
    _root, _authority, classes, after = memo_of(tmp_path)
    assert not after.pending_starts and after.terminal.data["outcome"] == "failed"
    (failed,) = [entry.data for entry in after.entries if entry.data["record"] == "failed"]
    assert failed["identity"] == pending.data["identity"] and failed["attempt"] == pending.data["attempt"]
    assert failed["code"] == "agent_turn_result_invalid"
    assert len(shim_requests(tmp_path)) == dispatched


def test_orphaned_process_group_is_quiesced_before_recovery(tmp_path, monkeypatch) -> None:
    """The orchestrator died while the CLI ran; its grandchild outlives both. Resume admits the live group
    (`needs_quiescence` at the read-only preflight), stops it under the writer lock, then recovers b2 without redispatch."""
    from orchestrator.workflow.evaluated.agent_sessions import Receipt
    from orchestrator.workflow.evaluated.agent_turn_recovery import quiesce
    plan = {"claude": PLAN["claude"], "codex": [PLAN["codex"][0], {"mode": "orphan", "result": {"notes": ["done"]}}]}
    _install(tmp_path, monkeypatch, plan)
    _stopped(tmp_path, STOP_WHEN_ORPHANED, {"ORPHAN_DIR": str(tmp_path / "bin")}, "run", *fixture(tmp_path))
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    receipt = _receipt(run_root, pending)
    assert pending.data["identity"].endswith("/ b2") and receipt["completion"] == "launching"
    orphan = int((tmp_path / "bin" / ".codex.orphan").read_text())
    try:
        assert os.getpgid(orphan) == receipt["pgid"]      # the grandchild is a live member of the recorded group ...
        assert quiesce(Receipt(**receipt), probe_only=True) == "alive"   # ... so the read-only preflight sees `needs_quiescence`
        resumed = _cli(tmp_path, "resume", run_root.name)
        assert resumed.returncode == 0, resumed.stderr
        with pytest.raises(ProcessLookupError):
            os.killpg(receipt["pgid"], 0)
    finally:
        try:
            os.killpg(receipt["pgid"], signal.SIGKILL)
        except ProcessLookupError:
            pass
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["b2"]["attempt"] == 1 and len(shim_requests(tmp_path)) == 4


def _launched_receipt(pgid, start_time):
    from orchestrator.workflow.evaluated.agent_sessions import Receipt
    return Receipt(run_id="r", agent="a", turn="t", attempt=1, predecessor=None, input_digest="sha256:" + "0" * 64,
                   adapter="codex_exec_jsonl_stdout", config_digest="sha256:" + "0" * 64, mode="resume", locator="s",
                   pgid=pgid, leader_start_time=start_time, position_before=None, position_after=None,
                   completion="launching", result_digest=None)


def test_quiesce_never_signals_a_reused_pgid(tmp_path) -> None:
    """R3: after our group is gone its pgid can be handed to an unrelated process of the same user. A live leader whose
    start time differs from the one the receipt recorded at `launching` is that stranger: `quiescent`, no signal sent."""
    from orchestrator.workflow.evaluated.agent_turn_recovery import quiesce
    from orchestrator.workflow.evaluated.agent_turns import leader_start_time
    stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)   # a group leader we do not own
    try:
        live = leader_start_time(stranger.pid)
        assert live is not None
        assert quiesce(_launched_receipt(stranger.pid, live + 1)) == "quiescent"   # full mode (SIGTERM/SIGKILL allowed), yet ...
        assert stranger.poll() is None                    # ... the stranger was never signalled
        os.killpg(stranger.pid, 0)                        # and its group is still there
    finally:
        stranger.kill()
        stranger.wait()


@pytest.mark.parametrize("turn, plan", [
    ("/ a2", {"claude": [PLAN["claude"][0], {"mode": "nonzero-before-append"}, PLAN["claude"][1]], "codex": PLAN["codex"]}),
    ("/ b1", {"claude": PLAN["claude"], "codex": [{"mode": "nonzero-before-append"}, *PLAN["codex"]]}),
], ids=["later-turn", "first-turn"])
def test_unprovable_quiescence_refuses_unresolved_on_resume_without_redispatch(tmp_path, monkeypatch, turn, plan) -> None:
    """Killed after `launching`. The receipt's recorded group is then one this test owns and never reaps, with its
    leader's start time (R3): after SIGTERM and SIGKILL its zombie leader still answers `killpg(pgid, 0)`, so the group
    cannot be proven stopped. Public resume refuses `agent_turn_unresolved` with no memo or receipt write and no
    dispatch, where a stoppable group gives a2 its next attempt and b1 a bootstrap."""
    from orchestrator.workflow.evaluated.agent_turns import leader_start_time
    _install(tmp_path, monkeypatch, plan)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "launching", "STOP_TURN": turn}, "run", *fixture(tmp_path))
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    path = run_root / Path(pending.data["result_path"]).parent / "receipt.json"
    receipt = json.loads(path.read_text())
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        path.write_text(json.dumps({**receipt, "pgid": holder.pid, "leader_start_time": leader_start_time(holder.pid)}))
        evidence = ((run_root / "memo.jsonl").read_bytes(), path.read_bytes(), len(shim_requests(tmp_path)))
        resumed = _cli(tmp_path, "resume", run_root.name)
        assert resumed.returncode == 1 and "agent_turn_unresolved" in resumed.stderr, resumed.stderr
        assert holder.poll() is not None                   # resume did try to stop the group before refusing
        assert ((run_root / "memo.jsonl").read_bytes(), path.read_bytes(), len(shim_requests(tmp_path))) == evidence
    finally:
        holder.kill()
        holder.wait()


def test_not_dispatched_needs_a_proven_empty_group_before_any_head_check() -> None:
    """Task 10 review: an unchanged head alone never closes `not_dispatched`. A group that cannot be proven stopped (here an
    unreaped zombie leader still answers `killpg(pgid, 0)`) is unresolved, and the head is not even consulted."""
    from orchestrator.workflow.evaluated.agent_turns import _proves_no_dispatch, leader_start_time
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        receipt = _launched_receipt(child.pid, leader_start_time(child.pid))
        resolved = SimpleNamespace(restricted_profile=None)
        assert _proves_no_dispatch(resolved, receipt, ProviderPerformerError("provider_exit_nonzero", "x")) is False
    finally:
        child.kill()
        child.wait()


@pytest.mark.parametrize("driver, receipt_state", [(BROKEN_VERIFY, "unknown"), (BROKEN_PROJECT, "completed")], ids=["verify", "project"])
def test_unmapped_exception_after_launch_is_recovered_on_resume_when_the_native_turn_completed(tmp_path, monkeypatch, driver, receipt_state) -> None:
    """Resume half of Task 10's unmapped-exception rules (rows 3 and 6): whether the receipt stayed `unknown` (verification
    seam) or `completed` (projection seam), the native store shows the completed turn bound to the attempt and `result.json`
    is intact, so the same ordinal is committed with zero redispatch."""
    _install(tmp_path, monkeypatch)
    run = subprocess.run([sys.executable, "-c", driver, "run", *fixture(tmp_path)], cwd=tmp_path, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", "BROKEN_TURN": "/ a2"})
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr, run.stderr
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    assert pending.data["identity"].endswith("/ a2") and len(shim_requests(tmp_path)) == 3
    assert _receipt(run_root, pending)["completion"] == receipt_state
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["a2"]["attempt"] == 1 and after.terminal.data["outcome"] == "completed"
    assert len(shim_requests(tmp_path)) == 4             # a2 never redispatched
    assert _receipt(run_root, pending)["result_digest"] == turns(after, classes)["a2"]["result_digest"]


@pytest.mark.parametrize("stop_at", ["completed", "proof"])
def test_kill_between_native_completion_and_commit_recovers_the_same_ordinal_with_zero_redispatch(tmp_path, monkeypatch, stop_at) -> None:
    _install(tmp_path, monkeypatch)
    frontend = fixture(tmp_path)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": stop_at, "STOP_TURN": "/ b1"}, "run", *frontend)
    run_root, _authority, classes, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts
    assert pending.endswith("/ b1") and len(shim_requests(tmp_path)) == 2
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _root, _authority, classes, after = memo_of(tmp_path)
    t = turns(after, classes)
    assert t["b1"]["attempt"] == 1 and after.terminal.data["outcome"] == "completed"
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude", "codex", "claude", "codex"]   # b1 never redispatched


def test_kill_after_intent_before_launch_allocates_the_next_attempt_on_resume(tmp_path, monkeypatch) -> None:
    """Design row 2: reserved but demonstrably not dispatched (no `launching`) -> evidence kept, next ordinal allowed."""
    _install(tmp_path, monkeypatch)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "intent", "STOP_TURN": "/ a2"}, "run", *fixture(tmp_path))
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["a2"]["attempt"] == 2 and _receipt(run_root, pending)["completion"] == "not_dispatched"
    (closed,) = [e.data for e in after.entries if e.data["record"] == "failed"]     # the reducer admits one pending start
    assert closed["attempt"] == 1 and closed["code"] not in DISPATCHED_FAILURE_CODES   # never blocks an invalidation cut
    assert closed["code"] == "provider_preparation_failed" and closed["exit_info"]["error"]   # R5: the proof is recorded
    assert len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("crash_in_window", [False, True], ids=["once", "crash-after-receipt"])
def test_resume_proves_a_launched_attempt_not_dispatched_and_allocates_the_next(tmp_path, monkeypatch, crash_in_window) -> None:
    """R5/R6: killed after `launching` while the CLI still sleeps before any store write. Resume stops the live group,
    the adapter proves the predecessor head unchanged, the receipt records `not_dispatched`, the attempt closes `failed`
    with its proof, and a2 runs as attempt 2. A resume that dies between that receipt write and the `failed` row is
    finished by the next resume from the receipt alone."""
    plan = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": "timeout", "result": {}},
                       {"mode": "success", "result": {"text": "d2"}}], "codex": PLAN["codex"]}
    _install(tmp_path, monkeypatch, plan)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "launching", "STOP_TURN": "/ a2"}, "run", *fixture(tmp_path))
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    assert _receipt(run_root, pending)["completion"] == "launching"
    if crash_in_window:
        _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "not_dispatched", "STOP_TURN": "/ a2"}, "resume", run_root.name)
        assert set(memo_of(tmp_path)[3].pending_starts) == {pending.data["identity"]}
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    assert turns(after, classes)["a2"]["attempt"] == 2 and _receipt(run_root, pending)["completion"] == "not_dispatched"
    rows = [e.data for e in after.entries if e.data.get("identity") == pending.data["identity"] and e.data["record"] in {"started", "failed"}]
    assert [r["record"] for r in rows] == ["started", "failed", "started"]
    expected = "receipt records proven non-dispatch" if crash_in_window else "head unchanged, process group quiescent"
    assert rows[1]["code"] == "provider_preparation_failed" and expected in rows[1]["exit_info"]["error"]
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude", "codex", "claude", "codex"]


def test_kill_between_started_and_attempt_directory_allocates_the_next_attempt(tmp_path, monkeypatch) -> None:
    """`started` is appended before `mkdir_exclusive`: a kill in that window leaves no directory, no receipt, no launch.
    Resume classifies it like a missing receipt (read-only at preflight), closes it `failed` and runs attempt 2."""
    _install(tmp_path, monkeypatch)
    _stopped(tmp_path, STOP_AFTER_RECORD, {"STOP_RECORD": "started", "STOP_TURN": "/ a2"}, "run", *fixture(tmp_path))
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    assert not (run_root / Path(pending.data["result_path"]).parent).exists()
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _r, _a, classes, after = memo_of(tmp_path)
    rows = [e.data for e in after.entries if e.data.get("identity") == pending.data["identity"] and e.data["record"] in {"started", "failed"}]
    assert [r["record"] for r in rows] == ["started", "failed", "started"]
    assert rows[1]["code"] == "provider_preparation_failed" and "attempt directory never created" in rows[1]["exit_info"]["error"]
    assert turns(after, classes)["a2"]["attempt"] == 2 and len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("record, turn", [("committed", "/ b1"), ("settled", "/ a2")])
def test_kill_after_commit_or_settle_reconciles_without_native_append(tmp_path, monkeypatch, record, turn) -> None:
    _install(tmp_path, monkeypatch)
    frontend = fixture(tmp_path)
    _stopped(tmp_path, STOP_AFTER_RECORD, {"STOP_RECORD": record, "STOP_TURN": turn}, "run", *frontend)
    run_root, *_ = memo_of(tmp_path)
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _root, _authority, classes, after = memo_of(tmp_path)
    t = turns(after, classes)
    assert set(t) == {"a1", "b1", "a2", "b2"} and all(v["attempt"] == 1 for v in t.values())
    settled_by = {e.data["identity"].rsplit("/ ", 1)[1]: e.data["by"] for e in after.entries if e.data["record"] == "settled"}
    assert settled_by[turn.strip("/ ")] == ("reconcile" if record == "committed" else "settle")
    assert len(shim_requests(tmp_path)) == 4             # every turn dispatched exactly once across run and resume


def test_completed_run_resumes_readonly_after_native_stores_disappear(tmp_path, monkeypatch) -> None:
    _install(tmp_path, monkeypatch)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    run_root, *_ = memo_of(tmp_path)
    import shutil
    shutil.rmtree(tmp_path / "codex"); shutil.rmtree(tmp_path / "claude")
    for attempt in (run_root / "effects").rglob("receipt.json"):
        attempt.unlink()
    before = {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"}
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"} == before


@pytest.mark.parametrize("mode", ["interrupted", "nonzero"])
def test_later_turn_unresolved_refuses_on_resume_and_preserves_the_pending_start(tmp_path, monkeypatch, mode) -> None:
    plan = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": mode, "result": {}}], "codex": PLAN["codex"]}
    _install(tmp_path, monkeypatch, plan)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 1
    run_root, _a, _c, memo = memo_of(tmp_path)
    memo_bytes = (run_root / "memo.jsonl").read_bytes()
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 2 and "agent_turn_unresolved" in resumed.stderr
    assert (run_root / "memo.jsonl").read_bytes() == memo_bytes
    assert len(shim_requests(tmp_path)) == 3


def test_codex_overlap_after_an_interrupted_turn_classifies_unresolved(tmp_path, monkeypatch) -> None:
    """Task 6 WATCH: someone resumes the thread by hand after b2 was interrupted; Codex appends a new `task_started` after
    the unclosed turn, which the adapter rejects as an overlap. Resume must refuse `agent_turn_unresolved`, never crash."""
    from orchestrator.providers.native_store import NativeStoreError, native_store_adapter
    plan = {"claude": PLAN["claude"], "codex": [PLAN["codex"][0], {"mode": "interrupted"}, {"mode": "interrupted"}]}
    _install(tmp_path, monkeypatch, plan)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 1
    run_root, _a, _c, memo = memo_of(tmp_path)
    (pending,) = memo.pending_starts.values()
    session = _receipt(run_root, pending)["locator"]
    subprocess.run([str(tmp_path / "bin" / "codex"), "exec", "resume", session], input=b"by hand", cwd=tmp_path, check=False)
    adapter = native_store_adapter("codex_exec_jsonl_stdout")
    with pytest.raises(NativeStoreError, match="overlaps"):
        adapter.head(adapter.locate(session).path)
    memo_bytes = (run_root / "memo.jsonl").read_bytes()
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 2 and "agent_turn_unresolved" in resumed.stderr, resumed.stderr
    assert (run_root / "memo.jsonl").read_bytes() == memo_bytes


@pytest.mark.parametrize("field, value", [("locator", "other"), ("position_after", {"turn_id": "x", "end_line": 99}),
                                          ("result_digest", "sha256:" + "2" * 64)])
def test_completed_receipt_freezes_its_native_facts(tmp_path, field, value) -> None:
    """Task 10 review: once `completed`, `locator` and `position_after` are frozen; `completed -> completed` may only add
    the first `result_digest`."""
    from orchestrator.workflow.evaluated.agent_sessions import write_receipt
    from orchestrator.workflow.evaluated.agent_turns import update_receipt
    from orchestrator.workflow.evaluated.memo import MemoError
    from orchestrator.workflow.workspace_files import WorkspaceFiles
    files = WorkspaceFiles(tmp_path)
    write_receipt(files, _launched_receipt(4242, 77))
    update_receipt(files, position_after={"turn_id": "t", "end_line": 9}, completion="completed")
    update_receipt(files, result_digest="sha256:" + "1" * 64)
    with pytest.raises(MemoError, match="memo_inconsistent"):
        update_receipt(files, **{field: value})
    files.close()


@pytest.mark.parametrize("field, value", [("adapter", "claude_stream_json_stdout"), ("locator", "00000000-0000-4000-8000-000000000000")])
def test_replay_ignores_a_receipt_that_disagrees_with_a_committed_proof(tmp_path, monkeypatch, field, value) -> None:
    """R8: a committed turn, settled or not, never consults its attempt receipt; the inline proof is sole authority."""
    _install(tmp_path, monkeypatch)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    run_root, _a, classes, memo = memo_of(tmp_path)
    path = run_root / Path(turns(memo, classes)["b1"]["result_path"]).parent / "receipt.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), field: value}))
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("field, value", [("adapter", "unknown_native_store"), ("config_digest", "sha256:" + "1" * 64)])
def test_replay_refuses_a_tampered_committed_proof(tmp_path, monkeypatch, field, value) -> None:
    """The proof itself is still checked: an unknown store adapter (replay) or a config digest that disagrees with the
    allocation (reducer) refuses `memo_inconsistent`."""
    _install(tmp_path, monkeypatch)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    run_root, _a, classes, memo = memo_of(tmp_path)
    lines = (run_root / "memo.jsonl").read_bytes().splitlines(keepends=True)
    index = next(n for n, line in enumerate(lines) if b'"record":"committed"' in line and turns(memo, classes)["b1"]["identity"].encode() in line)
    row = json.loads(lines[index])
    row["proof"][field] = value
    lines[index] = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    (run_root / "memo.jsonl").write_bytes(b"".join(lines))
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 2 and "memo_inconsistent" in resumed.stderr, resumed.stderr


_CORRELATED_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt same (:fills (task :text)) -> String "{task}")
  (defprompt inline (:fills (task :text)) "{task}")
  (defworkflow run ((task String)) -> String
    (let* ((agent1 (agent providers.codex :model "gpt-6-luna" :effort "low"))
           (checked1 (provider-result agent1 :prompt (same :task task) :timeout-sec 20))
           (text1 (provider-result agent1 :prompt (inline :task task) :timeout-sec 20))
           (checked2 (provider-result agent1 :prompt (same :task task) :timeout-sec 20))
           (text2 (provider-result agent1 :prompt (inline :task task) :timeout-sec 20)))
      text2)))'''
_CORRELATED_REPLY = '  "yes"\r\n⌘  '
def _tokens(input_tokens, output_tokens, cache_read):
    return {"inputTokens": input_tokens, "outputTokens": output_tokens, "cachedInputTokens": cache_read}


_CORRELATED_PLAN = {"codex": [
    {"result": "checked", "usage": _tokens(50, 4, 20)},
    {"text": "", "usage": _tokens(80, 7, 40)},
    {"result": "checked again", "usage": _tokens(120, 10, 60)},
    {"text": _CORRELATED_REPLY, "usage": _tokens(150, 12, 70), "prior_usage": _tokens(120, 10, 60)},
]}
_STOP_BEFORE_PREPARATION = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns
verify = agent_turns._verify_completion
def stop(attempt, *args, **kwargs):
    if os.environ["STOP_TURN"] in attempt.identity:
        os._exit(75)
    return verify(attempt, *args, **kwargs)
agent_turns._verify_completion = stop
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def _correlated_resume(root, run_id):
    return subprocess.run([sys.executable, "-c", _FAKE_OBSERVATION
                           + "from orchestrator.cli import main\nraise SystemExit(main())", "resume", run_id],
                          cwd=root, capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"})


def _stop_correlated(root, stop_at):
    env = {"STOP_TURN": "/ text2"}
    if stop_at == "native":
        driver = _STOP_BEFORE_PREPARATION
    elif stop_at == "proof":
        driver, env["STOP_AT_COMPLETION"] = STOP_AFTER_RECEIPT, "proof"
    else:
        driver, env["STOP_RECORD"] = STOP_AFTER_RECORD, stop_at
    _stopped(root, driver, env, "run", *fixture(root, _CORRELATED_SOURCE))


@pytest.mark.parametrize("stop_at", ["native", "proof", "committed", "settled"])
def test_correlated_resume_commits_one_inline_result(tmp_path, monkeypatch, stop_at) -> None:
    from orchestrator.workflow.run_ref.contracts import canonical_sha256

    monkeypatch.setenv("ORCHESTRATOR_OUTPUT_BUNDLE_PATH", str(tmp_path / "inherited.json"))
    _install(tmp_path, monkeypatch, _CORRELATED_PLAN)
    _stop_correlated(tmp_path, stop_at)
    run_root, _authority, _classes, before = memo_of(tmp_path)
    start = next(e for key, e in before.latest_starts.items() if key.endswith("/ text2"))
    receipt = _receipt(run_root, start)
    assert receipt["schema"] == "agent_turn_receipt.v2"
    assert start.data["input_parts"]["delivery"] == canonical_sha256("text/1")
    path = run_root / start.data["result_path"]
    assert not path.exists()
    usage = json.loads(path.with_name("usage.json").read_text())
    assert usage["complete"] and usage["rows"][0]["tokens"] == {"input": 20, "output": 2, "cache_read": 10, "cache_write": 0}
    stray = path
    if stop_at == "native":
        stray = tmp_path / "unrelated.json"
        path.symlink_to(stray)
    stray.write_text('"stray bundle"')
    requests = shim_requests(tmp_path)
    assert len(requests) == 4 and requests[1]["prompt_sha256"] == requests[3]["prompt_sha256"]
    assert requests[1]["request_key"] != requests[3]["request_key"] == receipt["request_key"]
    if stop_at in {"committed", "settled"}:
        shutil.rmtree(tmp_path / "codex")
        path.with_name("receipt.json").unlink()
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _root, _authority, _classes, after = memo_of(tmp_path)
    assert shim_requests(tmp_path) == requests
    commits = [e.data for e in after.entries if e.data["record"] == "committed" and e.data["identity"] == start.data["identity"]]
    assert [(r["value"], r["result_digest"]) for r in commits] == [(_CORRELATED_REPLY, canonical_sha256(_CORRELATED_REPLY))]
    assert after.terminal.data["value"] == _CORRELATED_REPLY
    assert json.loads(stray.read_text()) == "stray bundle"


@pytest.mark.parametrize("keyed", [False, True])
def test_missing_pending_receipt_cannot_authorize_redispatch(tmp_path, monkeypatch, keyed):
    if keyed:
        _install(tmp_path, monkeypatch, _CORRELATED_PLAN)
        _stop_correlated(tmp_path, "proof")
    else:
        _install(tmp_path, monkeypatch)
        _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": "completed", "STOP_TURN": "/ a2"},
                 "run", *fixture(tmp_path))
    run_root, _, _, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    attempt = (run_root / pending.data["result_path"]).parent
    (attempt / "receipt.json").unlink()
    (attempt / "prompt.txt").unlink()
    assert (attempt / "stdout.txt").stat().st_size
    requests = shim_requests(tmp_path)
    memo_bytes = (run_root / "memo.jsonl").read_bytes()
    resume = _correlated_resume(tmp_path, run_root.name) if keyed else _cli(tmp_path, "resume", run_root.name)
    assert resume.returncode != 0 and "agent_turn_unresolved" in resume.stderr
    assert shim_requests(tmp_path) == requests
    assert (run_root / "memo.jsonl").read_bytes() == memo_bytes


@pytest.mark.parametrize("field", ["request_key", "generation", "position_before", "position_after", "attempt", "result_digest"])
def test_crossed_pending_correlated_receipts_refuse_without_appending(tmp_path, monkeypatch, field) -> None:
    _install(tmp_path, monkeypatch, _CORRELATED_PLAN)
    _stop_correlated(tmp_path, "proof")
    run_root, _authority, _classes, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    first = next(e for key, e in before.latest_starts.items() if key.endswith("/ text1"))
    prior = _receipt(run_root, first)
    path = (run_root / pending.data["result_path"]).with_name("receipt.json")
    receipt = json.loads(path.read_bytes())
    if field == "generation":
        receipt[field] = str(uuid4())
    elif field == "attempt":
        receipt[field] += 1
    else:
        receipt[field] = prior[field]
    path.write_text(json.dumps(receipt))
    memo_bytes = (run_root / "memo.jsonl").read_bytes()
    requests = shim_requests(tmp_path)
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode != 0, resumed.stdout
    assert shim_requests(tmp_path) == requests
    assert (run_root / "memo.jsonl").read_bytes() == memo_bytes


def _correlated_run(root, source):
    return subprocess.run([sys.executable, "-c", _FAKE_OBSERVATION
                           + "from orchestrator.cli import main\nraise SystemExit(main())", "run", *fixture(root, source)],
                          cwd=root, capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"})


_FRESH_CORRELATED_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt inline (:fills (task :text)) "{task}")
  (defworkflow run ((task String)) -> String
    (let* ((agent1 (agent providers.codex :model "gpt-6-luna" :effort "low"))
           (text1 (provider-result agent1 :prompt (inline :task task) :timeout-sec 20)))
      text1)))'''


def test_correlated_text_refuses_unproven_agent_before_turn_start(tmp_path, monkeypatch) -> None:
    _install(tmp_path, monkeypatch, {})
    source = _FRESH_CORRELATED_SOURCE.replace("agent providers.codex", "agent providers.claude")
    run = _correlated_run(tmp_path, source)
    assert run.returncode != 0 and "provider_final_text_unsupported" in run.stderr
    assert "fresh_session" in run.stderr and "claude" in run.stderr
    assert not (tmp_path / ".orchestrate" / "runs").exists()
    assert not list((tmp_path / "bin").glob(".*.calls"))


@pytest.mark.parametrize("keeps_live_terminal", [False, True])
def test_correlated_fresh_recovers_after_append_before_preparation(tmp_path, monkeypatch, keeps_live_terminal) -> None:
    _install(tmp_path, monkeypatch, {"codex": [{"text": ""}]})
    _stopped(tmp_path, _STOP_BEFORE_PREPARATION, {"STOP_TURN": "/ text1"},
             "run", *fixture(tmp_path, _FRESH_CORRELATED_SOURCE))
    run_root, _authority, _classes, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    receipt = _receipt(run_root, pending)
    requests = shim_requests(tmp_path)
    assert len(requests) == 1 and receipt["locator"] == requests[0]["session"]
    assert receipt["generation"] == receipt["request_key"] == requests[0]["request_key"]
    if not keeps_live_terminal:
        stdout = (run_root / pending.data["result_path"]).with_name("stdout.txt")
        stdout.write_bytes(stdout.read_bytes().splitlines(keepends=True)[0])
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert memo_of(tmp_path)[3].terminal.data["value"] == ""
    assert shim_requests(tmp_path) == requests


@pytest.mark.parametrize("changed", [{"native_text": "contradiction"}, {"native_turn_id": "different-native-turn"}])
@pytest.mark.parametrize("crash", ["none", "complete", "partial"])
def test_correlated_live_native_disagreement_refuses_on_resume(tmp_path, monkeypatch, changed, crash) -> None:
    # Leave later turns available so an erroneous commit can finish the workflow.
    _install(tmp_path, monkeypatch, {"codex": [_CORRELATED_PLAN["codex"][0], {"text": "reply", **changed},
                                              *_CORRELATED_PLAN["codex"][2:]]})
    if crash != "none":
        _stopped(tmp_path, _STOP_BEFORE_PREPARATION, {"STOP_TURN": "/ text1"},
                 "run", *fixture(tmp_path, _CORRELATED_SOURCE))
    else:
        run = _correlated_run(tmp_path, _CORRELATED_SOURCE)
        assert run.returncode != 0 and "agent_turn_unresolved" in run.stderr
    run_root, _authority, classes, pending = memo_of(tmp_path)
    assert set(turns(pending, classes)) == {"checked1"}
    if crash == "partial":
        start, = pending.pending_starts.values()
        stdout = (run_root / start.data["result_path"]).with_name("stdout.txt")
        stdout.write_bytes(b"".join(stdout.read_bytes().splitlines(keepends=True)[:-1]))
    requests = shim_requests(tmp_path)
    refused = _correlated_resume(tmp_path, run_root.name)
    assert refused.returncode != 0 and "agent_turn_unresolved" in refused.stderr
    assert shim_requests(tmp_path) == requests


@pytest.mark.parametrize("changed", [{"effective_model": "different-model"}, {"effective_sandbox": "readOnly"}])
@pytest.mark.parametrize("fresh", [True, False], ids=["fresh", "resume"])
def test_correlated_mismatched_effective_policy_refuses_before_append(tmp_path, monkeypatch, changed, fresh) -> None:
    checked = [] if fresh else [_CORRELATED_PLAN["codex"][0]]
    _install(tmp_path, monkeypatch, {"codex": [*checked, {"text": "reply", **changed}]})
    run = _correlated_run(tmp_path, _FRESH_CORRELATED_SOURCE if fresh else _CORRELATED_SOURCE)
    assert run.returncode != 0
    run_root, _authority, _classes, memo = memo_of(tmp_path)
    launch = next(e for key, e in memo.latest_starts.items() if key.endswith("/ text1"))
    assert b"effective" in (run_root / launch.data["result_path"]).with_name("stdout.txt").read_bytes()
    assert len(shim_requests(tmp_path)) == len(checked)


def test_correlated_replay_rejects_checked_proof_substitution(tmp_path, monkeypatch) -> None:
    _install(tmp_path, monkeypatch, _CORRELATED_PLAN)
    _stop_correlated(tmp_path, "committed")
    run_root, _authority, classes, before = memo_of(tmp_path)
    identity = turns(before, classes)["text2"]["identity"]
    path = run_root / "memo.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    row = next(row for row in rows if row["record"] == "committed" and row["identity"] == identity)
    for field in ("generation", "request_key", "position_before"):
        del row["proof"][field]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    memo_bytes = path.read_bytes()
    requests = shim_requests(tmp_path)
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode != 0 and "memo_inconsistent" in resumed.stderr
    assert memo_bytes == path.read_bytes() and requests == shim_requests(tmp_path)


def test_correlated_prior_usage_is_not_reported_as_new_turn_usage(tmp_path, monkeypatch) -> None:
    previous = _tokens(120, 10, 60)
    plan = {"codex": [*_CORRELATED_PLAN["codex"][:3], {"text": _CORRELATED_REPLY, "prior_usage": previous}]}
    _install(tmp_path, monkeypatch, plan)
    run = _correlated_run(tmp_path, _CORRELATED_SOURCE)
    assert run.returncode == 0, run.stderr
    run_root, _authority, classes, memo = memo_of(tmp_path)
    attempt = (run_root / turns(memo, classes)["text2"]["result_path"]).parent
    usage = json.loads((attempt / "usage.json").read_text())
    assert usage["status"] == "unknown" and not usage.get("rows")


@pytest.mark.parametrize("contradiction", [
    "rpc", "turn", "key", "item-turn", "item-thread", "nested-turn", "item-error", "item-status",
    "failed-status", "duplicate-start", "wrong-end", "duplicate-final", "error", "response-id",
    "rpc-id", "duplicate-input", "started-user-key", "response-turn", "nested-thread",
    "wrong-end-alias", "duplicate-end", "rpc-error", "outer-status", "outer-error",
    "start-turn", "outer-final-error", "wrong-end-thread", "duplicate-json",
    "buffered-key", "buffered-wrong-end", "buffered-duplicate-start", "buffered-item-thread", "buffered-error",
    "late-user-key", "late-user-repeat", "post-response-user-key", "post-response-user-repeat",
    *[order + fault for order in ("", "buffered-", "rpc-first-") for fault in (
        "started-user-id", "started-user-text", "completed-user-text", "duplicate-user-start")],
])
@pytest.mark.parametrize("keep_capture", [False, True])
def test_correlated_contradictory_protocol_refuses_initial_and_recovered_commit(
    tmp_path, monkeypatch, contradiction, keep_capture,
) -> None:
    step = {"text": "reply", "contradiction": contradiction.removeprefix("buffered-").removeprefix("rpc-first-")}
    if contradiction.startswith("buffered-"):
        step["cut_before_completion"] = "missing-response"
    if contradiction.startswith("rpc-first-"):
        step["cut_before_completion"] = "response-first"
    if step["contradiction"] == "key":
        step["live_request_key"] = str(uuid4())
    _install(tmp_path, monkeypatch, {"codex": [_CORRELATED_PLAN["codex"][0], step, *_CORRELATED_PLAN["codex"][2:]]})
    run = _correlated_run(tmp_path, _CORRELATED_SOURCE)
    assert run.returncode != 0 and "agent_turn_unresolved" in run.stderr
    run_root, _authority, classes, before = memo_of(tmp_path)
    assert set(turns(before, classes)) == {"checked1"}
    requests = shim_requests(tmp_path)
    assert len(requests) == 2
    pending, = before.pending_starts.values()
    completion = _receipt(run_root, pending)["completion"]
    memo = run_root / "memo.jsonl"
    saved = memo.read_bytes()
    if not keep_capture:
        (run_root / pending.data["result_path"]).with_name("stdout.txt").unlink()
    refused = _correlated_resume(tmp_path, run_root.name)
    assert completion == "conflicted"
    assert refused.returncode != 0 and "agent_turn_unresolved" in refused.stderr
    assert shim_requests(tmp_path) == requests and set(turns(memo_of(tmp_path)[3], classes)) == {"checked1"}
    assert (tmp_path / "bin" / ".codex.calls").read_text() == ".."
    assert memo.read_bytes() == saved


@pytest.mark.parametrize("keep_capture", [False, True])
@pytest.mark.parametrize("cut", [
    "eof", "torn", "missing-response", "notice-only", "response-only", "user-start-only", "nonzero",
])
def test_correlated_eof_before_completion_recovers_native_reply(tmp_path, monkeypatch, keep_capture, cut):
    step = {"text": "reply", "cut_before_completion": cut, "initial_user_start": True}
    _install(tmp_path, monkeypatch, {"codex": [_CORRELATED_PLAN["codex"][0], step, *_CORRELATED_PLAN["codex"][2:]]})
    run = _correlated_run(tmp_path, _CORRELATED_SOURCE)
    assert run.returncode != 0 and "agent_turn_unresolved" in run.stderr
    run_root, _, classes, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    assert _receipt(run_root, pending)["completion"] == "unknown"
    if not keep_capture:
        (run_root / pending.data["result_path"]).with_name("stdout.txt").unlink()
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    recovered = turns(memo_of(tmp_path)[3], classes)["text1"]
    assert recovered["value"] == "reply" and recovered["attempt"] == 1
    assert len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("keep_capture", [False, True])
@pytest.mark.parametrize(("cut", "changed"), [
    *[(cut, {"native_turn_id": "other"}) for cut in ("notice-only", "response-only", "eof", "torn", "nonzero")],
    *[(cut, {"native_text": "different"}) for cut in ("eof", "torn", "nonzero")],
])
def test_correlated_interrupted_live_evidence_blocks_divergent_successor(tmp_path, monkeypatch, keep_capture, cut, changed):
    step = {"text": "reply", "cut_before_completion": cut, **changed}
    _install(tmp_path, monkeypatch, {"codex": [_CORRELATED_PLAN["codex"][0], step, *_CORRELATED_PLAN["codex"][2:]]})
    run = _correlated_run(tmp_path, _CORRELATED_SOURCE)
    assert run.returncode != 0 and "agent_turn_unresolved" in run.stderr
    run_root, _, classes, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    assert set(turns(before, classes)) == {"checked1"}
    requests = shim_requests(tmp_path)
    assert len(requests) == 2
    completion = _receipt(run_root, pending)["completion"]
    if not keep_capture:
        (run_root / pending.data["result_path"]).with_name("stdout.txt").unlink()
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode != 0 and "agent_turn_unresolved" in resumed.stderr
    assert shim_requests(tmp_path) == requests and (run_root / "memo.jsonl").read_bytes() == before.raw
    assert completion == "conflicted"


@pytest.mark.parametrize(("cut", "changed"), [
    ("eof", {"native_text": "different"}), ("notice-only", {"native_turn_id": "other"}),
    ("response-only", {"native_turn_id": "other"}),
])
def test_correlated_recovery_checks_private_capture_before_failure_receipt(tmp_path, monkeypatch, cut, changed):
    step = {"text": "private-final-marker", "cut_before_completion": cut, **changed}
    _install(tmp_path, monkeypatch, {"codex": [_CORRELATED_PLAN["codex"][0], step, *_CORRELATED_PLAN["codex"][2:]]})
    _stopped(tmp_path, '''import os
from orchestrator.workflow.evaluated import agent_turns
agent_turns._live_failure_conflict = lambda *_: os._exit(75)
from orchestrator.cli import main
raise SystemExit(main())
''', {}, "run", *fixture(tmp_path, _CORRELATED_SOURCE))
    run_root, _, _, before = memo_of(tmp_path)
    pending, = before.pending_starts.values()
    assert _receipt(run_root, pending)["completion"] == "launching"
    capture = (run_root / pending.data["result_path"]).with_name("stdout.txt")
    assert step["text"].encode() not in capture.read_bytes()
    requests = shim_requests(tmp_path)
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode != 0 and "agent_turn_unresolved" in resumed.stderr
    assert shim_requests(tmp_path) == requests and (run_root / "memo.jsonl").read_bytes() == before.raw


@pytest.mark.parametrize("order", [None, "response-first"])
def test_correlated_initial_user_start_can_complete(tmp_path, monkeypatch, order):
    _install(tmp_path, monkeypatch, {"codex": [{"text": "reply", "initial_user_start": True,
                                                 "cut_before_completion": order}]})
    run = _correlated_run(tmp_path, _FRESH_CORRELATED_SOURCE)
    assert run.returncode == 0, run.stderr
    assert memo_of(tmp_path)[3].terminal.data["value"] == "reply"
    assert len(shim_requests(tmp_path)) == 1


def test_correlated_fresh_replay_rejects_an_adapter_without_keyed_evidence(tmp_path, monkeypatch) -> None:
    _install(tmp_path, monkeypatch, {"codex": [{"text": "reply"}]})
    run = _correlated_run(tmp_path, _FRESH_CORRELATED_SOURCE)
    assert run.returncode == 0, run.stderr
    run_root, _authority, classes, before = memo_of(tmp_path)
    identity = turns(before, classes)["text1"]["identity"]
    path = run_root / "memo.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    row = next(row for row in rows if row["record"] == "committed" and row["identity"] == identity)
    row["proof"]["adapter"] = "claude_stream_json_stdout"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    shutil.rmtree(tmp_path / "codex")
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode != 0 and "memo_inconsistent" in resumed.stderr
    assert len(shim_requests(tmp_path)) == 1


@pytest.mark.parametrize("opening", ["thread/start", "thread/resume"])
@pytest.mark.parametrize("initialize_conflict", [False, True], ids=["open", "initialize"])
def test_correlated_setup_contradiction_allows_explicit_retry(tmp_path, monkeypatch, opening, initialize_conflict) -> None:
    fresh = opening == "thread/start"
    failed = {"setup_contradiction": "initialize" if initialize_conflict else opening}
    plan = [failed, {"text": "fresh reply"}] if fresh else [
        _CORRELATED_PLAN["codex"][0], failed, *_CORRELATED_PLAN["codex"][1:],
    ]
    _install(tmp_path, monkeypatch, {"codex": plan})
    run = _correlated_run(tmp_path, _FRESH_CORRELATED_SOURCE if fresh else _CORRELATED_SOURCE)
    assert run.returncode != 0
    run_root, _authority, classes, before = memo_of(tmp_path)
    assert set(turns(before, classes)) == (set() if fresh else {"checked1"})
    requests = shim_requests(tmp_path)
    assert len(requests) == (0 if fresh else 1)
    resumed = _correlated_resume(tmp_path, run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    after = memo_of(tmp_path)[3]
    assert after.terminal.data["value"] == ("fresh reply" if fresh else _CORRELATED_REPLY)
    assert turns(after, classes)["text1"]["attempt"] == 2
    requests = shim_requests(tmp_path)
    assert len(requests) == (1 if fresh else 4)
    if not fresh:
        assert len({request["session"] for request in requests}) == 1


_REJECT_KEYED_HANDSHAKE = r'''
import json, os, threading
from pathlib import Path
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.workflow.evaluated import agent_turns

failure = os.environ["HANDSHAKE_FAILURE"]
prepare = ProviderExecutor.prepare_invocation
bind = agent_turns.AgentTurnControl.bind
write = agent_turns.write_receipt
callback_for = ProviderExecutor._build_session_stdout_callback

def prepare_without_keyed_timeout(self, *args, **kwargs):
    invocation, error = prepare(self, *args, **kwargs)
    if invocation is not None and self._keyed_codex(invocation):
        invocation.timeout_sec = None
    return invocation, error

def bind_with_watchdog(self, process, pgid):
    bind(self, process, pgid)
    if not self._keyed:
        return
    def rescue():
        if process.poll() is None:
            Path("handshake-watchdog").touch()
            process.stdin.close()
    watchdog = threading.Timer(3, rescue)
    watchdog.daemon = True
    watchdog.start()

def fail_locator(files, receipt):
    if failure == "receipt" and receipt.completion == "launching" and receipt.request_key and receipt.locator:
        Path("handshake-rejected").touch()
        raise OSError("injected locator receipt failure")
    return write(files, receipt)

def changed_identity_callback(self, **kwargs):
    callback = callback_for(self, **kwargs)
    if failure == "receipt" or not self._keyed_codex(kwargs["invocation"]):
        return callback
    def replace_identity(chunk):
        row = json.loads(chunk)
        if row.get("type") == "thread.started":
            Path("handshake-rejected").touch()
            wrong = b'{"type":"thread.started","thread_id":"unexpected-session"}\n'
            chunk = wrong if failure == "mismatch" else chunk + wrong
        callback(chunk)
    return replace_identity

ProviderExecutor.prepare_invocation = prepare_without_keyed_timeout
ProviderExecutor._build_session_stdout_callback = changed_identity_callback
agent_turns.AgentTurnControl.bind = bind_with_watchdog
agent_turns.write_receipt = fail_locator
'''


@pytest.mark.parametrize("failure", ["receipt", "mismatch", "ambiguous"])
def test_keyed_handshake_rejection_closes_input_and_quiesces_without_timeout(tmp_path, monkeypatch, failure) -> None:
    resumed_thread = failure == "mismatch"
    plan = [_CORRELATED_PLAN["codex"][0]] if resumed_thread else []
    _install(tmp_path, monkeypatch, {"codex": [*plan, {"text": "unexpected append"}]})
    source = _CORRELATED_SOURCE if resumed_thread else _FRESH_CORRELATED_SOURCE
    script = _FAKE_OBSERVATION + _REJECT_KEYED_HANDSHAKE
    script += "from orchestrator.cli import main\nraise SystemExit(main())"
    run = subprocess.run([sys.executable, "-c", script, "run", *fixture(tmp_path, source)],
                         cwd=tmp_path, capture_output=True, text=True, timeout=12,
                         env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
                              "HANDSHAKE_FAILURE": failure})
    expected_code = "provider_exit_nonzero" if resumed_thread else "agent_turn_unresolved"
    assert run.returncode != 0 and f"[{expected_code}]" in run.stderr, run.stderr
    assert (tmp_path / "handshake-rejected").exists()
    assert not (tmp_path / "handshake-watchdog").exists(), "executor left the bridge waiting for prompt input"
    assert len(shim_requests(tmp_path)) == len(plan)
    run_root, _authority, classes, memo = memo_of(tmp_path)
    assert set(turns(memo, classes)) == ({"checked1"} if resumed_thread else set())
    attempt = next(entry for identity, entry in memo.latest_starts.items() if identity.endswith("/ text1"))
    receipt = _receipt(run_root, attempt)
    assert receipt["completion"] == ("not_dispatched" if resumed_thread else "unknown")
    with pytest.raises(ProcessLookupError):
        os.killpg(receipt["pgid"], 0)
