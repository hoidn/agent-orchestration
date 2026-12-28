"""Two agents, four typed turns: distinct native identities, predecessor lineage, exactly four dispatches."""
from __future__ import annotations

import json
import os
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import read_memo
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.test_workflow_evaluated_invalidate import _cli

SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Draft (text String)) (defrecord Feedback (notes List[String]))
  (defprompt draft (:fills (task :text)) -> Draft "Draft: {task}")
  (defprompt review (:fills (text :text)) -> Feedback "Review: {text}")
  (defprompt revise (:fills (text :text) (notes :value List[String])) -> Draft "Revise: {text} {notes}")
  (defprompt execute (:fills (text :text)) -> Feedback "Execute: {text}")
  (defworkflow run ((task String)) -> Feedback
    (let* ((designer (agent providers.claude :model "planner" :effort "high"))
           (reviewer (agent providers.codex :model "reviewer" :effort "high"))
           (a1 (provider-result designer :prompt (draft :task task) :timeout-sec 60))
           (b1 (provider-result reviewer :prompt (review :text a1.text) :timeout-sec 60))
           (a2 (provider-result designer :prompt (revise :text a1.text :notes b1.notes) :timeout-sec 60))
           (b2 (provider-result reviewer :prompt (execute :text a2.text) :timeout-sec 60)))
      b2)))'''

PLAN = {"claude": [{"mode": "success", "result": {"text": "d1"}}, {"mode": "success", "result": {"text": "d2"}}],
        "codex": [{"mode": "success", "result": {"notes": ["n"]}}, {"mode": "success", "result": {"notes": ["done"]}}]}


def fixture(root: Path, source: str = SOURCE) -> list[str]:
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex"}))
    return ["main.orc", "--source-root", str(root), "--provider-externs-file", "providers.json", "--input", "task=t"]


def memo_of(root: Path):
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    authority = load_run_authority(run_root)
    classes = site_classes(authority.program)
    return run_root, authority, classes, read_memo(authority.memo_path, classes)


def turns(memo, classes):
    return {i.rsplit("/ ", 1)[1]: c.data for i, c in memo.active_commits.items() if classes[i] == "agent_turn"}


@contextmanager
def _managed_four_turns(root, monkeypatch, *, task="t", managed=True):
    from orchestrator.workflow.evaluated import runtime
    from tests.test_live_scheduler import _Adapter
    from tests.test_provider_observation import _FakeObservationBackend
    from tests.test_workflow_evaluated_command_lifecycle import _publish
    from tests.workflow_lisp_closed_program_helpers import build

    source = SOURCE
    if managed:
        source = source.replace("(a1 (provider-result", "(answer (with-lead designer (let* ((a1 (provider-result")
        source = source.replace("      b2)))", "      b2))))\n      answer)))")
    fixture(root, source)
    plan = {**PLAN, "claude": [{**PLAN["claude"][0], "tool_activity": True}, PLAN["claude"][1]]}
    install_agent_shims(root / "bin", monkeypatch, codex_home=root / "codex", claude_home=root / "claude", plan=plan)
    program = build(root, source, entry_path="main.orc",
        providers={"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex"})
    monkeypatch.setattr(runtime, "managed_adapter", lambda authority: _Adapter(2))
    monkeypatch.setattr(runtime, "observation_backend", lambda: _FakeObservationBackend())
    run = root / ".orchestrate" / "runs" / "run-1"
    with _publish(root, program, run_root=run, inputs={"task": task}) as authority:
        yield authority, program


def _run_managed(authority, root, task):
    from orchestrator.workflow.evaluated import runtime

    failures = []
    assert runtime.execute_pure_run(authority, {"task": task}, run_id="run-1",
        workspace=root, on_error=failures.append) == (0, {"notes": ["done"]}), failures


def test_historical_exchange(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.live_sessions import exchange, project

    task = "first-designer-task"
    before_advance = []
    with _managed_four_turns(tmp_path, monkeypatch, task=task) as (authority, _program):
        run = authority.run_root

        def capture_first_exchange(row):
            if row["record"] == "committed" and row.get("identity", "").endswith("/ a1"):
                path = (run / row["result_path"]).with_name("exchange.txt")
                before_advance.append(path.read_text(encoding="utf-8"))

        _run_managed(replace(authority, observer=capture_first_exchange), tmp_path, task)
    (tmp_path / "claude").rename(tmp_path / "archived-native-store")
    projection = project(run)
    first = next(node for node in projection.nodes if node.kind == "attempt" and node.label == "a1")
    second = next(node for node in projection.nodes if node.kind == "attempt" and node.label == "a2")
    assert first.outcome == second.outcome == "completed" and second.predecessor == first.key
    attachment = (run / first.result_path).with_name("exchange.txt")
    first_exchange, = before_advance
    assert exchange(run, first.key).text == first_exchange
    assert exchange(run, first.key).status == "verified"
    prompt, _, result = first_exchange.partition("\n\nResult\n")
    assert task in prompt and json.loads(result) == {"text": "d1"}
    assert attachment.stat().st_mode & 0o777 == 0o600
    assert b"PRIVATE SHIM COMMAND" in attachment.with_name("stdout.txt").read_bytes()
    attachment.write_bytes(b"substituted")
    assert exchange(run, first.key).status == "corrupt"
    attachment.unlink()
    assert exchange(run, first.key).status == "missing"
    outside = tmp_path / "outside.txt"
    outside.write_text(first_exchange, encoding="utf-8")
    attachment.symlink_to(outside)
    assert exchange(run, first.key).status == "corrupt"
    assert exchange(run, first.key).text is None
    attachment.unlink()
    attachment.hardlink_to(outside)
    assert exchange(run, first.key).status == "corrupt"
    attachment.unlink()
    attachment.write_text(first_exchange, encoding="utf-8")
    attachment.chmod(0o600)
    old = attachment.parent
    moved = old.with_name("moved")
    old.rename(moved)
    old.symlink_to(moved, target_is_directory=True)
    assert exchange(run, first.key).status == "corrupt"
    _root, _authority, classes, memo = memo_of(tmp_path)
    assert turns(memo, classes)["a1"]["value"] == {"text": "d1"}
    assert len(shim_requests(tmp_path)) == 4


@pytest.mark.parametrize("oversized", [False, True])
def test_historical_exchange_marks_sanitized_and_truncated_content(tmp_path, monkeypatch, oversized):
    from orchestrator.workflow.evaluated import live_sessions

    secret = "sk-test-should-never-appear"
    task = f"\x1b[2J <b>read</b> /home/example/private.txt {secret} "
    if oversized:
        task += "ó" * 40_000
    with _managed_four_turns(tmp_path, monkeypatch, task=task) as (authority, _program):
        _run_managed(authority, tmp_path, task)
        run = authority.run_root
    first = next(node for node in live_sessions.project(run).nodes if node.kind == "attempt" and node.label == "a1")
    exchange = live_sessions.exchange(run, first.key)
    assert exchange.status == ("truncated" if oversized else "verified")
    assert ("truncated" if oversized else "sanitized") in exchange.omissions
    assert exchange.text.endswith('Result\n{"text":"d1"}\n')
    assert all(text not in exchange.text for text in ("\x1b", "<b>", "/home/example/private.txt", secret))
    assert len(exchange.text.encode()) <= 64 * 1024


@pytest.mark.parametrize("remove_attachment", [False, True])
def test_historical_exchange_survives_pending_turn_recovery(tmp_path, monkeypatch, remove_attachment):
    from orchestrator.workflow.evaluated import effect_execution, live_sessions, runtime
    from orchestrator.workflow.evaluated.replay import discover_prefix
    from orchestrator.workflow import workspace_files as files_module
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    append = runtime._append_effect_commit
    rename = files_module.rename_noreplace_at

    def interrupt(source_fd, source, target_fd, target):
        rename(source_fd, source, target_fd, target)
        if target == "exchange.txt":
            raise KeyboardInterrupt

    with _managed_four_turns(tmp_path, monkeypatch) as (authority, program):
        with monkeypatch.context() as interrupted:
            interrupted.setattr(files_module, "rename_noreplace_at", interrupt)
            with pytest.raises(KeyboardInterrupt):
                _run_managed(authority, tmp_path, "t")
        sites = site_classes(program)
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        reached, = discover_prefix(authority, snapshot).frontiers
        pending = snapshot.pending_starts[reached.identity].data
        attachment = (authority.run_root / pending["result_path"]).with_name("exchange.txt")
        assert attachment.exists(), "the staged rename must precede the commit"
        first = next(node for node in live_sessions.project(authority.run_root).nodes if node.identity == reached.identity)
        assert live_sessions.exchange(authority.run_root, first.key).status == "unavailable"
        frozen = attachment.read_bytes()
        inode = attachment.stat().st_ino
        if remove_attachment:
            attachment.unlink()
        else:
            directory_inode = attachment.parent.stat().st_ino
            fsync = os.fsync
            publish = WorkspaceFiles.publish_new
            reused = False
            synced = set()

            def publish_collision(files, path, content):
                nonlocal reused
                try:
                    publish(files, path, content)
                except FileExistsError:
                    if path == "exchange.txt":
                        reused = True
                    raise

            def record_sync(fd):
                if reused:
                    synced.add(os.fstat(fd).st_ino)
                fsync(fd)

            def check_sync(authority, committed, fatal_publication):
                assert {inode, directory_inode} <= synced
                append(authority, committed, fatal_publication)

            monkeypatch.setattr(WorkspaceFiles, "publish_new", publish_collision)
            monkeypatch.setattr(os, "fsync", record_sync)
            monkeypatch.setattr(runtime, "_append_effect_commit", check_sync)

        with closing(WorkspaceFiles(tmp_path)) as workspace_files:
            attempt = runtime.prepare_effect(authority, reached.node, reached.operands, reached.identity,
                owner=reached.owner, reader=reached.reader, workspace=tmp_path, run_files=authority.run_files,
                workspace_files=workspace_files, site_classes=sites, provider_executor=None)
            assert attempt.recovered and attempt.managed is None
            result = runtime.finish_effect(attempt, effect_execution.perform_external(attempt))
        assert result.json_value() == {"text": "d1"}
        assert attachment.read_bytes() == frozen
        if not remove_attachment:
            assert attachment.stat().st_ino == inode
        first = next(node for node in live_sessions.project(authority.run_root).nodes if node.identity == reached.identity)
        assert first.attempt == pending["attempt"] and first.status == "completed"
        assert live_sessions.exchange(authority.run_root, first.key).status == "verified"
    assert len(shim_requests(tmp_path)) == 1


def test_historical_exchange_bounds_work_before_redaction_and_json(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import live_sessions
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    limit = live_sessions._EXCHANGE_SECTION_LIMIT
    secret = "API_KEY=sk-private-credential"

    class OversizedPrompt(bytes):
        def decode(self, *args, **kwargs):
            pytest.fail("oversized prompt reached the UTF-8 decoder")

    prompt = OversizedPrompt((("a" * (limit - 16)) + " " + secret + ("z" * limit)).encode())
    reply = {"value": "y" * (limit * 3)}
    sanitize = live_sessions.terminal_safe_text
    encode = live_sessions.canonical_json_bytes

    def bounded_sanitize(text):
        assert len(text) <= limit, "oversized content reached the sanitizer"
        return sanitize(text)

    def bounded_encode(value):
        assert value is not reply, "oversized result reached the JSON encoder"
        return encode(value)

    monkeypatch.setattr(live_sessions, "terminal_safe_text", bounded_sanitize)
    monkeypatch.setattr(live_sessions, "canonical_json_bytes", bounded_encode)
    with closing(WorkspaceFiles(tmp_path)) as files:
        resolved = SimpleNamespace(canonical_cut=SimpleNamespace(task_slice=prompt))
        attempt = SimpleNamespace(attempt_files=files, recovered=False, resolved=resolved)
        proof = live_sessions._freeze_exchange(attempt, {"effect_class": "provider", "value": reply}, "turn-1")
        text = files.read("exchange.txt").decode()
    assert "truncated" in proof["exchange_omissions"]
    assert "API_KEY" not in text and "sk-private" not in text


@pytest.mark.parametrize("direct", [False, True])
def test_historical_exchange_ordinary_completion_skips_journal_read(tmp_path, monkeypatch, direct):
    from orchestrator.workflow.evaluated import runtime
    from tests.test_live_scheduler import _program
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    finish = runtime.finish_effect
    read = runtime.read_memo
    counts = []

    def track(attempt, *args, **kwargs):
        if attempt.node["class"] not in {"provider", "agent_turn"}:
            return finish(attempt, *args, **kwargs)
        with monkeypatch.context() as tracking:
            calls = []

            def count(*args, **kwargs):
                calls.append(args[0])
                return read(*args, **kwargs)

            tracking.setattr(runtime, "read_memo", count)
            result = finish(attempt, *args, **kwargs)
        counts.append(len(calls))
        return result

    monkeypatch.setattr(runtime, "finish_effect", track)
    if direct:
        install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
            claude_home=tmp_path / "claude", plan={"codex": [{"result": "done"}]})
        with _publish(tmp_path, _program(tmp_path, "(provider (job))")) as authority:
            assert runtime.execute_pure_run(authority, {}, run_id="run-1", workspace=tmp_path) == (0, "done")
        assert counts == [0]
    else:
        with _managed_four_turns(tmp_path, monkeypatch, managed=False) as (authority, _program):
            _run_managed(authority, tmp_path, "t")
        assert counts == [0, 0, 0, 0]


def test_historical_exchange_recovered_provider_stays_pending_on_attachment_failure(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import runtime
    from orchestrator.workflow.evaluated.parallel import ParallelPublicationError
    from tests.test_live_scheduler import _Adapter, _program
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    program = _program(tmp_path, "(parallel ((work (provider (job)))) work)")
    adapter = _Adapter(2)
    monkeypatch.setattr(runtime, "managed_adapter", lambda authority: adapter)
    original = runtime.finish_effect
    completions = []

    def retain(attempt, outcome, **kwargs):
        completions.append((attempt, outcome))
        return original(attempt, outcome, **kwargs)

    def interrupt(*args):
        raise KeyboardInterrupt

    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as interrupted:
            interrupted.setattr(runtime, "finish_effect", retain)
            interrupted.setattr(runtime, "_append_effect_commit", interrupt)
            with pytest.raises(KeyboardInterrupt):
                runtime.execute_pure_run(authority, {}, run_id="run-1", workspace=tmp_path)
        (attempt, outcome), = completions
        directory = Path(attempt.result_path).parent
        with closing(authority.run_files.subroot(directory)) as files:
            files.write_atomic("exchange.txt", b"substituted")
            recovered = replace(attempt, attempt_files=files, managed=None, recovered=True)
            with pytest.raises(ParallelPublicationError):
                original(recovered, outcome)
        snapshot = read_memo(authority.memo_path, attempt.site_classes, run_files=authority.run_files)
        assert set(snapshot.pending_starts) == {attempt.identity}
        assert attempt.identity not in snapshot.active_commits
    assert adapter.started == [attempt.identity]


def test_historical_exchange_selects_checked_service_occurrence(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import live_sessions, runtime
    from tests.test_live_scheduler import _Adapter, _program, _run
    from tests.test_provider_observation import _FakeObservationBackend

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
        claude_home=tmp_path / "claude", plan={"codex": [{"result": "answer"}]})
    monkeypatch.setattr(runtime, "observation_backend", lambda: _FakeObservationBackend())
    program = _program(tmp_path, """(let* ((lead (agent provider)))
        (with-lead lead (parallel ((work (provider (job)))) work)))""")
    result, failures, _, snapshot = _run(tmp_path, monkeypatch, program, _Adapter(2, open_questions=True))
    assert result == (0, "done"), failures
    (identity, ordinal), = snapshot.live.services.values()
    run = tmp_path / ".state" / "runs" / "run-1"
    nodes = live_sessions.project(run).nodes
    service = next(node for node in nodes if node.identity == identity and node.attempt == ordinal)
    provider = next(node for node in nodes if node.effect_class == "provider")
    assert service.effect_class == "agent_turn" and service.status == "completed"
    captured = live_sessions.exchange(run, service.key)
    assert captured.status == "verified"
    assert captured.text.endswith(f"\n\nResult\n{snapshot.live.outcomes[identity, ordinal].data['value']}\n")
    assert live_sessions.exchange(run, provider.key).status == "verified"


def test_historical_exchange_validates_receipt_fields_separately(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import live_sessions
    from orchestrator.workflow.evaluated.memo import MemoError, reduce_memo
    from orchestrator.workflow.run_ref.contracts import canonical_json_bytes

    with _managed_four_turns(tmp_path, monkeypatch) as (authority, program):
        _run_managed(authority, tmp_path, "t")
        run = authority.run_root
        journal = authority.memo_path
        states = [json.loads(line) for line in journal.read_bytes().splitlines()]
    classes = site_classes(program)
    first = next(node for node in live_sessions.project(run).nodes if node.kind == "attempt" and node.label == "a1")
    allocation = next(row for row in states if row.get("effect_class") == "agent")
    row = next(row for row in states if row.get("effect_class") == "agent_turn")
    digest, omissions = row["exchange_digest"], row["exchange_omissions"]

    def bytes_with_changes():
        return b"".join(canonical_json_bytes(state) + b"\n" for state in states)

    row["exchange_digest"] = "not a digest"
    with pytest.raises(MemoError, match="exchange_digest"):
        reduce_memo(bytes_with_changes(), classes, run=run.name)
    row["exchange_digest"] = digest
    row["exchange_omissions"] = [*omissions, "unrecognized"]
    with pytest.raises(MemoError, match="exchange omissions"):
        reduce_memo(bytes_with_changes(), classes, run=run.name)
    row.pop("exchange_digest")
    row.pop("exchange_omissions")
    allocation.update(exchange_digest=digest, exchange_omissions=omissions)
    with pytest.raises(MemoError, match="exchange evidence requires an exact managed"):
        reduce_memo(bytes_with_changes(), classes, run=run.name)
    allocation.pop("exchange_digest")
    allocation.pop("exchange_omissions")
    journal.write_bytes(bytes_with_changes())
    assert live_sessions.exchange(run, first.key).status == "unavailable"


def test_clean_run_commits_four_turns_on_two_native_sessions(tmp_path, monkeypatch) -> None:
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = _cli(tmp_path, "run", *fixture(tmp_path))
    assert run.returncode == 0, run.stderr
    run_root, _authority, classes, memo = memo_of(tmp_path)
    assert memo.terminal.data == {"record": "terminal", "outcome": "completed", "value": {"notes": ["done"]}}
    t = turns(memo, classes)
    assert set(t) == {"a1", "b1", "a2", "b2"}
    assert [t[k]["value"] for k in ("a1", "b1", "a2", "b2")] == [{"text": "d1"}, {"notes": ["n"]}, {"text": "d2"}, {"notes": ["done"]}]
    designer = t["a1"]["proof"]["agent"]; reviewer = t["b1"]["proof"]["agent"]
    assert designer.endswith("/ designer") and reviewer.endswith("/ reviewer")
    assert (t["a1"]["proof"]["predecessor"], t["a2"]["proof"]["predecessor"]) == (None, t["a1"]["identity"])
    assert (t["b1"]["proof"]["predecessor"], t["b2"]["proof"]["predecessor"]) == (None, t["b1"]["identity"])
    assert t["a1"]["proof"]["locator"] == t["a2"]["proof"]["locator"] != t["b1"]["proof"]["locator"] == t["b2"]["proof"]["locator"]
    assert t["a2"]["proof"]["position"]["end_line"] > t["a1"]["proof"]["position"]["end_line"]
    assert (t["a1"]["proof"]["adapter"], t["b1"]["proof"]["adapter"]) == ("claude_stream_json_stdout", "codex_exec_jsonl_stdout")
    # predecessor is a dependency even where the prompt does not consume it (b2 reads a2 only)
    assert t["b1"]["identity"] in t["b2"]["depends_on"] and designer in t["a1"]["depends_on"]
    for row in t.values():
        assert (row["identity"], row["attempt"]) in memo.settlements
        assert "exchange_digest" not in row and "exchange_omissions" not in row
        assert not (run_root / Path(row["result_path"]).parent / "exchange.txt").exists()
    requests = shim_requests(tmp_path)
    assert [r["tool"] for r in requests] == ["claude", "codex", "claude", "codex"]
    assert requests[0]["session"] == requests[2]["session"] and "--resume" in requests[2]["argv"] and "--resume" not in requests[0]["argv"]
    assert requests[1]["session"] == requests[3]["session"] and "resume" in requests[3]["argv"]
    assert all("--model" in r["argv"] or "--model" in " ".join(r["argv"]) for r in requests)
    attempt = run_root / Path(t["a1"]["result_path"]).parent
    receipt = json.loads((attempt / "receipt.json").read_text())
    assert receipt["completion"] == "completed" and receipt["locator"] == t["a1"]["proof"]["locator"]
    assert receipt["position_after"] == t["a1"]["proof"]["position"] and receipt["result_digest"] == t["a1"]["result_digest"]
    assert receipt["pgid"] is not None and receipt["leader_start_time"] is not None       # launch facts recorded at bind (R3) ...
    assert receipt["config_digest"] == t["a1"]["proof"]["config_digest"]                    # ... and monotone: they survive completion


def test_input_parts_bind_agent_and_predecessor(tmp_path, monkeypatch) -> None:
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    _root, _authority, classes, memo = memo_of(tmp_path)
    t = turns(memo, classes)
    for name, row in t.items():
        assert {"agent", "predecessor", "declaration", "values", "policy", "params", "prompt", "dependency_rows", "delivery"} <= set(row["input_parts"])
    assert t["a1"]["input_parts"]["agent"] == t["a2"]["input_parts"]["agent"] != t["b1"]["input_parts"]["agent"]
    assert t["a1"]["input_parts"]["predecessor"] != t["a2"]["input_parts"]["predecessor"]


def test_completed_resume_is_readonly_and_dispatches_nothing(tmp_path, monkeypatch) -> None:
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    run_root, *_ = memo_of(tmp_path)
    before = {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"}
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"} == before
    assert len(shim_requests(tmp_path)) == 4


def test_receipt_updates_are_monotone(tmp_path) -> None:
    from orchestrator.workflow.evaluated.agent_sessions import Receipt, read_receipt, write_receipt
    from orchestrator.workflow.evaluated.agent_turns import update_receipt
    from orchestrator.workflow.evaluated.memo import MemoError
    from orchestrator.workflow.workspace_files import WorkspaceFiles
    files = WorkspaceFiles(tmp_path)
    write_receipt(files, Receipt(run_id="r", agent="a", turn="t", attempt=1, predecessor=None, input_digest="sha256:" + "0" * 64,
                                 adapter="codex_exec_jsonl_stdout", config_digest="sha256:" + "0" * 64, mode="fresh", locator=None,
                                 pgid=None, leader_start_time=None, position_before=None, position_after=None, completion="intent", result_digest=None))
    update_receipt(files, completion="launching", pgid=4242, leader_start_time=77)
    done = update_receipt(files, locator="sess", position_after={"turn_id": "t", "end_line": 9}, completion="completed")
    assert (done.pgid, done.leader_start_time, done.locator, done.completion) == (4242, 77, "sess", "completed")   # launch facts survive later writes
    assert (read_receipt(files).pgid, read_receipt(files).leader_start_time) == (4242, 77)
    with pytest.raises(MemoError, match="memo_inconsistent"):
        update_receipt(files, completion="intent")                                          # never backwards
    files.close()


def test_policy_mismatch_refuses_before_dispatch(tmp_path, monkeypatch) -> None:
    from orchestrator.workflow.evaluated.agent_sessions import AgentBinding
    from orchestrator.workflow.evaluated.agent_turns import AgentTurnError, check_origins
    with pytest.raises(AgentTurnError) as excinfo:
        check_origins({"origins": ["codex"]}, AgentBinding("x", "r", "claude_unrestricted_workspace", {}, "sha256:" + "0" * 64))
    assert excinfo.value.code == "agent_policy_mismatch"


# Kill-free seam: the executor has bound the child (receipt `launching`) and the CLI completed normally; completion
# verification then raises an exception the coordinator does not map. Task 11 reuses this driver for the resume half.
BROKEN_VERIFY = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns
verify = agent_turns._verify_completion
def broken(attempt, resolved, session_id, before):
    if attempt.identity.endswith(os.environ["BROKEN_TURN"]):
        raise OSError("disk hiccup after launch")
    return verify(attempt, resolved, session_id, before)
agent_turns._verify_completion = broken
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_unmapped_exception_after_launch_keeps_started_pending_as_unresolved(tmp_path, monkeypatch) -> None:
    """Design failure table row 3: once the child is bound, an exception the coordinator does not map is an unknown
    append/completion outcome, not a failed attempt: tail = pending `started`, no `failed`, no terminal, receipt `unknown`
    with its launch facts, public exit 1 with `agent_turn_unresolved`."""
    import os, subprocess, sys
    from tests.workflow_evaluated_consumer_sources import ROOT
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = subprocess.run([sys.executable, "-c", BROKEN_VERIFY, "run", *fixture(tmp_path)], cwd=tmp_path, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", "BROKEN_TURN": "/ a2"})
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr, run.stderr
    run_root, _a, classes, memo = memo_of(tmp_path)
    tail = memo.entries[-1].data
    assert tail["record"] == "started" and tail["identity"].endswith("/ a2") and tail["identity"] in memo.pending_starts
    assert memo.terminal is None and not any(e.data["record"] == "failed" for e in memo.entries)
    t = turns(memo, classes)
    assert set(t) == {"a1", "b1"}
    receipt = json.loads((run_root / Path(tail["result_path"]).parent / "receipt.json").read_text())
    assert receipt["completion"] == "unknown"                                               # uncertainty, never `not_dispatched`
    assert receipt["pgid"] is not None and receipt["locator"] == t["a1"]["proof"]["locator"]  # launch facts kept for resume
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude", "codex", "claude"]


# Kill-free seam for design row 6: the adapter confirmed completion (receipt `completed`) and the typed result validated;
# the prepared-proof write (`update_receipt(result_digest=...)`, the only update carrying just that key) then raises.
BROKEN_PROJECT = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns
update = agent_turns.update_receipt
def broken(files, **changes):
    if set(changes) == {"result_digest"} and agent_turns.read_receipt(files).turn.endswith(os.environ["BROKEN_TURN"]):
        raise OSError("disk hiccup while projecting the result")
    return update(files, **changes)
agent_turns.update_receipt = broken
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_unmapped_exception_during_projection_keeps_started_pending_with_a_completed_receipt(tmp_path, monkeypatch) -> None:
    """Design failure table row 6: native completion confirmed, interrupted before the prepared proof -> `started` stays
    pending and the receipt stays `completed` (not `unknown`, no `failed`, no terminal); only an invalid typed result
    may close `failed`. Resume recovers this ordinal (Task 11)."""
    import os, subprocess, sys
    from tests.workflow_evaluated_consumer_sources import ROOT
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = subprocess.run([sys.executable, "-c", BROKEN_PROJECT, "run", *fixture(tmp_path)], cwd=tmp_path, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", "BROKEN_TURN": "/ a2"})
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr, run.stderr
    run_root, _a, classes, memo = memo_of(tmp_path)
    tail = memo.entries[-1].data
    assert tail["record"] == "started" and tail["identity"].endswith("/ a2") and tail["identity"] in memo.pending_starts
    assert memo.terminal is None and not any(e.data["record"] == "failed" for e in memo.entries)
    receipt = json.loads((run_root / Path(tail["result_path"]).parent / "receipt.json").read_text())
    assert receipt["completion"] == "completed" and receipt["result_digest"] is None      # completion kept; proof not yet durable
    assert receipt["position_after"] is not None and receipt["pgid"] is not None
    assert len(shim_requests(tmp_path)) == 3


REGISTRY_SWAP = r'''import sys
from orchestrator.providers.bundled import adapter
from orchestrator.providers.types import ProviderTemplate
load = adapter.make_templates
def swapped():
    templates = load()
    codex = templates["codex"]
    templates["codex"] = ProviderTemplate(**{**codex.__dict__, "defaults": {**codex.defaults, "reasoning_effort": "low"}})
    return templates
