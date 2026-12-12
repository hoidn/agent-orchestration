from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from experiments.consistency_decisions import discovery


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD").decode().strip()


@pytest.fixture
def history(tmp_path: Path) -> tuple[Path, list[str]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Discovery Fixture")
    _git(repo, "config", "user.email", "discovery@example.test")

    (repo / "space name.txt").write_text("base\n", encoding="utf-8")
    (repo / "internal-link").symlink_to("space name.txt")
    revisions = [_commit(repo, "base")]

    (repo / "space name.txt").write_text("first edit\n", encoding="utf-8")
    revisions.append(_commit(repo, "first edit"))
    (repo / "interim.txt").write_text("temporary\n", encoding="utf-8")
    revisions.append(_commit(repo, "temporary file"))
    (repo / "space name.txt").write_text("base\n", encoding="utf-8")
    (repo / "interim.txt").unlink()
    revisions.append(_commit(repo, "revert and remove"))
    (repo / "endpoint.txt").write_text("endpoint\n", encoding="utf-8")
    revisions.append(_commit(repo, "range endpoint"))
    return repo, revisions


def _patch(repo: Path, old: str, new: str) -> bytes:
    return subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "--no-replace-objects",
            f"--attr-source={new}",
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--diff-algorithm=myers",
            "--binary",
            "--full-index",
            "--no-color",
            old,
            new,
            "--",
        ],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def test_exports_committed_endpoints_full_patches_and_path_accounting(
    history: tuple[Path, list[str]], tmp_path: Path
) -> None:
    repo, revisions = history
    output = tmp_path / "prepared"

    # A later commit, tracked dirt, and untracked dirt must not enter the packet.
    (repo / "later.txt").write_text("later\n", encoding="utf-8")
    later = _commit(repo, "later than the selected range")
    (repo / "space name.txt").write_text("dirty edit\n", encoding="utf-8")
    (repo / "untracked.txt").write_text("dirty file\n", encoding="utf-8")

    discovery.prepare_range(repo, revisions, output)

    assert (output / "before" / "space name.txt").read_text(encoding="utf-8") == "base\n"
    assert (output / "after" / "space name.txt").read_text(encoding="utf-8") == "base\n"
    assert (output / "after" / "endpoint.txt").read_text(encoding="utf-8") == "endpoint\n"
    assert (output / "after" / "internal-link").is_symlink()
    assert (output / "after" / "internal-link").read_text(encoding="utf-8") == "base\n"
    assert not (output / "after" / "later.txt").exists()
    assert not (output / "after" / "untracked.txt").exists()
    assert not (output / "after" / ".git").exists()
    assert {path.name for path in output.iterdir()} == {
        "before",
        "after",
        "01.patch",
        "02.patch",
        "03.patch",
        "04.patch",
        "summary.json",
    }
    assert all((output / f"{index:02}.patch").read_bytes() == _patch(repo, revisions[index - 1], revisions[index]) for index in range(1, 5))

    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["revisions"] == revisions
    assert summary["before"] == revisions[0]
    assert summary["after"] == revisions[4]
    assert [step["changed_names"] for step in summary["steps"]] == [
        ["space name.txt"],
        ["interim.txt"],
        ["interim.txt", "space name.txt"],
        ["endpoint.txt"],
    ]
    assert summary["net_names"] == ["endpoint.txt"]
    assert later != revisions[-1]


def test_first_parent_merge_is_one_ordered_change(tmp_path: Path) -> None:
    repo = tmp_path / "merge-repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Discovery Fixture")
    _git(repo, "config", "user.email", "discovery@example.test")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    ids = [_commit(repo, "base")]
    (repo / "first.txt").write_text("first\n", encoding="utf-8")
    ids.append(_commit(repo, "first parent one"))
    _git(repo, "switch", "-c", "side")
    (repo / "side.txt").write_text("side\n", encoding="utf-8")
    side = _commit(repo, "side change")
    _git(repo, "switch", "main")
    (repo / "second.txt").write_text("second\n", encoding="utf-8")
    ids.append(_commit(repo, "first parent two"))
    _git(repo, "merge", "--no-ff", "-m", "merge side", side)
    ids.append(_git(repo, "rev-parse", "HEAD").decode().strip())
    (repo / "last.txt").write_text("last\n", encoding="utf-8")
    ids.append(_commit(repo, "after merge"))

    output = tmp_path / "merge-output"
    discovery.prepare_range(repo, ids, output)

    assert (output / "after" / "side.txt").read_text(encoding="utf-8") == "side\n"
    merge_step = json.loads((output / "summary.json").read_text())["steps"][2]
    assert merge_step["from"] == ids[2]
    assert merge_step["to"] == ids[3]
    assert merge_step["changed_names"] == ["side.txt"]
    assert (output / "03.patch").read_bytes() == _patch(repo, ids[2], ids[3])


