"""Full-prefix live edit planning and publication against pinned runs."""

from dataclasses import replace
from hashlib import sha256
import json
import re
import sys
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated import live_control, live_edit
from orchestrator.workflow.evaluated.authority import RunAuthorityError, load_run_authority, program_artifact_name
from orchestrator.workflow.evaluated.effect_inputs import _resolve_provider_effect_input
from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter, PiRestricted
from orchestrator.workflow.evaluated.live_sessions import _inspection, project
from orchestrator.workflow.evaluated.live_source import rebuild, source_artifact_name
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import MemoError, read_memo
from orchestrator.workflow.evaluated.rebase import PlanRefusal, compute_plan
from orchestrator.workflow.evaluated.replay import discover_prefix
from tests.stand_in_kit import RUN, build_kit, call_processes, start_cli
from tests.test_live_cli import ARGS, LEAD, WORK, finished, launch, poll, rows, run_dir, send, setup, wait, worker
from tests.test_live_codex import requests
from tests.test_live_edit_hold import _arm_editor, _await_preview, _confirmation_result, _draft, _launch_hook, _selection
from tests.test_live_join import joined
from tests.test_live_pi import captures
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.test_workflow_evaluated_prompt_edit_continue import SHIM, _fixture, _orchestrator


def _run(root, source, *args, cli=_orchestrator, expected=0):
    (root / "main.orc").write_text(source.replace("(defmodule live)", "(defmodule main)").replace("(defmodule periodic)", "(defmodule main)"))
    result = cli(root, "run", "main.orc", "--source-root", ".", "--editable",
                           "--provider-externs-file", "providers.json", "--no-chat", *args)
    assert result.returncode == expected, result.stderr
    run, = (root / ".orchestrate/runs").iterdir()
    return run


def _truncate(run, boundary):
    path = run / "memo.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    rows = list(map(json.loads, lines))
    index = next(i for i, row in enumerate(rows) if boundary(row))
    path.write_bytes(b"".join(lines[:index]))
    return rows[index:]


def _select(view, token):
    row, = [n for n in view.nodes if n.edit_origin and n.selected_bytes == token]
    return row


def _edit_kit(root, monkeypatch):
    kit = build_kit(root, ("claude", "claude"))
    (kit.ws / "bin").symlink_to(kit.bin, target_is_directory=True)
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    source = kit.ws / "main.orc"
    helper = kit.ws / "helper.orc"
    helper.write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule helper) (export serial-prompt Report)
      (defpath Report :kind relpath :under "reviews" :must-exist true)
      (defprompt serial-prompt (:fills) -> Report "future"))''')
    source.write_text(source.read_text().replace("(export run)", "(import helper :only (serial-prompt Report)) (export run)")
                      .replace('  (defpath Report :kind relpath :under "reviews" :must-exist true)\n', "")
                      .replace(':prompt prompts.serial :inputs (task reports)\n        :model "stand-in" :effort "low" :returns Report',
                               ':prompt (serial-prompt) :model "stand-in" :effort "low"'))
    _arm_editor(kit.ws, monkeypatch)
    kit.plan({"item0": "converse_block", "item1": "converse_block"})
    return kit, (source, helper)


def _public_preview(kit, run, operator):
    _draft(kit.ws, run, operator, editor_open=lambda: kit.release("item1"))
    operator.write(b"propose\n")
    operator.wait_for(b"draining")
    kit.release("item0")
    operator.wait_for(b"Final preview")
    return re.search(rb"confirm (edit-[0-9a-f]{64})", operator.output)[1]


def test_apply_once(tmp_path, monkeypatch):
    kit, files = _edit_kit(tmp_path, monkeypatch)
    original = tuple(path.read_bytes() for path in files)
    hook = '''
from pathlib import Path
from tests.test_live_cli import wait
from orchestrator.workflow.evaluated import views
publish = views.publish_evaluated_view
def pause(authority, entry, **kwargs):
    result = publish(authority, entry, **kwargs)
    if entry.data['record'] == 'rebased':
        Path('published').touch()
        wait(Path('release-publication').is_file)
    return result
