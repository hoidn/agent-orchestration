"""Checked when-ready programs through the writer, recovery and public CLI."""

import pytest

from tests.workflow_evaluated_timing_helpers import exercise


def test_release(tmp_path):
    t = exercise(tmp_path, "release")
    assert t["decisions"] == [False, False, True]
    assert t["predicate_bytes"] == t["captures"]
    assert t["sibling_progress"] and t["publish_counts"] == [0, 0, 1]
    assert t["build_counts"] == [0, 0, 1] and t["argument_reads"] == 1
    assert t["positive_commit"] in t["publish_dependencies"]
    assert t["replay_calls"] == 0


def test_guard_scope(tmp_path):
    t = exercise(tmp_path, "discarded_result")
    assert t["body_finished_before_next"] and t["omitted_release_refused"]
    for site in ("zero_arg_helper", "inside_group", "result_consumer"):
        assert t["release"] in t[site]
    for site in ("sibling", "after_discard", "unrelated_join"):
        assert t["release"] not in t[site]


def test_body_is_not_the_predicate(tmp_path):
    t = exercise(tmp_path, "body_false")
    assert t["result"] is False and t["attempts"] == t["body_entries"] == 1
    assert exercise(tmp_path / "untaken", "untaken")["snapshots_and_launches"] == []
    assert exercise(tmp_path / "failure", "body_failure")["repolls"] == 0


@pytest.mark.parametrize("blocked_scenario", [
    "cancel", "exhaust", "missing", "malformed", "unsafe", "oversized",
    "used", "tools", "aliased", "ordinal_gap", "forged_digest",
])
def test_held(tmp_path, blocked_scenario):
    assert exercise(tmp_path, blocked_scenario)["publish_count"] == 0


@pytest.mark.parametrize("order,count", [("guard_first", 0), ("guard_last", 1)])
def test_operand_order(tmp_path, order, count):
    assert exercise(tmp_path, order)["h_before_release"] == count


def test_padded_boolean_preserves_terminal_bytes(tmp_path, monkeypatch):
    from hashlib import sha256
    import json
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, count, _records

    boundaries = install(tmp_path, monkeypatch, [True])
    shim = tmp_path / "bin/pi"
    shim.write_text(shim.read_text().replace('"text": json.dumps(terminal)', '"text": "  true  "'))
    checked = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, checked, inputs=inputs) as authority:
        result, errors = call(tmp_path, authority, inputs)
        assert errors == [] and result == (0, False)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commit, = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        assert commit["result_digest"] == "sha256:" + sha256(b"  true  ").hexdigest()
        assert commit["timing_terminal"] == "  true  "
        assert call(tmp_path, authority, inputs, resume=True) == (result, [])
        assert count(tmp_path, "publish") == 1


def test_canonical_guard_history_without_terminal_field(tmp_path, monkeypatch):
    import json
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, _records, _replay

    boundaries = install(tmp_path, monkeypatch, [True])
    checked = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, checked, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commit, = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        commit.pop("timing_terminal")
        assert _replay(authority, rows).terminal.data["value"] is False



@pytest.mark.parametrize("shared", [False, True], ids=["dedicated-reviewer", "shared-lead"])
def test_when_ready_in_lead_scope_requires_distinct_reviewer(tmp_path, monkeypatch, shared):
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    from tests.workflow_evaluated_timing_helpers import AGENT, GUARD, _publish, build, call, captures, install, source

    boundaries = install(tmp_path, monkeypatch, [False, True])
    lead = "reviewer" if shared else "lead"
    scoped = source(f"(let* ((lead {AGENT})) (with-lead {lead} {GUARD}))")
    if shared:
        with pytest.raises(LispFrontendCompileError) as failure:
            build(tmp_path, scoped, providers={"pi": "pi"}, boundaries=boundaries)
        assert any(item.code == "timing_ownership" for item in failure.value.diagnostics)
        assert not (tmp_path / "pi-launches.jsonl").exists()
        return
    checked = build(tmp_path, scoped, providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, checked, inputs=inputs) as authority:
        result, errors = call(tmp_path, authority, inputs)
        assert errors == [] and result == (0, False), (result, errors)
        memo = authority.memo_path.read_bytes()
        assert len(captures(tmp_path)) == 2
        assert call(tmp_path, authority, inputs, resume=True) == (result, [])
        assert authority.memo_path.read_bytes() == memo and len(captures(tmp_path)) == 2


