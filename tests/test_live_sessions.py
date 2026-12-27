"""Read-only navigation over histories written by the public workflow commands."""
from __future__ import annotations

from dataclasses import replace
import json
import shutil
import time

import pytest

from orchestrator.workflow.evaluated import live_sessions
from orchestrator.workflow.evaluated.authority import RunAuthorityError
from orchestrator.workflow.evaluated.live_sessions import project, resolve
from orchestrator.workflow.evaluated.memo import MemoError
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests import test_workflow_evaluated_edit_resume_plan as edits
from tests.agent_session_shims import install_agent_shims
from tests.stand_in_kit import RUN, build_kit, start_cli
from tests.test_workflow_evaluated_agent_turns import PLAN, fixture, memo_of
from tests.test_workflow_evaluated_edit_resume_accept import accept_command
from tests.test_workflow_evaluated_invalidate import _cli, _tree_bytes

completed = edits.completed


def test_attempts_survive_retry(tmp_path):
    kit = build_kit(tmp_path, ("claude", "claude"))
    kit.plan({"item1": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "0")
    _, stderr = process.communicate(timeout=60)
    assert process.returncode == 0, stderr
    (run,) = (kit.ws / ".orchestrate" / "runs").iterdir()
    before = _tree_bytes(run)

    view = project(run)
    latest_path = (kit.attempt_dir("item1") / "result.json").relative_to(run).as_posix()
    (latest,) = [n for n in view.nodes if n.result_path == latest_path]
    attempts = [n for n in view.nodes if n.kind == "attempt" and n.identity == latest.identity]
    assert [(n.attempt, n.status) for n in attempts] == [(1, "failed"), (2, "completed")]
    assert resolve(run, attempts[0].key, "inspect") == attempts[0]
    assert attempts[0].key != attempts[1].key
    assert load_evaluated_view(run)["steps"][latest.identity]["attempt"] == 2
    assert _tree_bytes(run) == before
    assert attempts[0].failure_code
    assert attempts[0].activation == attempts[1].activation
    assert any(segment.endswith("[1]") for segment in latest.activation)
    assert "then" in latest.activation
    assert attempts[0].parent == attempts[1].parent
    assert resolve(run, latest.source, "inspect").origin == latest.origin
    assert any(n.kind == "source" and n.sites and not n.uses for n in view.nodes)
    with pytest.raises(ValueError, match="refresh"):
        resolve(run, attempts[0].key, "steer")


def test_attempt_keys_survive_an_accepted_rebase_and_invalidation(completed, tmp_path):
    root, run = edits._copy(completed(edits.serial), tmp_path)
    before = project(run)
    (first,) = [n for n in before.nodes if n.kind == "attempt" and n.label == "s1"]
    (old,) = [n for n in before.nodes if n.kind == "attempt" and n.label == "s2"]
    edits.edit(root, "           (s2 ", f"           (x {edits.NEW})\n           (s2 ")
    result = _cli(root, *accept_command(edits.refused(root, run).stderr))
    assert result.returncode == 0, result.stderr

    rebased = project(run)
    assert rebased.revision != before.revision
    assert rebased.frontier > before.frontier
    assert resolve(run, first.key, "inspect") == first
    retired = resolve(run, old.key, "inspect")
    assert retired.status == "invalidated"
    assert retired.outcome == "completed"
    assert retired.origin == old.origin
    (new,) = [n for n in rebased.nodes if n.kind == "attempt" and n.label == "s2" and n.attempt == 2]
    assert new.revision != old.revision
    assert new.origin != old.origin
    assert new.source != old.source
    assert _cli(root, "invalidate", run.name, new.identity).returncode == 0

    (root / "pipe.orc").unlink()
    durable = _tree_bytes(run)
    assert resolve(run, old.key, "inspect") == retired
    latest = resolve(run, new.key, "inspect")
    assert latest.status == "invalidated"
    assert latest.invalidated_at > retired.invalidated_at
    assert _tree_bytes(run) == durable


def test_selections_refuse_cross_root_and_unreadable_authority(completed, tmp_path):
    _, run = edits._copy(completed(edits.serial), tmp_path)
    selection = next(n.key for n in project(run).nodes if n.kind == "attempt")
    other_root = tmp_path / "other-runs" / run.name
    shutil.copytree(run, other_root)
    with pytest.raises(ValueError):
        resolve(other_root, selection, "inspect")
    with pytest.raises(ValueError, match="refresh"):
        resolve(run, "missing", "inspect")

    (run / "memo.jsonl").write_bytes(b"{}\n")
    before = _tree_bytes(run)
    with pytest.raises(MemoError, match="memo_inconsistent"):
        resolve(run, selection, "inspect")
    assert _tree_bytes(run) == before


def test_agents_link_to_the_proven_predecessor_in_turn_order(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                        claude_home=tmp_path / "claude", plan=PLAN)
    result = _cli(tmp_path, "run", *fixture(tmp_path), "--no-chat")
    assert result.returncode == 0, result.stderr
    run, *_ = memo_of(tmp_path)

    view = project(run)
    turns = {n.label: n for n in view.nodes if n.effect_class == "agent_turn"}
    assert {tuple(resolve(run, key, "inspect").label for key in session.turns)
            for session in view.sessions} == {("a1", "a2"), ("b1", "b2")}
    assert turns["a2"].predecessor == turns["a1"].key
    assert turns["b2"].predecessor == turns["b1"].key
    assert turns["a1"].predecessor is None
    assert turns["a1"].agent == turns["a2"].agent != turns["b1"].agent


def test_shared_definition_links_every_checked_site_and_attempt(completed, tmp_path):
    _, run = edits._copy(completed(edits.procedure), tmp_path)
    view = project(run)

    sites = [n for n in view.nodes if n.kind == "attempt" and n.label == "u"]
    assert len(sites) == 2
    first, second = sites
    assert first.parent != second.parent
    assert first.source == second.source
    source = resolve(run, first.source, "inspect")
    assert source.sites == (first.identity, second.identity)
    assert source.uses == (first.key, second.key)


def test_unrelated_progress_keeps_a_running_attempt_selectable(tmp_path):
    kit = build_kit(tmp_path, ("claude", "claude"))
    kit.plan({"item0": "block", "item1": "block"})
    process = start_cli(kit, *RUN, "--no-chat")
    try:
        kit.wait_started("item0", "item1", process=process, timeout=30)
        (run,) = (kit.ws / ".orchestrate" / "runs").iterdir()
        before = project(run)
        (selected,) = [n for n in before.nodes if n.kind == "attempt" and any(s.endswith("[1]") for s in n.activation)]
        assert selected.status == "running"

        kit.release("item0")
        deadline = time.monotonic() + 15
        after = project(run)
        while after.frontier == before.frontier and time.monotonic() < deadline:
            time.sleep(0.05)
            after = project(run)
        assert after.frontier > before.frontier
        assert resolve(run, selected.key, "inspect") == selected
    finally:
        kit.release("item0")
        kit.release("item1")
        _, stderr = process.communicate(timeout=60)
    assert process.returncode == 0, stderr


def test_torn_tail_is_outside_the_projected_frontier(completed, tmp_path):
    _, run = edits._copy(completed(edits.serial), tmp_path)
    original = project(run)
    with (run / "memo.jsonl").open("ab") as journal:
        journal.write(b'{"record":"rebased"')
    before = _tree_bytes(run)

    assert project(run) == original
    assert _tree_bytes(run) == before


def test_workspace_context_and_scanned_directory_bind_selections(tmp_path):
    root = edits.serial(tmp_path / "ws")
    state_dir = tmp_path / "state"
    result = _cli(root, "run", *edits.RUN_ARGS, "--state-dir", str(state_dir))
    assert result.returncode == 0, result.stderr
    (run,) = state_dir.iterdir()

    bound = next(n for n in project(run, workspace=root).nodes if n.kind == "attempt")
    assert resolve(run, bound.key, "inspect", workspace=root) == bound
    with pytest.raises(ValueError, match="workspace"):
        resolve(run, bound.key, "inspect", workspace=tmp_path)
    file_context = tmp_path / "context"
    file_context.touch()
    with pytest.raises(RunAuthorityError, match="workspace.*directory"):
        project(run, workspace=file_context)

    alias = run.with_name("alias")
    alias.symlink_to(run, target_is_directory=True)
    with pytest.raises(ValueError, match="run directory"):
        resolve(alias, bound.key, "inspect", workspace=root)


@pytest.mark.parametrize("reader", ["project", "resolve"])
def test_legacy_workspace_context_matches_the_scanned_layout(completed, tmp_path, reader):
    root, run = edits._copy(completed(edits.serial), tmp_path)
    header = run / "run.json"
    legacy = json.loads(header.read_bytes())
    del legacy["result_root"]
    header.write_text(json.dumps(legacy))

    implicit = project(run)
    assert project(run, workspace=root) == implicit
    selected = next(n for n in implicit.nodes if n.kind == "attempt")
    assert resolve(run, selected.key, "inspect", workspace=root) == selected
    assert resolve(run, selected.key, "inspect") == selected

    with pytest.raises(RunAuthorityError, match="workspace"):
        if reader == "project":
            project(run, workspace=tmp_path)
        else:
            resolve(run, selected.key, "inspect", workspace=tmp_path)


def test_retired_state_only_run_has_the_existing_reader_refusal(tmp_path):
    run = tmp_path / "retired"
    run.mkdir()
    (run / "state.json").write_text('{"status":"completed"}')
    before = _tree_bytes(run)

    with pytest.raises(ValueError, match="workflow_execution_profile_retired"):
        project(run)
    assert _tree_bytes(run) == before


def test_ambiguous_selection_refuses_without_choosing_a_match(completed, tmp_path, monkeypatch):
    _, run = edits._copy(completed(edits.serial), tmp_path)
    view = project(run)
    node = next(n for n in view.nodes if n.kind == "attempt")
    # Model a duplicate key to exercise the refusal even though produced keys are distinct.
    duplicate = replace(node, label="another match")
    monkeypatch.setattr(live_sessions, "project", lambda *args, **kwargs: replace(view, nodes=(*view.nodes, duplicate)))

    with pytest.raises(live_sessions.SelectionError, match="selection_ambiguous"):
        resolve(run, node.key, "inspect")


def test_substituted_attempt_result_locator_refuses_inspection(completed, tmp_path):
    _, run = edits._copy(completed(edits.serial), tmp_path)
    view = project(run)
    (first,) = [n for n in view.nodes if n.kind == "attempt" and n.label == "s1"]
    (second,) = [n for n in view.nodes if n.kind == "attempt" and n.label == "s2"]
    journal = run / "memo.jsonl"
    rows = [json.loads(line) for line in journal.read_bytes().splitlines()]
    for row in rows:
        if row.get("result_path") == first.result_path:
            row["result_path"] = second.result_path
    journal.write_text("".join(json.dumps(row) + "\n" for row in rows))
    before = _tree_bytes(run)

    with pytest.raises(ValueError, match="result locator"):
        resolve(run, first.key, "inspect")
    assert _tree_bytes(run) == before