views.publish_evaluated_view = pause
'''
    with _launch_hook(kit.ws, (*RUN, "--editable"), hook) as proc:
        run = run_dir(kit.ws)
        kit.wait_started("item0", "item1", process=proc)
        with joined(kit.ws, run) as operator:
            token = _public_preview(kit, run, operator)
            with _inspection(run, kit.ws, edits=True) as (capture, view):
                candidate, plan = live_edit.preview_plan(
                    capture, kit.ws, _select(view, b'"future"'), b'"replacement"')
                frontier, = plan.reuse.frontiers
                assert len(plan.kept) == 2
                retained = dict(capture.snapshot.active_commits)
                header = (run / "run.json").read_bytes()
                base = capture.authority.source_bundle.revision
            operator.write(b"confirm " + token + b"\n")
            published = kit.ws / "published"
            wait(lambda: published.is_file() or proc.poll() is not None)
            assert published.is_file() and kit.launches("serial") == 0
            operator.kill()
            (kit.ws / "release-publication").touch()
        finished(proc)
    for name in ("item0", "item1", "serial"):
        assert kit.launches(name) == 1
    assert call_processes(kit) == []
    changed, = [row for row in rows(run) if row["record"] == "rebased"]
    assert changed["source_revision"] == candidate.bundle.revision
    assert changed["parent_source_revision"] == base
    assert changed["program_digest"] == candidate.program.digest
    assert (run / "run.json").read_bytes() == header
    assert tuple(path.read_bytes() for path in files) == original
    with _inspection(run, kit.ws) as (capture, view):
        assert view.revision == candidate.program.digest
        assert all(capture.snapshot.active_commits[identity] == original for identity, original in retained.items())
        serial = capture.snapshot.active_commits[frontier.identity]
        wanted = _resolve_provider_effect_input(capture.authority, frontier.node, frontier.operands,
            frontier.identity, kit.ws, frontier.reader, serial, serial.data["result_path"], None)
    assert sha256(kit.sent_as_digested("serial")).digest() == sha256(wanted.digested_prompt.encode()).digest()
    before = (run / "memo.jsonl").read_bytes()
    finished(start_cli(kit, "resume", run.name, "--no-chat"))
    assert (run / "memo.jsonl").read_bytes() == before
    for name in (source_artifact_name(candidate.bundle.revision), program_artifact_name(candidate.program.digest)):
        artifact = run / name
        backed_up = tmp_path / name
        artifact.rename(backed_up)
        artifact.symlink_to(backed_up)
        try:
            with start_cli(kit, "resume", run.name, "--no-chat") as proc:
                _, stderr = proc.communicate(timeout=10)
                assert proc.returncode == 2 and "memo_inconsistent" in stderr, stderr
        finally:
            artifact.unlink()
            backed_up.rename(artifact)
    assert [kit.launches(name) for name in ("item0", "item1", "serial")] == [1, 1, 1]


def _lead_switch(root, run, directory, original, replacement):
    owner, selection = _selection(root, run, original)
    with live_control.edit_client(run, owner, uuid4().hex) as edit:
        assert edit("hold", selection, replacement)["state"] == "draining"
        (root / directory / "release").touch()
        preview = _await_preview(edit)
        assert edit("confirm", payload=preview["token"])["state"] == "confirming"
        applied = _confirmation_result(edit)
        assert applied["state"] == "applied", applied
    return applied


def _idle(root, run, directory):
    wait((root / directory / "ready").is_file)
    live = poll(root, run, lambda data: data["scopes"] and data["scopes"][0]["actions"])
    return live["generation"], live["scopes"][0]


def _converse_and_wait(root, run, scope, nonce):
    assert send(root, run, "converse", scope["key"], "Continue", nonce=nonce)["disposition"] == "queued"
    latest = poll(root, run, lambda live: live["scopes"][0]["actions"]
                  and live["scopes"][0]["predecessor"] != scope["predecessor"])
    return latest["scopes"][0]


def _refuse_bad_lineage(root, run, authority):
    from orchestrator.cli.commands.evaluated import _resume_build_request

    journal = run / "memo.jsonl"
    raw = journal.read_bytes()
    history = rows(run)
    first, second = [row for row in history if row["record"] == "rebased"]
    try:
        journal.write_bytes(raw[:authority.source_lineage[0][0]])
        with pytest.raises(MemoError, match="verified source ancestry"):
            read_memo(journal, site_classes(authority.program), authority=authority)

        first["parent_source_revision"] = "sha256:" + "0" * 64
        journal.write_text("".join(json.dumps(row) + "\n" for row in history))
        with pytest.raises(RunAuthorityError, match="source ancestry"):
            load_run_authority(run)

        first.pop("parent_source_revision")
        source = first.pop("source_revision")
        journal.write_text("".join(json.dumps(row) + "\n" for row in history))
        with pytest.raises(RunAuthorityError, match="source ancestry"):
            load_run_authority(run)
        first.update(parent_source_revision=authority.header["source_revision"], source_revision=source)

        base = authority.source_bundle
        forged = base.sources[base.entry].replace(b'"future"', b'"replacement"').replace(
            b"(initial (lead (draft-work :brief brief)))", b'(initial (lead (draft-work :brief "sabotage")))')
        bundle = replace(base, sources={**base.sources, base.entry: forged}, program_digest=None)
        candidate = rebuild(_resume_build_request(authority.header, root, None), bundle).program
        bundle = replace(bundle, program_digest=candidate.digest)
        assert candidate.sites == authority.program.sites
        assert live_edit.live_source._execution_policy(candidate) == live_edit.live_source._execution_policy(authority.program)
        (run / source_artifact_name(bundle.revision)).write_bytes(bundle.artifact())
        (run / program_artifact_name(candidate.digest)).write_text(candidate.artifact())
        first["source_revision"] = bundle.revision
        second["parent_source_revision"] = bundle.revision
        journal.write_text("".join(json.dumps(row) + "\n" for row in history))
        with pytest.raises(RunAuthorityError, match="source bundle.*program"):
            with _inspection(run, root):
                pytest.fail("the source of an intermediate revision was paired with an unrelated program")
        result = _orchestrator(root, "resume", run.name)
        assert result.returncode == 2 and "memo_inconsistent" in result.stderr, result.stderr
        first["program_digest"] = candidate.digest
        journal.write_text("".join(json.dumps(row) + "\n" for row in history))
        assert load_run_authority(run).program.digest == authority.program.digest
        with pytest.raises(MemoError, match="invalid source switch.*retained position, declaration or binding changed"):
            with _inspection(run, root):
                pytest.fail("invalid intermediate source switch was accepted")
    finally:
        journal.write_bytes(raw)


def _read_legacy_return(root, run, authority):
    from orchestrator.workflow.run_ref.contracts import canonical_json_bytes

    legacy = replace(authority.source_bundle, program_digest=None)
    (run / source_artifact_name(legacy.revision)).write_bytes(legacy.artifact())
    header, journal = run / "run.json", run / "memo.jsonl"
    old_header, old_journal = header.read_bytes(), journal.read_bytes()
    history = rows(run)
    first, second = [row for row in history if row["record"] == "rebased"]
    try:
        header.write_bytes(canonical_json_bytes(dict(authority.header, source_revision=legacy.revision)))
        first["parent_source_revision"] = second["source_revision"] = legacy.revision
        journal.write_bytes(b"".join(canonical_json_bytes(row) + b"\n" for row in history))
        with _inspection(run, root) as (capture, _):
            assert capture.authority.source_bundle == legacy
            assert capture.authority.program.digest == authority.program.digest
            assert len(capture.authority.source_lineage) == 2
    finally:
        header.write_bytes(old_header)
        journal.write_bytes(old_journal)


def test_switch_idle_lead_twice_and_return_to_first_revision(tmp_path, monkeypatch):
    root = tmp_path
    setup(root, monkeypatch, f'''(let* ((lead {LEAD})) (with-lead lead
        (let* ((initial (lead (draft-work :brief brief)))
               (one (parallel ((actor :workspace "one" {WORK})) actor))
               (two (parallel ((actor :workspace "two" {WORK})) actor))
               (three (parallel ((actor :workspace "three" {WORK})) actor)))
          (lead (draft-work :brief "future")))))''')
    for directory in ("one", "two", "three"):
        worker(root / directory, pause=True, result=directory)
    original = (root / "live.orc").read_bytes()
    with launch(root, *ARGS, "--editable") as proc:
        run = run_dir(root)
        first_generation, start = _idle(root, run, "one")
        first_nonce, second_nonce = uuid4().hex, uuid4().hex
        start = _converse_and_wait(root, run, start, first_nonce)
        first = _lead_switch(root, run, "one", b'"future"', '"replacement"')
        generation, middle = _idle(root, run, "two")
        assert middle["scope"] == start["scope"] and middle["predecessor"] == start["predecessor"]
        assert middle["selection"] != start["selection"] and middle["key"] != start["key"]
        stale = live_control.Control(generation, uuid4().hex, "converse", start["key"], "Stale",
                                     predecessor=start["predecessor"])
        assert live_control.submit(run, stale).disposition == "stale"
        assert send(root, run, "converse", middle["key"], "Duplicate", nonce=first_nonce)["disposition"] == "rejected"
        middle = _converse_and_wait(root, run, middle, second_nonce)
        second = _lead_switch(root, run, "two", b'"replacement"', '"future"')
        last_generation, final = _idle(root, run, "three")
        assert final["predecessor"] == middle["predecessor"] and final["selection"] not in {start["selection"], middle["selection"]}
        _converse_and_wait(root, run, final, uuid4().hex)
        (root / "three/release").touch()
        finished(proc)
    with _inspection(run, root, controls=True) as (capture, view):
        snapshot, authority = capture.snapshot, capture.authority
        lead, = [node for node in view.nodes if node.kind == "lead"]
        assert lead.status == "closed" and "converse" not in lead.actions
        assert len(snapshot.live.scopes) == len(snapshot.live.scope_closes) == 1
        base = authority.header
        assert second["program"] == base["program_digest"] != first["program"]
        assert second["revision"] == base["source_revision"] != first["revision"]
        services = [entry for entry in snapshot.live.turns.values() if entry.data.get("service_input")]
        assert [entry.data["service_input"]["payload"]["writer_generation"] for entry in services] == [
            first_generation, generation, last_generation]
        assert [entry.data["activation"].rsplit(" / ", 1)[-1] for entry in services] == [f"operator[{i}]" for i in range(3)]
        for entry, revision in zip(services, (second, first, second), strict=True):
            attempt = entry.data["activation"], entry.data["attempt"]
            assert authority.program_at(entry.offset).digest == snapshot.live.bindings[attempt].revision == revision["program"]
        old_keys = [node.key for node in view.nodes if node.kind == "attempt"]
    assert len(captures(root)) == 5
    assert all(sum(row["method"] == "turn/start" for row in requests(root / name)) == 1 for name in ("one", "two", "three"))
    assert (root / "live.orc").read_bytes() == original
    result = _orchestrator(root, "resume", run.name)
    assert result.returncode == 0, result.stderr
    with _inspection(run, root) as (_, view):
        assert [node.key for node in view.nodes if node.kind == "attempt"] == old_keys
    _refuse_bad_lineage(root, run, authority)
    _read_legacy_return(root, run, authority)


def test_focused_navigator_recovers_after_switch_and_lead_closure(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, f"""(let* ((lead {LEAD})) (with-lead lead
      (let* ((initial (lead (draft-work :brief brief)))
             (one (parallel ((actor :workspace "one" {WORK})) actor))
             (two (parallel ((actor :workspace "two" {WORK})) actor)))
        (lead (draft-work :brief "future")))))""")
    _arm_editor(tmp_path, monkeypatch)
    for directory in ("one", "two"):
        worker(tmp_path / directory, pause=True, result=directory)
    with launch(tmp_path, *ARGS, "--editable") as proc:
        run = run_dir(tmp_path)
        _, start = _idle(tmp_path, run, "one")
        with joined(tmp_path, run) as operator:
            _draft(tmp_path, run, operator)
            operator.write(b"propose\n")
            operator.wait_for(b"draining")
            operator.write(b"list\nselect " + start["selection"].encode() + b"\n")
            operator.wait_for(start["predecessor"].encode())
            (tmp_path / "one/release").touch()
            operator.wait_for(b"Final preview")
            token = re.search(rb"confirm (edit-[0-9a-f]{64})", operator.output)[1]
            operator.write(b"confirm " + token + b"\n")
            _, middle = _idle(tmp_path, run, "two")
            assert middle["selection"] != start["selection"]
            invalid = b"selection does not identify one occurrence"
            key = middle["selection"].encode()
            wait(lambda: key in operator.output or invalid in operator.output)
            assert key in operator.output
            operator.wait_for(b"Edit applied")
            mark = len(operator.output)
            operator.write(b"converse stale\n")
            wait(lambda: b"invalid" in operator.output[mark:])
            assert len(captures(tmp_path)) == 1
            operator.write(b"select " + key + b"\n")
            wait(lambda: b"converse TEXT" in operator.output[mark:])

            # A draft already bound to the open lead must not target its closed history.
            operator.write(b"converse draft")
            operator.wait_for(b"converse draft")
            (tmp_path / "two/release").touch()
            finished(proc)
            lead, = [node for node in project(run).nodes if node.kind == "lead"]
            assert lead.status == "closed" and lead.key == start["selection"]
            mark = len(operator.output)
            operator.write(b"\n")
            wait(lambda: lead.key.encode() in operator.output[mark:] or invalid in operator.output[mark:])
            assert lead.key.encode() in operator.output[mark:]
            operator.write(b"quit\n")
            assert operator.finish() == 0
    assert len(captures(tmp_path)) == 2
    assert not any(row["record"] == "live_proposed" for row in rows(run))


def _plan(capture, workspace, source):
    from orchestrator.cli.commands.evaluated import _resume_build_request
    from orchestrator.workflow_lisp.closed.artifact import prepare_closed_program_bundle

    authority = replace(capture.authority, run_files=capture.files)
    request = _resume_build_request(authority.header, workspace, capture.files)
    request.source_path.write_text(source.replace("(defmodule live)", "(defmodule main)"))
    built = prepare_closed_program_bundle(request)
    return compute_plan(authority, built.program, authority.header["bound_inputs"], workspace=workspace,
                        provider_io=built.provider_io.bind(built.program), full_reuse=True,
                        adapter=IntegratedManagedAdapter())


def test_shared_helper(tmp_path):
    _fixture(tmp_path)
    shim = tmp_path / "bin/codex"
    shim.write_text(shim.read_text().replace('{"ok": true}', '"ok"'))
    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defprompt message (:fills) -> String "shared")
      (defprompt later (:fills) -> String "future")
      (defproc first () -> String (providers.review (message)))
      (defproc second () -> String (providers.review (message)))
      (defworkflow run () -> String
        (let* ((results (list/map-effect ((i (list 1 2 3 4))) :max 4 (first)))
               (also (second)))
          (providers.review (later)))))"""
    run = _run(tmp_path, source)
    starts = [row for row in map(json.loads, (run / "memo.jsonl").read_bytes().splitlines())
              if row["record"] == "started"]
    _truncate(run, lambda row: row == starts[-1])
    (tmp_path / "main.orc").unlink()
    before = _tree_bytes(run)
    calls = (tmp_path / "calls.log").read_bytes()
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        shared = _select(view, b'"shared"')
        assert len(shared.uses) == 5
        assert len({use.owner for use in shared.checked_uses}) == 2
        fourth = next(n for n in view.nodes if n.key == shared.uses[3])
        assert "[4]" in fourth.identity
        first = next(e for e in capture.snapshot.entries if e.data["record"] == "committed")
        with pytest.raises(PlanRefusal) as conflict:
            live_edit.preview_plan(capture, tmp_path, shared, b'"changed"')
        assert conflict.value.identity == first.data["identity"]
        assert conflict.value.changed_parts
        assert conflict.value.uses == shared.uses
        future = _select(view, b'"future"')
        preview, plan = live_edit.preview_plan(capture, tmp_path, future, b'"new"')
        assert live_edit.require_reuse(plan) is None
        assert plan.program.digest == preview.program.digest
        assert len(plan.kept) == 5 and plan.kept[0] == first
        assert plan.runs_first == (plan.reuse.frontiers[0].identity,)
        assert plan.reuse.costs and len(plan.reuse.costs) == 5
        assert plan.reuse.frontiers[0].reader is not None
        assert (plan.runs_first[0], "provider") in plan.reuse.future_sites
        assert plan.reuse.journal_bytes == capture.snapshot.complete_bytes
        for change in (dict(cut=0), dict(record="invalidated"), dict(cancelled=plan.kept),
                       dict(retired=plan.kept), dict(unproven=(("x", 1, None),)), dict(reuse=None)):
            with pytest.raises(PlanRefusal):
                live_edit.require_reuse(replace(plan, **change))
    assert _tree_bytes(run) == before
    assert (tmp_path / "calls.log").read_bytes() == calls


def test_idle_scope(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, f"""
        (let* ((lead {LEAD}))
          (with-lead lead
            (let* ((first (lead (draft-work :brief brief))))
              (lead (draft-work :brief "future")))))""")
    worker(tmp_path)
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide")
    _truncate(run, lambda row: row["record"] == "live_turn_reserved" and row["predecessor"])
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        lead, = capture.snapshot.live.scopes
        turns, = capture.snapshot.live.turns
        preview, plan = live_edit.preview_plan(
            capture, tmp_path, _select(view, b'"future"'), b'"new"', adapter=IntegratedManagedAdapter())
        assert plan.reuse.open_scopes == (lead,)
        assert plan.reuse.bindings[lead].predecessor == turns[0]
        assert plan.reuse.frontiers[0].lead_route == (lead,)
        node = _select(view, b'"future"')
        with pytest.raises(PlanRefusal):
            live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=PiRestricted())
        with pytest.raises(ValueError):
            compute_plan(capture.authority, preview.program, capture.authority.header["bound_inputs"],
                         workspace=tmp_path, provider_io=preview.provider_io)
        journal = run / "memo.jsonl"
        raw = journal.read_bytes()
        journal.write_bytes(raw[:capture.snapshot.live.scopes[lead].end])
        with pytest.raises(PlanRefusal) as stale:
            live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=IntegratedManagedAdapter())
        assert stale.value.code == "live_edit_stale"
        journal.write_bytes(raw)
    assert _tree_bytes(run) == before


def _lead_run(root, monkeypatch, body):
    setup(root, monkeypatch, body)
    worker(root)
    source = (root / "live.orc").read_text()
    run = _run(root, source, "--input", "brief=guide")
    starts = [row for row in map(json.loads, (run / "memo.jsonl").read_bytes().splitlines())
              if row["record"] == "started"]
    _truncate(run, lambda row: row == starts[-1] or row.get("activation") == starts[-1]["identity"])
    return run, source


@pytest.mark.parametrize("change", ["move", "alias", "nest", "closed_body", "closed_result"])
def test_scope_positions_and_bindings(tmp_path, monkeypatch, change):
    job = f"(parallel ((step {WORK})) step)"
    body = f"""(let* ((lead {LEAD}) (alias lead)
                     (pure (with-lead lead (with-lead alias "done")))
                     (worker {job}))
               (lead (draft-work :brief "future")))"""
    run, source = _lead_run(tmp_path, monkeypatch, body)
    old = '(with-lead lead (with-lead alias "done"))'
    if change == "move":
        candidate = source.replace(f"(pure {old})\n                     (worker {job})",
                                   f"(worker {job}) (pure {old})")
    else:
        value = {
            "alias": '(with-lead lead (with-lead lead "done"))',
            "nest": '(with-lead alias (with-lead lead "done"))',
            "closed_body": f'(with-lead lead (with-lead alias {WORK}))',
            "closed_result": '(with-lead lead (with-lead alias "different"))',
        }[change]
        candidate = source.replace(old, value)
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, _):
        assert len(capture.snapshot.live.scope_closes) == 2
        with pytest.raises(PlanRefusal) as conflict:
            _plan(capture, tmp_path, candidate)
        assert conflict.value.identity in capture.snapshot.live.scopes
    assert _tree_bytes(run) == before


def test_drained_group_cannot_reopen(tmp_path, monkeypatch):
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
        worker(tmp_path / name)
    body = f"""(let* ((lead {LEAD}))
              (with-lead lead (let* ((group (parallel ((done :workspace "first" {WORK}) (unused :workspace "second" "empty")) done)))
                (lead (draft-work :brief "future")))))"""
    run, source = _lead_run(tmp_path, monkeypatch, body)
    with _inspection(run, tmp_path, edits=True) as (capture, _):
        with pytest.raises(PlanRefusal):
            _plan(capture, tmp_path, source.replace('(unused :workspace "second" "empty")', f'(unused :workspace "second" {WORK})'))


def test_service_head_and_frozen_inputs(tmp_path, monkeypatch):
    body = f"""(let* ((lead {LEAD}))
      (with-lead lead
        (let* ((first (lead (draft-work :brief brief))) (worker {WORK}))
          (lead (draft-work :brief "future")))))"""
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, requests=["ask"])
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide")
    _truncate(run, lambda row: row["record"] == "live_turn_reserved" and row["anchor"] is None
              and row["predecessor"] is not None)
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        service, = capture.snapshot.live.services.values()
        scope, = capture.snapshot.live.scopes
        node = _select(view, b'"future"')
        adapter = IntegratedManagedAdapter()
        preview, plan = live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        assert plan.reuse.bindings[scope].predecessor == service[0]
        assert service[0] in {entry.data["identity"] for entry in plan.kept}
        assert plan.reuse.frontiers[0].lead_route == (scope,)
        history = capture.snapshot.live.copy()
        reservation = history.turns[service]
        history.turns[service] = replace(reservation, data={
            key: value for key, value in reservation.data.items() if key != "service_input"
        })
        legacy = replace(capture.snapshot, live=history)
        discover_prefix(capture.authority, legacy)
        with pytest.raises(PlanRefusal) as missing:
            discover_prefix(capture.authority, legacy, trace=live_edit.Trace(capture.authority, legacy))
        assert missing.value.identity == service[0]
        with pytest.raises(PlanRefusal):
            live_edit.preview_plan(capture, tmp_path, node, b'"new"')
        with pytest.raises(PlanRefusal):
            compute_plan(capture.authority, preview.program, preview.inputs, workspace=tmp_path,
                         provider_io=preview.provider_io, full_reuse=True, diverged=ValueError())
    assert _tree_bytes(run) == before


def test_pending_and_terminal_refuse(tmp_path, monkeypatch):
    body = f'(let* ((lead {LEAD})) (with-lead lead (lead (draft-work :brief "future"))))'
    setup(tmp_path, monkeypatch, body)
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide")
    path = run / "memo.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    rows = list(map(json.loads, lines))
    for record in ("terminal", "live_turn_reserved", "started", "committed"):
        count = len(rows) if record == "terminal" else max(i for i, row in enumerate(rows)
                                                            if row["record"] == record) + 1
        path.write_bytes(b"".join(lines[:count]))
        with _inspection(run, tmp_path, edits=True) as (capture, view):
            node = _select(view, b'"future"')
            with pytest.raises(PlanRefusal):
                live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=IntegratedManagedAdapter())
        assert path.read_bytes() == b"".join(lines[:count])


def test_preview_keeps_admitted_checker(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.machine import site_classes
    from tests.test_live_every import CHECKER, install, script, skill_file
    from tests.workflow_inprocess_cli_helpers import cli_inprocess

    install(tmp_path, monkeypatch)
    (tmp_path / "providers.json").write_text('{"author":"codex","pi":"pi"}')
    path = skill_file(tmp_path)
    run = _run(tmp_path, script(action=CHECKER, monitor="author", interval="1h"), cli=cli_inprocess)
    _truncate(run, lambda row: row["record"] == "timing_timer_opened")
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        adapter = IntegratedManagedAdapter()
        program = capture.authority.program
        adapter.preflight_program(program, site_classes(program), workspace=tmp_path)
        admitted = dict(adapter.skills)
        node = _select(view, b'"Work"')
        _, plan = live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        live_edit.require_reuse(plan)
        path.write_bytes(path.read_bytes() + b"\nchanged\n")
        with pytest.raises(PlanRefusal):
            live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        assert adapter.skills == admitted
    assert _tree_bytes(run) == before


def test_guard_release_and_c8(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import CHECK, install, source

    commands = install(tmp_path, monkeypatch, [True])
    (tmp_path / "providers.json").write_text('{"pi":"pi", "providers.review":"codex"}')
    shim = tmp_path / "bin/codex"
    shim.write_text(f"#!{sys.executable}\n" + SHIM.replace('{"ok": true}', '"ok"'))
    shim.chmod(0o700)
    (tmp_path / "commands.json").write_text(json.dumps({
        name: {"stable_command": binding.stable_command, "closure": binding.closure, "must_not_repeat": True}
        for name, binding in commands.items()
    }))
    text = source(f'(when-ready {CHECK} (let* ((first (h))) (providers.review (later))))')
    text = text.replace("(defworkflow run ((guide Guide)) -> Bool",
                        '(defprompt later (:fills) -> String "future") (defworkflow run ((guide Guide)) -> String')
    run = _run(tmp_path, text, "--input", "guide=out/public/guide", "--command-boundaries-file", "commands.json")
    starts = [row for row in map(json.loads, (run / "memo.jsonl").read_bytes().splitlines())
              if row["record"] == "started"]
    _truncate(run, lambda row: row == starts[-1])
    (tmp_path / "out/public/guide").write_text("changed")
    before = _tree_bytes(run)
    calls = (tmp_path / "calls").read_bytes()
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        candidate = text.replace('"future"', '"new"')
        _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"',
                                         adapter=IntegratedManagedAdapter())
        guard, = capture.snapshot.deadlines.decided
        assert plan.reuse.frontiers[0].releases == {guard}
        assert guard in plan.kept[-1].data["depends_on"]
        assert plan.kept[-1].data["input_parts"]["wait_releases"]
        with pytest.raises(PlanRefusal):
            _plan(capture, tmp_path, candidate.replace(CHECK, CHECK.replace('"5ms"', '"9ms"')))
        (tmp_path / "h.py").write_text("pass")
        with pytest.raises(PlanRefusal) as conflict:
            _plan(capture, tmp_path, candidate)
        assert conflict.value.identity == plan.kept[-1].data["identity"]
        assert conflict.value.changed_files
    assert _tree_bytes(run) == before
    assert (tmp_path / "calls").read_bytes() == calls


def test_open_scope_return_differs_from_idle_frontier(tmp_path, monkeypatch):
    body = f"""(let* ((lead {LEAD}) (value (with-lead lead "done")))
          (lead (draft-work :brief "future")))"""
    # No turn is needed to prove the recorded scope. The following managed call is beyond the boundary.
    body = body.replace('(lead (draft-work :brief "future"))',
                        '(with-lead lead (lead (draft-work :brief "future")))')
    run, source = _lead_run(tmp_path, monkeypatch, body)
    _truncate(run, lambda row: row["record"] == "live_scope_closed")
    with _inspection(run, tmp_path, edits=True) as (capture, _):
        scope, = capture.snapshot.live.scopes
        trace = live_edit.Trace(capture.authority, capture.snapshot)
        prefix = discover_prefix(capture.authority, capture.snapshot, trace=trace)
        assert trace.boundary == scope and not prefix.frontiers
        assert trace.open_scopes == (scope,)
        future = source.replace('"done"', '(lead (draft-work :brief brief))')
        with pytest.raises(PlanRefusal) as conflict:
            _plan(capture, tmp_path, future)
        assert conflict.value.identity == scope


def test_operator_head_is_the_last_service_turn(tmp_path, monkeypatch):
    body = f"""(let* ((lead {LEAD}))
      (with-lead lead
        (let* ((first (lead (draft-work :brief brief))) (worker {WORK}))
          (lead (draft-work :brief "future")))))"""
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path, *ARGS, "--editable") as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        assert send(tmp_path, run, "converse", scope["key"], "Follow up")["disposition"] == "queued"
        poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != scope["predecessor"])
        (tmp_path / "release").touch()
        finished(proc)
    _truncate(run, lambda row: row["record"] == "live_turn_reserved" and row["anchor"] is None
              and row["predecessor"] is not None)
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        scope, = capture.snapshot.live.scopes
        turn, = [key for key, row in capture.snapshot.live.turns.items() if row.data["anchor"]]
        assert capture.snapshot.live.turns[turn].data["anchor"] == {"scope": scope}
        _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"',
                                         adapter=IntegratedManagedAdapter())
        assert plan.reuse.bindings[scope].predecessor == turn[0]
        assert plan.reuse.frontiers[0].lead_route == (scope,)
        assert capture.snapshot.live.ordinals[scope, "operator"] == 1
    assert _tree_bytes(run) == before


def _fail_first_launch(monkeypatch, activation):
    from orchestrator.workflow.evaluated import agent_turns
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError

    launch = agent_turns.launch_provider
    failed = False

    def fail_before_dispatch(node, resolved, identity, *args, **kwargs):
        nonlocal failed
        if activation in identity and not failed:
            failed = True
            raise ProviderPerformerError("provider_preparation_failed", "stand-in failed before launch")
        return launch(node, resolved, identity, *args, **kwargs)

    monkeypatch.setattr(agent_turns, "launch_provider", fail_before_dispatch)


@pytest.mark.parametrize("failed_monitor", [False, True])
def test_preview_keeps_worker_retry_review(tmp_path, monkeypatch, failed_monitor):
    from threading import Event

    from orchestrator.cli.commands import evaluated
    from orchestrator.workflow.evaluated import retry, timing
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    from tests.test_live_every import install, script
    from tests.workflow_inprocess_cli_helpers import cli_inprocess

    install(tmp_path, monkeypatch, pause=True)
    (tmp_path / "providers.json").write_text('{"author":"codex", "pi":"pi"}')
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    reviewing, retried = Event(), Event()
    perform = IntegratedManagedAdapter.perform

    def stagger(adapter, attempt, channel):
        if "branch:work" in attempt.identity and attempt.ordinal == 1:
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
            if failed_monitor and row["ordinal"] == 1:
                now += 100
            else:
                (tmp_path / "release").touch()

    execute = evaluated.execute_pure_run
    monkeypatch.setattr(evaluated, "execute_pure_run",
                        lambda authority, *args, **kw: execute(replace(authority, observer=advance), *args, **kw))
    monkeypatch.setattr(retry, "_process_may_live", lambda *_: False)
    monkeypatch.setattr(IntegratedManagedAdapter, "perform", stagger)
    if failed_monitor:
        _fail_first_launch(monkeypatch, "visit[1]")
    action = ('(reviewer (focus) :context ctx)' if failed_monitor else
              '(let* ((text (reviewer (focus) :context ctx))) (steer work text))')
    later = '(provider-result author :prompt (later) :model "gpt-6-luna" :effort "low")'
    text = script(action=action).replace("(defworkflow run", '(defprompt later (:fills) -> String "future") (defworkflow run')
    text = text.replace("(parallel ((passes", "(let* ((handled (parallel ((passes")
    text = text.replace("passes))))", f"passes))) (let* ((last (parallel ((future {later})) future))) handled)))))")
    run = _run(tmp_path, text, "--max-retries", "1", "--retry-delay", "0", cli=cli_inprocess)
    _truncate(run, lambda row: row["record"] == "live_turn_reserved" and "branch:future" in row["activation"])
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        worker_turns = {key: outcome for key, outcome in capture.snapshot.live.outcomes.items() if "branch:work" in key[0]}
        assert [(key[1], row.data["record"]) for key, row in worker_turns.items()] == [(1, "failed"), (2, "committed")]
        period, = capture.snapshot.deadlines.timers.values()
        assert period.closed and period.results
        if not failed_monitor:
            assert period.starts[1].data["target"]["attempt"] == 1
        if failed_monitor:
            assert period.results[1].data["outcome"]["variant"] == "FAILED"
            assert 2 in period.results
        _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"changed"',
                                         adapter=IntegratedManagedAdapter())
        assert {entry.data["attempt"] for entry in plan.kept if "branch:work" in entry.data["identity"]} == {2}
        assert len(plan.reuse.costs) == 2
    assert _tree_bytes(run) == before


def test_reuse_of_failed_responder_needs_exact_receipt(tmp_path, monkeypatch):
    from tests.workflow_inprocess_cli_helpers import cli_inprocess

    body = f"""(let* ((lead {LEAD}) (backup {LEAD}))
      (with-lead backup
        (let* ((initial (with-lead lead {WORK})))
          (backup (draft-work :brief "future")))))"""
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, requests=["ask"])
    _fail_first_launch(monkeypatch, "responder[")
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide", cli=cli_inprocess)
    _truncate(run, lambda row: row["record"] == "live_turn_reserved" and row["anchor"] is None
              and row["predecessor"])
    before = _tree_bytes(run)
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        failures = [(key, row) for key, row in capture.snapshot.live.outcomes.items() if row.data["record"] == "failed"]
        (failed, _), = failures
        assert failed in capture.snapshot.live.services.values()
        assert any(entry.data.get("reason") == "unavailable" for entry in capture.snapshot.entries
                   if entry.data["record"] == "live_handoff")
        node = _select(view, b'"future"')
        adapter = IntegratedManagedAdapter()
        _, plan = live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        assert live_edit.require_reuse(plan) is None
        start = next(entry for entry in capture.snapshot.entries if entry.data["record"] == "started"
                     and (entry.data["identity"], entry.data["attempt"]) == failed)
        receipt = (run / start.data["result_path"]).with_name("receipt.json")
        raw = receipt.read_bytes()
        receipt.unlink()
        with pytest.raises(PlanRefusal) as missing:
            live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        assert missing.value.identity == failed[0]
        receipt.write_text(json.dumps({**json.loads(raw), "attempt": failed[1] + 1}))
        with pytest.raises(PlanRefusal) as crossed:
            live_edit.preview_plan(capture, tmp_path, node, b'"new"', adapter=adapter)
        assert crossed.value.identity == failed[0]
        receipt.write_bytes(raw)
    assert _tree_bytes(run) == before


@pytest.mark.parametrize("retry", [False, True], ids=["early-close", "late-entry"])
def test_scope_bounds_all_ordinary_body_attempts(tmp_path, monkeypatch, retry):
    from orchestrator.workflow.evaluated.memo import MemoError
    from tests.test_workflow_evaluated_lineage_resume import STEP

    body = f"""(let* ((lead {LEAD})
                     (value (with-lead lead (command-result h :argv ("python" "h.py" "h" 1) :returns Int))))
               (with-lead lead (lead (draft-work :brief "future"))))"""
    setup(tmp_path, monkeypatch, body)
    (tmp_path / "h.py").write_text(STEP)
    (tmp_path / "commands.json").write_text(json.dumps({
        "h": {"stable_command": ["python", "h.py"], "closure": ["h.py"]}
    }))
    if retry:
        (tmp_path / "fail-h").touch()
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide",
               "--command-boundaries-file", "commands.json", expected=int(retry))
    if retry:
        resumed = _orchestrator(tmp_path, "resume", run.name, "--no-chat")
        assert resumed.returncode == 0, resumed.stderr
    _truncate(run, lambda row: row["record"] == "live_turn_reserved")
    if retry:
        with _inspection(run, tmp_path, edits=True) as (capture, view):
            _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"',
                                             adapter=IntegratedManagedAdapter())
            assert plan.kept[-1].data["attempt"] == 2
    path = run / "memo.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    rows = list(map(json.loads, lines))
    close = next(i for i, row in enumerate(rows) if row["record"] == "live_scope_closed")
    starts = [i for i, row in enumerate(rows) if row["record"] == "started" and " / body / " in row["identity"]]
    assert starts[-1] < close
    if retry:
        first, second = starts
        entered = next(i for i, row in enumerate(rows) if row["record"] == "live_scope_entered")
        failed = next(i for i, row in enumerate(rows) if row["record"] == "failed")
        assert entered < first < failed < second
        lines.insert(failed, lines.pop(entered))
    else:
        lines.insert(starts[0], lines.pop(close))
    path.write_bytes(b"".join(lines))

    with pytest.raises((PlanRefusal, MemoError)) as refusal:
        with _inspection(run, tmp_path, edits=True) as (capture, view):
            live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"',
                                   adapter=IntegratedManagedAdapter())
    if retry:
        assert refusal.value.identity == rows[starts[0]]["identity"]
    assert path.read_bytes() == b"".join(lines)


def test_scope_barriers_keep_siblings_independent(tmp_path, monkeypatch):
    body = f"""(let* ((left-lead {LEAD}) (right-lead {LEAD})
                     (result (parallel ((left (with-lead left-lead "left"))
                                        (right (with-lead right-lead "right"))) left)))
               (with-lead left-lead (left-lead (draft-work :brief "future"))))"""
    setup(tmp_path, monkeypatch, body)
    run = _run(tmp_path, (tmp_path / "live.orc").read_text(), "--input", "brief=guide")
    _truncate(run, lambda row: row["record"] == "live_turn_reserved")
    path = run / "memo.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    rows = list(map(json.loads, lines))
    first_scope = min(i for i, row in enumerate(rows) if row["record"] == "live_scope_entered")
    last_branch = max(i for i, row in enumerate(rows) if row["record"] == "live_scope_closed")
    branches = lines[first_scope:last_branch + 1]
    reordered = [line for line in branches if b"branch:right" in line]
    reordered.extend(line for line in branches if b"branch:left" in line)
    assert len(reordered) == len(branches) == 4 and b"branch:right" in reordered[0]
    lines[first_scope:last_branch + 1] = reordered
    path.write_bytes(b"".join(lines))
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"',
                                         adapter=IntegratedManagedAdapter())
        assert len(plan.reuse.bindings) == 3 and len(plan.reuse.open_scopes) == 1
    assert path.read_bytes() == b"".join(lines)


def test_same_classes_require_the_checked_live_revision(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import MemoError, read_memo
    from tests import rebased_fixture as fx

    setup(tmp_path, monkeypatch, f'(let* ((lead {LEAD}) (scope (with-lead lead "closed"))) "old")')
    args = ("live.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
            "--input", "brief=guide", "--no-chat")
    result = _orchestrator(tmp_path, "run", *args)
    assert result.returncode == 0, result.stderr
    run, = (tmp_path / ".orchestrate/runs").iterdir()
    before = load_run_authority(run)
    source = tmp_path / "live.orc"
    source.write_text(source.read_text().replace('"old"', '"new"'))
    fx.rebase(run, tmp_path, None, args)
    after = load_run_authority(run)
    old_sites, new_sites = site_classes(before.program), site_classes(after.program)
    assert old_sites == new_sites
    assert old_sites.authority.revision != new_sites.authority.revision
    assert replace(old_sites.authority, revision=new_sites.authority.revision) == new_sites.authority
    with pytest.raises(MemoError):
        read_memo(after.memo_path, old_sites)
    assert read_memo(after.memo_path, dict(new_sites)).lineage.tables[-1].authority == new_sites.authority


def test_future_edit_after_c8_checks_only_the_replacement_execution(tmp_path):
    from tests.test_workflow_evaluated_lineage_resume import STEP

    _fixture(tmp_path)
    shim = tmp_path / "bin/codex"
    shim.write_text(shim.read_text().replace('{"ok": true}', '"ok"'))
    (tmp_path / "step.py").write_text(STEP)
    (tmp_path / "commands.json").write_text(json.dumps({
        "step": {"stable_command": ["python", "step.py"], "closure": ["step.py"]}
    }))
    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defprompt later (:fills) -> String "future")
      (defworkflow run () -> String
        (let* ((a (command-result step :argv ("python" "step.py" "a" 1) :returns Int))
               (b (command-result step :argv ("python" "step.py" "b" a) :returns Int)))
          (providers.review (later)))))"""
    (tmp_path / "fail-a").touch()
    run = _run(tmp_path, source, "--command-boundaries-file", "commands.json", expected=1)
    initial = _orchestrator(tmp_path, "resume", run.name, "--no-chat")
    assert initial.returncode == 0, initial.stderr
    a, b = (f"workflow:main::run / {site}" for site in ("a", "b"))
    invalidated = _orchestrator(tmp_path, "invalidate", run.name, a)
    assert invalidated.returncode == 0, invalidated.stderr
    (tmp_path / "fail-b").touch()
    failed = _orchestrator(tmp_path, "resume", run.name, "--no-chat")
    assert failed.returncode == 1, failed.stderr
    resumed = _orchestrator(tmp_path, "resume", run.name, "--no-chat")
    assert resumed.returncode == 0, resumed.stderr
    starts = [row for row in map(json.loads, (run / "memo.jsonl").read_bytes().splitlines())
              if row["record"] == "started"]
    assert starts[-1]["identity"] not in (a, b) and starts[-1]["attempt"] == 2
    _truncate(run, lambda row: row == starts[-1])
    before = _tree_bytes(run)
    launches = (tmp_path / "calls.log").read_bytes()
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        _, plan = live_edit.preview_plan(capture, tmp_path, _select(view, b'"future"'), b'"new"')
        assert [(commit.data["identity"], commit.data["attempt"]) for commit in plan.kept] == [(a, 3), (b, 3)]
        trace = live_edit.Trace(capture.authority, capture.snapshot)
        assert trace.attempts == {a: [3], b: [2, 3]}
    assert _tree_bytes(run) == before
    assert (tmp_path / "calls.log").read_bytes() == launches