def test_guard_timeout_reaches_process_deadline(tmp_path, monkeypatch):
    from orchestrator.providers.executor import ProviderExecutor
    from tests.workflow_evaluated_timing_helpers import GUARD, _publish, build, call, install, source

    boundaries = install(tmp_path, monkeypatch, [True])
    checked = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    wait = ProviderExecutor._wait_for_controlled_process
    timeouts = []

    def observe(executor, *, process, control, timeout_sec):
        timeouts.append(timeout_sec)
        return wait(executor, process=process, control=control, timeout_sec=timeout_sec)

    monkeypatch.setattr(ProviderExecutor, "_wait_for_controlled_process", observe)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, checked, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
    assert timeouts == [600]


def test_public_cli_and_history(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer_cli import cli, memo
    from tests.workflow_evaluated_timing_helpers import install, source, CHECK, captures
    from orchestrator.workflow.evaluated.live_sessions import project

    install(tmp_path, monkeypatch, [False, True])
    guard = CHECK.replace("((path guide))", "(guide)")
    source_text = source(f"(when-ready {guard} false)").split("(defproc path", 1)[0]
    source_text += f'''(defworkflow run ((guide Guide)) -> Bool
            (let* ((reviewer (agent pi :model "gpt-6-luna" :effort "low")))
              (when-ready {guard} false))))'''
    (tmp_path / "live.orc").write_text(source_text)
    (tmp_path / "providers.json").write_text('{"pi":"pi"}')
    args = ("run", "live.orc", "--source-root", ".", "--input", "guide=out/public/guide", "--provider-slots", "1")
    refused = cli(tmp_path, *args, "--chat")
    assert refused.returncode != 0 and not (tmp_path / "pi-launches.jsonl").exists()
    ran = cli(tmp_path, *args, "--no-chat")
    assert ran.returncode == 0, ran.stderr
    run, rows = memo(tmp_path)
    report = cli(tmp_path, "report", "--run-id", run.name, "--format", "json")
    assert report.returncode == 0, report.stderr
    import json
    view = json.loads(report.stdout)["run"]
    wait, = view["waits"]
    assert wait["last_decision"] is True and wait["remaining"] == 0
    assert wait["deadline_ms"] is None and len(captures(tmp_path)) == 2
    assert "guide1" not in report.stdout and "Z3VpZGUx" not in report.stdout
    assert project(run).controls["waits"] == view["waits"]
    assert not any(turn["actions"] for turn in view["live"]["turns"])
    assert cli(tmp_path, "resume", run.name, "--no-chat").returncode == 0
    assert rows == memo(tmp_path)[1] and len(captures(tmp_path)) == 2


def test_bounded_evidence(tmp_path):
    from contextlib import closing
    from orchestrator._common.safe_tree import SafeTreeRejectionError
    from orchestrator.workflow.workspace_files import WorkspaceFiles
    from orchestrator.workflow.evaluated.wait_evidence import capture

    (tmp_path / "first").write_bytes(b"a" * 8192)
    (tmp_path / "second").write_bytes(b"b" * 8192)
    (tmp_path / "link").symlink_to("missing")
    with closing(WorkspaceFiles(tmp_path)) as files:
        root = files.root_fd
        assert capture(root, ("first", "missing", "second")) == (b"a" * 8192, None, b"b" * 8192)
        for paths in (("first", "second", "first"), ("link",), ("first/child",), (".",)):
            with pytest.raises((SafeTreeRejectionError, ValueError)):
                capture(root, paths)


def test_nested_releases(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import AGENT, CHECK, install, source, build, _publish, call, _records
    import json

    boundaries = install(tmp_path, monkeypatch, [True, True])
    inner = CHECK.replace("reviewer", "second")
    body = f'''(when-ready {CHECK}
      (let* ((second {AGENT}) (ignored (when-ready {inner} (h))))
        (publish (build-docs))))'''
    program = build(tmp_path, source(body), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        outer, nested = [row["activation"] for row in _records(rows, "timing_decided")]
        commits = _records(rows, "committed")
        by_name = {name: next(row for row in commits if "procedure:live::" + name in row["identity"])
                   for name in ("h", "publish", "build-docs")}
        assert {outer, nested} <= set(by_name["h"]["depends_on"])
        for name in ("publish", "build-docs"):
            assert outer in by_name[name]["depends_on"] and nested not in by_name[name]["depends_on"]
        assert call(tmp_path, authority, inputs, resume=True) == ((0, False), [])


def test_overdue_negative_and_missing_recovery(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, _records, GUARD, Interrupted
    from orchestrator.workflow.evaluated import timing, views
    from orchestrator.workflow.evaluated.live_sessions import project
    from dataclasses import replace
    import json

    boundaries = install(tmp_path, monkeypatch, [True])
    program = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    (tmp_path / inputs["guide"]).unlink()
    monkeypatch.setattr(timing, "clock", lambda: ("boot", 100))
    with _publish(tmp_path, program, inputs=inputs) as authority:
        def interrupt(row):
            if row["record"] == "timing_decided":
                raise Interrupted
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=interrupt), inputs)
        wait, = views.load_evaluated_view(authority.run_root)["waits"]
        assert wait["last_decision"] == "missing" and wait["deadline_ms"] == 105 and wait["remaining"] == 2
        assert project(authority.run_root).controls["waits"] == [wait]
        (tmp_path / inputs["guide"]).write_text("appeared")
        monkeypatch.setattr(timing, "clock", lambda: ("boot", 10000))
        assert call(tmp_path, authority, inputs, resume=True) == ((0, False), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len(_records(rows, "timing_woken")) == 1
        assert [row["value"] for row in _records(rows, "timing_decided")] == [None, True]


def test_private_sibling_file_refused(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, GUARD
    from orchestrator.workflow.pure_expr import PureExprEvaluationError

    boundaries = install(tmp_path, monkeypatch, [True])
    (tmp_path / "out/private").write_text("private")
    program = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/private"}
    with pytest.raises(PureExprEvaluationError), _publish(tmp_path, program, inputs=inputs):
        pytest.fail("private path reached launch")
    assert not (tmp_path / "pi-launches.jsonl").exists()
    assert not (tmp_path / "calls").read_bytes()



@pytest.mark.parametrize("stage", ["timing_reserved", "live_turn_reserved", "committed", "settled"])
def test_recover_inside_one_check(tmp_path, monkeypatch, stage):
    from dataclasses import replace
    from tests.workflow_evaluated_timing_helpers import (
        install, source, build, _publish, call, GUARD, Interrupted, captures, count, _records,
    )
    import json

    boundaries = install(tmp_path, monkeypatch, [True])
    program = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}

    def interrupt(row):
        if row["record"] == stage and (stage != "committed" or row["effect_class"] == "agent_turn"):
            raise Interrupted

    with _publish(tmp_path, program, inputs=inputs) as authority:
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=interrupt), inputs)
        (tmp_path / inputs["guide"]).write_text("replaced")
        assert call(tmp_path, authority, inputs, resume=True) == ((0, False), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        for record in ("timing_reserved", "timing_captured", "timing_decided"):
            assert len(_records(rows, record)) == 1
        assert len(captures(tmp_path)) == count(tmp_path, "publish") == 1


def test_edit_reuses_only_the_checked_release(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import rebase
    from orchestrator.workflow.evaluated.memo import MemoError
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, captures

    boundaries = install(tmp_path, monkeypatch, [True])
    inputs = {"guide": "out/public/guide"}
    program = build(tmp_path, source(f"(let* ((x {GUARD})) false)"), providers={"pi": "pi"}, boundaries=boundaries)
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        (tmp_path / inputs["guide"]).write_text("new guide")
        candidate = build(tmp_path, source(f"(let* ((x {GUARD})) true)"), providers={"pi": "pi"},
                          boundaries=boundaries)
        plan = rebase.compute_plan(authority, candidate, inputs, workspace=tmp_path, provider_io=None)
        assert not plan.cancelled
        changed = build(tmp_path, source(f"(let* ((x {GUARD})) false)".replace("Ready?", "Other?")), providers={"pi": "pi"},
                        boundaries=boundaries)
        with pytest.raises((rebase.PlanRefusal, MemoError)):
            rebase.compute_plan(authority, changed, inputs, workspace=tmp_path, provider_io=None)
        assert len(captures(tmp_path)) == 1


def test_reject_tool_use_in_reviewer(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, count

    boundaries = install(tmp_path, monkeypatch, [True])
    shim = tmp_path / "bin/pi"
    shim.write_text(shim.read_text().replace("    pause(plan)", '    session.tool(plan, "foreign")'))
    inputs = {"guide": "out/public/guide"}
    program = build(tmp_path, source(GUARD), providers={"pi": "pi"}, boundaries=boundaries)
    with _publish(tmp_path, program, inputs=inputs) as authority:
        result, errors = call(tmp_path, authority, inputs)
        assert result[0] != 0 and errors
        assert count(tmp_path, "publish") == count(tmp_path, "build") == 0
        assert "timing_decided" not in authority.memo_path.read_text()


@pytest.mark.parametrize("arm", ["(if true {} false)", "(if false true {})"])
def test_conditional_guard_dispatch(tmp_path, monkeypatch, arm):
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, count, captures

    boundaries = install(tmp_path, monkeypatch, [False, True])
    body = f"(f {arm.format(GUARD)} (h))"
    program = build(tmp_path, source(body), providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        assert len(captures(tmp_path)) == 2
        assert [count(tmp_path, name) for name in ("read", "build", "publish", "h")] == [1, 1, 1, 1]
        assert call(tmp_path, authority, inputs, resume=True) == ((0, False), [])


@pytest.mark.parametrize("mutation", ["locator", "end_line", "turn_id"])
def test_reject_discontinuous_predicate_history(tmp_path, monkeypatch, mutation):
    import json
    from orchestrator.workflow.evaluated.memo import MemoError
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, GUARD, _replay, _records

    boundaries = install(tmp_path, monkeypatch, [False, True])
    program = build(tmp_path, source(GUARD.replace("(publish (build-docs))", "false")),
                    providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert _replay(authority, rows).raw == authority.memo_path.read_bytes()
        first, second = [row["proof"] for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        if mutation == "locator":
            locator = second["locator"]
            second["locator"] = locator[:-1] + ("0" if locator[-1] != "0" else "1")
        else:
            second["position"][mutation] = first["position"][mutation]
            if mutation == "turn_id":
                bound = _records(rows, "live_turn_bound")[-1]
                bound["turn"]["native_turn"] = second["position"][mutation]
                reserved = _records(rows, "live_turn_reserved")[-1]
                _records(rows, "live_turn_closed")[-1]["history_digest"] = canonical_sha256(
                    [canonical_sha256([None, reserved]), bound])
        _records(rows, "timing_decided")[-1]["receipt"] = canonical_sha256(second)
        with pytest.raises(MemoError, match="predicate.*native predecessor"):
            _replay(authority, rows)


def test_same_type_local_return_cannot_skip_guard(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import install, source, build, _publish, call, count, captures

    boundaries = install(tmp_path, monkeypatch, [True])
    body = '''(take (if true
      (when-ready (reviewer "Ready?" :show ((path guide)) :every "5ms" :max 2)
        (let* ((x (build-docs))) guide))
      guide))'''
    text = source(body).replace("(defworkflow run", '(defproc take ((g Guide)) -> Bool (h)) (defworkflow run')
    program = build(tmp_path, text, providers={"pi": "pi"}, boundaries=boundaries)
    inputs = {"guide": "out/public/guide"}
    with _publish(tmp_path, program, inputs=inputs) as authority:
        assert call(tmp_path, authority, inputs) == ((0, False), [])
        assert len(captures(tmp_path)) == count(tmp_path, "build") == count(tmp_path, "h") == 1
