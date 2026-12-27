"""Phase 3b T7: an acceptance killed in each crash window of Edit And Continue §4 (W1 to W5).

A gated launcher runs the public CLI with one function wrapped per window; at the window it publishes a marker and
blocks, and the test kills its process group (no sleeps decide anything). Afterwards the run is entirely under the
old program or entirely under the new one with the cut applied, nothing was dispatched before the record was
durable, and the next `resume` does what the design's table says. Commands are local Python stand-ins.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.evaluated.effect_inputs import _resolve_provider_effect_input
from orchestrator.workflow.evaluated.live_edit import preview_plan
from orchestrator.workflow.evaluated.live_control import edit_client
from orchestrator.workflow.evaluated.live_sessions import _inspection
from orchestrator.workflow.evaluated.live_source import edit_index_name, source_artifact_name
from orchestrator.workflow.evaluated.memo import current_digest
from tests import rebased_fixture as fx
from tests.stand_in_kit import RUN, call_processes, start_cli
from tests.test_live_cli import finished, run_dir, wait
from tests.test_live_edit import _edit_kit, _public_preview, _select
from tests.test_live_edit_hold import _await_preview, _confirmation_result, _launch_hook, _selection, _two_blocked_serial
from tests.test_live_join import joined
from tests.test_workflow_evaluated_edit_resume_plan import NEW, cmd, edit, run, serial, tree
from tests.workflow_inprocess_cli_helpers import cli_inprocess

ROOT = Path(__file__).resolve().parents[1]

_GATE = '''\
import os, signal, sys
from pathlib import Path

window, marker = os.environ["ORC_TEST_WINDOW"], Path(os.environ["ORC_TEST_MARKER"])


def stop():
    temporary = marker.with_name(marker.name + ".tmp")
    temporary.write_text(window)
    temporary.replace(marker)
    signal.pause()


def rebased(row):
    return isinstance(row, dict) and row.get("record") in {"rebased", "invalidated"}


from orchestrator.workflow import workspace_files
from orchestrator.workflow.evaluated import memo, views, runtime

if window in {"W0", "W1"}:              # the temporary file is synced, its name not yet taken
    real_rename = workspace_files.rename_noreplace_at
    def rename(*args):
        prefix = "source." if window == "W0" else "closed_program."
        if args[3].startswith(prefix) and ("--editable" not in sys.argv or Path("confirming-edit").is_file()):
            stop()
        return real_rename(*args)
    workspace_files.rename_noreplace_at = rename
elif window == "W2":                     # the artifact is durable, no record
    real_repair = memo.repair_torn_tail
    def repair(*args, **kwargs):
        stop()
    memo.repair_torn_tail = repair
elif window in {"W3", "W4"}:             # half a record; a complete record whose sync is not acknowledged
    real_append = memo.append_record
    def append(path, row, **kwargs):
        if not rebased(row):
            return real_append(path, row, **kwargs)
        encoded = memo._encode_record(row)
        with open(path, "ab") as journal:
            journal.write(encoded[: len(encoded) // 2] if window == "W3" else encoded)
        stop()
    memo.append_record = append
elif window in {"W5", "W6"}:            # the record is durable, before or after view publication
    real_publish = views.publish_evaluated_view
    def publish(authority, entry, **kwargs):
        if window == "W5" and rebased(entry.data):
            stop()
        result = real_publish(authority, entry, **kwargs)
        if window == "W6" and rebased(entry.data):
            stop()
        return result
    views.publish_evaluated_view = publish
elif window == "commit":                 # after each committed step: the kill suite's window
    real_runtime_append = runtime.append_record
    def committed(*args, **kwargs):
        entry = real_runtime_append(*args, **kwargs)
        if entry.data.get("record") == "committed":
            stop()
        return entry
    runtime.append_record = committed

'''


def env() -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}


def killed(root: Path, window: str, *args: str) -> None:
    """Run `orchestrator ARGS` until it reaches `window`, then kill its process group."""
    control = root.parent / f"control-{window}-{time.monotonic_ns()}"
    control.mkdir()
    (control / "gate.py").write_text(_GATE + "\nfrom orchestrator.cli import main\nraise SystemExit(main())\n")
    marker = control / "reached"
    process = subprocess.Popen([sys.executable, str(control / "gate.py"), *args], cwd=root,
                               env={**env(), "ORC_TEST_WINDOW": window, "ORC_TEST_MARKER": str(marker)},
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        deadline = time.monotonic() + 60
        while process.poll() is None and not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        if not marker.exists():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            pytest.fail(f"never reached {window}: {process.communicate(timeout=10)}")
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
        shutil.rmtree(control)


def accept_words(stderr: str) -> list[str]:
    (line,) = [line.strip() for line in stderr.splitlines() if " --accept-changes=plan-" in line]
    words = shlex.split(line)
    return words[words.index("resume"):]


def log(root: Path) -> list[str]:
    return (root / "log.txt").read_text().split()


def records(run_root: Path, kind: str) -> list[dict]:
    return [row for row in fx.rows(run_root) if row["record"] == kind]


def edited(tmp_path: Path) -> tuple[Path, Path, str]:
    """A completed four-step run, `x` inserted before `s2`; (workspace, run root, the printed command's token)."""
    root = serial(tmp_path / "ws")
    run_root = run(root)
    edit(root, "           (s2 ", f"           (x {NEW})\n           (s2 ")
    refused = cli_inprocess(root, "resume", run_root.name)
    assert refused.returncode == 2, refused.stderr
    return root, run_root, accept_words(refused.stderr)[-1].removeprefix("--accept-changes=")


IN_FORCE = {"W1": "old", "W2": "old", "W3": "old", "W4": "new", "W5": "new"}


def _live_candidate(kit, run):
    with _inspection(run, kit.ws, edits=True) as (capture, view):
        candidate, plan = preview_plan(capture, kit.ws, _select(view, b'"future"'), b'"replacement"')
        previous, = capture.prefix.frontiers
        updated, = plan.reuse.frontiers
        return candidate, previous, updated


@pytest.mark.parametrize("window", ["W0", *IN_FORCE, "W6"])
def test_live_edit_kill_recovers_exactly_one_source_and_program(tmp_path, monkeypatch, window):
    kit, files = _edit_kit(tmp_path, monkeypatch)
    original = tuple(path.read_bytes() for path in files)
    marker = tmp_path / "reached"
    monkeypatch.setenv("ORC_TEST_WINDOW", window)
    monkeypatch.setenv("ORC_TEST_MARKER", str(marker))
    with _launch_hook(kit.ws, (*RUN, "--editable"), _GATE) as proc:
        try:
            run = run_dir(kit.ws)
            kit.wait_started("item0", "item1", process=proc)
            header = (run / "run.json").read_bytes()
            with joined(kit.ws, run) as operator:
                token = _public_preview(kit, run, operator)
                candidate, previous, updated = _live_candidate(kit, run)
                (kit.ws / "confirming-edit").touch()
                operator.write(b"confirm " + token + b"\n")
                wait(lambda: marker.is_file() or proc.poll() is not None)
                assert marker.read_text() == window
                assert kit.launches("serial") == 0 and call_processes(kit) == []
                proc.kill()
                _, stderr = proc.communicate(timeout=10)
                assert proc.returncode == -signal.SIGKILL, stderr
        finally:
            kit.release("item0")
            kit.release("item1")
    accepted = window in {"W4", "W5", "W6"}
    source_path = run / source_artifact_name(candidate.bundle.revision)
    index_path = run / edit_index_name(candidate.bundle.revision, candidate.program.digest)
    assert source_path.exists() == (window != "W0")
    assert index_path.is_file()
    assert len(records(run, "rebased")) == accepted
    authority = load_run_authority(run)
    assert (authority.program.digest, authority.source_bundle.revision) == (
        (candidate.program.digest, candidate.bundle.revision) if accepted
        else (authority.header["program_digest"], authority.header["source_revision"]))
    if accepted:
        index = index_path.read_bytes()
        index_path.unlink()
    else:
        # Even hostile bytes at an orphan name give the previous revision no new authority.
        source_path.write_bytes(b"orphan source")
        index_path.write_bytes(b"orphan index")
    finished(start_cli(kit, "resume", run.name, "--no-chat"))
    assert len(records(run, "rebased")) == accepted
    assert [kit.launches(name) for name in ("item0", "item1", "serial")] == [1, 1, 1]
    frontier = updated if accepted else previous
    with _inspection(run, kit.ws) as (capture, _):
        serial = capture.snapshot.active_commits[frontier.identity]
        wanted = _resolve_provider_effect_input(capture.authority, frontier.node, frontier.operands,
            frontier.identity, kit.ws, frontier.reader, serial, serial.data["result_path"], None)
    assert sha256(kit.sent_as_digested("serial")).digest() == sha256(wanted.digested_prompt.encode()).digest()
    assert (run / "run.json").read_bytes() == header
    assert tuple(path.read_bytes() for path in files) == original
    if accepted:
        assert index_path.read_bytes() == index


@pytest.mark.parametrize("failure", ["sync", "view"])
def test_live_edit_publication_failure_stops_old_writer(tmp_path, monkeypatch, failure):
    kit, _ = _edit_kit(tmp_path, monkeypatch)
    monkeypatch.setenv("ORC_TEST_FAILURE", failure)
    hook = '''
import os
from pathlib import Path
from orchestrator.workflow.evaluated import views

failure = os.environ["ORC_TEST_FAILURE"]
fsync, publish = os.fsync, views.publish_evaluated_view
def fail_sync(fd):
    if failure == "sync" and Path("confirming-edit").is_file() and os.readlink(f"/proc/self/fd/{fd}").endswith("/memo.jsonl"):
        raise OSError(5, "injected memo sync failure")
    return fsync(fd)
def fail_view(authority, entry, **kwargs):
    if failure == "view" and entry.data["record"] == "rebased":
        raise OSError(5, "injected view failure")
    return publish(authority, entry, **kwargs)
os.fsync, views.publish_evaluated_view = fail_sync, fail_view
'''
    with _launch_hook(kit.ws, (*RUN, "--editable"), hook) as proc:
        try:
            run = run_dir(kit.ws)
            kit.wait_started("item0", "item1", process=proc)
            with joined(kit.ws, run) as operator:
                token = _public_preview(kit, run, operator)
                (kit.ws / "confirming-edit").touch()
                operator.write(b"confirm " + token + b"\n")
                operator.wait_for(b"change may be in force" if failure == "sync" else b"change is in force")
            _, stderr = proc.communicate(timeout=10)
            assert proc.returncode == 2, stderr
            assert "nothing was dispatched" in stderr
        finally:
            kit.release("item0")
            kit.release("item1")
    assert kit.launches("serial") == 0 and call_processes(kit) == []
    assert len(records(run, "rebased")) == 1 and not records(run, "terminal")
    finished(start_cli(kit, "resume", run.name, "--no-chat"))
    assert [kit.launches(name) for name in ("item0", "item1", "serial")] == [1, 1, 1]


def test_live_edit_retry_syncs_reused_artifacts_before_appending(tmp_path, monkeypatch):
    args = _two_blocked_serial(tmp_path, monkeypatch)
    hook = '''
import os, stat
from pathlib import Path
from orchestrator.workflow import workspace_files
from orchestrator.workflow.evaluated import memo

rename, fsync, append = workspace_files.rename_noreplace_at, os.fsync, memo.append_record
def renamed(*args):
    result = rename(*args)
    if Path("first-confirm").is_file() and args[3].startswith("closed_program."):
        Path("program-renamed").touch()
    return result
def synced(fd):
    directory = stat.S_ISDIR(os.fstat(fd).st_mode) and (Path(f"/proc/self/fd/{fd}").readlink() / "memo.jsonl").exists()
    if directory and Path("program-renamed").is_file() and not Path("sync-failed").is_file():
        Path("sync-failed").touch()
        raise OSError(5, "injected directory sync failure after rename")
    fsync(fd)
    if directory and Path("retry-confirm").is_file():
        with Path("ordering").open("a") as stream:
            print("sync", file=stream)
def appended(path, row, **kwargs):
    if row["record"] == "rebased":
        with Path("ordering").open("a") as stream:
            print("append", file=stream)
    return append(path, row, **kwargs)
workspace_files.rename_noreplace_at, os.fsync, memo.append_record = renamed, synced, appended
'''
    with _launch_hook(tmp_path, args, hook) as proc:
        run = run_dir(tmp_path)
        calls = tmp_path / "calls.log"
        wait(calls.is_file)
        generation, selection = _selection(tmp_path, run)
        with edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release").touch()
            first = _await_preview(request)
            (tmp_path / "first-confirm").touch()
            assert request("confirm", payload=first["token"])["state"] == "confirming"
            refused = _confirmation_result(request)
            assert refused["state"] == "refused" and refused.get("change_in_force") is None
        assert (tmp_path / "sync-failed").is_file()
        assert not records(run, "rebased")
        artifact, = run.glob("closed_program.*.json")
        identity = artifact.stat().st_ino
        bundle = run / source_artifact_name(first["preview"]["revision"])
        source_identity = bundle.stat().st_ino
        wait(lambda: len(calls.read_text().splitlines()) == 2)
        with edit_client(run, generation, uuid4().hex) as request:
            assert request("hold", selection, '"replacement"')["state"] == "draining"
            (tmp_path / "release-middle").touch()
            final = _await_preview(request)
            assert final["preview"]["program"] == first["preview"]["program"]
            (tmp_path / "retry-confirm").touch()
            assert request("confirm", payload=final["token"])["state"] == "confirming"
            assert _confirmation_result(request)["state"] == "applied"
        finished(proc)
    ordering = (tmp_path / "ordering").read_text().splitlines()
    assert ordering.count("append") == 1 and "sync" in ordering[:ordering.index("append")]
    assert artifact.stat().st_ino == identity
    assert bundle.stat().st_ino == source_identity
    assert len(records(run, "rebased")) == 1


@pytest.mark.parametrize("window", list(IN_FORCE))
def test_kill_in_each_window_leaves_the_old_program_or_the_new_one(tmp_path, window):
    root, run_root, token = edited(tmp_path)
    header = json.loads((run_root / "run.json").read_text())["program_digest"]
    dispatched = log(root)

    killed(root, window, "resume", run_root.name, f"--accept-changes={token}")

    assert log(root) == dispatched                                    # nothing ran before the record was durable
    in_force = current_digest(run_root, header)
    assert (in_force == header) == (IN_FORCE[window] == "old")
    artifacts = sorted(run_root.glob("closed_program.*.json"))
    assert len(artifacts) == (0 if window == "W1" else 1)
    if IN_FORCE[window] == "new":
        assert artifacts[0].name == f"closed_program.{in_force.removeprefix('sha256:')}.json"
        resumed = cli_inprocess(root, "resume", run_root.name)
        assert resumed.returncode == 0, resumed.stderr
        assert log(root) == [*dispatched, "x", "s2", "s3", "s4"] and len(records(run_root, "rebased")) == 1
        stale = cli_inprocess(root, "resume", run_root.name, f"--accept-changes={token}")
        assert stale.returncode == 2 and stale.stderr.startswith("[resume_preflight_failed] "), stale.stderr
        return
    if window == "W2":                       # reformatted since: same digest, other bytes; the artifact is reused
        kept = artifacts[0].read_bytes()
        source = (root / "pipe.orc").read_text()
        (root / "pipe.orc").write_text(";; reformatted\n" + source.replace("(let* (", "(let*\n      ("))
    again = cli_inprocess(root, "resume", run_root.name)
    assert again.returncode == 2 and again.stderr.startswith("[resume_program_changed] "), again.stderr
    assert accept_words(again.stderr)[-1] == f"--accept-changes={token}"
    done = cli_inprocess(root, *accept_words(again.stderr))
    assert done.returncode == 0, done.stderr
    assert log(root) == [*dispatched, "x", "s2", "s3", "s4"] and len(records(run_root, "rebased")) == 1
    assert (run_root / "memo.jsonl").read_bytes().endswith(b"\n")    # a torn tail (W3) was repaired, not kept
    if window == "W2":
        assert artifacts[0].read_bytes() == kept


def test_failed_sync_exits_2_and_says_the_change_may_be_in_force(tmp_path, monkeypatch):
    root, run_root, token = edited(tmp_path)
    dispatched = log(root)
    real_fsync, failed = os.fsync, []

    def fsync(fd):
        if not failed and os.readlink(f"/proc/self/fd/{fd}").endswith("memo.jsonl"):
            failed.append(fd)
            raise OSError(5, "injected sync failure")
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    done = cli_inprocess(root, "resume", run_root.name, f"--accept-changes={token}")
    monkeypatch.setattr(os, "fsync", real_fsync)

    assert done.returncode == 2, done.stderr
    assert done.stderr.startswith("[memo_sync_failed] "), done.stderr
    assert "the accepted change may be in force; nothing was dispatched" in done.stderr
    (report,) = [line.strip() for line in done.stderr.splitlines() if line.startswith("    ") and " report " in line]
    words = shlex.split(report)
    assert cli_inprocess(root, *words[words.index("report"):]).returncode == 0
    assert log(root) == dispatched
    resumed = cli_inprocess(root, "resume", run_root.name)        # the record survived: W5's outcome
    assert resumed.returncode == 0, resumed.stderr
    assert log(root) == [*dispatched, "x", "s2", "s3", "s4"]


def test_kills_under_an_edited_program_reach_the_uninterrupted_value(tmp_path):
    root = serial(tmp_path / "ws")
    (root / "fail-s3").write_text("")
    run_root = run(root, code=1)
    (root / "fail-s3").unlink()
    edit(root, "           (s3 ", f"           (x {cmd('x', 's2')})\n           (s3 ")
    clean = tmp_path / "clean"
    shutil.copytree(root, clean, ignore=shutil.ignore_patterns(".orchestrate", "log.txt"))
    expected = cli_inprocess(clean, "run", "pipe.orc", "--command-boundaries-file", "commands.json")
    assert expected.returncode == 0, expected.stderr
    refused = cli_inprocess(root, "resume", run_root.name)

    killed(root, "commit", *accept_words(refused.stderr))           # after x commits under the edited program
    while len(records(run_root, "committed")) < 5:                   # s1, s2, x, s3, s4: one kill after each commit
        killed(root, "commit", "resume", run_root.name)
    done = cli_inprocess(root, "resume", run_root.name)

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == expected.stdout.splitlines()[-1]
    assert log(root) == ["s1", "s2", "s3", "x", "s3", "s4"]           # s1 and s2 kept, each new step once


def test_journal_with_a_record_reduced_without_the_kind_is_memo_inconsistent(tmp_path, monkeypatch):
    """An older build, which knows no `rebased` record: it refuses the run and writes nothing."""
    from orchestrator.workflow.evaluated import memo, memo_reducer
    root, run_root, token = edited(tmp_path)
    assert cli_inprocess(root, "resume", run_root.name, f"--accept-changes={token}").returncode == 0
    before = tree(root)
    older = memo_reducer._RECORDS - {"rebased"}
    monkeypatch.setattr(memo_reducer, "_RECORDS", older)
    assert not memo.known_record("rebased")  # The writer and reader share the reducer’s registry.
    monkeypatch.setattr(memo_reducer, "_LAST", None, raising=False)

    for words, code in ((("resume", run_root.name), 2), (("invalidate", run_root.name, "workflow:pipe::run / s4"), 2),
                        (("report", "--run-id", run_root.name), 1)):
        done = cli_inprocess(root, *words)
        assert done.returncode == code and "record kind is missing or unknown" in done.stderr + done.stdout, (
            words, done.stderr)
    monkeypatch.undo()                       # the suite's fold guard re-reads the journal with this build's kinds
    after = tree(root)
    assert {name: after[name] for name in before} == before


@pytest.mark.parametrize("failure", ["view error", "unexpected error"])
def test_view_failure_after_the_record_exits_2_and_says_the_change_is_in_force(tmp_path, monkeypatch, failure):
    """Any failure once the record is durable, an unexpected exception included, exits 2 with the in-force lines."""
    from orchestrator.workflow.evaluated import views
    root, run_root, token = edited(tmp_path)
    dispatched, real = log(root), views.publish_evaluated_view
    error = views.ViewPublicationError if failure == "view error" else RuntimeError

    def publish(authority, entry, **kwargs):
        if entry.data["record"] == "rebased":
            raise error("injected view failure")
        return real(authority, entry, **kwargs)

    monkeypatch.setattr(views, "publish_evaluated_view", publish)
    done = cli_inprocess(root, "resume", run_root.name, f"--accept-changes={token}")
    monkeypatch.undo()

    assert done.returncode == 2 and "the accepted change is in force; nothing was dispatched" in done.stderr
    assert log(root) == dispatched and len(records(run_root, "rebased")) == 1
    resumed = cli_inprocess(root, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert log(root) == [*dispatched, "x", "s2", "s3", "s4"]