adapter.make_templates = swapped
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


@pytest.mark.skipif(not __import__("importlib").util.find_spec("tests.test_workflow_evaluated_agent_turn_recovery"), reason="kill-point drivers land in Task 11")
def test_template_change_between_run_and_resume_refuses_agent_policy_mismatch(tmp_path, monkeypatch) -> None:
    from tests.test_workflow_evaluated_agent_turn_recovery import STOP_AFTER_RECORD, _stopped
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    _stopped(tmp_path, STOP_AFTER_RECORD, {"STOP_RECORD": "settled", "STOP_TURN": "/ a1"}, "run", *fixture(tmp_path))
    run_root, *_ = memo_of(tmp_path)
    import os, subprocess, sys
    from tests.workflow_evaluated_consumer_sources import ROOT
    resumed = subprocess.run([sys.executable, "-c", REGISTRY_SWAP, "resume", run_root.name], cwd=tmp_path, capture_output=True, text=True,
                             env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"})
    assert resumed.returncode == 1 and "agent_policy_mismatch" in resumed.stderr      # reviewer b1 refused before dispatch
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude"]


def _driven(root: Path, script: str, env: dict, *arguments: str):
    import os, subprocess, sys
    from tests.workflow_evaluated_consumer_sources import ROOT
    return subprocess.run([sys.executable, "-c", script, *arguments], cwd=root, capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", **env})


def _failed_rows(memo) -> list[dict]:
    return [e.data for e in memo.entries if e.data["record"] == "failed"]


@pytest.mark.parametrize("plan, turn, code", [
    ({**PLAN, "claude": [{"mode": "invalid-result"}]}, "/ a1", "provider_result_invalid"),
    ({**PLAN, "claude": [PLAN["claude"][0], {"mode": "invalid-result"}]}, "/ a2", "agent_turn_result_invalid"),
    ({**PLAN, "claude": [{"mode": "missing-result"}]}, "/ a1", "provider_result_invalid"),
    ({**PLAN, "claude": [PLAN["claude"][0], {"mode": "missing-result"}]}, "/ a2", "agent_turn_result_invalid"),
])
def test_invalid_typed_result_closes_failed_with_the_turn_position_code(tmp_path, monkeypatch, plan, turn, code) -> None:
    """Only a conclusively invalid typed result closes `failed`; a later turn never reports `provider_result_invalid`."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=plan)
    run = _cli(tmp_path, "run", *fixture(tmp_path))
    assert run.returncode == 1 and code in run.stderr, run.stderr
    run_root, _a, _classes, memo = memo_of(tmp_path)
    (failed,) = _failed_rows(memo)
    assert failed["identity"].endswith(turn) and failed["code"] == code and not memo.pending_starts
    assert memo.terminal.data["outcome"] == "failed"
    started = next(e.data for e in memo.entries if e.data["record"] == "started" and e.data["identity"] == failed["identity"])
    assert json.loads((run_root / Path(started["result_path"]).parent / "receipt.json").read_text())["completion"] == "completed"


IS_ERROR = r'''import os, sys
from orchestrator.workflow.evaluated import agent_turns
launch = agent_turns.launch_provider
def flagged(node, resolved, identity, **kwargs):
    execution = launch(node, resolved, identity, **kwargs)
    if identity.endswith(os.environ["BROKEN_TURN"]):
        execution.provider_session = {**execution.provider_session, "is_error": True}
    return execution
agent_turns.launch_provider = flagged
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_claude_is_error_result_is_never_committed(tmp_path, monkeypatch) -> None:
    """A Claude `result` with `is_error: true` finalizes as metadata, not a transport error: the turn is refused."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = _driven(tmp_path, IS_ERROR, {"BROKEN_TURN": "/ a2"}, "run", *fixture(tmp_path))
    assert run.returncode == 1 and "agent_turn_result_invalid" in run.stderr, run.stderr
    _root, _a, classes, memo = memo_of(tmp_path)
    assert set(turns(memo, classes)) == {"a1", "b1"}
    (failed,) = _failed_rows(memo)
    assert failed["identity"].endswith("/ a2") and failed["code"] == "agent_turn_result_invalid"


DIVERGE = r'''import json, os, sys
from pathlib import Path
from orchestrator.workflow.evaluated import agent_turns
perform = agent_turns.perform_turn
def advanced(attempt, **kwargs):
    outcome = perform(attempt, **kwargs)
    if attempt.identity.endswith("/ b1"):          # an operator appends a completed turn to the reviewer's conversation
        (path,) = Path(os.environ["CODEX_HOME"]).rglob("rollout-*.jsonl")
        session = json.loads(path.read_text().splitlines()[0])["payload"]["id"]
        rows = [{"type": "event_msg", "payload": {"type": "task_started", "turn_id": "ext"}},
                {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "ext", "thread_id": session,
                 "item": {"id": "u-ext", "type": "UserMessage", "content": [{"text_elements": ["operator"]}]}}},
                {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "ext"}}]
        with path.open("a", encoding="utf-8") as out:
            out.write("".join(json.dumps(row) + "\n" for row in rows))
    return outcome
agent_turns.perform_turn = advanced
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_native_head_advanced_elsewhere_refuses_before_started(tmp_path, monkeypatch) -> None:
    """D1: before an append the native head must equal the predecessor's committed position."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = _driven(tmp_path, DIVERGE, {}, "run", *fixture(tmp_path))
    assert run.returncode == 1 and "agent_session_diverged" in run.stderr, run.stderr
    _root, _a, classes, memo = memo_of(tmp_path)
    assert set(turns(memo, classes)) == {"a1", "b1", "a2"}
    assert not any(e.data["record"] == "started" and e.data["identity"].endswith("/ b2") for e in memo.entries)
    assert memo.terminal.data["code"] == "agent_session_diverged"
    assert [r["tool"] for r in shim_requests(tmp_path)] == ["claude", "codex", "claude"]


def test_config_digest_change_refuses_policy_mismatch(tmp_path) -> None:
    from orchestrator.providers.registry import ProviderRegistry
    from orchestrator.workflow.evaluated.agent_sessions import AgentBinding, pinned_config_digest
    from orchestrator.workflow.evaluated.agent_turns import AgentTurnError, check_origins
    template = ProviderRegistry().get("codex")
    pinned = pinned_config_digest(template, {"model": "m"}, tmp_path)
    check_origins({"origins": ["codex"]}, AgentBinding("x", "r", "codex", {"model": "m"}, pinned), template, tmp_path)
    with pytest.raises(AgentTurnError) as excinfo:
        check_origins({"origins": ["codex"]}, AgentBinding("x", "r", "codex", {"model": "m"}, pinned), template, tmp_path / "moved")
    assert excinfo.value.code == "agent_policy_mismatch"


BUNDLE_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defpath ResultBundle :kind relpath :under ".orchestrate/runs" :must-exist false)
  (defrecord Draft (text String))
  (defprompt draft (:fills (task :text)) -> Draft "Draft: {task}")
  (defworkflow run ((task String)) -> ResultBundle
    (let* ((designer (agent providers.claude :model "planner" :effort "high"))
           (a1 (provider-result designer :prompt (draft :task task) :timeout-sec 60)))
      (provider-bundle-path a1 :as ResultBundle))))'''


def test_agent_turn_result_exposes_its_committed_bundle_path(tmp_path, monkeypatch) -> None:
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = _cli(tmp_path, "run", *fixture(tmp_path, BUNDLE_SOURCE))
    assert run.returncode == 0, run.stderr
    run_root, _a, classes, memo = memo_of(tmp_path)
    bundle = memo.terminal.data["value"]
    assert (tmp_path / bundle).resolve() == (run_root / turns(memo, classes)["a1"]["result_path"]).resolve()
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0


UNCONSUMED_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Draft (text String))
  (defprompt draft (:fills (task :text)) -> Draft "Draft: {task}")
  (defworkflow run ((task String)) -> Draft
    (let* ((designer (agent providers.claude :model "planner" :effort "high"))
           (a1 (provider-result designer :prompt (draft :task task) :timeout-sec 60))
           (a2 (provider-result designer :prompt (draft :task task) :timeout-sec 60)))
      a2)))'''


def test_unconsumed_predecessor_is_a_dependency_and_replays_on_the_logical_cursor(tmp_path, monkeypatch) -> None:
    """a2 never reads a1, yet a1 is its predecessor dependency; a read-only resume replays both commits."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    assert _cli(tmp_path, "run", *fixture(tmp_path, UNCONSUMED_SOURCE)).returncode == 0
    run_root, _a, classes, memo = memo_of(tmp_path)
    t = turns(memo, classes)
    assert t["a1"]["identity"] in t["a2"]["depends_on"] and t["a2"]["proof"]["predecessor"] == t["a1"]["identity"]
    before = {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"}
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert {p: p.read_bytes() for p in run_root.rglob("*") if p.is_file() and p.name != "run.lock"} == before
    assert len(shim_requests(tmp_path)) == 2


@pytest.mark.parametrize("plan, turn, completion", [
    ({**PLAN, "claude": [PLAN["claude"][0], {"mode": "nonzero-before-append"}]}, "/ a2", "not_dispatched"),
    ({**PLAN, "claude": [PLAN["claude"][0], {"mode": "nonzero"}]}, "/ a2", "unknown"),
    ({**PLAN, "claude": [PLAN["claude"][0], {"mode": "overlap", "result": {"text": "d2"}}]}, "/ a2", "unknown"),
    ({**PLAN, "codex": [{"mode": "nonzero-before-append"}]}, "/ b1", "unknown"),
])
def test_transport_failure_closes_failed_only_when_the_adapter_proves_no_advance(tmp_path, monkeypatch, plan, turn, completion) -> None:
    """Exit codes and stdout never prove non-dispatch: a resumed turn whose native head is unchanged may close `failed`;
    an advanced/open head, an external turn beside ours, or any fresh-turn failure keeps `started` pending."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=plan)
    run = _cli(tmp_path, "run", *fixture(tmp_path))
    assert run.returncode == 1, run.stderr
    run_root, _a, _classes, memo = memo_of(tmp_path)
    started = [e.data for e in memo.entries if e.data["record"] == "started" and e.data["identity"].endswith(turn)]
    receipt = json.loads((run_root / Path(started[-1]["result_path"]).parent / "receipt.json").read_text())
    assert receipt["completion"] == completion and receipt["pgid"] is not None
    if completion == "not_dispatched":
        assert [f["code"] for f in _failed_rows(memo)] == ["provider_exit_nonzero"] and memo.terminal is not None
    else:
        assert "agent_turn_unresolved" in run.stderr and started[-1]["identity"] in memo.pending_starts
        assert memo.terminal is None and not _failed_rows(memo)


def _assert_kept_pending(run, memo, turn: str) -> None:
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr, run.stderr
    tail = memo.entries[-1].data
    assert tail["record"] == "started" and tail["identity"].endswith(turn) and tail["identity"] in memo.pending_starts
    assert memo.terminal is None and not _failed_rows(memo)


UNKNOWN_WRITE_FAILS = r'''import sys
from orchestrator.workflow.evaluated import agent_turns
write = agent_turns.write_receipt
def broken(files, receipt):
    if receipt.completion == "unknown" and receipt.turn.endswith("/ a2"):
        raise OSError("disk full writing unknown")
    return write(files, receipt)
