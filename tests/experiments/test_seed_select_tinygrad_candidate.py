"""Worker checkout and single-method placement for the numerical development tasks."""

import json
import subprocess
import xml.etree.ElementTree as ET

import pytest

from experiments.compare.repos import git
from experiments.seed_select.development import tinygrad_candidate as runner

TEST_PATH = "test/unit/test_sum.py"
BASE = b"""class TestSum:
    def test_existing(self):
        assert 2 + 2 == 4

    @old
    def test_changed(self):
        assert 2 + 3 == 5
"""
VISIBLE = b"""    @new
    def test_changed(self):
        assert 3 + 4 == 7
"""
HIDDEN = b"""    def test_other(self):
        assert 3 + 5 == 8
"""


def test_visible_replacement_changes_only_the_named_method_and_its_decorators():
    reference = b"class TestSum:\n" + VISIBLE + b"\n" + HIDDEN
    assert runner.visible_test_file(BASE, reference, "TestSum", "test_changed") == BASE[:BASE.index(b"    @old")] + VISIBLE


def test_candidate_has_only_seed_history_and_the_visible_check(tmp_path):
    source, out = tmp_path / "source", tmp_path / "trial"
    file = source / TEST_PATH
    file.parent.mkdir(parents=True)
    file.write_bytes(BASE)
    git(source, "init", "-q")
    git(source, "add", ".")
    git(source, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    parent = git(source, "rev-parse", "HEAD")
    new_method = b"""    @new
    def test_new(self):
        assert 2 + 4 == 6
"""
    file.write_bytes(BASE.replace(b"2 + 2", b"4 + 0") + b"\n" + new_method + b"\n" + HIDDEN)
    (source / "sum.py").write_text("reference code only")
    git(source, "add", ".")
    git(source, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "reference")
    reference = git(source, "rev-parse", "HEAD")
    selector = f"{TEST_PATH}::TestSum::test_new"
    task = {"id": "sum", "public_task": "Sum the values.", "visible": [{"selector": selector}],
            "anchor": {"parent": parent, "commit": reference, "upstream_test_files": [TEST_PATH]}}
    result = runner.prepare(task, source, "/python", out, "CPU:LLVM")
    tree = out / "candidate"
    assert result["inputs"] == {"repo": str(tree), "task": "Sum the values."}
    assert git(tree, "log", "--format=%s") == "compare seed\nbase"
    assert result["seed_commit"] == git(tree, "rev-parse", "HEAD")
    assert git(tree, "remote") == ""
    assert subprocess.run(["git", "-C", tree, "cat-file", "-e", reference], capture_output=True).returncode != 0
    assert (tree / TEST_PATH).read_bytes() == BASE
    assert not (tree / "sum.py").exists()
    assert (out / "visible" / TEST_PATH).read_bytes() == BASE + b"\n" + new_method
    check = json.loads((tree / "dev-check.json").read_text())
    assert check["withheld"] and check["argv"][-1:] == [selector]
    state = tree / ".orchestrate"
    state.mkdir()
    (state / "run.json").write_text("{}")
    assert git(tree, "status", "--porcelain") == ""


@pytest.mark.parametrize("failure,cause,scored", [
    ("Exception: backward pass tensor 0 failed shape (2,): Not equal to tolerance", "AssertionError", True),
    ("Exception: forward pass failed shape (2,): no such file", "FileNotFoundError", False),
    ("FileNotFoundError: 'clang'", "FileNotFoundError", False),
    ("TypeError: unsupported operand", "TypeError", False),
])
def test_score_distinguishes_the_tinygrad_comparison_assertion_from_unresolved_exceptions(tmp_path, failure, cause, scored):
    node = "test/backend/test_ops.py::TestOps::test_relu6"
    junit = tmp_path / "tests.xml"
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", classname="test.backend.test_ops.TestOps", name="test_relu6")
    ET.SubElement(case, "failure", message=failure).text = f"E   {cause}: details"
    ET.ElementTree(suite).write(junit)
    outcome = runner.classify(junit, [node], 1)
    if scored:
        assert outcome["score"] == 0
    else:
        assert outcome["cases"] == {node: "non-assertion failure"} and "score" not in outcome


@pytest.mark.parametrize("case", ["skipped", "error", "missing", "duplicate", "bad-exit"])
def test_an_incomplete_or_inconsistent_pytest_result_has_no_binary_score(tmp_path, case):
    selector = "test/unit/test_sum.py::TestSum::test_existing"
    suite = ET.Element("testsuite")
    if case != "missing":
        test = ET.SubElement(suite, "testcase", classname="test.unit.test_sum.TestSum", name="test_existing")
        if case in ("skipped", "error"):
            ET.SubElement(test, case)
        if case == "duplicate":
            suite.append(test)
    junit = tmp_path / "tests.xml"
    ET.ElementTree(suite).write(junit)
    verdict = runner.classify(junit, [selector], 1 if case == "bad-exit" else 0)
    assert "reason" in verdict and "score" not in verdict
