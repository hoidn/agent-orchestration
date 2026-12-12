from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from experiments.consistency_decisions.brief import MAX_BRIEF_CHARS, build_brief


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=Brief Fixture", "-c", "user.email=brief@example.test", "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def make_repo(path: Path) -> tuple[Path, str]:
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "docs").mkdir()
    (path / "specs").mkdir()
    (path / "docs/index.md").write_text("# Routes\n[Guide](guide.md) and [command contract](../specs/cli.md).\n", encoding="utf-8")
    (path / "docs/guide.md").write_text("Old guide introduction.\n", encoding="utf-8")
    (path / "specs/cli.md").write_text("Old command contract.\n", encoding="utf-8")
    return path, commit(path, "base")


def blob(repo: Path, revision: str, path: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "show", f"{revision}:{path}"], check=True, capture_output=True, text=True).stdout


def test_brief_keeps_first_parent_changes_sources_and_open_issue(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    (repo / "docs/guide.md").write_text("First guide.\n", encoding="utf-8")
    first = commit(repo, "change guide")
    (repo / "docs/guide.md").write_text("Old guide introduction.\n", encoding="utf-8")
    reverted = commit(repo, "revert guide")
    (repo / "docs/guide.md").write_text("Current guide with orchestrator message.\n", encoding="utf-8")
    (repo / "specs/cli.md").write_text("Current command contract.\n", encoding="utf-8")
    head = commit(repo, "current guide and rule")
    (repo / "docs/guide.md").write_text("Dirty working tree must not enter.\n", encoding="utf-8")
    (repo / "untracked.md").write_text("Uncommitted text.\n", encoding="utf-8")
    prior = {"q1": {"guide_path": "docs/guide.md", "rule_path": "specs/cli.md", "reason": "An open question."}}

    brief = build_brief(repo, base[:12], head[:12], prior)

    assert brief["base"] == base and brief["head"] == head
    assert brief["open"] == prior
    assert brief["sources"]["docs/guide.md"] == blob(repo, head, "docs/guide.md")
    assert brief["sources"]["specs/cli.md"] == blob(repo, head, "specs/cli.md")
    assert "untracked.md" not in brief["sources"]
    assert "Dirty working tree" not in str(brief)
    assert "First guide." in brief["changes"] and "Old guide introduction." in brief["changes"]
    assert f"{base} -> {first}" in brief["changes"]
    assert f"{first} -> {reverted}" in brief["changes"]
    assert f"{reverted} -> {head}" in brief["changes"]
    assert "docs/guide.md" in brief["changes"] and "specs/cli.md" in brief["changes"]


def test_brief_includes_current_index_route_and_direct_linked_docs(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    (repo / "docs/guide.md").write_text("[Authority](../specs/cli.md)\n", encoding="utf-8")
    (repo / "specs/cli.md").write_text("CLI route and authority.\n", encoding="utf-8")
    head = commit(repo, "change guide")

    brief = build_brief(repo, base, head, {})

    assert brief["sources"]["docs/index.md"] == blob(repo, head, "docs/index.md")
    assert "Guide" in brief["sources"]["docs/index.md"]
    assert brief["sources"]["specs/cli.md"] == blob(repo, head, "specs/cli.md")


def test_code_only_change_keeps_route_and_committed_diff(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    (repo / "runtime.py").write_text("committed code\n", encoding="utf-8")
    head = commit(repo, "change runtime")

    brief = build_brief(repo, base, head, {})

    assert set(brief["sources"]) == {"docs/index.md"}
    assert "runtime.py" in brief["changes"]
    assert "committed code" in brief["changes"]


def test_missing_and_symlink_pending_sources_are_named_without_reading_target(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    outside = tmp_path / "outside.md"
    outside.write_text("secret external text", encoding="utf-8")
    (repo / "docs/leak.md").symlink_to(outside)
    head = commit(repo, "add external symlink")
    prior = {
        "missing": {"guide_path": "docs/gone.md", "rule_path": "specs/cli.md", "reason": "still open"},
        "linked": {"guide_path": "docs/leak.md", "rule_path": "specs/cli.md", "reason": "still open"},
    }

    brief = build_brief(repo, base, head, prior)

    assert "docs/gone.md" not in brief["sources"]
    assert "docs/leak.md" not in brief["sources"]
    assert "secret external text" not in str(brief)
    assert any("Missing source" in item and "docs/gone.md" in item for item in brief["omitted"])
    assert any("symlink" in item and "docs/leak.md" in item for item in brief["omitted"])


def test_non_first_parent_base_is_rejected(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    git(repo, "checkout", "--orphan", "other")
    (repo / "docs/index.md").write_text("Other root.\n", encoding="utf-8")
    head = commit(repo, "other root")

    with pytest.raises(ValueError, match="first-parent"):
        build_brief(repo, base, head, {})


def test_long_source_is_exactly_truncated_and_packet_stays_bounded(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    long_text = "# Guide intro\n" + "A long committed paragraph.\n" * 2_000
    (repo / "docs/guide.md").write_text(long_text, encoding="utf-8")
    head = commit(repo, "long guide")
    prior = {"q": {"guide_path": "docs/guide.md", "rule_path": "specs/cli.md", "reason": "open"}}

    brief = build_brief(repo, base, head, prior)

    excerpt = brief["sources"]["docs/guide.md"]
    assert excerpt == long_text[:len(excerpt)]
    assert "# Guide intro" in excerpt
    assert len(json.dumps(brief, ensure_ascii=False)) <= MAX_BRIEF_CHARS
    assert any("Truncated source" in item and "docs/guide.md" in item for item in brief["omitted"])


def test_first_open_issue_centers_contiguous_excerpt_on_surviving_quote(tmp_path: Path) -> None:
    repo, base = make_repo(tmp_path / "repo")
    prefix = "Opening authority.\n" + "Earlier rule text.\n" * 1_500
    guide_quote = "The prior guide instruction still applies."
    rule_quote = "The prior command rule still applies."
    guide = prefix + guide_quote + "\n" + "Later guide text.\n" * 1_500
    rule = prefix + rule_quote + "\n" + "Later contract text.\n" * 1_500
    (repo / "docs/guide.md").write_text(guide, encoding="utf-8")
    (repo / "specs/cli.md").write_text(rule, encoding="utf-8")
    quoted_head = commit(repo, "record original quotes")
    updated_guide = guide.replace("Opening authority.", "Changed opening authority.", 1)
    updated_rule = rule.replace("Opening authority.", "Changed opening rule.", 1)
    (repo / "docs/guide.md").write_text(updated_guide, encoding="utf-8")
    (repo / "specs/cli.md").write_text(updated_rule, encoding="utf-8")
    head = commit(repo, "change introductions")
    prior = {"open-1": {"guide_path": "docs/guide.md", "rule_path": "specs/cli.md", "reason": "recheck current wording", "guide_quote": guide_quote, "rule_quote": rule_quote}}

    brief = build_brief(repo, quoted_head, head, prior)

    for path, full_text, quote in (("docs/guide.md", updated_guide, guide_quote), ("specs/cli.md", updated_rule, rule_quote)):
        excerpt = brief["sources"][path]
        assert len(excerpt) == 12_000
        assert quote in excerpt
        assert excerpt in full_text
        assert full_text.find(excerpt) > 0
    assert "Opening authority." in brief["changes"]
    assert "Changed opening authority." in brief["changes"]


def test_first_open_issue_falls_back_to_source_prefix_when_old_quote_is_gone(tmp_path: Path) -> None:
    repo, _ = make_repo(tmp_path / "repo")
    guide_quote = "previous guide wording"
    rule_quote = "previous rule wording"
    old_guide = "Current guide begins here.\n" + "Updated guide text.\n" * 300 + guide_quote + "\n"
    old_rule = "Current rule begins here.\n" + "Updated rule text.\n" * 300 + rule_quote + "\n"
    (repo / "docs/guide.md").write_text(old_guide, encoding="utf-8")
    (repo / "specs/cli.md").write_text(old_rule, encoding="utf-8")
    quoted_head = commit(repo, "record passages that will be removed")
    guide = "Current guide begins here.\n" + "Updated guide text.\n" * 1_000
    rule = "Current rule begins here.\n" + "Updated rule text.\n" * 1_000
    (repo / "docs/guide.md").write_text(guide, encoding="utf-8")
    (repo / "specs/cli.md").write_text(rule, encoding="utf-8")
    head = commit(repo, "replace quoted passage")
    prior = {"open-1": {"guide_path": "docs/guide.md", "rule_path": "specs/cli.md", "reason": "recheck", "guide_quote": guide_quote, "rule_quote": rule_quote}}

    brief = build_brief(repo, quoted_head, head, prior)

    assert brief["sources"]["docs/guide.md"].startswith("Current guide begins here.")
    assert brief["sources"]["specs/cli.md"].startswith("Current rule begins here.")
