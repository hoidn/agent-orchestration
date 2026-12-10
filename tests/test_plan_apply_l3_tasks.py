"""L3's Task 11 append step (experiments/plan_apply_check/l3_tasks.py) on fixture packages; nothing is evaluated."""
from __future__ import annotations

import json

import pytest

from experiments.plan_apply_check import l3_tasks


@pytest.fixture
def l3(tmp_path, monkeypatch):
    monkeypatch.setattr(l3_tasks, "BUILT", tmp_path / "built")
    monkeypatch.setattr(l3_tasks, "TASKS", tmp_path / "tasks")
    monkeypatch.setattr(l3_tasks, "MINED", tmp_path / "mined.jsonl")
    monkeypatch.setattr(l3_tasks, "rows", lambda: [{"id": "old0000000", "commit": "old", "tier": "T1",
                                                    "withheld_id": "old0000000-withheld"}])
    for directory in (tmp_path / "built", tmp_path / "tasks", tmp_path / "pkgs"):
        directory.mkdir()
    return tmp_path


def package(root, pid):
    (root / pid / "seed").mkdir(parents=True)
    (root / pid / "seed" / "dev-check.json").write_text("{}")
    return root / pid


def candidate(cid):
    return {"id": cid, "commit": cid * 4, "parent": "p", "rank": "r", "tier": "T3", "subject": "fix: x",
            "source_files": ["orchestrator/a.py"], "source_lines": 10, "tests": ["tests/test_a.py"]}


def test_appending_keeps_earlier_rows_and_packages_and_adds_only_new_ids(l3):
    package(l3 / "pkgs", "aaaaaaaaaa-withheld")
    package(l3 / "pkgs", "bbbbbbbbbb-withheld")
    evaluated = {c: {"visible": "tests/test_a.py::test_v", "hidden": ["tests/test_a.py::test_h"]}
                 for c in ("aaaaaaaaaa", "bbbbbbbbbb")}
    l3_tasks.append_admitted([candidate("aaaaaaaaaa")], evaluated, l3 / "pkgs", "tip")
    first = (l3 / "mined.jsonl").read_bytes()
    built = sorted(p.name for p in (l3 / "built").iterdir())

    added = l3_tasks.append_admitted([candidate("bbbbbbbbbb")], evaluated, l3 / "pkgs", "tip")

    assert added == ["bbbbbbbbbb-withheld"]
    assert (l3 / "mined.jsonl").read_bytes().startswith(first)
    assert [json.loads(line)["id"] for line in (l3 / "mined.jsonl").read_text().splitlines()] == [
        "aaaaaaaaaa", "bbbbbbbbbb"]
    assert built == ["aaaaaaaaaa-withheld"]
    assert (l3 / "tasks" / "bbbbbbbbbb-withheld" / "seed" / "dev-check.json").is_file()


def test_an_existing_package_directory_refuses_the_write(l3):
    package(l3 / "pkgs", "cccccccccc-withheld")
    package(l3 / "tasks", "cccccccccc-withheld")
    evaluated = {"cccccccccc": {"visible": "v", "hidden": []}}
    with pytest.raises(SystemExit, match="exists already"):
        l3_tasks.append_admitted([candidate("cccccccccc")], evaluated, l3 / "pkgs", "tip")
    assert not (l3 / "mined.jsonl").exists()


def test_a_task_already_listed_refuses_the_write(l3):
    package(l3 / "pkgs", "old0000000-withheld")
    with pytest.raises(SystemExit, match="exists already"):
        l3_tasks.append_admitted([candidate("old0000000")], {"old0000000": {"visible": "v", "hidden": []}},
                                 l3 / "pkgs", "tip")
