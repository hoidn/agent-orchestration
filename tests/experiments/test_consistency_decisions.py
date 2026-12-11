import json
from pathlib import Path
import re
import subprocess

import pytest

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


def packet(result):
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
        data = packet(result)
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
        data = packet(result)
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
    assert packet(result)["status"] == "RECONSTRUCTION_REQUIRED"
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
    data = packet(result)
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
