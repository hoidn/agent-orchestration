"""`orchestrator fork` refusals (design run_fork_and_tune, F5): each raised before any step runs, with exit 2 and no
fork directory left behind, on the stand-ins of `tests/fork_tune_kit.py`."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import fork_tune_kit
from tests.fork_tune_kit import SITE, build, tree_digest

CHEAP = "claude-haiku-5-5"
CHANGE = SITE.format("change")

if shutil.which("bwrap") is None or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"]).returncode:
    pytest.skip("a fork needs bubblewrap: `bwrap --dev-bind / / true` fails here", allow_module_level=True)


def _parent(tmp_path: Path, source: str = fork_tune_kit.PIPE, *, snapshots: bool = True):
    kit = build(tmp_path / "k", source)
    extra = ("--snapshots", str(tmp_path / "snaps")) if snapshots else ()
    result = kit.run(*extra)
    assert result.returncode == 0, result.stderr
    (run_id,) = kit.run_ids()
    return kit, run_id


def _fork(kit, run_id: str, tmp_path: Path, *settings: str, at: str = CHANGE, env=None):
    argv = ["fork", run_id, "--at", at, *settings, "--snapshots", str(tmp_path / "snaps"), "--into",
            str(tmp_path / "fork")]
    if env is None:
        return kit.orc(*argv)
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=kit.ws, env=env,
                          capture_output=True, text=True, timeout=180)


def _refused(result, code: str, tmp_path: Path, kit, calls_before: int) -> tuple:
    return (result.returncode, f"[{code}]" in result.stderr, (tmp_path / "fork").exists(),
            len(kit.calls()) == calls_before)


def _assert_refused(kit, run_id, tmp_path, code, *settings, at=CHANGE, env=None):
    calls, before = len(kit.calls()), tree_digest(kit.ws)
    result = _fork(kit, run_id, tmp_path, *settings, at=at, env=env)
    assert _refused(result, code, tmp_path, kit, calls) == (2, True, False, True), result.stderr
    assert tree_digest(kit.ws) == before


def test_a_running_parent_is_refused(tmp_path):
    from orchestrator.run_lock import run_writer_lock

    kit, run_id = _parent(tmp_path)
    with run_writer_lock(kit.ws / ".orchestrate" / "runs" / run_id):
        _assert_refused(kit, run_id, tmp_path, "fork_parent_running", "--model", CHEAP)


def test_an_edited_parent_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    assert kit.orc("invalidate", run_id, SITE.format("docs")).returncode == 0
    _assert_refused(kit, run_id, tmp_path, "fork_parent_edited", "--model", CHEAP)


def test_an_unknown_site_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id, tmp_path, "fork_site_unknown", "--model", CHEAP, at=SITE.format("nowhere"))


def test_a_command_site_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id, tmp_path, "fork_site_not_provider", "--model", CHEAP, at=SITE.format("report"))


def test_a_site_the_parent_did_not_reach_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, fork_tune_kit.REPAIR)
    (repair,) = [site for site in _sites(kit, run_id) if site.endswith("/ repair")]
    _assert_refused(kit, run_id, tmp_path, "fork_site_not_reached", "--model", CHEAP, at=repair)


def test_a_setting_given_as_an_input_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, fork_tune_kit.INPUT_MODEL)
    _assert_refused(kit, run_id, tmp_path, "fork_setting_not_literal", "--model", CHEAP)


def test_a_role_the_manifest_does_not_bind_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id, tmp_path, "fork_provider_unbound", "--provider", "providers.nowhere")


def test_a_fork_that_changes_nothing_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id, tmp_path, "fork_no_change", "--model", fork_tune_kit.PARENT_MODEL)


def test_a_literal_shared_by_two_sites_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, fork_tune_kit.SHARED)
    site = next(identity for identity in _sites(kit, run_id) if identity.startswith(SITE.format("change")))
    _assert_refused(kit, run_id, tmp_path, "fork_edit_not_local", "--model", CHEAP, at=site)


def test_a_parent_run_without_snapshots_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, snapshots=False)
    _assert_refused(kit, run_id, tmp_path, "fork_snapshot_missing", "--model", CHEAP)


def test_a_snapshot_whose_journal_prefix_changed_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    index = tmp_path / "snaps" / run_id / "index.jsonl"
    rows = [json.loads(line) for line in index.read_text().splitlines()]
    rows[2]["journal_sha256"] = "0" * 64
    index.write_text("".join(json.dumps(row) + "\n" for row in rows))
    _assert_refused(kit, run_id, tmp_path, "fork_snapshot_stale", "--model", CHEAP)


def test_a_program_with_a_parallel_map_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, fork_tune_kit.PARALLEL)
    _assert_refused(kit, run_id, tmp_path, "fork_class_unsupported", "--model", CHEAP, at=SITE.format("docs"))


def test_a_cut_before_the_site_is_refused(tmp_path):
    """`change` rewrites the prompt `plan` bound, so the plan at `docs` cuts at `plan`."""
    kit = build(tmp_path / "k")
    kit.flaws({fork_tune_kit.PARENT_MODEL: {"change": "rewrite_plan_prompt"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    _assert_refused(kit, run_id, tmp_path, "fork_cut_moved", "--model", CHEAP, at=SITE.format("docs"))


def test_a_missing_bwrap_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path)
    env = {**kit.env(), "PATH": os.pathsep.join([str(kit.bin), os.path.dirname(sys.executable)])}
    assert shutil.which("bwrap", path=env["PATH"]) is None
    _assert_refused(kit, run_id, tmp_path, "fork_same_path_unavailable", "--model", CHEAP, env=env)


def test_an_existing_destination_is_refused_and_kept(tmp_path):
    kit, run_id = _parent(tmp_path)
    (tmp_path / "fork").mkdir()
    (tmp_path / "fork" / "mine").write_text("keep\n")
    result = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    assert (result.returncode, "[fork_destination_exists]" in result.stderr,
            (tmp_path / "fork" / "mine").read_text()) == (2, True, "keep\n"), result.stderr


def test_a_refused_fork_leaves_no_directory(tmp_path):
    """Refused inside the namespace, after the fork directory was written."""
    kit = build(tmp_path / "k")
    kit.flaws({fork_tune_kit.PARENT_MODEL: {"change": "rewrite_plan_prompt"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    result = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=SITE.format("docs"))
    assert (result.returncode, (tmp_path / "fork").exists(), list(tmp_path.glob("fork*"))) == (2, False, []), \
        result.stderr


def _sites(kit, run_id: str) -> list[str]:
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.machine import site_nodes

    return list(site_nodes(load_run_authority(kit.ws / ".orchestrate" / "runs" / run_id).program))


def test_a_git_worktree_workspace_is_warned_at_snapshot_time_and_refused(tmp_path):
    """A worktree's index, HEAD and branch lie outside the workspace directory (`.git` is a file), so a forked
    step's commit would land on the parent's branch."""
    def git(*argv: str, cwd: Path) -> str:
        return subprocess.run(["git", *argv], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "main", cwd=repo)
    git("config", "user.email", "a@example.invalid", cwd=repo)
    git("config", "user.name", "a", cwd=repo)
    (repo / "README").write_text("r\n")
    git("add", "-A", cwd=repo)
    git("commit", "-qm", "base", cwd=repo)
    (tmp_path / "k").mkdir()
    git("worktree", "add", "-q", "-b", "task", str(tmp_path / "k" / "ws"), cwd=repo)
    kit = build(tmp_path / "k")
    (kit.ws / ".gitignore").write_text(".orchestrate/\n")
    # every coding step commits its work, as an agent in a worktree does
    kit.stand_in('if flaw == "break":', 'if role == "change":\n    import subprocess\n'
                 '    subprocess.run(["git", "add", "-A", "."], cwd=root)\n'
                 '    subprocess.run(["git", "commit", "-qm", f"change by {model}"], cwd=root)\nif flaw == "break":')
    parent = kit.run("--snapshots", str(tmp_path / "snaps"))
    assert parent.returncode == 0, parent.stderr
    (run_id,) = kit.run_ids()
    head, status = git("rev-parse", "task", cwd=kit.ws), git("status", "--short", cwd=kit.ws)
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    assert ("fork_git_outside_workspace" in parent.stderr, fork.returncode,
            "[fork_git_outside_workspace]" in fork.stderr,
            (tmp_path / "fork").exists()) == (True, 2, True, False), (parent.stderr[-300:], fork.stderr[-300:])
    assert (git("rev-parse", "task", cwd=kit.ws), git("status", "--short", cwd=kit.ws)) == (head, status)


@pytest.mark.parametrize("place", ["workspace", "snapshots"])
def test_a_fork_directory_inside_the_parent_is_refused(tmp_path, place):
    kit, run_id = _parent(tmp_path)
    before = (tree_digest(kit.ws), tree_digest(tmp_path / "snaps"))
    into = kit.ws / "forks" / "one" if place == "workspace" else tmp_path / "snaps" / run_id / "one"
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(tmp_path / "snaps"),
                   "--into", str(into))
    assert (fork.returncode, "[fork_destination_inside_parent]" in fork.stderr, into.exists(),
            (tree_digest(kit.ws), tree_digest(tmp_path / "snaps")) == before) == (2, True, False, True), fork.stderr


@pytest.mark.parametrize("place", ["workspace", "snapshots"])
def test_a_tune_out_inside_the_parent_is_refused(tmp_path, place):
    kit, run_id = _parent(tmp_path)
    before = (tree_digest(kit.ws), tree_digest(tmp_path / "snaps"))
    out = kit.ws / "tuned" if place == "workspace" else tmp_path / "snaps" / "tuned"
    (tmp_path / "candidates.json").write_text(json.dumps([{"provider": "providers.claude", "model": CHEAP,
                                                           "effort": "high"}]))
    tune = kit.orc("tune", run_id, "--snapshots", str(tmp_path / "snaps"), "--candidates",
                   str(tmp_path / "candidates.json"), "--out", str(out))
    assert (tune.returncode, "[tune_out_inside_parent]" in tune.stderr, out.exists(),
            (tree_digest(kit.ws), tree_digest(tmp_path / "snaps")) == before) == (2, True, False, True), tune.stderr


def test_a_refused_fork_leaves_no_directory_when_the_workspace_holds_a_read_only_directory(tmp_path):
    kit = build(tmp_path / "k")
    (kit.ws / "vendor").mkdir()
    (kit.ws / "vendor" / "lib.txt").write_text("v\n")
    (kit.ws / "vendor").chmod(0o555)
    kit.flaws({fork_tune_kit.PARENT_MODEL: {"change": "rewrite_plan_prompt"}})
    try:
        assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
        (run_id,) = kit.run_ids()
        result = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=SITE.format("docs"))
        assert (result.returncode, "[fork_cut_moved]" in result.stderr, (tmp_path / "fork").exists()) == (
            2, True, False), result.stderr
    finally:
        subprocess.run(["chmod", "-R", "u+rwx", str(tmp_path)], check=False)     # so pytest can delete its basetemp


# ---- named refusals in place of tracebacks and wrong codes (review finding 11) ------------------------------------

def _failing_bwrap(kit, tmp_path: Path) -> dict:
    """The kit's environment with a `bwrap` on PATH that fails every call."""
    stub = tmp_path / "failing-bwrap"
    stub.mkdir()
    (stub / "bwrap").write_text("#!/bin/sh\nexit 1\n")
    (stub / "bwrap").chmod(0o755)
    return {**kit.env(), "PATH": os.pathsep.join([str(stub), str(kit.bin), os.path.dirname(sys.executable)])}


