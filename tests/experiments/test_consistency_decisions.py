import copy
import hashlib
import json
import os
import sys
from pathlib import Path
import re
import subprocess

import pytest

from experiments.consistency_decisions import replay, state, visits
from experiments.consistency_decisions.replay import prepare_case


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "experiments" / "consistency_decisions" / "cases.json"
SOURCE_PATHS = ["docs/index.md", "specs/cli.md", "specs/security.md", "docs/workflow_monitoring.md"]


def git(repo, *args, check=True):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and proc.returncode:
        raise AssertionError(proc.stderr)
    return proc


def cases():
    return json.loads(MANIFEST.read_text())["cases"]


def read_packet(result):
    return json.loads(Path(result["packet"]).read_text())


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def tiny_repo(path):
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "guide.md").write_text("base\n")
    first = commit(path, "first")
    (path / "guide.md").write_text("head\n")
    second = commit(path, "second")
    return first, second


def test_preparation_uses_pinned_objects(tmp_path):
    before = git(ROOT, "diff", "--binary", "HEAD", "--", *SOURCE_PATHS).stdout
    results = [prepare_case(ROOT, case, tmp_path / "packets") for case in cases()]
    after = git(ROOT, "diff", "--binary", "HEAD", "--", *SOURCE_PATHS).stdout

    assert before == after
    assert len(results) == 7
    for case, result in zip(cases(), results):
        assert result["status"] == "READY"
        data = read_packet(result)
        assert data["head_commit"] == case["head_commit"]
        assert data["base_commit"] == case["base_commit"]
        assert data["first_parent"] == case["first_parent"]
        assert data["parent_commits"] == case["parent_commits"]
        assert {receipt["path"] for receipt in data["receipts"]} == set(SOURCE_PATHS)
        for receipt in data["receipts"]:
            path = receipt["path"]
            oid = git(ROOT, "rev-parse", f"{case['head_commit']}:{path}").stdout.strip()
            content = git(ROOT, "cat-file", "blob", oid).stdout
            assert (receipt["blob_id"], receipt["content"]) == (oid, content)
            assert receipt["command"]["returncode"] == 0
            assert receipt["commit"] == case["head_commit"]
        for ref in data["evidence"]:
            assert any(item["ref"] == ref for receipt in data["receipts"] for item in receipt["citations"])


def test_preparation_excludes_later_answers(tmp_path):
    all_cases = cases()
    for index, case in enumerate(all_cases):
        result = prepare_case(ROOT, case, tmp_path / "packets")
        raw = Path(result["packet"]).read_text()
        data = json.loads(raw)
        assert result["status"] == "READY"
        assert not {"assessor", "reader", "expected", "disposition", "finding"} & data.keys()
        assert data["head_commit"] == case["head_commit"]
        assert all(later["head_commit"] not in raw for later in all_cases[index + 1:])
        guide = next(r["content"] for r in data["receipts"] if r["path"] == "docs/workflow_monitoring.md")
        assert guide == git(ROOT, "cat-file", "blob", f"{case['head_commit']}:docs/workflow_monitoring.md").stdout
    early_trust = json.loads(Path(prepare_case(ROOT, all_cases[5], tmp_path / "trust")["packet"]).read_text())
    guide = next(r["content"] for r in early_trust["receipts"] if r["path"] == "docs/workflow_monitoring.md")
    assert "Do not point an `agy` call under" not in guide
    assert "745a75f22d739758352fac61989c58980bc93bb8" not in json.dumps(early_trust)


def test_missing_evidence_is_incomplete(tmp_path):
    case = cases()[0]
    missing_commit = {**case, "event_id": "missing-commit", "head_commit": "f" * 40}
    missing_path = {**case, "event_id": "missing-path", "source_paths": [*case["source_paths"], "docs/no-such-source.md"]}

    for index, invalid in enumerate((missing_commit, missing_path)):
        result = prepare_case(ROOT, invalid, tmp_path / f"missing-{index}")
        assert result["status"] == "INCOMPLETE"
        data = read_packet(result)
        assert data["status"] == "INCOMPLETE"
        assert result["reason"]
        assert any(receipt.get("status") == "MISSING" for receipt in data["receipts"])


def test_nonancestor_range_requires_reconstruction(tmp_path):
    repo = tmp_path / "repo"
    base, first_parent = tiny_repo(repo)
    git(repo, "checkout", "-q", "-b", "other", base)
    (repo / "guide.md").write_text("other branch\n")
    other = commit(repo, "other")
    git(repo, "checkout", "-q", "main")
    (repo / "guide.md").write_text("main branch\n")
    head = commit(repo, "main")
    case = {
        "event_id": "diverged", "base_commit": other, "first_parent": first_parent, "parent_commits": [first_parent],
        "head_commit": head, "scope": "test", "question_id": "q", "question": "q?",
        "governing_choice": "g", "reader_routes": [], "source_paths": ["guide.md"], "citation_refs": [],
    }

    result = prepare_case(repo, case, tmp_path / "out")
    assert result["status"] == "RECONSTRUCTION_REQUIRED"
    assert read_packet(result)["status"] == "RECONSTRUCTION_REQUIRED"
    assert "ancestor" in result["reason"].lower()
    assert head != base