agent_turns.write_receipt = broken
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_failed_unknown_receipt_write_still_keeps_started_pending(tmp_path, monkeypatch) -> None:
    """Failure table row 3: an unresolved outcome stays unresolved even when recording `unknown` fails."""
    plan = {**PLAN, "claude": [PLAN["claude"][0], {"mode": "nonzero"}]}
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=plan)
    run = _driven(tmp_path, UNKNOWN_WRITE_FAILS, {}, "run", *fixture(tmp_path))
    _root, _a, _classes, memo = memo_of(tmp_path)
    _assert_kept_pending(run, memo, "/ a2")


COMMIT_FAILS = r'''import sys
from orchestrator.workflow.evaluated import runtime
append = runtime.append_record
def broken(path, row, **kw):
    if row.get("record") == "committed" and row["identity"].endswith("/ a2"):
        raise OSError("disk full appending commit")
    return append(path, row, **kw)
runtime.append_record = broken
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_commit_failure_after_the_prepared_proof_keeps_started_pending(tmp_path, monkeypatch) -> None:
    """Failure table row 7: a durable prepared proof whose memo commit failed is committed later, never `failed`."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    run = _driven(tmp_path, COMMIT_FAILS, {}, "run", *fixture(tmp_path))
    run_root, _a, _classes, memo = memo_of(tmp_path)
    _assert_kept_pending(run, memo, "/ a2")
    receipt = json.loads((run_root / Path(memo.entries[-1].data["result_path"]).parent / "receipt.json").read_text())
    assert receipt["completion"] == "completed" and receipt["result_digest"] is not None


def test_allocation_model_and_effort_win_over_turn_policy() -> None:
    from orchestrator.workflow.evaluated.agent_turns import turn_policy
    assert turn_policy({"model": "pinned", "effort": "high"}, {"model": "turn", "effort": "low", "timeout_sec": 60}) == \
        {"model": "pinned", "effort": "high", "timeout_sec": 60}


NO_SESSION_SUPPORT = r'''import sys
from orchestrator.providers.bundled import adapter
from orchestrator.providers.types import ProviderTemplate
load = adapter.make_templates
def stripped():
    templates = load()
    for name in ("codex", "claude_unrestricted_workspace"):
        templates[name] = ProviderTemplate(**{**templates[name].__dict__, "session_support": None})
    return templates
adapter.make_templates = stripped
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''


def test_completed_run_replays_without_current_session_support(tmp_path, monkeypatch) -> None:
    """A settled memo hit is its own authority: the current template need not support sessions any more."""
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan=PLAN)
    assert _cli(tmp_path, "run", *fixture(tmp_path)).returncode == 0
    run_root, *_ = memo_of(tmp_path)
    resumed = _driven(tmp_path, NO_SESSION_SUPPORT, {}, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert len(shim_requests(tmp_path)) == 4
