"""Combined live workflow through the public terminal, durable writer and provider stand-ins."""

import json
import os
import re
import signal

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.run_lock import run_writer_active
from orchestrator.workflow.evaluated.effect_inputs import _resolve_provider_effect_input
from orchestrator.workflow.evaluated.live_edit import preview_plan
from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
from orchestrator.workflow.evaluated.live_sessions import SelectionError, _inspection, project, resolve
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from tests.test_dashboard_terminal import _hang_up
from tests.test_live_cli import (
    LEAD, _assert_fresh_managed_retry, _assert_managed_failure_artifacts, _assert_managed_inputs_before_failure,
    answer, full_report, poll, question, replay, rows, run_dir, send, setup, wait, worker,
)
from tests.test_live_codex import requests
from tests.test_live_editor import _editor
from tests.test_live_join import executor_pid, joined, launching
from tests.test_live_pi import captures
from tests.test_workflow_evaluated_observer_cli import cli, environment


OLD = b'"Prepare {text}"'
NEW = b'"Publish {text}"'
RESULT = '  {"text": "guide", "items": [1, 2]}  '
GUIDE = "out/public/guide"
ARGS = ("run", "live.orc", "--source-root", ".", "--input", f"guide={GUIDE}", "--editable",
        "--max-retries", "1", "--retry-delay", "0", "--provider-slots", "4")
WORK = '(provider-result worker :prompt (work) :model "gpt-6-luna" :effort "low")'
SOURCE = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule live) (import std/timing :only (when-ready VisitOutcome)) (export run)
  (defpath Guide :kind relpath :under "out/public" :must-exist false)
  (defprompt work (:fills) -> String "Work")
  (defprompt focus (:fills) -> String "Review")
  (defprompt publish (:fills (text :text)) {OLD.decode()})
  (defworkflow run ((guide Guide)) -> String
    (let* ((lead {LEAD}) (reviewer {LEAD})
           (joined
            (with-lead lead
              (parallel
                ((draft :workspace "draft" (expose {WORK}))
                 (checks :workspace "checks" {WORK})
                 (gate :workspace "gate"
                   (let* ((checker {LEAD}))
                     (when-ready (checker "Ready?" :show (guide) :every "200ms" :max 2) "released")))
                 (reviews (every (ctx draft) :interval "100ms" :max 1
                            (let* ((text (reviewer (focus) :context ctx))) (steer draft text)))))
                (string/concat draft (string/concat checks gate))))))
      (provider-result worker :prompt (publish :text joined) :model "gpt-6-luna" :effort "low"))))
'''

# Only the detached writer reads the elapsed-clock fixture or stops at W5.
WRITER_HOOK = '''
import sys

if "from orchestrator.cli.commands.join import _executor" in " ".join(sys.orig_argv):
    import os
    from pathlib import Path
    import signal
    from orchestrator.workflow.evaluated import timing, views

    control = Path(os.environ["ORC_LIFECYCLE_TEST"])
    timing.clock = lambda: ("test-boot", int((control / "tick").read_text()))
    real_publish = views.publish_evaluated_view

    def publish(authority, entry, **kwargs):
        if entry.data["record"] == "rebased":
            (control / "W5").touch()
            signal.pause()
        return real_publish(authority, entry, **kwargs)

    views.publish_evaluated_view = publish