def test_dirty_worktree_does_not_change_pinned_evidence(tmp_path):
    repo = tmp_path / "repo"
    base, head = tiny_repo(repo)
    (repo / "guide.md").write_text("uncommitted edit\n")
    before = git(repo, "status", "--porcelain").stdout
    case = {
        "event_id": "dirty", "base_commit": base, "first_parent": base, "parent_commits": [base],
        "head_commit": head, "scope": "test", "question_id": "q", "question": "q?",
        "governing_choice": "g", "reader_routes": [], "source_paths": ["guide.md"],
        "citation_refs": ["guide.md:1-1"],
    }

    result = prepare_case(repo, case, tmp_path / "out")
    data = read_packet(result)
    assert result["status"] == "READY"
    assert data["receipts"][0]["content"] == "head\n"
    assert git(repo, "status", "--porcelain").stdout == before


def test_scripted_judgments_cite_existing_pinned_lines():
    for case in cases():
        if case["assessor"] and case["assessor"]["variant"] == "RESOLVED":
            findings = [case["assessor"]["finding"]]
        else:
            findings = []
        if case["reader"]:
            findings.append(case["reader"])
        for finding in findings:
            for ref in finding["evidence"]:
                match = re.fullmatch(r"(.+):(\d+)-(\d+)", ref)
                assert match, ref
                path, start, end = match.group(1), int(match.group(2)), int(match.group(3))
                assert path in case["source_paths"]
                content = git(ROOT, "cat-file", "blob", f"{case['head_commit']}:{path}").stdout
                lines = content.splitlines()
                assert 1 <= start <= end <= len(lines), ref
                assert any(line.strip() for line in lines[start - 1:end]), ref
        if case["assessor"] and case["assessor"]["variant"] == "RESOLVED" and case["assessor"]["finding"]["variant"] == "AGREES":
            assert case["assessor"]["finding"].get("inactive") is (case["head_commit"].startswith("067f1258"))


def test_preparation_rejects_escaping_paths_and_in_repo_output(tmp_path):
    case = cases()[0]
    escaping = {**case, "event_id": "escape", "source_paths": ["../AGENTS.md"]}
    with pytest.raises(ValueError, match="inside the repository"):
        prepare_case(ROOT, escaping, tmp_path / "out")
    with pytest.raises(ValueError, match="outside the inspected repository"):
        prepare_case(ROOT, case, ROOT / "packet-output")


@pytest.fixture(scope="module")
def historical(tmp_path_factory):
    out = tmp_path_factory.mktemp("visits")
    root = Path.cwd()
    rows = []
    for i, case in enumerate(json.loads((visits.KIT / "cases.json").read_text())["cases"]):
        prepared = replay.prepare_case(root, case, out / str(i))
        packet = Path(prepared["packet"])
        result, run_id = visits.visit(packet, out / "state.json", {k: case.get(k) for k in ("assessor", "reader")})
        log = packet.with_suffix("") / "calls.jsonl"
        calls = [json.loads(line)["role"] for line in log.read_text().splitlines()] if log.exists() else []
        rows.append((result["action"], calls, json.loads((out / "state.json").read_text())))
    return rows


def test_conditional_reader_runs_only_for_uncertainty(historical):
    assert [calls for _, calls, _ in historical] == [
        ["assessor"], ["assessor"], ["assessor"], [], ["assessor"], ["assessor", "reader"], ["assessor"]
    ]


def test_duplicate_preserves_open_question(historical):
    assert [action for action, _, _ in historical[:4]] == [
        "INACTIVE", "CORRECTION_READY", "CORRECTION_READY", "REUSED"
    ]


def test_corrective_edit_closes_without_another_pass(historical):
    assert [action for action, _, _ in historical[4:]] == ["CLOSED", "CORRECTION_READY", "CLOSED"]


def test_trust_order_cases_are_distinct(historical):
    # Every state is captured immediately after a real public-CLI visit.
    states = [row[2] for row in historical]
    assert [sum(g["status"] == "OPEN" for g in s["correction_groups"]) for s in states] == [0, 1, 1, 1, 0, 1, 0]
    assert [len(s["correction_groups"]) for s in states] == [0, 1, 1, 1, 1, 2, 2]
    assert len(states[5]["questions"]) == 2
    assert sorted(q["disposition"]["action"] for q in states[5]["questions"].values()) == [
        "CLOSED", "CORRECTION_READY"
    ]
    assert all(q["disposition"]["action"] == "CLOSED" for q in states[6]["questions"].values())