def test_a_mistyped_run_id_is_refused_by_name(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id + "x", tmp_path, "fork_run_not_found", "--model", CHEAP)


def test_a_setting_that_is_not_printable_ascii_is_refused_by_name(tmp_path):
    kit, run_id = _parent(tmp_path)
    _assert_refused(kit, run_id, tmp_path, "fork_setting_value_invalid", "--model", "claude-haikü")


def test_continue_without_a_working_bwrap_is_refused_by_name(tmp_path):
    kit, run_id = _parent(tmp_path)
    assert _fork(kit, run_id, tmp_path, "--model", CHEAP, "--no-run").returncode == 0
    calls = len(kit.calls())
    result = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "fork", "--continue", str(tmp_path / "fork")],
                            cwd=kit.ws, env=_failing_bwrap(kit, tmp_path), capture_output=True, text=True, timeout=180)
    assert (result.returncode, "[fork_same_path_unavailable]" in result.stderr, "Traceback" in result.stderr,
            len(kit.calls()) - calls) == (2, True, False, 0), result.stderr[-400:]


def _tune(kit, run_id: str, tmp_path: Path, candidates: list[dict], *extra: str, env=None):
    (tmp_path / "candidates.json").write_text(json.dumps(candidates))
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", "tune", run_id, "--snapshots",
                           str(tmp_path / "snaps"), "--candidates", str(tmp_path / "candidates.json"), "--out",
                           str(tmp_path / "out"), *extra], cwd=kit.ws, env=env or kit.env(), capture_output=True,
                          text=True, timeout=180)