'''


def _tick(control, elapsed):
    update = control / "next-tick"
    update.write_text(str(elapsed))
    update.replace(control / "tick")


def _script(root, monkeypatch):
    setup(
        root, monkeypatch, terminal="review", ready="reviewing", wait_for="release-review", hold_timeout=45,
        responders={
            "draft": {"fresh": {"terminal": answer("draft"), "target_branch": "draft",
                                "ready": "leading", "wait_for": "release-lead"}},
            "checks": {"continued": {"terminal": {"variant": "Pass"}, "count": 0,
                                     "ready": "passing", "wait_for": "release-lead"}},
        },
    )
    worker(root / "draft", requests=["ask"], arguments=question("draft"), steers=1,
           user_start="paired", steer_start="paired", failure="overload", pause_terminal="first", hold_timeout=45)
    worker(root / "checks", requests=["ask"], arguments=question("checks"),
           wait_for="../leading", result="checked", hold_timeout=45)
    (root / "gate").mkdir()
    (root / "gate/.orc-live-pi.json").write_text(json.dumps({"terminal": True}))
    worker(root, exec_text=RESULT)
    (root / "live.orc").write_text(SOURCE)
    _editor(root, monkeypatch)
    monkeypatch.setenv("TMPDIR", str(root.parent))
    (root / "original").write_bytes(OLD)
    (root / "saved").write_bytes(NEW)
    control = root.parent / "control"
    control.mkdir()
    (control / "sitecustomize.py").write_text(WRITER_HOOK)
    _tick(control, 1000)
    return control


def _events(run, record, **match):
    return [row for row in rows(run) if row["record"] == record
            and all(row.get(key) == value for key, value in match.items())]


def _visit_and_retry(root, control, run):
    wait((root / "leading").is_file)
    wait(lambda: len(_events(run, "live_request_opened")) == 2)
    first, = [row["turn"] for row in _events(run, "live_turn_bound")
              if "branch:draft" in row["turn"]["activation"]]
    missing, = wait(lambda: _events(run, "timing_decided"))
    assert missing["value"] is None
    wait(lambda: _events(run, "timing_timer_opened"))
    worker(root / "draft", pause="retry", result="drafted", hold_timeout=45)
    _tick(control, 1100)
    wait((root / "reviewing").is_file)
    visit, = _events(run, "timing_visit_started")
    assert visit["target"] == first
    (root / "release-lead").touch()
    wait((root / "draft/first-ready").is_file)
    assert not _events(run, "timing_visit_settled")
    (root / "draft/first-release").touch()
    retry, = wait(lambda: [row["turn"] for row in _events(run, "live_turn_bound")
                           if row["turn"]["activation"] == first["activation"] and row["turn"]["attempt"] == 2])
    wait((root / "draft/retry-ready").is_file)
    failure, = _events(run, "failed", identity=first["activation"])
    closed, = _events(run, "live_turn_closed", activation=first["activation"], attempt=1)
    assert failure["code"] == "provider_exit_nonzero" and failure["retry_at"] > 0
    journal = rows(run)
    assert journal.index(closed) < journal.index(failure)
    wire = requests(root / "draft")
    starts = [row for row in wire if row["method"] == "turn/start"]
    _assert_fresh_managed_retry(journal, first, failure, wire, starts)
    _assert_managed_inputs_before_failure(journal, first, closed, scoped=True)
    _assert_managed_failure_artifacts(run, journal, failure, wire)
    assert not _events(run, "timing_visit_settled")
    return first, retry


def _terminal_command(operator, command, marker):
    offset = len(operator.output)
    operator.write(command + b"\n")
    return _terminal_reply(operator, offset, marker)


def _terminal_reply(operator, offset, marker):
    def ready():
        out = operator.output[offset:]
        _, found, rest = out.partition(marker)
        return out if found and b"\r\n> " in rest else None

    return wait(ready)


def _rejoin_and_hold(root, run, operator, failed, first):
    operator.wait_for(b"> ")
    initial = _terminal_command(operator, b"refresh", b"provider_exit_nonzero")
    assert failed.key.encode() in initial and b"attempt 1" in initial and b"failed" in initial
    assert "reply · acknowledged".encode() in initial and "steer · acknowledged".encode() in initial
    _terminal_command(operator, b"exchange", b"Exchange unavailable")
    reservations = _events(run, "live_turn_reserved")
    service, = [row for row in reservations if (row.get("anchor") or {}).get("turn") == first]
    service_node, = [node for node in project(run).nodes
                     if node.identity == service["activation"] and node.kind == "attempt"]
    _terminal_command(operator, b"select " + service_node.key.encode(), b"exchange")
    exchange = _terminal_command(operator, b"exchange", b"Exchange verified")
    assert service_node.exchange_digest and service_node.result_digest.encode() in exchange
    (root / "release-review").touch()
    expired, = wait(lambda: _events(run, "timing_visit_settled"))
    assert expired["outcome"] == {"variant": "EXPIRED"}
    ready, = _events(run, "timing_visit_ready")
    assert ready["ordinal"] == expired["ordinal"] == 1
    selected, = [node for node in project(run, workspace=root).nodes if node.selected_bytes == OLD]
    _terminal_command(operator, b"expressions", selected.key.encode())
    _terminal_command(operator, b"select " + selected.key.encode(), b"Edit expression")
    _terminal_command(operator, b"edit", b"Private preview")
    draining = _terminal_command(operator, b"propose", b"draining")
    assert b"admitted group" in draining
    assert not (root / "requests.jsonl").exists()
    return selected, len(operator.output)


def _settle_group(root, control, run):
    live = poll(root, run, lambda live: any("answer" in request["actions"] and request["generation"] == 1
                                             for request in live["requests"]))
    request, = [row for row in live["requests"] if row["questions"][0]["id"] == "checks"]
    assert request["generation"] == 1 and "answer" in request["actions"]
    assert send(root, run, "answer", request["key"], answer("checks"))["disposition"] == "won"
    (root / "draft/retry-release").touch()
    (root / GUIDE).parent.mkdir(parents=True)
    (root / GUIDE).write_text("ready")
    _tick(control, 1200)


def _checked_candidate(root, run, selected, preview):
    with _inspection(run, root, edits=True) as (capture, view):
        original, = capture.prefix.frontiers
        candidate, plan = preview_plan(capture, root, selected, NEW,
                                       adapter=IntegratedManagedAdapter())
        updated, = plan.reuse.frontiers
        kept = {entry.data["identity"]: entry for entry in plan.kept}
        base = capture.authority.source_bundle.revision
        assert view.revision == capture.authority.program.digest
        assert plan.record == "rebased" and plan.cut is None
        assert capture.snapshot.active_commits == kept and len(kept) == 9
    assert preview.count(b"Kept ") == len(kept)
    for key, entry in kept.items():
        assert f"Kept {key} · attempt {entry.data['attempt']}".encode() in preview
    digests = f"Source {candidate.bundle.revision} · program {candidate.program.digest}"
    assert digests.encode() in preview
    assert candidate.bundle.sources[root / "live.orc"] == SOURCE.encode().replace(OLD, NEW, 1)
    return base, candidate, kept, original, updated


def _kill_after_confirm(control, run, operator, child, preview):
    token, = re.findall(rb"confirm (edit-[0-9a-f]{64})", preview)
    prefix = (run / "memo.jsonl").read_bytes()
    offset = len(operator.output)
    operator.write(b"confirm " + token + b"\n")
    marker = control / "W5"
    wait(lambda: marker.is_file() or not run_writer_active(run))
    assert marker.is_file(), "confirmed edit did not reach durable publication"
    _terminal_reply(operator, offset, b"confirming")
    os.kill(child, signal.SIGKILL)
    assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == -signal.SIGKILL
    assert not run_writer_active(run)
    published = (run / "memo.jsonl").read_bytes()
    assert published.startswith(prefix) and published[len(prefix):].count(b"\n") == 1
    changed, = _events(run, "rebased")
    assert changed["from_offset"] is None
    _terminal_reply(operator, offset, b"writer connection lost")
    _terminal_command(operator, b"confirm " + token, b"no attached edit proposal")
    return changed


def _assert_drained(root, run, first, retry):
    journal = rows(run)
    proposals = _events(run, "live_proposed")
    handoff, = _events(run, "live_handoff")
    assert {(row["action"], row["turn"]["native_turn"]) for row in proposals} == {
        ("reply", first["native_turn"]), ("steer", first["native_turn"]), ("reply", handoff["turn"]["native_turn"]),
    }
    assert len(proposals) == 3
    assert all(row["turn"] != retry for row in proposals)
    decisions = _events(run, "live_decision", disposition="acknowledged")
    assert {row["nonce"] for row in decisions} == {row["nonce"] for row in proposals}
    assert [row["value"] for row in _events(run, "timing_decided")] == [None, True]
    assert len(_events(run, "timing_woken")) == len(_events(run, "timing_timer_closed")) == 1
    closed, = _events(run, "live_scope_closed")
    assert journal[-1] == closed
    assert not (root / "requests.jsonl").exists()
    draft = [row["method"] for row in requests(root / "draft")]
    assert draft[:2] == draft[-2:] == ["thread/start", "turn/start"]
    assert sorted(draft[2:-2]) == ["reply", "turn/steer"]
    assert [row["method"] for row in requests(root / "checks")] == ["thread/start", "turn/start", "reply"]
    pi = captures(root)
    assert len(pi) == 4
    services = [row for row in pi if row["questions"]]
    assert [row["questions"][0]["id"] for row in services] == ["draft", "checks"]
    first_service, second_service = services
    assert first_service["path"] == second_service["path"]
    assert "--session" not in first_service["argv"] and "--session" in second_service["argv"]


def _assert_published(root, run, changed, base, candidate, kept, selected, failed, first):
    assert (changed["parent_source_revision"], changed["source_revision"], changed["program_digest"]) == (
        base, candidate.bundle.revision, candidate.program.digest)
    with _inspection(run, root) as (capture, view):
        assert capture.authority.source_bundle == candidate.bundle
        assert capture.authority.source_bundle.program_digest == view.revision == candidate.program.digest
        assert capture.snapshot.active_commits == kept
        assert capture.authority.program_at(failed.start_offset).digest == first["revision"]
        assert resolve(run, failed.key, "inspect").result_path == failed.result_path
    with pytest.raises(SelectionError) as refused:
        resolve(run, selected.key, "edit", workspace=root)
    assert refused.value.code == "selection_absent"
    assert not (root / "requests.jsonl").exists()


def _assert_finished(root, run, kept, original, updated, candidate, first):
    launch, = requests(root)
    assert launch["method"] == "exec"
    assert launch["has_bundle"] is False
    effects = [node for node in _ast_nodes(candidate.program.tree["body"])
               if node.get("class") in {"provider", "agent_turn"}]
    text_nodes = [node for node in effects if node.get("result_mode") == "text"]
    checked_nodes = [node for node in effects if node.get("result_mode") == "checked"]
    text_node, = text_nodes
    assert len(checked_nodes) == 4
    assert text_node["site"] == updated.node["site"] and "contract" not in text_node
    assert all("contract" in node for node in checked_nodes)
    started, = _events(run, "started", identity=updated.identity)
    assert started["attempt"] == 1
    assert not _events(run, "live_turn_reserved", activation=updated.identity)
    journal = rows(run)
    scope_closed, = _events(run, "live_scope_closed")
    assert journal.index(scope_closed) < journal.index(started)
    with _inspection(run, root) as (capture, _):
        commits = capture.snapshot.active_commits
        assert {key: commits[key] for key in kept} == kept and len(commits) == len(kept) + 1
        final = commits[updated.identity]
        assert capture.authority.program_at(final.offset).digest == candidate.program.digest
        assert updated.node["result_mode"] == "text" and "contract" not in updated.node
        assert capture.authority.program_at(kept[first["activation"]].offset).digest == first["revision"]
        digests = []
        for frontier in (original, updated):
            rendered = _resolve_provider_effect_input(
                capture.authority, frontier.node, frontier.operands, frontier.identity, root, frontier.reader,
                final, final.data["result_path"], None)
            digests.append(rendered.input_parts)
    previous, checked = digests
    assert previous["prompt"] != checked["prompt"]
    assert started["input_parts"]["prompt"] == checked["prompt"] == launch["sent"]
    assert started["input_parts"]["values"] == checked["values"] == previous["values"]
    assert updated.operands[0].json_value() == "draftedcheckedreleased"
    assert final.data["value"] == RESULT
    assert not (run / final.data["result_path"]).exists()
    assert final.data["result_digest"] == canonical_sha256(RESULT)
    terminal, = _events(run, "terminal")
    assert terminal["value"] == RESULT


def _usage(root, run):
    report = full_report(root, run)
    by_id = {step["identity"]: step["usage"] for step in report["steps"] if "usage" in step}
    services = [by_id[row["activation"]] for row in _events(run, "live_turn_reserved") if row.get("anchor")]
    first, second = services
    for use, tokens in ((first, (6, 2, 4)), (second, (3, 1, 2))):
        assert use["attempts"] == 1 and not use["partial"] and use["cost_usd"] > 0
        assert use["tokens"] == dict(zip(("input", "output", "cache_read", "cache_write"), (*tokens, 0), strict=True))
    assert sum(step["partial"] for step in by_id.values()) == 1
    total = report["run"]["usage"]
    assert total["attempts"] == sum(step["attempts"] for step in by_id.values())
    assert total["tokens"] == {key: sum(step["tokens"][key] for step in by_id.values()) for key in total["tokens"]}
    assert total["cost_usd"] == pytest.approx(sum(step["cost_usd"] for step in by_id.values()))
    assert total["partial"] and not total["upper_bound"] and total["unknown_attempts"] == 0
    return report["run"], by_id


def test_live_workflow_lifecycle(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    control = _script(root, monkeypatch)
    stale_bundle = root / "stale-result.json"
    stale_bundle.write_text(json.dumps("stale"))
    stale_bundle_before = stale_bundle.read_bytes()
    monkeypatch.setenv("ORCHESTRATOR_OUTPUT_BUNDLE_PATH", str(stale_bundle))
    variables = environment(root)
    pythonpath = os.pathsep.join((str(control), variables["PYTHONPATH"]))
    with launching(root, *ARGS, PYTHONPATH=pythonpath, ORC_LIFECYCLE_TEST=str(control)) as owner:
        owner.wait_for(b"> ")
        child = executor_pid(owner)
        run = run_dir(root)
        header = (run / "run.json").read_bytes()
        first, retry = _visit_and_retry(root, control, run)
        _hang_up(owner)
        assert owner.process.returncode == 0 and run_writer_active(run)
        failed, = [node for node in project(run).nodes if node.outcome == "failed"]
        with joined(root, run, failed.key) as operator:
            selected, offset = _rejoin_and_hold(root, run, operator, failed, first)
            _settle_group(root, control, run)
            preview = _terminal_reply(operator, offset, b"Final preview")
            _assert_drained(root, run, first, retry)
            before, before_steps = _usage(root, run)
            assert before["usage"]["attempts"] == 7
            base, candidate, kept, original, updated = _checked_candidate(root, run, selected, preview)
            changed = _kill_after_confirm(control, run, operator, child, preview)
    _assert_published(root, run, changed, base, candidate, kept, selected, failed, first)
    assert (run / "run.json").read_bytes() == header
    assert (root / "live.orc").read_bytes() == SOURCE.encode()
    recovered, recovered_steps = _usage(root, run)
    assert (recovered["usage"], recovered_steps) == (before["usage"], before_steps)
    resumed = cli(root, "resume", run.name)
    assert resumed.returncode == 0, resumed.stderr
    _assert_finished(root, run, kept, original, updated, candidate, first)
    assert stale_bundle.read_bytes() == stale_bundle_before
    after, after_steps = _usage(root, run)
    assert after["status"] == "completed" and after["workflow_outputs"] == RESULT
    assert after["usage"]["attempts"] == 8
    assert after["usage"]["tokens"] == {"input": 55, "output": 17, "cache_read": 18, "cache_write": 0}
    assert {key: after_steps[key] for key in before_steps} == before_steps
    replay(root, run, root / "draft", root / "checks", root)
    assert (run / "run.json").read_bytes() == header
    assert (root / "live.orc").read_bytes() == SOURCE.encode()
    replayed, replayed_steps = _usage(root, run)
    assert (replayed["usage"], replayed_steps) == (after["usage"], after_steps)
