"""`orchestrator fork`: a copy of a finished run continued from one provider site with one setting changed, in the
workspace as it was before that site, at the parent's path (design run_fork_and_tune, F1 to F4), on the stand-ins
of `tests/fork_tune_kit.py`."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from orchestrator.cli.commands.fork import own_usage
from tests import fork_tune_kit
from tests.fork_tune_kit import (PARENT_MODEL, SITE, SLEEPY, build, in_another_namespace_at, outcome,
                                 tree_digest, wait_for)

CHEAP = "claude-haiku-5-5"
CHANGE = SITE.format("change")

if shutil.which("bwrap") is None or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"]).returncode:
    pytest.skip("a fork needs bubblewrap: `bwrap --dev-bind / / true` fails here", allow_module_level=True)


def _parent(tmp_path: Path):
    """A finished parent run with snapshots; the cheap model writes nothing at `change`."""
    kit = build(tmp_path / "k")
    kit.flaws({CHEAP: {"change": "nothing"}})
    snapshots = tmp_path / "snaps"
    result = kit.run("--snapshots", str(snapshots))
    assert (result.returncode, outcome(result, kit.ws)) == (0, "DONE"), result.stderr
    (run_id,) = kit.run_ids()
    return kit, snapshots, run_id


def _edited(source: str, site: str, model: str) -> str:
    """`source` with the model literal of the call form bound to `site` replaced."""
    head, tail = source.split(f"({site} (provider-result", 1)
    return head + f"({site} (provider-result" + tail.replace(f'"{PARENT_MODEL}"', f'"{model}"', 1)


def _accept_in_place(kit, run_id: str):
    """Edit the parent's source and accept the plan over the finished workspace, as `resume --accept-changes`."""
    from orchestrator.workflow.evaluated.rebase import plan_resume

    (kit.ws / "pipe.orc").write_text(_edited((kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    token = plan_resume(kit.ws / ".orchestrate" / "runs" / run_id, kit.ws).token
    return kit.orc("resume", run_id, f"--accept-changes={token}", "--no-chat")


def test_a_fork_gives_the_fresh_runs_verdict_where_accepting_in_place_does_not(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(snapshots),
                   "--into", str(tmp_path / "fork"))
    forked = outcome(fork, tmp_path / "fork" / "workspace")

    fresh_kit = build(tmp_path / "fresh")
    fresh_kit.flaws({CHEAP: {"change": "nothing"}})
    (fresh_kit.ws / "pipe.orc").write_text(_edited((fresh_kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    fresh = fresh_kit.run()

    in_place = _accept_in_place(kit, run_id)
    assert (fork.returncode, fresh.returncode, in_place.returncode) == (0, 0, 0), (fork.stderr, in_place.stderr)
    assert {"accepted in place": outcome(in_place, kit.ws), "fork": forked, "fresh run": outcome(fresh, fresh_kit.ws)} == {
        "accepted in place": "DONE", "fork": "FAILED", "fresh run": "FAILED"}


def test_the_parent_is_unchanged_and_the_fork_ran_at_its_path(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    before = (tree_digest(kit.ws), tree_digest(snapshots))
    parent_calls = len(kit.calls())
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(snapshots),
                   "--into", str(tmp_path / "fork"))
    assert fork.returncode == 0, fork.stderr
    assert (tree_digest(kit.ws), tree_digest(snapshots)) == before
    assert [(call["role"], call["model"], call["cwd"]) for call in kit.calls()[parent_calls:]] == [
        ("change", CHEAP, str(kit.ws)), ("docs", PARENT_MODEL, str(kit.ws))]
    assert (tmp_path / "fork" / "workspace" / ".orchestrate" / "runs" / run_id / "memo.jsonl").exists()


def _fork(kit, run_id: str, tmp_path: Path, *settings: str, at: str = CHANGE, into: str = "fork"):
    return kit.orc("fork", run_id, "--at", at, *settings, "--snapshots", str(tmp_path / "snaps"), "--into",
                   str(tmp_path / into))


def _usage(kit, workspace: Path) -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(workspace.glob(".orchestrate/runs/*/effects/*/attempt-*/usage.json"))]


def test_a_cross_vendor_fork_runs_the_site_on_the_other_cli_and_meters_it(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    parent_calls = len(kit.calls())
    fork = _fork(kit, run_id, tmp_path, "--provider", "providers.codex", "--model", "gpt-6-luna", "--effort", "medium")
    assert (fork.returncode, outcome(fork, tmp_path / "fork" / "workspace")) == (0, "DONE"), fork.stderr
    assert fork.stderr.count("[provider_host_access]") == 2 and "[provider_host_access]" not in fork.stdout
    assert [(call["tool"], call["role"], call["model"], call["effort"]) for call in kit.calls()[parent_calls:]] == [
        ("codex", "change", "gpt-6-luna", "medium"), ("claude", "docs", PARENT_MODEL, "high")]
    record = json.loads((tmp_path / "fork" / "fork.json").read_text())
    assert record["changes"] == [{"setting": "provider", "before": "providers.claude", "after": "providers.codex"},
                                 {"setting": "model", "before": PARENT_MODEL, "after": "gpt-6-luna"},
                                 {"setting": "effort", "before": "high", "after": "medium"}]
    own = own_usage(tmp_path / "fork")
    luna = (1000 * 0.1 + 200 * 0.5) / 1e6
    sonnet = (1000 * 2 + 200 * 10) / 1e6
    assert (own["calls"], own["unknown_attempts"], round(own["cost_usd"], 9), own["models"]["served"]) == (
        2, 0, round(luna + sonnet, 9), ["claude-sonnet-5-5", "gpt-6-luna"])
    assert "turn.completed.usage" in [usage["source"] for usage in _usage(kit, tmp_path / "fork" / "workspace")]


def test_rerun_runs_the_parents_setting_again_from_the_site(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    parent_calls = len(kit.calls())
    fork = _fork(kit, run_id, tmp_path, "--rerun")
    rows = _journal(tmp_path / "fork" / "workspace")
    assert (fork.returncode, outcome(fork, tmp_path / "fork" / "workspace")) == (0, "DONE"), fork.stderr
    assert [(call["role"], call["model"]) for call in kit.calls()[parent_calls:]] == [
        ("change", PARENT_MODEL), ("docs", PARENT_MODEL)]
    assert ([row["record"] for row in rows if row["record"] in ("invalidated", "rebased")],
            json.loads((tmp_path / "fork" / "fork.json").read_text())["changes"]) == ([], [])


def test_a_fork_at_a_loop_site_runs_every_later_round_again(tmp_path):
    kit = build(tmp_path / "k", fork_tune_kit.LOOP)
    kit.flaws({CHEAP: {"change": "nothing"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    parent_calls = len(kit.calls())
    site = SITE.format("change / body / loop:n[*] / round")
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=site)
    fresh_kit = build(tmp_path / "fresh", fork_tune_kit.LOOP.replace('"claude-sonnet-5-5" :effort "high" :returns Note)))',
                                                                   f'"{CHEAP}" :effort "high" :returns Note)))'))
    fresh_kit.flaws({CHEAP: {"change": "nothing"}})
    fresh = fresh_kit.run()
    assert [(call["role"], call["model"]) for call in kit.calls()[parent_calls:]] == [
        ("change", CHEAP), ("change", CHEAP), ("docs", PARENT_MODEL)], fork.stderr
    assert (outcome(fork, tmp_path / "fork" / "workspace"), outcome(fresh, fresh_kit.ws)) == ("FAILED", "FAILED")


def test_a_workspace_file_that_names_its_path_points_into_the_fork(tmp_path):
    kit = build(tmp_path / "k", linked=True)
    kit.flaws({CHEAP: {"change": "nothing"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    assert ((kit.ws / "link.txt").read_text().strip(), (kit.ws / "src/app.txt").read_text()) == (
        str(kit.ws / "src/app.txt"), "correct\n")
    assert (fork.returncode, outcome(fork, tmp_path / "fork" / "workspace")) == (0, "FAILED"), fork.stderr


def test_own_usage_counts_only_attempts_after_the_fork(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=SITE.format("docs"))
    assert fork.returncode == 0, fork.stderr
    own = own_usage(tmp_path / "fork")
    record = json.loads((tmp_path / "fork" / "fork.json").read_text())
    assert (own["calls"], round(own["cost_usd"], 9), len(_usage(kit, tmp_path / "fork" / "workspace"))) == (
        1, round((1000 * 0.1 + 200 * 0.5) / 1e6, 9), 3)
    assert (record["parent"]["journal_bytes"], record["snapshot"]["journal_bytes"] < len(_journal_bytes(kit.ws))) == (
        len(_journal_bytes(kit.ws)), True)


def test_a_source_outside_the_workspace_is_edited_in_a_copy_at_its_path(tmp_path):
    kit = build(tmp_path / "k", outside=True)
    kit.flaws({CHEAP: {"change": "nothing"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    source = kit.source.read_bytes()
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    assert (fork.returncode, outcome(fork, tmp_path / "fork" / "workspace"), kit.source.read_bytes() == source,
            [call["model"] for call in kit.calls()][-2:]) == (0, "FAILED", True, [CHEAP, PARENT_MODEL]), fork.stderr


def test_no_run_records_the_fork_and_continue_runs_it(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    parent_calls = len(kit.calls())
    made = _fork(kit, run_id, tmp_path, "--model", CHEAP, "--no-run")
    record = json.loads((tmp_path / "fork" / "fork.json").read_text())
    assert (made.returncode, len(kit.calls()), "--continue" in made.stdout) == (0, parent_calls, True), made.stderr
    journal = _journal_bytes(kit.ws)
    assert (record["parent"]["workspace"], record["parent"]["run_id"], record["parent"]["journal_bytes"],
            record["parent"]["journal_sha256"], record["site"], record["snapshot"]["identity"],
            record["snapshot"]["seq"], record["token"].startswith("plan-"),
            record["program_digest"] != record["parent"]["program_digest"]) == (
        str(kit.ws), run_id, len(journal), hashlib.sha256(journal).hexdigest(), CHANGE, CHANGE, 2, True, True)
    continued = kit.orc("fork", "--continue", str(tmp_path / "fork"))
    assert (continued.returncode, outcome(continued, tmp_path / "fork" / "workspace"),
            [call["model"] for call in kit.calls()[parent_calls:]]) == (0, "FAILED", [CHEAP, PARENT_MODEL]), \
        continued.stderr


def test_the_forks_record_digests_the_journal_prefix_it_inherited(tmp_path):
    """Forks of one run at one cut share a prefix; the record holds the cut and the digest of the bytes before it
    (boundary invariant 1, the lineage record)."""
    kit, snapshots, run_id = _parent(tmp_path)
    made = _fork(kit, run_id, tmp_path, "--rerun", "--no-run")
    snapshot = json.loads((tmp_path / "fork" / "fork.json").read_text())["snapshot"]
    inherited = _journal_bytes(tmp_path / "fork" / "workspace")
    assert (made.returncode, 0 < len(inherited) < len(_journal_bytes(kit.ws)), snapshot["journal_bytes"],
            snapshot.get("journal_sha256")) == (0, True, len(inherited), hashlib.sha256(inherited).hexdigest()), \
        made.stderr


def test_a_fork_made_in_a_forks_workspace_is_refused(tmp_path):
    """A `--rerun` fork's journal holds no `rebased` record, so only its place says that it is a fork: a fork made
    there would run at the first fork's path, not at the parent's."""
    kit, snapshots, run_id = _parent(tmp_path)
    assert _fork(kit, run_id, tmp_path, "--rerun").returncode == 0
    second = kit.orc("fork", run_id, "--at", CHANGE, "--rerun", "--no-run", "--snapshots", str(snapshots), "--into",
                     str(tmp_path / "fork2"), cwd=tmp_path / "fork" / "workspace")
    assert (second.returncode, "[fork_parent_edited]" in second.stderr, (tmp_path / "fork2").exists()) == (
        2, True, False), second.stderr[-400:]


def _journal_bytes(workspace: Path) -> bytes:
    (memo,) = workspace.glob(".orchestrate/runs/*/memo.jsonl")
    return memo.read_bytes()


def _journal(workspace: Path) -> list[dict]:
    return [json.loads(line) for line in _journal_bytes(workspace).splitlines()]


# ---- a fork's run root holds only what existed before the forked step (review finding 1) -------------------------

# The cheap coder is right only when it finds the stronger model's result for this very step somewhere under the
# workspace. A fresh run has no such file; a fork whose run root held the parent's later records would.
PEEK = '''if flaw == "peek":
    found = any("change by claude-sonnet-5-5" in path.read_text(errors="replace")
                for path in root.rglob("*") if path.is_file())
    flaw = None if found else "wrong"
if flaw != "nothing":'''


def test_a_forked_step_cannot_read_what_the_parents_later_steps_recorded(tmp_path):
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw != "nothing":', PEEK)
    kit.flaws({CHEAP: {"change": "peek"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    fresh_kit = build(tmp_path / "fresh")
    fresh_kit.stand_in('if flaw != "nothing":', PEEK)
    fresh_kit.flaws({CHEAP: {"change": "peek"}})
    (fresh_kit.ws / "pipe.orc").write_text(_edited((fresh_kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    fresh = fresh_kit.run()
    assert (fork.returncode, fresh.returncode) == (0, 0), (fork.stderr, fresh.stderr)
    assert outcome(fork, tmp_path / "fork" / "workspace") == outcome(fresh, fresh_kit.ws) == "FAILED"


def test_a_forks_run_root_holds_only_what_existed_before_the_step(tmp_path):
    """Every file under a fork's run root, before it continues, existed when the snapshot was taken: the journal is
    the parent's first `journal_bytes`, no derived view, and only attempt directories started before that offset."""
    kit, snapshots, run_id = _parent(tmp_path)
    made = _fork(kit, run_id, tmp_path, "--model", CHEAP, "--no-run", at=SITE.format("docs"))
    assert made.returncode == 0, made.stderr
    offset = json.loads((tmp_path / "fork" / "fork.json").read_text())["snapshot"]["journal_bytes"]
    parent_journal = _journal_bytes(kit.ws)
    before, position = set(), 0
    for line in parent_journal.splitlines(keepends=True):
        row = json.loads(line)
        if row["record"] == "started" and position < offset:
            before.add(Path(row["result_path"]).parent.as_posix())
        position += len(line)
    run_root = tmp_path / "fork" / "workspace" / ".orchestrate" / "runs" / run_id
    files = sorted(path.relative_to(run_root).as_posix() for path in run_root.rglob("*") if path.is_file())
    attempts = {"/".join(name.split("/")[:3]) for name in files if name.startswith("effects/")}
    assert ((run_root / "memo.jsonl").read_bytes() == parent_journal[:offset], attempts == before,
            sorted(name for name in files if not name.startswith("effects/"))) == (
        True, True, ["closed_program.json", "memo.jsonl", "run.json", "run.lock"]), files


# ---- a fork's processes end with it (review finding 6) ------------------------------------------------------------

def _start(kit, *argv: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=kit.ws, env=kit.env(),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _sleepy_parent(tmp_path: Path):
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw == "break":', SLEEPY)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    (kit.control / "sleep").write_text("")
    return kit, run_id


def test_a_terminated_fork_leaves_no_process_running(tmp_path):
    kit, run_id = _sleepy_parent(tmp_path)
    fork = _start(kit, "fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(tmp_path / "snaps"),
                  "--into", str(tmp_path / "fork"))
    try:
        wait_for(kit.control / "started-docs", fork, "the forked docs step")
        fork.send_signal(signal.SIGTERM)
        fork.wait(timeout=30)
        time.sleep(2)
        left = in_another_namespace_at(kit.ws)
    finally:
        for pid in in_another_namespace_at(kit.ws):
            os.kill(pid, signal.SIGKILL)
    assert left == []


def test_an_interrupted_fork_is_refused_beside_a_live_attempt_and_continues_after_it(tmp_path):
    kit, run_id = _sleepy_parent(tmp_path)
    into = tmp_path / "fork"
    fork = _start(kit, "fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(tmp_path / "snaps"),
                  "--into", str(into))
    first = None
    try:
        wait_for(kit.control / "started-docs", fork, "the forked docs step")
        fork.send_signal(signal.SIGTERM)
        fork.wait(timeout=30)
        (kit.control / "started-docs").unlink()
        first = _start(kit, "fork", "--continue", str(into))
        wait_for(kit.control / "started-docs", first, "the continued docs step")
        beside = kit.orc("fork", "--continue", str(into))
        first.send_signal(signal.SIGTERM)
        first.wait(timeout=30)
    finally:
        for pid in in_another_namespace_at(kit.ws):
            os.kill(pid, signal.SIGKILL)
    (kit.control / "sleep").unlink()
    after = kit.orc("fork", "--continue", str(into))
    assert (beside.returncode, "workspace_run_already_active" in beside.stderr, after.returncode,
            outcome(after, into / "workspace")) == (2, True, 0, "DONE"), (
        beside.stderr[-400:], after.stderr[-400:])


# ---- what a forked step cannot write (review finding 5) -----------------------------------------------------------

# At `docs` the stand-in tries to overwrite the parent's snapshot of the workspace before `change`, the fork's
# record (found from the mount table, as any process in the namespace can) and the file TAMPER_SOURCE.
TAMPER = '''if role == "docs" and os.environ.get("TAMPER"):
    targets = list(Path(os.environ["TAMPER"]).glob("*/2/src/app.txt"))
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        if line.split()[4] == str(root):
            targets.append(Path(line.split()[3]).parent / "fork.json")
    if os.environ.get("TAMPER_SOURCE"):
        targets.append(Path(os.environ["TAMPER_SOURCE"]))
    for target in targets:
        try:
            target.write_text("{}")
        except OSError:
            pass
if flaw == "break":'''


def test_a_forked_step_cannot_write_the_parents_snapshots_or_the_forks_record(tmp_path, monkeypatch):
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw == "break":', TAMPER)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    before = tree_digest(tmp_path / "snaps")
    monkeypatch.setenv("TAMPER", str(tmp_path / "snaps"))
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=SITE.format("docs"))
    record = json.loads((tmp_path / "fork" / "fork.json").read_text())
    assert (fork.returncode, tree_digest(tmp_path / "snaps") == before, record.get("site")) == (
        0, True, SITE.format("docs")), fork.stderr


def test_a_rerun_step_cannot_write_a_source_outside_the_workspace(tmp_path, monkeypatch):
    kit = build(tmp_path / "k", outside=True)
    kit.stand_in('if flaw == "break":', TAMPER)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    source = kit.source.read_bytes()
    monkeypatch.setenv("TAMPER", str(tmp_path / "snaps"))
    monkeypatch.setenv("TAMPER_SOURCE", str(kit.source))
    fork = _fork(kit, run_id, tmp_path, "--rerun", at=SITE.format("docs"))
    assert (fork.returncode, kit.source.read_bytes() == source) == (0, True), fork.stderr


def test_a_forks_plan_cancels_nothing_so_it_warns_of_no_rollback(tmp_path):
    """The fork's journal ends before SITE, so its plan cuts nothing: no step is cancelled and resume's warning about
    files that cancelled steps wrote has nothing to say."""
    kit, snapshots, run_id = _parent(tmp_path)
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP)
    rebased = [row for row in _journal(tmp_path / "fork" / "workspace") if row["record"] == "rebased"]
    assert (fork.returncode, [row["from_offset"] for row in rebased], "rolled back" in fork.stdout + fork.stderr) == (
        0, [None], False), fork.stderr


# ---- a forked step cannot read the parent's later snapshots (second review, finding 1) ----------------------------

# The cheap coder is right only when some `app.txt` two levels above its working directory already holds the
# answer. Beside a fresh run there is none; beside a fork lies the parent's snapshot directory, whose next snapshot
# (taken before `docs`) is the workspace as the parent's `change` left it.
LOOK_AROUND = '''if flaw == "look_around":
    found = any(path.read_text(errors="replace") == "correct\\n" for path in root.parent.parent.rglob("app.txt")
                if path.is_file() and root not in path.parents)
    flaw = None if found else "wrong"
if flaw != "nothing":'''


def test_a_forked_step_cannot_read_the_parents_later_snapshots(tmp_path):
    kit = build(tmp_path / "p" / "k")
    kit.stand_in('if flaw != "nothing":', LOOK_AROUND)
    kit.flaws({CHEAP: {"change": "look_around"}})
    assert kit.run("--snapshots", str(tmp_path / "p" / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    into = tmp_path / "forks" / "one"
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(tmp_path / "p" / "snaps"),
                   "--into", str(into))
    fresh_kit = build(tmp_path / "f" / "k")
    fresh_kit.stand_in('if flaw != "nothing":', LOOK_AROUND)
    fresh_kit.flaws({CHEAP: {"change": "look_around"}})
    (fresh_kit.ws / "pipe.orc").write_text(_edited((fresh_kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    fresh = fresh_kit.run("--snapshots", str(tmp_path / "f" / "snaps"))
    assert (fork.returncode, fresh.returncode) == (0, 0), (fork.stderr, fresh.stderr)
    assert outcome(fork, into / "workspace") == outcome(fresh, fresh_kit.ws) == "FAILED"


# ---- a failed fork is continued as a fork, never from the host (second review, finding 3) -------------------------

def _failed_fork(tmp_path: Path):
    """A fork at `docs` whose cheap `docs` step fails: the fork ends failed, with `docs` to run again."""
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw != "nothing":', 'if flaw == "fail":\n    sys.exit(1)\nif flaw != "nothing":')
    kit.flaws({CHEAP: {"docs": "fail"}})
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    fork = _fork(kit, run_id, tmp_path, "--model", CHEAP, at=SITE.format("docs"))
    assert fork.returncode == 1, fork.stderr
    return kit, run_id, fork


def test_a_failed_fork_says_how_to_continue_the_fork_not_the_parent(tmp_path):
    kit, run_id, fork = _failed_fork(tmp_path)
    said = (fork.stdout + fork.stderr).splitlines()
    assert ([line for line in said if f"fork --continue {tmp_path / 'fork'}" in line] != [],
            [line for line in said if f"resume {run_id}" in line]) == (True, []), said[-12:]


def test_resume_in_a_forks_directory_does_not_run_a_step_outside_the_namespace(tmp_path):
    kit, run_id, _failed = _failed_fork(tmp_path)
    kit.flaws({})
    calls = len(kit.calls())
    resumed = kit.orc("resume", run_id, "--no-chat", cwd=tmp_path / "fork" / "workspace")
    invalidated = kit.orc("invalidate", run_id, SITE.format("docs"), cwd=tmp_path / "fork" / "workspace")
    outside = [call["cwd"] for call in kit.calls()[calls:] if call["cwd"] != str(kit.ws)]
    assert (resumed.returncode, "[fork_workspace_outside_namespace]" in resumed.stderr, invalidated.returncode,
            "[fork_workspace_outside_namespace]" in invalidated.stderr, outside) == (2, True, 2, True, []), (
        resumed.stderr[-400:], invalidated.stderr[-400:])