HAIKU = {"provider": "providers.claude", "model": CHEAP, "effort": "high"}


@pytest.mark.parametrize("case", ["failing bwrap", "mistyped run id", "non-ascii candidate"])
def test_tune_refuses_by_name(tmp_path, case):
    kit, run_id = _parent(tmp_path)
    calls = len(kit.calls())
    if case == "failing bwrap":
        result, code = _tune(kit, run_id, tmp_path, [HAIKU], "--verify", "true",
                             env=_failing_bwrap(kit, tmp_path)), "fork_same_path_unavailable"
    elif case == "mistyped run id":
        result, code = _tune(kit, run_id + "x", tmp_path, [HAIKU]), "tune_run_not_found"
    else:
        result, code = _tune(kit, run_id, tmp_path, [{**HAIKU, "effort": "hígh"}]), "tune_candidates_invalid"
    assert (result.returncode, f"[{code}]" in result.stderr, "Traceback" in result.stderr,
            len(kit.calls()) - calls) == (2, True, False, 0), result.stderr[-400:]


def test_the_run_root_is_copied_under_the_parents_writer_lock(tmp_path):
    """A writer that takes the parent's lock after the fork was prepared refuses the copy, and nothing is left."""
    from argparse import Namespace

    from orchestrator.cli.commands.fork import ForkRefusal, make, prepare
    from orchestrator.run_lock import run_writer_lock

    kit, run_id = _parent(tmp_path)
    args = Namespace(run_id=run_id, at=CHANGE, snapshots=str(tmp_path / "snaps"), rerun=False, provider=None,
                     model=CHEAP, effort=None)
    prepared = prepare(args, kit.ws)
    with run_writer_lock(kit.ws / ".orchestrate" / "runs" / run_id), pytest.raises(ForkRefusal) as refused:
        make(prepared, tmp_path / "fork")
    assert refused.value.code == "fork_parent_running"