@pytest.mark.parametrize(
    "revision_factory",
    [
        lambda ids: ids[:-1],
        lambda ids: [ids[0], ids[1], ids[3], ids[2], ids[4]],
        lambda ids: [ids[0], "A" + ids[1][1:], *ids[2:]],
    ],
    ids=["wrong-length", "not-first-parent-consecutive", "uppercase-object-id"],
)
def test_rejects_invalid_revision_sequences(
    history: tuple[Path, list[str]], tmp_path: Path, revision_factory
) -> None:
    repo, ids = history
    output = tmp_path / "invalid-output"

    with pytest.raises(discovery.DiscoveryError):
        discovery.prepare_range(repo, revision_factory(ids), output)
    assert not output.exists()
    assert not list(tmp_path.glob(".invalid-output.staging-*"))


def test_rejects_output_inside_checkout_or_existing_destination(
    history: tuple[Path, list[str]], tmp_path: Path
) -> None:
    repo, ids = history
    with pytest.raises(discovery.DiscoveryError, match="outside the checkout"):
        discovery.prepare_range(repo, ids, repo / "prepared")

    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(discovery.DiscoveryError, match="must be new"):
        discovery.prepare_range(repo, ids, existing)


def test_missing_commit_object_fails_without_publishing(
    history: tuple[Path, list[str]], tmp_path: Path
) -> None:
    repo, ids = history
    missing = repo / ".git" / "objects" / ids[2][:2] / ids[2][2:]
    assert missing.is_file()
    missing.unlink()
    output = tmp_path / "missing-history-output"

    with pytest.raises(discovery.DiscoveryError, match="unavailable"):
        discovery.prepare_range(repo, ids, output)
    assert not output.exists()
    assert not list(tmp_path.glob(".missing-history-output.staging-*"))


@pytest.mark.parametrize("target", ["../outside.txt", "/etc/passwd"])
def test_rejects_symlinks_that_leave_a_snapshot(target: str, tmp_path: Path) -> None:
    repo = tmp_path / "unsafe-link-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Discovery Fixture")
    _git(repo, "config", "user.email", "discovery@example.test")
    (repo / "link").symlink_to(target)
    ids = [_commit(repo, "unsafe link")]
    revisions = ids[:]
    for index in range(4):
        (repo / f"step-{index}.txt").write_text(str(index), encoding="utf-8")
        revisions.append(_commit(repo, f"step {index}"))
    output = tmp_path / "unsafe-link-output"

    with pytest.raises(discovery.DiscoveryError, match="symlink"):
        discovery.prepare_range(repo, revisions, output)
    assert not output.exists()
    assert not list(tmp_path.glob(".unsafe-link-output.staging-*"))


def test_ignores_replace_refs(tmp_path: Path) -> None:
    repo = tmp_path / "replace-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Discovery Fixture")
    _git(repo, "config", "user.email", "discovery@example.test")
    (repo / "value.txt").write_text("original\n", encoding="utf-8")
    ids = [_commit(repo, "original")]
    for index in range(4):
        (repo / f"step-{index}.txt").write_text(str(index), encoding="utf-8")
        ids.append(_commit(repo, f"step {index}"))
    (repo / "value.txt").write_text("replacement\n", encoding="utf-8")
    replacement = _commit(repo, "replacement object")
    _git(repo, "replace", ids[2], replacement)

    output = tmp_path / "replace-output"
    discovery.prepare_range(repo, ids, output)

    assert (output / "after" / "value.txt").read_text(encoding="utf-8") == "original\n"


def test_cli_uses_selected_range_and_writes_outside_checkout(
    history: tuple[Path, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, ids = history
    output = tmp_path / "cli-output"
    monkeypatch.setattr(discovery, "_load_range", lambda name: ids if name == "Q01" else [])

    assert discovery.main(["--repo", str(repo), "--range", "Q01", "--output", str(output)]) == 0
    assert json.loads((output / "summary.json").read_text())["revisions"] == ids


def test_patch_uses_committed_attributes_ignores_dirty_untracked_rules(tmp_path: Path) -> None:
    repo = tmp_path / "attributes-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Discovery Fixture")
    _git(repo, "config", "user.email", "discovery@example.test")
    (repo / "document.md").write_text("before\n", encoding="utf-8")
    (repo / "binary.dat").write_bytes(b"\x00before\n")
    ids = [_commit(repo, "base")]
    (repo / "document.md").write_text("after\n", encoding="utf-8")
    (repo / "binary.dat").write_bytes(b"\x00after\n")
    ids.append(_commit(repo, "edit"))
    for index in range(3):
        (repo / f"step-{index}.txt").write_text(str(index), encoding="utf-8")
        ids.append(_commit(repo, f"step {index}"))

    (repo / ".gitattributes").write_text("*.md -diff\n*.dat -diff\n", encoding="utf-8")
    output = tmp_path / "attributes-output"
    discovery.prepare_range(repo, ids, output)

    patch = (output / "01.patch").read_bytes()
    assert b"-before\n+after\n" in patch
    assert b"GIT binary patch" in patch
    assert b"Binary files " not in patch