def _synthetic_visit(tmp_path, variant, evidence):
    # Synthetic answers on a real historical packet exercise routes absent from the seven controls.
    case = json.loads((visits.KIT / "cases.json").read_text())["cases"][1]
    prepared = replay.prepare_case(Path.cwd(), case, tmp_path / "control")
    source = Path(prepared["packet"])
    finding = dict(case["assessor"]["finding"], variant=variant)
    if variant == "AGREES":
        finding.update(inactive=False)
    if evidence is not None:
        finding["evidence"] = evidence
    selected, _ = visits.visit(source, tmp_path / "state.json",
                               {"assessor": {"variant": "RESOLVED", "finding": finding}})
    retained = json.loads((tmp_path / "state.json").read_text())
    assert not retained["correction_groups"]
    return selected["action"], retained


@pytest.mark.parametrize(("variant", "expected"), [("CONFLICT", "NEEDS_DECISION"), ("UNCHECKED", "PENDING")])
def test_conflict_and_unchecked_stay_open(tmp_path, variant, expected):
    action, retained = _synthetic_visit(tmp_path, variant, None)
    assert action == expected
    entry, = retained["questions"].values()
    assert entry["disposition"]["action"] == expected
    assert entry["disposition"]["reopening_condition"]


def test_unsupported_agreement_is_incomplete(tmp_path):
    action, _ = _synthetic_visit(tmp_path, "AGREES", ["unknown.md:1-5"])
    assert action == "INCOMPLETE"


def test_closing_evidence_contains_a_working_index_route(tmp_path):
    from scripts.check_doc_links import LINK, problems

    for case in cases():
        finding = (case["assessor"] or {}).get("finding", {})
        if finding.get("variant") != "AGREES" or finding["inactive"]:
            continue
        folder = tmp_path / case["event_id"]
        data = json.loads(Path(replay.prepare_case(ROOT, case, folder)["packet"]).read_text())
        sources = {item["path"]: item for item in data["receipts"]}
        index = folder / "index.md"
        routes = [target for item in sources["docs/index.md"]["citations"]
                  if item["ref"] in finding["evidence"] for target in LINK.findall(item["text"])
                  if target.partition("#")[0] == "workflow_monitoring.md"]
        assert routes
        index.write_text("\n".join(f"[route]({target})" for target in routes))
        (folder / "workflow_monitoring.md").write_text(sources["docs/workflow_monitoring.md"]["content"])
        assert problems(index) == []


def test_resume_is_bound_to_packet_and_state(tmp_path):
    case = cases()[0]
    source = Path(prepare_case(ROOT, case, tmp_path)["packet"])
    saved = tmp_path / "state.json"
    answers = {"assessor": case["assessor"]}
    _, run_id = visits.visit(source, saved, answers)
    with pytest.raises(ValueError, match="identity"):
        visits.visit(source, tmp_path / "other.json", answers, resume=True)
    different = dict(case, event_id="different-question", question_id="other")
    second = Path(prepare_case(ROOT, different, tmp_path)["packet"])
    value, other_run = visits.visit(second, saved, answers)
    assert other_run != run_id and value["question_id"] == "other"
    source.write_text(source.read_text() + "\n")
    with pytest.raises(ValueError, match="identity"):
        visits.visit(source, saved, answers, resume=True)


def _cases():
    return json.loads(replay.MANIFEST_PATH.read_text())["cases"]


def _args(output, *, resume=False):
    return ["--repo", str(ROOT), "--output", str(output), *( ["--resume"] if resume else [])]


def _run(output, *, resume=False):
    return replay.main(_args(output, resume=resume))


def _subset_manifest(tmp_path, monkeypatch, cases):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps({"schema_version": 1, "cases": cases}))
    monkeypatch.setattr(replay, "MANIFEST_PATH", path)


def _report(output):
    return json.loads((output / "report.json").read_text())