# ---- git state outside the workspace, in every layout (second review, finding 2) ---------------------------------

COMMITTING = ('if role == "change":\n    import subprocess\n'
              '    subprocess.run(["git", "add", "-A", "."], cwd=root, capture_output=True)\n'
              '    subprocess.run(["git", "commit", "-qm", f"change by {model}"], cwd=root, capture_output=True)\n'
              'if flaw == "break":')


def _git(*argv: str, cwd: Path, env=None) -> str:
    return subprocess.run(["git", *argv], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout.strip()


def _repository(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git("init", "-q", "-b", "main", cwd=path)
    _git("config", "user.email", "a@example.invalid", cwd=path)
    _git("config", "user.name", "a", cwd=path)
    (path / "README").write_text("r\n")
    _git("add", "README", cwd=path)
    _git("commit", "-qm", "base", cwd=path)


def _git_layout(tmp_path: Path, layout: str):
    """(kit, the repository whose HEAD a commit in the workspace moves, extra environment)."""
    if layout == "subdirectory_of_a_clone":             # the workspace is k/ws inside the repository k
        _repository(tmp_path / "k")
        (tmp_path / "k" / ".gitignore").write_text(".orchestrate/\nbin/\nkit/\nsource/\n")
        return build(tmp_path / "k"), tmp_path / "k", {}
    if layout == "clone_at_the_workspace":              # .git inside the workspace: forkable
        kit = build(tmp_path / "k")
        _repository(kit.ws)
        (kit.ws / ".gitignore").write_text(".orchestrate/\n")
        return kit, kit.ws, {}
    _repository(tmp_path / "store")
    kit = build(tmp_path / "k")
    if layout == "git_dir_in_the_environment":
        return kit, tmp_path / "store", {"GIT_DIR": str(tmp_path / "store" / ".git"), "GIT_WORK_TREE": str(kit.ws)}
    os.symlink(tmp_path / "store" / ".git", kit.ws / ".git")      # dot_git_is_a_link
    (kit.ws / ".gitignore").write_text(".orchestrate/\n")
    return kit, kit.ws, {}


@pytest.mark.parametrize("layout", ["subdirectory_of_a_clone", "git_dir_in_the_environment", "dot_git_is_a_link",
                                    "clone_at_the_workspace"])
def test_a_repository_outside_the_workspace_is_refused_in_every_layout(tmp_path, layout):
    kit, repository, extra = _git_layout(tmp_path, layout)
    kit.stand_in('if flaw == "break":', COMMITTING)
    env = {**kit.env(), **extra}
    run = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "run", "pipe.orc", "--no-chat",
                          *fork_tune_kit.MANIFESTS, "--snapshots", str(tmp_path / "snaps")], cwd=kit.ws, env=env,
                         capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stderr
    (run_id,) = kit.run_ids()
    head = _git("rev-parse", "HEAD", cwd=repository, env=env)
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP, env=env)
    expected = (0, False) if layout == "clone_at_the_workspace" else (2, True)
    assert ((fork.returncode, "[fork_git_outside_workspace]" in fork.stderr), _git("rev-parse", "HEAD", cwd=repository,
            env=env)) == (expected, head), fork.stderr[-400:]
