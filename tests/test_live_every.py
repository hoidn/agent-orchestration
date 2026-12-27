"""Periodic visits through checked source execution, managed transports and replay."""

import json
from dataclasses import replace

import pytest

from orchestrator.workflow.evaluated import timing
from tests.test_live_codex import install_live_codex, requests
from tests.test_live_pi import captures, install_live_pi
from tests.test_workflow_evaluated_command_lifecycle import _publish
from tests.workflow_evaluated_timing_helpers import call
from tests.workflow_lisp_closed_program_helpers import build


def program(root, **options):
    return build(root, script(**options), providers={"author": "codex", "pi": "pi"})


def script(*, action='(reviewer (focus) :context ctx)', source=None, interval="100ms", cap=2, monitor="pi"):
    if source is None:
        source = '(provider-result author :prompt (job) :model "gpt-6-luna" :effort "low" :timeout-sec 12)'
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule periodic) (import std/timing :only (VisitOutcome)) (export run)
      (defprompt job (:fills) -> String "Work")
      (defprompt focus (:fills) -> String "Inspect")
      (defworkflow run () -> List[VisitOutcome]
        (let* ((reviewer (agent {monitor} :model "gpt-6-luna" :effort "low")))
          (parallel ((passes (every (ctx work) :interval "{interval}" :max {cap} {action}))
                     (work {source})) passes))))'''


def install(root, patch, **plan):
    install_live_codex(root, patch)
    install_live_pi(root, patch)
    (root / ".orc-live-codex.json").write_text(json.dumps(plan))
    (root / ".orc-live-pi.json").write_text(json.dumps({"terminal": "check"}))


def run(root, patch, *, action=None, capacity=2, source=None, plan=None):
    install(root, patch, **(plan or {}))
    now = 1000
    patch.setattr(timing, "clock", lambda: ("test-boot", now))

    def watch(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_settled":
            if row["ordinal"] < 2:
                now += 100
            else:
                (root / "release").touch()

    checked = program(root, source=source, **({} if action is None else {"action": action}))
    with _publish(root, checked, inputs={}) as authority:
        authority = replace(authority, observer=watch)
        result, errors = call(root, authority, {}, provider_slots=capacity)
        assert errors == [] and result[0] == 0, (errors, result)
        before = authority.memo_path.read_bytes()
        launches = sum(len(path.read_bytes()) for path in root.glob("*jsonl"))
        assert call(root, authority, {}, resume=True, provider_slots=capacity) == (result, [])
        assert authority.memo_path.read_bytes() == before
        assert launches == sum(len(path.read_bytes()) for path in root.glob("*jsonl"))
        return result[1], [json.loads(line) for line in before.splitlines()]


def test_check_idle(tmp_path, monkeypatch):
    visits, rows = run(tmp_path, monkeypatch, plan={"pause": True})
    assert visits == [dict(ordinal=i, slot=i, outcome={"variant": "COMPLETED", "text": "check"})
                      for i in (1, 2)]
    reviews = captures(tmp_path)
    assert len(reviews) == 2 and reviews[0]["path"] == reviews[1]["path"]
    assert all("--no-tools" in launch["argv"] and "--tools" not in launch["argv"] for launch in reviews)
    assert len([row for row in rows if row["record"] == "timing_visit_started"]) == 2


@pytest.mark.parametrize("action", ['(steer work "plain")',
    '(let* ((focus (reviewer (focus) :context ctx))) (steer work focus))'])
def test_steer(tmp_path, monkeypatch, action):
    visits, rows = run(tmp_path, monkeypatch, action=action, plan={"steers": 2})
    assert [v["outcome"] for v in visits] == [{"variant": "ACKNOWLEDGED"}] * 2
    target, = [row["turn"] for row in rows if row["record"] == "live_turn_bound"
               and "branch:work" in row["turn"]["activation"]]
    sent = [row for row in requests(tmp_path) if row["method"] == "turn/steer"]
    assert len(sent) == 2 and all(row["expectedTurnId"] == target["native_turn"] for row in sent)
    assert len({row["clientUserMessageId"] for row in sent}) == 2


def test_busy_tick_and_padded_unicode_result(tmp_path, monkeypatch):
    from hashlib import sha256
    from threading import Event
    from orchestrator.workflow.evaluated import parallel
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    shim = tmp_path / "bin/pi"
    raw = '  "café\\u0021"  '
    shim.write_text(shim.read_text().replace('"text": json.dumps(terminal)', f'"text": {raw!r}'))
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    perform = IntegratedManagedAdapter.perform
    poll = parallel.ParallelCoordinator._poll_elapsed
    skipped = Event()

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now = 1100
        if row["record"] == "live_turn_bound" and "visit[1]" in row["turn"]["activation"]:
            now = 1200
        if row["record"] == "timing_visit_settled":
            if row["ordinal"] == 1:
                now = 1300
            else:
                (tmp_path / "release").touch()

    def observe(writer):
        delay = poll(writer)
        if now == 1200 and any(wake.due_ms == 1300 for wake in writer.elapsed.values()):
            skipped.set()
        return delay

    def hold(adapter, attempt, channel):
        result = perform(adapter, attempt, channel)
        if "visit[1]" in attempt.identity:
            assert skipped.wait(3)
        return result

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", hold)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", observe)
    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and [v["slot"] for v in result[1]] == [1, 3]
        assert [v["outcome"]["text"] for v in result[1]] == ["café!"] * 2
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commits = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        assert all(row["result_digest"] == "sha256:" + sha256(raw.encode()).hexdigest() for row in commits)
        assert all(row["timing_terminal"] == raw for row in commits)
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])
        assert len(captures(tmp_path)) == 2


def test_ordered_monitor_chain(tmp_path, monkeypatch):
    action = '(let* ((first (reviewer (focus) :context ctx))) (reviewer (focus) :context ctx))'
    visits, rows = run(tmp_path, monkeypatch, action=action, plan={"pause": True})
    assert [v["outcome"]["variant"] for v in visits] == ["COMPLETED", "COMPLETED"]
    sessions = captures(tmp_path)
    assert len(sessions) == 4 and len({turn["path"] for turn in sessions}) == 1
    commits = [row for row in rows if row["record"] == "committed" and row["effect_class"] == "agent_turn"]
    assert [row["proof"]["predecessor"] for row in commits] == [None] + [row["identity"] for row in commits[:-1]]
    assert len({row["input_parts"]["visit_snapshot"] for row in commits}) == 2


def test_starved(tmp_path, monkeypatch):
    visits, rows = run(tmp_path, monkeypatch, capacity=1)
    assert visits == []
    assert not (tmp_path / "pi-launches.jsonl").exists()
    assert not any(row["record"] == "timing_visit_started" for row in rows)


def test_failed_source_preserves_sibling(tmp_path, monkeypatch):
    from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch)
    (tmp_path / "source.py").write_text("""import os, sys
from pathlib import Path
if not Path("release").exists():
    sys.exit(4)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("true")
""")
    command = '(command-result source :argv ("python" "source.py") :returns Bool)'
    boundary = ExternalToolBinding(name="source", stable_command=("python", "source.py"), closure=("source.py",))
    saved = '(provider-result author :prompt (job) :model "gpt-6-luna" :effort "low")'
    body = script(source=command, interval="1h").replace(
        '(work ', f'(saved :workspace "saved" {saved}) (work :workspace "work" ')
    (tmp_path / "saved").mkdir()
    (tmp_path / "work").mkdir()
    (tmp_path / "work/source.py").write_bytes((tmp_path / "source.py").read_bytes())
    checked = build(tmp_path, body, providers={"pi": "pi", "author": "codex"}, boundaries={"source": boundary})
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "command_exit_nonzero"
        (tmp_path / "work/release").touch()
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == ((0, []), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len(_records(rows, "timing_timer_opened")) == len(_records(rows, "timing_timer_resumed")) == 1
        assert [row["failed"] for row in _records(rows, "timing_timer_closed")] == [True, False]
        assert sum(row["method"] == "turn/start" for row in requests(tmp_path / "saved")) == 1


def test_tool_enabled_monitor_refused(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch)
    checked = program(tmp_path, monitor="author")
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "live_profile_unsupported"
        assert not list(tmp_path.glob("*jsonl"))


def test_public_cli(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer_cli import cli, memo

    install(tmp_path, monkeypatch, steers=1)
    (tmp_path / "periodic.orc").write_text(script(action='(steer work "focus")', cap=1))
    (tmp_path / "providers.json").write_text('{"pi":"pi","author":"codex"}')
    args = ("run", "periodic.orc", "--source-root", ".", "--provider-slots", "2")
    assert cli(tmp_path, *args, "--chat").returncode != 0
    assert not (tmp_path / "requests.jsonl").exists()
    ran = cli(tmp_path, *args, "--no-chat")
    assert ran.returncode == 0, ran.stderr
    root, rows = memo(tmp_path)
    report = cli(tmp_path, "report", "--run-id", root.name, "--format", "json")
    assert report.returncode == 0, report.stderr
    view = json.loads(report.stdout)["run"]
    timer, = view["timers"]
    assert timer["closed"] and timer["remaining"] == 0
    visit, = timer["visits"]
    assert visit["ordinal"] == 1 and visit["slot"] >= 1 and visit["outcome"] == "ACKNOWLEDGED"
    assert "recovery_gap" not in report.stdout
    before = requests(tmp_path)
    assert cli(tmp_path, "resume", root.name, "--no-chat").returncode == 0
    assert requests(tmp_path) == before and rows == memo(tmp_path)[1]


def test_forged_visit(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError
    from orchestrator.workflow.run_ref.contracts import canonical_sha256

    visits, rows = run(tmp_path, monkeypatch, action='(steer work "focus")', plan={"steers": 2})
    assert len(visits) == 2
    opened, = _records(rows, "timing_timer_opened")
    first = _records(rows, "timing_visit_started")[0]
    first["target"]["attempt"] += 1
    first["digest"] = canonical_sha256([opened, {k: v for k, v in first.items() if k != "digest"}])
    with _publish(tmp_path / "copy", program(tmp_path / "copy", action='(steer work "focus")'), inputs={}) as authority:
        with pytest.raises(MemoError, match="exact open target"):
            _replay(authority, rows)


def test_forged_outcome_and_origin(tmp_path, monkeypatch):
    from copy import deepcopy
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError

    action = '(steer work "plain")'
    _, rows = run(tmp_path, monkeypatch, action=action, plan={"steers": 2})
    with _publish(tmp_path / "copy", program(tmp_path / "copy", action=action), inputs={}) as authority:
        altered = deepcopy(rows)
        _records(altered, "timing_visit_settled")[0]["outcome"] = {"variant": "EXPIRED"}
        with pytest.raises(MemoError, match="outcome lacks matching action"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "live_proposed")[0].pop("timer")
        with pytest.raises(MemoError, match="nonce belongs to a periodic visit"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "timing_timer_opened")[0]["source"] += "1"
        with pytest.raises(MemoError, match="invalid timer anchor or source"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "timing_visit_started")[0]["observation"] += " "
        with pytest.raises(MemoError, match="frozen visit digest"):
            _replay(authority, altered)


@pytest.mark.parametrize("changed", ["digest", "value", "missing", "terminal"])
def test_monitor_commit_evidence(tmp_path, monkeypatch, changed):
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError

    _, rows = run(tmp_path, monkeypatch, plan={"pause": True})
    commit = next(row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn")
    if changed == "digest":
        commit["result_digest"] = "sha256:" + "0" * 64
    elif changed == "missing":
        commit.pop("timing_terminal")
    elif changed == "terminal":
        commit["timing_terminal"] = ' "check" '
    else:
        commit["value"] = "different"
        _records(rows, "timing_visit_ready")[0]["text"] = commit["value"]
        _records(rows, "timing_visit_settled")[0]["outcome"]["text"] = commit["value"]
        _records(rows, "terminal")[0]["value"][0]["outcome"]["text"] = commit["value"]
    with _publish(tmp_path / "copy", program(tmp_path / "copy"), inputs={}) as authority:
        with pytest.raises(MemoError, match="timing terminal"):
            _replay(authority, rows)


def test_unknown_delivery_blocks_join(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, steers=1, steer_response="missing")
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound":
            now += 100

    with _publish(tmp_path, program(tmp_path, action='(steer work "plain")'), inputs={}) as authority:
        authority = replace(authority, observer=advance)
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "live_delivery_uncertain"
        before = requests(tmp_path)
        assert sum(row["method"] == "turn/steer" for row in before) == 1
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert result[0] and errors
        assert requests(tmp_path) == before
        assert "timing_visit_settled" not in authority.memo_path.read_text()


def test_recover_literal_after_monitor_settlement(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch, pause=True)
    action = '(let* ((x (reviewer (focus) :context ctx))) (steer work "plain"))'
    checked = program(tmp_path, action=action, cap=1)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    from orchestrator.workflow.evaluated import parallel
    perform = IntegratedManagedAdapter.perform
    completed = Event()
    done = parallel.ParallelCoordinator._step_done

    def stagger(adapter, attempt, channel):
        outcome = perform(adapter, attempt, channel)
        if "visit[1]" in attempt.identity:
            assert completed.wait(5)
        return outcome

    def delay_source(writer, token, future):
        if token in writer.sources and not completed.is_set():
            # Model a process cut after the source commit but before its closure callback.
            writer.steps[token].running = False
            completed.set()
            return
        return done(writer, token, future)

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_started":
            (tmp_path / "release").touch()
        if row["record"] == "settled" and "visit[1]" in row["identity"]:
            raise Interrupted

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", stagger)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_step_done", delay_source)
    with _publish(tmp_path, checked, inputs={}) as authority:
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        before = requests(tmp_path)
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (result, errors)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        ready, = _records(rows, "timing_visit_ready")
        assert ready["text"] == "plain"
        assert not _records(rows, "live_proposed")
        assert requests(tmp_path) == before and len(captures(tmp_path)) == 1
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])


def test_recovery_after_commit(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()
        if row["record"] == "committed" and row["effect_class"] == "provider":
            raise Interrupted

    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        before = requests(tmp_path)
        now += 500
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (result, errors)
        assert requests(tmp_path) == before and len(captures(tmp_path)) == 1
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len(_records(rows, "timing_timer_opened")) == len(_records(rows, "timing_timer_closed")) == 1
        assert len(_records(rows, "timing_visit_started")) == 1
        assert result[1][0]["outcome"]["variant"] == "COMPLETED"


def test_closure_during_review(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    closed = Event()
    perform = IntegratedManagedAdapter.perform

    def delayed(adapter, attempt, channel):
        outcome = perform(adapter, attempt, channel)
        if attempt.node.get("timing_role") == "monitor":
            (tmp_path / "release").touch()
            assert closed.wait(5)
        return outcome

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_timer_closed":
            closed.set()

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", delayed)
    action = '(let* ((text (reviewer (focus) :context ctx))) (steer work text))'
    with _publish(tmp_path, program(tmp_path, action=action), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and result[1] == [dict(ordinal=1, slot=1, outcome={"variant": "CANCELLED"})]
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len([row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]) == 1
        assert not _records(rows, "live_proposed")
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])
        from orchestrator.workflow.evaluated.memo import MemoError
        from tests.workflow_evaluated_timing_helpers import _replay
        monitor, = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        monitor["value"] = "changed"
        with pytest.raises(MemoError, match="timing terminal"):
            _replay(authority, rows)
        assert len(captures(tmp_path)) == 1


def test_visits(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import agent_turns, parallel
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    poll = parallel.ParallelCoordinator._poll_elapsed
    launch = agent_turns.launch_provider
    failures = []

    def fail_before_dispatch(*args, **kwargs):
        if not failures:
            failures.append(1)
            raise ProviderPerformerError("provider_preparation_failed", "stand-in failed before launch")
        return launch(*args, **kwargs)

    def skip(writer):
        nonlocal now
        delay = poll(writer)
        if now == 1450 and any(wake.due_ms == 1500 for wake in writer.elapsed.values()):
            now = 1500
            return 0
        return delay

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now = 1100
        if row["record"] == "timing_visit_settled" and row["ordinal"] == 1:
            now = 1450
        if row["record"] == "live_turn_bound" and "visit[2]" in row["turn"]["activation"]:
            (tmp_path / "release").touch()

    monkeypatch.setattr(agent_turns, "launch_provider", fail_before_dispatch)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", skip)
    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert [(row["ordinal"], row["slot"]) for row in _records(rows, "timing_visit_started")] == [(1, 1), (2, 5)]
        assert [row["outcome"]["variant"] for row in result[1]] == ["FAILED", "COMPLETED"]
        assert len(captures(tmp_path)) == 1
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])


def test_recovery_gap_and_fixed_anchor(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import parallel
    from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch)
    (tmp_path / "source.py").write_text("""import os, time
from pathlib import Path
until = time.monotonic() + 6
while not Path("release").exists():
    assert time.monotonic() < until
    time.sleep(.01)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("true")
""")
    command = '(command-result source :argv ("python" "source.py") :returns Bool)'
    boundary = ExternalToolBinding(name="source", stable_command=("python", "source.py"), closure=("source.py",))
    checked = build(tmp_path, script(source=command), providers={"pi": "pi"}, boundaries={"source": boundary})
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    poll = parallel.ParallelCoordinator._poll_elapsed

    def advance(row):
        nonlocal now
        if row["record"] == "started" and "branch:work" in row["identity"]:
            now = 1100 if row["attempt"] == 1 else 1500
        if row["record"] == "timing_visit_started" and row["ordinal"] == 1:
            raise Interrupted
        if row["record"] == "timing_visit_settled" and row["ordinal"] == 2:
            (tmp_path / "release").touch()

    def skip(writer):
        nonlocal now
        delay = poll(writer)
        if now == 1450 and any(wake.due_ms == 1500 for wake in writer.elapsed.values()):
            now = 1500
            return 0
        return delay

    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", skip)
    with _publish(tmp_path, checked, inputs={}) as authority:
        authority = replace(authority, observer=advance)
        with pytest.raises(Interrupted):
            call(tmp_path, authority, {}, provider_slots=2)
        now = 1450
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        first, second = _records(rows, "timing_visit_started")
        assert first["slot"] == 1 and second["slot"] == 5
        assert json.loads(second["observation"])["recovery_gap"]
        assert len(_records(rows, "timing_timer_opened")) == 1


def test_retry_during_review(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    reviewing, retried = Event(), Event()
    perform = IntegratedManagedAdapter.perform

    def stagger(adapter, attempt, channel):
        if attempt.node["class"] == "provider" and attempt.ordinal == 1:
            channel.register(1, "first")
            assert reviewing.wait(5)
            raise ProviderPerformerError("provider_exit_nonzero", "first process ended")
        if attempt.node.get("timing_role") == "monitor":
            reviewing.set()
            assert retried.wait(5)
        return perform(adapter, attempt, channel)

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            if row["turn"]["attempt"] == 1:
                now += 100
            else:
                retried.set()
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()

    from orchestrator.workflow.evaluated import retry
    # The first attempt is an in-process stand-in with no child to reap.
    monkeypatch.setattr(retry, "_process_may_live", lambda *_: False)
    monkeypatch.setattr(IntegratedManagedAdapter, "perform", stagger)
    action = '(let* ((text (reviewer (focus) :context ctx))) (steer work text))'
    with _publish(tmp_path, program(tmp_path, action=action), inputs={}) as authority:
        authority = replace(authority, observer=advance, max_retries=1, retry_delay_ms=0)
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert errors == [] and result[1] == [dict(ordinal=1, slot=1, outcome={"variant": "EXPIRED"})]
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert _records(rows, "timing_visit_started")[0]["target"]["native_turn"] == "first"
        assert not _records(rows, "live_proposed")
        assert len(_records(rows, "timing_timer_opened")) == 1


@pytest.mark.parametrize("lost_ack", [False, True])
def test_targets(tmp_path, monkeypatch, lost_ack):
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch)
    for directory in ("one", "two"):
        (tmp_path / directory).mkdir()
        plan = {"steers": 1}
        if lost_ack and directory == "two":
            plan.update(steer_response="missing", pause_terminal=True)
        (tmp_path / directory / ".orc-live-codex.json").write_text(json.dumps(plan))
    body = script(action='(steer work "focus")', cap=1)
    body = body.replace('(defworkflow run ()', '(defproc child ()')
    body = body[:-1] + '''(defworkflow run () -> List[VisitOutcome]
        (parallel ((left :workspace "one" (child)) (right :workspace "two" (child))) left)))'''
    checked = build(tmp_path, body, providers={"pi": "pi", "author": "codex"})
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    targets = []

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound":
            targets.append(row["turn"]["native_turn"])
            if len(targets) == 2:
                now += 100
        if row["record"] == "committed" and "branch:left" in row["identity"] and row["effect_class"] == "provider":
            (tmp_path / "two/release").touch()

    with _publish(tmp_path, checked, inputs={}) as authority:
        active = replace(authority, observer=advance)
        if lost_ack:
            from orchestrator.workflow.evaluated.live_routing import Routes
            from tests.workflow_evaluated_timing_helpers import Interrupted

            record = Routes._record

            def cut(routes, target, nonce, disposition, evidence=None):
                if disposition == "uncertain" and "branch:right" in target.activation:
                    raise Interrupted
                return record(routes, target, nonce, disposition, evidence)

            with monkeypatch.context() as interruption:
                interruption.setattr(Routes, "_record", cut)
                with pytest.raises(Interrupted):
                    call(tmp_path, active, {}, provider_slots=2)
        else:
            result, errors = call(tmp_path, active, {}, provider_slots=2)
            assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        offers = _records(rows, "live_proposed")
        assert len(set(targets)) == len(offers) == 2
        assert {row["turn"]["native_turn"] for row in offers} == set(targets)
        for directory in ("one", "two"):
            sent, = [row for row in requests(tmp_path / directory) if row["method"] == "turn/steer"]
            native, = [row for row in requests(tmp_path / directory) if row["method"] == "turn/start"]
            assert sent["expectedTurnId"] == native["turn"]
            label = {"one": "left", "two": "right"}[directory]
            offer, = [row for row in offers if f"branch:{label}" in row["turn"]["activation"]]
            assert offer["turn"]["native_turn"] == native["turn"]
        before = [requests(tmp_path / directory) for directory in ("one", "two")]
        resumed, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        if lost_ack:
            assert resumed[0] and errors
            assert not _records(rows, "terminal")
            decisions = _records(rows, "live_decision")
            assert [row["disposition"] for row in decisions if "branch:right" in row["turn"]["activation"]] == ["offered"]
            assert any(row["disposition"] == "acknowledged" for row in decisions)
            assert any(row["record"] == "committed" and "branch:left" in row["identity"] for row in rows)
        else:
            assert (resumed, errors) == (result, [])
        assert before == [requests(tmp_path / directory) for directory in ("one", "two")]