def _calls_for(output, event_id):
    row = next(row for row in _report(output)["decisions"] if row["event_id"] == event_id)
    path = output / row["artifacts"]["calls"]
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_public_replay_all_development_cases(tmp_path):
    output = tmp_path / "replay"
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run([sys.executable, "-B", "-m", "experiments.consistency_decisions.replay",
                           *_args(output)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = _report(output)
    assert len(report["decisions"]) == len(_cases()) == 7
    assert [row["action"] for row in report["decisions"]] == [
        "INACTIVE", "CORRECTION_READY", "CORRECTION_READY", "REUSED", "CLOSED",
        "CORRECTION_READY", "CLOSED",
    ]
    assert (report["judgment_basis"], report["real_provider_calls"], report["correction_output"]) == (
        "scripted development control", 0, "recommendation only")
    roles = {case["event_id"]: [call["role"] for call in _calls_for(output, case["event_id"])]
             for case in _cases()}
    assert [len(roles[case["event_id"]]) for case in _cases()] == [1, 1, 1, 0, 1, 2, 1]
    assert sum(role == "reader" for calls in roles.values() for role in calls) == 1
    state = json.loads((output / "state.json").read_text())
    assert [len(row["new_correction_groups"]) for row in report["decisions"]] == [0, 1, 0, 0, 0, 1, 0]
    assert len(state["events"]) == 7
    assert len(state["correction_groups"]) == 2


def test_replay_resume_preserves_completed_visits(tmp_path, monkeypatch):
    case = next(case for case in _cases() if case["reader"] is not None)
    prior = _cases()[1]
    prior["assessor"]["finding"].update(variant="UNCHECKED", reason="A prerequisite is unresolved.")
    _subset_manifest(tmp_path, monkeypatch, [prior, case])
    output = tmp_path / "replay"
    original_shim = visits.SHIM
    patched = original_shim.replace(
        'answer = json.loads(os.environ["VISIT_ANSWERS"])[role]',
        'marker = Path(os.environ["VISIT_LOG"] + ".reader-failed")\n'
        'if role == "reader" and not marker.exists():\n'
        '    marker.write_text("once")\n'
        '    raise SystemExit(17)\n'
        'answer = json.loads(os.environ["VISIT_ANSWERS"])[role]',
    )
    monkeypatch.setattr(visits, "SHIM", patched)
    assert _run(output) == 1
    failed = next(row for row in _report(output)["decisions"] if row["event_id"] == case["event_id"])
    run_id = failed["run_id"]
    failed_calls = _calls_for(output, case["event_id"])
    assert [call["role"] for call in failed_calls] == ["assessor", "reader"]
    assert failed["action"] not in {"CLOSED", "CORRECTION_READY"}

    monkeypatch.setattr(visits, "SHIM", original_shim)
    saved = output / "state.json"
    snapshot = saved.read_bytes()
    saved.unlink()
    assert _run(output, resume=True) == 1
    assert not saved.exists()
    saved.write_bytes(snapshot)
    assert _run(output, resume=True) == 0
    assert [c["role"] for c in _calls_for(output, prior["event_id"])] == ["assessor"]
    assert read_state(saved)["questions"][prior["question_id"]]["disposition"]["action"] == "PENDING"
    recovered = next(row for row in _report(output)["decisions"] if row["event_id"] == case["event_id"])
    assert recovered["run_id"] == run_id
    assert [call["role"] for call in _calls_for(output, case["event_id"])] == ["assessor", "reader", "reader"]
    assert recovered["action"] == "CORRECTION_READY"


def test_retry_after_state_replace_is_idempotent(tmp_path, monkeypatch):
    case = _cases()[1]
    _subset_manifest(tmp_path, monkeypatch, [case])
    output = tmp_path / "replay"
    real_install = visits._install

    def install_then_interrupt(work):
        real_install(work)
        state_module = work / visits.KIT.relative_to(visits.ROOT) / "state.py"
        with state_module.open("a") as stream:
            stream.write('''
\nfrom pathlib import Path as _ReplayPath
_save_disposition = save_disposition
def save_disposition(*args, **kwargs):
    result = _save_disposition(*args, **kwargs)
    marker = _ReplayPath(__file__).with_name(".interrupt-after-save")
    with _ReplayPath(__file__).with_name("save-attempts.jsonl").open("a") as log:
        log.write("saved\\n")
    if not marker.exists():
        marker.write_text("once")
        raise RuntimeError("simulated interruption after durable state replacement")
    return result
''')

    monkeypatch.setattr(visits, "_install", install_then_interrupt)
    assert _run(output) == 1
    before = json.loads((output / "state.json").read_text())
    assert len(before["events"]) == 1
    assert len(before["correction_groups"]) == 1
    failed = _report(output)["decisions"][0]
    run_id = failed["run_id"]

    assert _run(output, resume=True) == 0
    after = json.loads((output / "state.json").read_text())
    assert (len(after["events"]), len(after["correction_groups"])) == (1, 1)
    recovered = _report(output)["decisions"][0]
    assert recovered["run_id"] == run_id
    assert [call["role"] for call in _calls_for(output, case["event_id"])] == ["assessor"]
    workspace = output / recovered["artifacts"]["workspace"]
    save_attempts = workspace / visits.KIT.relative_to(visits.ROOT) / "save-attempts.jsonl"
    assert save_attempts.read_text().splitlines() == ["saved", "saved"]


BASE = "0" * 40
HEAD = "1" * 40


def packet(
    event_id="event-1",
    question_id="question-1",
    *,
    base=BASE,
    head=HEAD,
    blob=None,
    content="Reader route is present.\n",
    scope="scope-1",
    governing_choice="choice-1",
    route_id="route-1",
    follow_up=None,
    status="READY",
):
    path = "docs/guide.md"
    blob = blob or hashlib.sha1(f"blob {len(content.encode())}\0".encode() + content.encode()).hexdigest()
    text = content.splitlines()[0]
    ref = f"{path}:1-1"
    return {
        "schema_version": 1,
        "status": status,
        "event_id": event_id,
        "base_commit": base,
        "first_parent": base,
        "parent_commits": [base],
        "head_commit": head,
        "scope": scope,
        "question_id": question_id,
        "question": f"Can the reader complete {question_id}?",
        "governing_choice": governing_choice,
        "reader_routes": [{"id": route_id, "paths": ["docs/index.md", path]}],
        "source_paths": [path],
        "follow_up": follow_up,
        "receipts": [
            {
                "status": "READY",
                "commit": head,
                "path": path,
                "blob_id": blob,
                "content": content,
                "citations": [{"ref": ref, "line_start": 1, "line_end": 1, "text": text}],
                "command": {"argv": ["git", "show"], "returncode": 0},
            }
        ],
        "evidence": [ref],
    }


def disposition(question_id, action, *, evidence=("docs/guide.md:1-1",)):
    return {
        "question_id": question_id,
        "action": action,
        "evidence": list(evidence),
        "reason": f"Selected {action} from cited evidence.",
        "reopening_condition": "A declared source or follow-up changes.",
    }


def read_state(path):
    return json.loads(path.read_text())


def test_finding_validation_requires_receipts_from_the_packet(tmp_path):
    prepared = packet()
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(prepared))
    finding = {
        "variant": "AGREES",
        "inactive": False,
        "evidence": prepared["evidence"],
        "reason": "The route supports the answer.",
        "reopening_condition": "The route changes.",
    }

    assert state.validate_finding(packet_path, finding) == {"valid": True, "reason": ""}
    finding["evidence"] = ["specs/missing.md:1-2"]
    result = state.validate_finding(packet_path, finding)
    assert result["valid"] is False
    assert "missing" in result["reason"].lower() or "receipt" in result["reason"].lower()


def test_saved_events_are_atomic_idempotent_and_reject_conflicts(tmp_path, monkeypatch):
    state_path = tmp_path / "state.json"
    first = packet()
    selected = disposition("question-1", "CORRECTION_READY")

    assert state.save_disposition(state_path, first, selected) == selected
    original = state_path.read_bytes()
    assert state.save_disposition(state_path, first, selected) == selected
    assert state_path.read_bytes() == original

    conflicting_input = copy.deepcopy(first)
    conflicting_input["scope"] = "different-scope"
    with pytest.raises(ValueError):
        state.save_disposition(state_path, conflicting_input, selected)

    conflicting_action = disposition("question-1", "CLOSED")
    with pytest.raises(ValueError):
        state.save_disposition(state_path, first, conflicting_action)

    second = packet(event_id="event-2", head="3" * 40)

    def fail_replace(*args, **kwargs):
        raise OSError("simulated replacement failure")

    monkeypatch.setattr(state.io_atomic.os, "replace", fail_replace)
    with pytest.raises(OSError):
        state.save_disposition(state_path, second, disposition("question-1", "PENDING"))
    assert state_path.read_bytes() == original
    assert list(tmp_path.glob(".orc-tmp-*.tmp")) == []


def test_reuse_preserves_open_disposition_and_records_scoped_progress(tmp_path):
    state_path = tmp_path / "state.json"
    first = packet()
    correction = disposition("question-1", "CORRECTION_READY")
    state.save_disposition(state_path, first, correction)

    repeated_evidence = packet(event_id="event-2", head="3" * 40)
    loaded = state.load_question(_write_packet(tmp_path, repeated_evidence), state_path)
    assert loaded["reusable"] is True
    assert loaded["context"]["receipts"][0]["citations"][0]["text"] == "Reader route is present."
    assert "content" not in loaded["context"]["receipts"][0]
    reused = disposition("question-1", "REUSED")
    state.save_disposition(state_path, repeated_evidence, reused)

    saved = read_state(state_path)
    assert saved["questions"]["question-1"]["disposition"] == correction
    assert saved["events"]["event-2"]["disposition"] == reused
    assert {row["scope"] for row in saved["accounted_ranges"]} == {"scope-1"}
    assert {event for row in saved["accounted_ranges"] for event in row["event_ids"]} == {"event-1", "event-2"}


def test_followup_resolution_reopens_without_original_file_change(tmp_path):
    state_path = tmp_path / "state.json"
    active = packet(
        follow_up={"id": "patch-1", "status": "in_progress", "owner": "writer"}
    )
    loaded_active = state.load_question(_write_packet(tmp_path, active), state_path)
    assert loaded_active["waiting"] is True
    state.save_disposition(state_path, active, disposition("question-1", "WAITING"))

    completed = packet(
        event_id="event-2",
        head="3" * 40,
        follow_up={"id": "patch-1", "status": "completed", "owner": None},
    )
    loaded_completed = state.load_question(_write_packet(tmp_path, completed), state_path)
    assert loaded_completed["waiting"] is False
    assert loaded_completed["reusable"] is False
    assert loaded_completed["reopening_condition"]
    state.save_disposition(state_path, completed, disposition("question-1", "CLOSED"))
    assert read_state(state_path)["questions"]["question-1"]["disposition"]["action"] == "CLOSED"


def test_followup_owner_loss_reopens_without_source_change(tmp_path):
    state_path = tmp_path / "state.json"
    owned = packet(follow_up={"id": "patch-1", "status": "in_progress", "owner": "writer"})
    state.save_disposition(state_path, owned, disposition("question-1", "WAITING"))

    owner_lost = packet(
        event_id="event-2",
        head="3" * 40,
        follow_up={"id": "patch-1", "status": "in_progress", "owner": None},
    )
    loaded = state.load_question(_write_packet(tmp_path, owner_lost), state_path)
    assert loaded["waiting"] is False
    assert loaded["reusable"] is False


def test_changed_example_invalidates_receipt(tmp_path):
    state_path = tmp_path / "state.json"
    original = packet(content="The original example includes the prerequisite.\n")
    state.save_disposition(state_path, original, disposition("question-1", "PENDING"))
    changed = packet(
        event_id="event-2",
        head="3" * 40,
        content="The changed example omits the prerequisite.\n",
    )
    loaded = state.load_question(_write_packet(tmp_path, changed), state_path)
    assert loaded["reusable"] is False


def test_revert_can_discharge_question(tmp_path):
    state_path = tmp_path / "state.json"
    original = packet(content="The original example includes the prerequisite.\n")
    changed = packet(
        event_id="event-2",
        head="3" * 40,
        content="The changed example omits the prerequisite.\n",
    )
    state.save_disposition(state_path, changed, disposition("question-1", "CORRECTION_READY"))
    reverted = packet(
        event_id="event-3",
        base="4" * 40,
        head="5" * 40,
        content=original["receipts"][0]["content"],
    )
    loaded = state.load_question(_write_packet(tmp_path, reverted), state_path)
    assert loaded["reusable"] is False
    state.save_disposition(state_path, reverted, disposition("question-1", "CLOSED"))
    assert read_state(state_path)["questions"]["question-1"]["disposition"]["action"] == "CLOSED"


def test_scoped_run_preserves_unrelated_pending(tmp_path):
    state_path = tmp_path / "state.json"
    first = packet(event_id="event-1", question_id="question-1", scope="range-a")
    state.save_disposition(state_path, first, disposition("question-1", "PENDING"))
    pending = copy.deepcopy(read_state(state_path)["questions"]["question-1"])

    second = packet(
        event_id="event-2",
        question_id="question-2",
        scope="range-b",
        governing_choice="choice-2",
        route_id="route-2",
    )
    state.save_disposition(state_path, second, disposition("question-2", "CLOSED"))
    saved = read_state(state_path)

    assert saved["questions"]["question-1"] == pending
    assert {row["scope"] for row in saved["accounted_ranges"]} == {"range-a", "range-b"}
    assert saved["questions"]["question-2"]["disposition"]["action"] == "CLOSED"


def test_shared_cause_groups_recommendations(tmp_path):
    state_path = tmp_path / "state.json"
    first = packet(question_id="question-1", governing_choice="same-choice", route_id="same-route")
    second = packet(
        event_id="event-2",
        question_id="question-2",
        head="3" * 40,
        governing_choice="same-choice",
        route_id="same-route",
    )
    state.save_disposition(state_path, first, disposition("question-1", "CORRECTION_READY"))
    state.save_disposition(state_path, second, disposition("question-2", "CORRECTION_READY"))
    saved = read_state(state_path)
    assert len(saved["correction_groups"]) == 1
    assert set(saved["correction_groups"][0]["question_ids"]) == {"question-1", "question-2"}

    separate_route = packet(
        event_id="event-3",
        question_id="question-3",
        head="5" * 40,
        governing_choice="same-choice",
        route_id="different-route",
    )
    state.save_disposition(state_path, separate_route, disposition("question-3", "CORRECTION_READY"))
    different_choice = packet(
        event_id="event-4",
        question_id="question-4",
        head="7" * 40,
        governing_choice="different-choice",
        route_id="same-route",
    )
    state.save_disposition(state_path, different_choice, disposition("question-4", "CORRECTION_READY"))
    assert len(read_state(state_path)["correction_groups"]) == 3


def test_rejected_correction_is_not_reissued(tmp_path):
    state_path = tmp_path / "state.json"
    rejected = packet(follow_up={"id": "correction-1", "status": "rejected", "owner": None})
    state.save_disposition(state_path, rejected, disposition("question-1", "CORRECTION_READY"))
    assert read_state(state_path)["correction_groups"] == []

    unchanged = packet(event_id="event-2", head="3" * 40)
    loaded = state.load_question(_write_packet(tmp_path, unchanged), state_path)
    assert loaded["reusable"] is False
    state.save_disposition(state_path, unchanged, disposition("question-1", "CORRECTION_READY"))
    saved = read_state(state_path)
    assert saved["correction_groups"] == []
    assert len(saved["rejected_corrections"]) == 1

    changed = packet(event_id="event-3", head="4" * 40, content="A changed reader route.\n")
    state.save_disposition(state_path, changed, disposition("question-1", "CORRECTION_READY"))
    assert len(read_state(state_path)["correction_groups"]) == 1


def test_reconstruction_disposition_does_not_advance_accounted_scope(tmp_path):
    state_path = tmp_path / "state.json"
    packet_ready = packet()
    state.save_disposition(state_path, packet_ready, disposition("question-1", "PENDING"))
    before = read_state(state_path)["questions"]["question-1"]

    packet_diverged = packet(event_id="event-2", status="RECONSTRUCTION_REQUIRED", head="3" * 40)
    selected = disposition("question-1", "RECONSTRUCTION_REQUIRED")
    assert state.save_disposition(state_path, packet_diverged, selected) == selected
    saved = read_state(state_path)
    assert saved["questions"]["question-1"] == before
    assert [row["event_ids"] for row in saved["accounted_ranges"]] == [["event-1"]]


def _write_packet(tmp_path, value):
    path = tmp_path / f"{value['event_id']}.json"
    path.write_text(json.dumps(value))
    return path


def test_closing_group_retains_identity_and_other_open_questions(tmp_path):
    path = tmp_path / "state.json"
    for number in (1, 2):
        item = packet(event_id=f"open-{number}", question_id=f"question-{number}")
        state.save_disposition(path, item, disposition(item["question_id"], "CORRECTION_READY"))
    group_id = read_state(path)["correction_groups"][0]["group_id"]
    for number, expected in ((1, "OPEN"), (2, "CLOSED")):
        item = packet(event_id=f"close-{number}", question_id=f"question-{number}")
        state.save_disposition(path, item, disposition(item["question_id"], "CLOSED"))
        group = read_state(path)["correction_groups"][0]
        assert group["group_id"] == group_id
        assert group["status"] == expected
        assert set(group["question_ids"]) == {"question-1", "question-2"}


@pytest.mark.parametrize("damage", ["content", "citation", "command", "commands", "missing", "evidence"])
def test_invalid_receipts_never_validate_agreement(tmp_path, damage):
    item = packet()
    receipt = item["receipts"][0]
    if damage == "content":
        receipt["content"] = "Unsupported replacement.\n"
    elif damage == "citation":
        receipt["citations"][0]["text"] = "Invented excerpt"
    elif damage == "command":
        receipt["command"]["returncode"] = 1
    elif damage == "commands":
        receipt["commands"] = [{"argv": ["git", "rev-parse"], "returncode": 1}]
    elif damage == "missing":
        item["receipts"] = []
    else:
        item["evidence"] = [None]
    packet_path = _write_packet(tmp_path, item)
    finding = {"variant": "AGREES", "inactive": False,
               **{key: value for key, value in disposition("question-1", "CLOSED").items()
                  if key not in {"action", "question_id"}}}
    assert state.validate_finding(packet_path, finding)["valid"] is False
    assert state.load_question(packet_path, tmp_path / "state.json")["status"] == "INCOMPLETE"
    with pytest.raises(ValueError):
        state.save_disposition(tmp_path / "state.json", item, disposition("question-1", "CLOSED"))


def test_incomplete_event_preserves_open_question_and_is_accounted(tmp_path):
    path = tmp_path / "state.json"
    state.save_disposition(path, packet(), disposition("question-1", "CORRECTION_READY"))
    before = read_state(path)["questions"]["question-1"]
    invalid = packet(event_id="incomplete")
    invalid["receipts"] = []
    selected = disposition("question-1", "INCOMPLETE")
    state.save_disposition(path, invalid, selected)
    saved = read_state(path)
    assert saved["questions"]["question-1"] == before
    assert saved["correction_groups"][0]["status"] == "OPEN"
    assert "incomplete" in {eid for row in saved["accounted_ranges"] for eid in row["event_ids"]}
    assert state.save_disposition(path, invalid, selected) == selected


def test_reuse_cannot_bypass_changed_evidence_or_unresolved_dependency(tmp_path):
    path = tmp_path / "state.json"
    state.save_disposition(path, packet(), disposition("question-1", "PENDING"))
    changed = packet(event_id="changed", content="Changed evidence.\n")
    with pytest.raises(ValueError, match="still-valid"):
        state.save_disposition(path, changed, disposition("question-1", "REUSED"))
    dependent = packet(event_id="dependent")
    dependent["dependencies"] = [{"id": "choice", "status": "unresolved"}]
    assert state.load_question(_write_packet(tmp_path, dependent), path)["reusable"] is False
    with pytest.raises(ValueError, match="still-valid"):
        state.save_disposition(path, dependent, disposition("question-1", "REUSED"))


def test_empty_agreement_evidence_does_not_clear_work(tmp_path):
    item = packet()
    with pytest.raises(ValueError, match="citation"):
        state.save_disposition(tmp_path / "state.json", item, disposition("question-1", "CLOSED", evidence=()))


def test_invalid_packet_shape_is_incomplete(tmp_path):
    path = tmp_path / "malformed.json"
    path.write_text("[]")
    assert state.load_question(path, tmp_path / "state.json")["status"] == "INCOMPLETE"
    item = packet()
    item["receipts"] = None
    assert state.load_question(_write_packet(tmp_path, item), tmp_path / "state.json")["status"] == "INCOMPLETE"


def test_pending_dependency_reaches_workflow_and_report(tmp_path, monkeypatch):
    first = cases()[2]
    dependency = {"id": "review-cli", "status": "pending"}
    answer = copy.deepcopy(first["assessor"])
    answer["finding"].update(variant="UNCHECKED", reason="Waiting on a review.")
    second = dict(cases()[3], dependencies=[dependency], assessor=answer)
    _subset_manifest(tmp_path, monkeypatch, [first, second])
    output = tmp_path / "pending"
    assert _run(output) == 0
    row = _report(output)["decisions"][-1]
    assert row["action"] == "PENDING"
    assert row["outstanding_dependency"] == [dependency]
    assert row["visits"] == ["assessor"]
    saved = read_state(output / "state.json")
    assert saved["questions"][second["question_id"]]["dependencies"] == [dependency]
    assert not any(g["status"] == "OPEN" for g in saved["correction_groups"])


def test_rejecting_existing_correction_closes_group_without_reissuing(tmp_path):
    path = tmp_path / "state.json"
    state.save_disposition(path, packet(), disposition("question-1", "CORRECTION_READY"))
    rejected = packet(event_id="rejected", follow_up={"id": "fix", "status": "rejected", "owner": None})
    state.save_disposition(path, rejected, disposition("question-1", "CORRECTION_READY"))
    group = read_state(path)["correction_groups"][0]
    assert group["status"] == "CLOSED"
    state.save_disposition(path, packet(event_id="unchanged"), disposition("question-1", "CORRECTION_READY"))
    assert read_state(path)["correction_groups"] == [group]
    changed = packet(event_id="changed", content="New evidence warrants reconsideration.\n")
    state.save_disposition(path, changed, disposition("question-1", "CORRECTION_READY"))
    groups = read_state(path)["correction_groups"]
    assert [group["status"] for group in groups] == ["CLOSED", "OPEN"]


def test_incomplete_malformed_receipts_can_be_retained_as_pending_evidence(tmp_path):
    path = tmp_path / "state.json"
    item = packet()
    item["receipts"] = None
    selected = disposition("question-1", "INCOMPLETE")
    state.save_disposition(path, item, selected)
    assert read_state(path)["questions"]["question-1"]["disposition"] == selected
    assert state.load_question(_write_packet(tmp_path, item), path)["status"] == "INCOMPLETE"


@pytest.mark.parametrize("action", ["PENDING", "WAITING", "NEEDS_DECISION"])
def test_unresolved_disposition_suppresses_previous_correction(tmp_path, action):
    path = tmp_path / "state.json"
    state.save_disposition(path, packet(), disposition("question-1", "CORRECTION_READY"))
    follow_up = {"id": "work", "status": "in_progress", "owner": "writer"} if action == "WAITING" else None
    later = packet(event_id="unresolved", follow_up=follow_up)
    state.save_disposition(path, later, disposition("question-1", action))
    saved = read_state(path)
    assert saved["questions"]["question-1"]["disposition"]["action"] == action
    assert saved["correction_groups"][0]["status"] == "CLOSED"
    assert saved["correction_groups"][0]["question_ids"] == ["question-1"]
