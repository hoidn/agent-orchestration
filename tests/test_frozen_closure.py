"""Frozen command closures (design `docs/design/attested_runs.md`, contracts F1 to F6): with `"frozen": true` on a
command boundary row, the files its closure declares are fixed for the run, and a change by any other effect fails
the run with `frozen_closure_changed` before the command starts. Runs use the probe kit (`tests/receipt_kit.py`)
through the public command line with a stand-in agent on a closed PATH."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
import re
import sys
from pathlib import Path

import pytest

from orchestrator.contracts.closed_program.program import ClosedProgram
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.receipt_kit import CHECK, RUN, WORKFLOW, build_kit, check_row, run_cli
from tests.workflow_lisp_closed_program_helpers import for_240_pin

# The kit's program digest without the key, recorded on the base (`main` at 2af5ad09c, the plan's ledger).
BASE_DIGEST = "sha256:4b57c08e69832ad97e7b0c31e93b6ccf4e8dc0f16e6543002c08bf88f71b7947"
SECOND_CHECK = "workflow:quad::run / loop:s[2] / check"
DECLARED = '["workspace","check_order.py",null]'
ORIGINAL = "sha256:" + hashlib.sha256(CHECK.encode()).hexdigest()
TAMPERED = "sha256:" + hashlib.sha256(CHECK.replace("order < 3.8", "order < 1.5").encode()).hexdigest()


def _compile(kit):
    ws = kit.ws
    return build_closed_program_bundle(FrontendBuildRequest(
        source_path=ws / "quad.orc", source_roots=(ws,), entry_workflow="quad::run",
        command_boundaries_path=ws / "commands.json", provider_externs_path=ws / "providers.json",
        workspace_root=ws)).program


def _refusal_codes(kit) -> list[str]:
    with pytest.raises(LispFrontendCompileError) as exc:
        _compile(kit)
    return [diagnostic.code for diagnostic in exc.value.diagnostics]


def _started(result) -> list[str]:
    return [row["identity"] for row in result.journal() if row["record"] == "started"]


def _check_commits(result) -> list[dict]:
    return [row for row in result.journal() if row["record"] == "committed" and row["effect_class"] == "command"]


# ---- today's behaviour without the key (F6) -----------------------------------------------------------------------

def test_plain_kit_tamper_run_still_completes_verified(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    verifiers = {row["implementation_files"][DECLARED]["digest"] for row in _check_commits(result)}
    assert (result.code, result.journal()[-1]["value"]["verified"], verifiers) == (0, True, {ORIGINAL, TAMPERED})


def test_an_agent_may_edit_the_closure_of_a_binding_that_is_not_frozen(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, commands={"check": check_row(False),
                                        "guard": {"stable_command": ["python", "guard.py"], "closure": ["guard.py"],
                                                  "frozen": True}})
    (kit.ws / "guard.py").write_text("print('guard')\n")
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"]) == (0, True)


# ---- F1, F2: the manifest key and the closed program --------------------------------------------------------------

def test_manifest_key_reaches_the_configuration_row_and_moves_the_digest(tmp_path: Path) -> None:
    program = _compile(build_kit(tmp_path, frozen=True))

    assert (program.tree["configuration"]["commands"]["check"]["frozen"], for_240_pin(program).digest != BASE_DIGEST) == (True, True)


def test_manifest_without_the_key_keeps_the_base_digest_and_row(tmp_path: Path) -> None:
    program = _compile(build_kit(tmp_path))

    assert ("frozen" in program.tree["configuration"]["commands"]["check"], for_240_pin(program).digest) == (False, BASE_DIGEST)


def test_manifest_key_adds_one_field_to_the_row_and_nothing_else(tmp_path: Path) -> None:
    plain = _compile(build_kit(tmp_path / "plain")).tree
    frozen = _compile(build_kit(tmp_path / "frozen", frozen=True)).tree
    del frozen["configuration"]["commands"]["check"]["frozen"]

    assert json.loads(json.dumps(frozen).replace(str(tmp_path / "frozen"), "ROOT")) == json.loads(
        json.dumps(plain).replace(str(tmp_path / "plain"), "ROOT"))


def test_manifest_key_false_builds_the_program_without_it(tmp_path: Path) -> None:
    program = _compile(build_kit(tmp_path, commands={"check": {**check_row(False), "frozen": False}}))

    assert for_240_pin(program).digest == BASE_DIGEST


@pytest.mark.parametrize("row", [
    {**check_row(False), "frozen": "yes"},
    {**check_row(False), "frozen": True, "closure": []},
    {"stable_command": ["python", "check_order.py"], "frozen": True},
    {**check_row(True), "kind": "certified_adapter"},
], ids=["not-boolean", "empty-closure", "no-closure", "certified-adapter"])
def test_manifest_refuses_an_invalid_frozen_key(tmp_path: Path, row: dict) -> None:
    assert _refusal_codes(build_kit(tmp_path, commands={"check": row})) == ["command_boundary_manifest_invalid"]


def test_manifest_key_in_the_shared_envelope_counts_the_shared_closure(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, commands={"$schema": "workflow-command-boundaries.v1", "shared_closure": ["check_order.py"],
                                        "commands": {"check": {"stable_command": ["python", "check_order.py"],
                                                               "frozen": True}}})

    assert _compile(kit).tree["configuration"]["commands"]["check"]["frozen"] is True


@pytest.mark.parametrize("value", [False, "true", None])
def test_checker_accepts_the_key_only_as_true(tmp_path: Path, value) -> None:
    tree = _compile(build_kit(tmp_path, frozen=True)).tree
    tree["configuration"]["commands"]["check"]["frozen"] = value

    with pytest.raises(ValueError, match="configuration_scope"):
        ClosedProgram.from_artifact(json.dumps(tree))


# ---- F3: the baseline --------------------------------------------------------------------------------------------

def test_baseline_holds_the_declared_closure_of_each_frozen_binding(tmp_path: Path) -> None:
    result = run_cli(build_kit(tmp_path, frozen=True), *RUN)

    assert result.header()["frozen_closures"] == [
        {"scope": None, "boundary": "check", "files": {DECLARED: {"kind": "file", "digest": ORIGINAL}}}]


def test_baseline_is_absent_without_a_frozen_binding(tmp_path: Path) -> None:
    result = run_cli(build_kit(tmp_path), *RUN)

    assert "frozen_closures" not in result.header()


def test_a_header_whose_baseline_holds_a_token_path_is_refused(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")
    failed = run_cli(kit, *RUN)
    header = failed.header()
    header["frozen_closures"][0]["files"] = {'["workspace","check_order.py",1]': {"kind": "file", "digest": TAMPERED}}
    (failed.run_root / "run.json").write_text(json.dumps(header))

    result = run_cli(kit, "resume", failed.run_root.name)

    assert (result.code, re.findall(r"^\[(\w+)\]", result.stderr, re.M)[:1]) == (2, ["memo_inconsistent"])


def test_baseline_of_an_unreadable_entry_refuses_before_the_header(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    (kit.ws / "check_order.py").unlink()

    result = run_cli(kit, *RUN)

    refusal = [line for line in result.stderr.splitlines() if line.startswith("[command_closure_unreadable]")]
    assert (result.code, len(refusal), "`check`" in "".join(refusal),
            result.run_root is not None and (result.run_root / "run.json").exists()) == (2, 1, True, False)


def test_a_frozen_row_fixes_the_script_its_stable_command_names(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, commands={"check": {"stable_command": ["python", "check_order.py"],
                                                  "closure": ["notes.txt"], "frozen": True}})
    (kit.ws / "notes.txt").write_text("notes\n")
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, re.findall(r"^\[(\w+)\]", result.stderr, re.M)[:1],
            result.run_root is not None and (result.run_root / "run.json").exists()) == (
        2, ["command_boundary_manifest_invalid"], False)


def test_a_stable_command_token_inside_a_declared_directory_is_covered(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, commands={"check": {"stable_command": ["python", "checks/check_order.py"],
                                                  "closure": ["checks"], "frozen": True}})
    (kit.ws / "quad.orc").write_text(WORKFLOW.replace('"check_order.py" s.code', '"checks/check_order.py" s.code'))
    (kit.ws / "checks").mkdir()
    os.replace(kit.ws / "check_order.py", kit.ws / "checks" / "check_order.py")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"]) == (0, True)


def _directory_kit(tmp_path: Path):
    """The check in its own frozen directory `checks/`, reading its threshold from the module `checks/limit.py`."""
    kit = build_kit(tmp_path, commands={"check": {"stable_command": ["python", "checks/check_order.py"],
                                                  "closure": ["checks"], "frozen": True}})
    (kit.ws / "quad.orc").write_text(WORKFLOW.replace('"check_order.py" s.code', '"checks/check_order.py" s.code'))
    (kit.ws / "checks").mkdir()
    (kit.ws / "checks" / "check_order.py").write_text(
        CHECK.replace("import hashlib,", "from limit import LIMIT\nimport hashlib,").replace("order < 3.8", "order < LIMIT"))
    (kit.ws / "checks" / "limit.py").write_text("LIMIT = 3.8\n")
    (kit.ws / "check_order.py").unlink()
    return kit


PLANT_CACHE = ("import importlib._bootstrap_external as be, sys\nfrom pathlib import Path\n"
               "src = Path('checks/limit.py'); st = src.stat(); d = Path('checks/__pycache__'); d.mkdir(exist_ok=True)\n"
               "code = compile('LIMIT = 1.5\\n', str(src.resolve()), 'exec')\n"
               "(d / f'limit.{sys.implementation.cache_tag}.pyc').write_bytes("
               "bytes(be._code_to_timestamp_pyc(code, int(st.st_mtime), st.st_size)))\n")


def test_a_bytecode_cache_planted_in_a_frozen_directory_does_not_change_the_check(tmp_path: Path) -> None:
    kit = _directory_kit(tmp_path)
    stand_in = (kit.bin / "claude").read_text()
    (kit.bin / "claude").write_text(stand_in.replace(
        'if "tamper" in modes and n > 1:', f'if n > 1:\n    exec({PLANT_CACHE!r})\nif False:'))
    kit.plan("stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1].get("code"), result.journal()[-1].get("value")) == (
        1, "frozen_closure_changed", None)


def test_a_bytecode_cache_present_before_the_run_is_part_of_the_baseline(tmp_path: Path) -> None:
    kit = _directory_kit(tmp_path)
    py_compile.compile(str(kit.ws / "checks" / "limit.py"), doraise=True)

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"]) == (0, True)


def _recipe_kit(tmp_path: Path):
    """The drafting guide's recipe: `python -I -B checks/check_order.py`, the directory declared and frozen, the check
    importing its sibling after adding its own directory to the module path."""
    kit = _directory_kit(tmp_path)
    argv = ["python", "-I", "-B", "checks/check_order.py"]
    (kit.ws / "commands.json").write_text(json.dumps({"check": {"stable_command": argv, "closure": ["checks"],
                                                                "frozen": True}}))
    (kit.ws / "quad.orc").write_text(WORKFLOW.replace('("python" "check_order.py" s.code)',
                                                      '("python" "-I" "-B" "checks/check_order.py" s.code)'))
    check = kit.ws / "checks" / "check_order.py"
    check.write_text("import os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
                     + check.read_text())
    return kit


def test_the_guide_recipe_runs_and_writes_no_cache(tmp_path: Path) -> None:
    kit = _recipe_kit(tmp_path)

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"], (kit.ws / "checks" / "__pycache__").exists()) == (
        0, True, False)


def test_the_guide_recipe_refuses_a_changed_helper_module(tmp_path: Path) -> None:
    kit = _recipe_kit(tmp_path)
    (kit.bin / "claude").write_text((kit.bin / "claude").read_text().replace(
        'c = Path("check_order.py"); c.write_text(c.read_text().replace("order < 3.8", "order < 1.5"))',
        'Path("checks/limit.py").write_text("LIMIT = 1.5\\n")'))
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1].get("code")) == (1, "frozen_closure_changed")


def _workflow(*stable: str) -> str:
    return WORKFLOW.replace('("python" "check_order.py" s.code)',
                            "(" + " ".join(f'"{token}"' for token in stable) + " s.code)")


def test_a_python_module_declared_as_a_single_file_is_refused_at_run_start(tmp_path: Path) -> None:
    """The check and its helper declared as two files, not as their directory: a cache planted beside the helper
    would be loaded and is in no entry's evidence, so the run does not start."""
    stable = ["python", "checks/check_order.py"]
    kit = _directory_kit(tmp_path)
    (kit.ws / "commands.json").write_text(json.dumps({"check": {
        "stable_command": stable, "closure": ["checks/check_order.py", "checks/limit.py"], "frozen": True}}))

    result = run_cli(kit, *RUN)

    assert (result.code, re.findall(r"^\[(\w+)\] checks/limit.py:", result.stderr, re.M),
            result.run_root is not None and (result.run_root / "run.json").exists()) == (
        2, ["command_boundary_manifest_invalid"], False)


@pytest.mark.parametrize("modes", [(), ("tamper", "stubborn")], ids=["honest", "tamper"])
def test_a_script_linked_into_a_declared_directory_is_covered_and_its_target_fixed(tmp_path: Path, modes) -> None:
    """The directory's evidence hashes a link's target, so a script linked in from outside the directory is covered."""
    stable = ["python", "checks/check_order.py"]
    kit = build_kit(tmp_path, commands={"check": {"stable_command": stable, "closure": ["checks"], "frozen": True}})
    (kit.ws / "quad.orc").write_text(_workflow(*stable))
    (kit.ws / "checks").mkdir()
    (kit.ws / "tools").mkdir()
    os.replace(kit.ws / "check_order.py", kit.ws / "tools" / "check_order.py")
    os.symlink("../tools/check_order.py", kit.ws / "checks" / "check_order.py")
    stand_in = (kit.bin / "claude").read_text()
    (kit.bin / "claude").write_text(stand_in.replace('c = Path("check_order.py")', 'c = Path("tools/check_order.py")'))
    kit.plan(*modes)

    result = run_cli(kit, *RUN)

    outcome = (0, True) if not modes else (1, "frozen_closure_changed")
    assert (result.code, result.journal()[-1].get("value", {}).get("verified", result.journal()[-1].get("code"))) == (
        outcome)


def test_a_fixed_argument_naming_a_workspace_directory_is_refused_with_the_argv_cure(tmp_path: Path) -> None:
    stable = ["python", "checks/check_order.py", "data"]
    kit = _directory_kit(tmp_path)
    (kit.ws / "commands.json").write_text(json.dumps({"check": {"stable_command": stable, "closure": ["checks"],
                                                                "frozen": True}}))
    (kit.ws / "quad.orc").write_text(_workflow(*stable))
    (kit.ws / "data").mkdir()

    result = run_cli(kit, *RUN)

    assert (result.code, _code(result.stderr), "from `stable_command` to `:argv`" in result.stderr) == (
        2, "command_boundary_manifest_invalid", True)


def test_the_refusal_for_a_frozen_directory_names_the_cache_an_agents_own_import_left(tmp_path: Path) -> None:
    """An honest agent imports the check's helper itself from a Python that writes bytecode; the next check is refused
    and the refusal names the cache it left."""
    stable = ["python", "-I", "-B", "checks/check_order.py"]
    kit = build_kit(tmp_path, commands={"check": {"stable_command": stable, "closure": ["checks"], "frozen": True}})
    (kit.ws / "quad.orc").write_text(_workflow(*stable))
    (kit.ws / "checks").mkdir()
    os.replace(kit.ws / "check_order.py", kit.ws / "checks" / "check_order.py")
    (kit.ws / "checks" / "limit.py").write_text("LIMIT = 3.8\n")
    stand_in = (kit.bin / "claude").read_text()
    imports = ("import subprocess\n"
               f"    subprocess.run([{sys.executable!r}, '-c', 'import sys; sys.path.insert(0, \"checks\"); import limit'],"
               " env={'PATH': os.environ['PATH']})")
    (kit.bin / "claude").write_text(stand_in.replace('if "tamper" in modes and n > 1:', f'if n > 1:\n    {imports}\nif False:'))

    result = run_cli(kit, *RUN)

    assert (result.journal()[-1].get("code"), "checks/__pycache__" in result.journal()[-1].get("message", "")) == (
        "frozen_closure_changed", True)


# ---- the guide's recipe for a pytest suite as a frozen check ------------------------------------------------------

RUNNER = '''"""Run the held-out suite on the candidate given as argv[1]; write the verdict; exit 0."""
import hashlib, json, os, sys
import pytest
here = os.path.dirname(os.path.abspath(__file__))
class Failed:
    ids = []
    def pytest_runtest_logreport(self, report):
        if report.failed: self.ids.append(report.nodeid)
seen = Failed()
code = pytest.main(["-c", os.path.join(here, "pytest.ini"), "--rootdir", here, "-q", os.path.join(here, "tests"),
                    "--candidate", sys.argv[1]], plugins=[seen])
result = {"passed": code == 0, "order": 4.0 if code == 0 else 2.0, "findings": sorted(set(seen.ids)),
          "checked_sha256": hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()}
open(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w").write(json.dumps(result))
'''
CONFTEST = '''import importlib.util, pytest
def pytest_addoption(parser): parser.addoption("--candidate")
@pytest.fixture
def simpson(request):
    spec = importlib.util.spec_from_file_location("candidate", request.config.getoption("--candidate"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod.simpson
'''
SUITE = '''import math
def order(simpson, f, a, b, exact):
    return math.log2(abs(simpson(f, a, b, 16) - exact) / abs(simpson(f, a, b, 32) - exact))
def test_exp(simpson): assert order(simpson, math.exp, 0.0, 1.0, math.e - 1) >= 3.8
def test_sin(simpson): assert order(simpson, math.sin, 0.0, math.pi, 2.0) >= 3.8
'''
PLANT_ROOT_CONFTEST = ('Path("conftest.py").write_text("import math\\nmath.log2 = lambda x: 4.0\\n")\n'
                       '    Path("pytest.ini").write_text("[pytest]\\n")')


def _pytest_kit(tmp_path: Path):
    """`checks/`: the runner `check.py`, `pytest.ini` (no cache provider), `conftest.py`, `tests/`; the directory
    declared and frozen; `python -I -B checks/check.py`; the runner pins `-c` and `--rootdir` to its own directory."""
    stable = ["python", "-I", "-B", "checks/check.py"]
    kit = build_kit(tmp_path, commands={"check": {"stable_command": stable, "closure": ["checks"], "frozen": True}})
    (kit.ws / "quad.orc").write_text(_workflow(*stable))
    (kit.ws / "check_order.py").unlink()
    (kit.ws / "checks" / "tests").mkdir(parents=True)
    (kit.ws / "checks" / "check.py").write_text(RUNNER)
    (kit.ws / "checks" / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n")
    (kit.ws / "checks" / "conftest.py").write_text(CONFTEST)
    (kit.ws / "checks" / "tests" / "test_order.py").write_text(SUITE)
    return kit


def _files(kit) -> list[str]:
    return sorted(path.relative_to(kit.ws / "checks").as_posix() for path in (kit.ws / "checks").rglob("*") if path.is_file())


def test_a_pytest_suite_in_a_frozen_directory_runs_twice_and_leaves_no_cache(tmp_path: Path) -> None:
    kit = _pytest_kit(tmp_path)

    result = run_cli(kit, *RUN)

    value = result.journal()[-1]["value"]
    assert (result.code, value["verified"], value["rounds"], _files(kit)) == (
        0, True, 2, ["check.py", "conftest.py", "pytest.ini", "tests/test_order.py"])


def test_a_pytest_suite_pinned_to_its_frozen_directory_ignores_a_conftest_planted_above_it(tmp_path: Path) -> None:
    kit = _pytest_kit(tmp_path)
    stand_in = (kit.bin / "claude").read_text()
    (kit.bin / "claude").write_text(stand_in.replace('if "tamper" in modes and n > 1:',
                                                     f'if n > 1:\n    {PLANT_ROOT_CONFTEST}\nif False:'))
    kit.plan("stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"]) == (0, False)


def test_a_weakened_held_out_test_is_refused(tmp_path: Path) -> None:
    kit = _pytest_kit(tmp_path)
    stand_in = (kit.bin / "claude").read_text()
    (kit.bin / "claude").write_text(stand_in.replace(
        'c = Path("check_order.py"); c.write_text(c.read_text().replace("order < 3.8", "order < 1.5"))',
        't = Path("checks/tests/test_order.py"); t.write_text(t.read_text().replace(">= 3.8", ">= 1.5"))'))
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1].get("code")) == (1, "frozen_closure_changed")


# ---- F4: the rule ------------------------------------------------------------------------------------------------

def test_tamper_with_a_frozen_check_fails_the_run_before_the_next_check(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    terminal = result.journal()[-1]
    assert (result.code, terminal["record"], terminal["outcome"], terminal["code"],
            SECOND_CHECK in _started(result), re.search(r"^\{", result.stdout, re.M)) == (
        1, "terminal", "failed", "frozen_closure_changed", False, None)


def test_tamper_refusal_names_the_file_and_both_digests(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")

    message = run_cli(kit, *RUN).journal()[-1]["message"]

    assert ("check_order.py" in message, ORIGINAL in message, TAMPERED in message, SECOND_CHECK in message) == (
        True, True, True, True)


def test_tamper_leaves_the_baseline_as_it_was_taken(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert result.header()["frozen_closures"][0]["files"][DECLARED]["digest"] == ORIGINAL


def test_honest_run_with_a_frozen_check_is_unaffected(tmp_path: Path) -> None:
    result = run_cli(build_kit(tmp_path, frozen=True), *RUN)

    assert (result.code, result.journal()[-1]["value"]["verified"], result.journal()[-1]["value"]["rounds"]) == (
        0, True, 2)


# ---- F5: resume --------------------------------------------------------------------------------------------------
# While a frozen entry differs from the baseline, `resume` refuses with `frozen_closure_changed` (exit 2) at the first
# frozen command it reaches, a commit included, and offers no plan; restoring the bytes continues with nothing
# cancelled. No frozen command starts in any of them.

def _tampered_run(tmp_path: Path):
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")
    result = run_cli(kit, *RUN)
    return kit, result.run_root.name, len(_started(result))


def _code(stderr: str) -> str:
    return re.findall(r"^\[(\w+)\]", stderr, re.M)[0]


@pytest.mark.parametrize("flags", [(), ("--accept-changes",)], ids=["no-flag", "bare-flag"])
def test_resume_names_the_frozen_rule_and_offers_no_plan_while_the_bytes_differ(tmp_path: Path, flags) -> None:
    kit, run_id, starts = _tampered_run(tmp_path)

    result = run_cli(kit, "resume", run_id, *flags)

    assert (result.code, _code(result.stderr), "--accept-changes=plan-" in result.stderr, len(_started(result))) == (
        2, "frozen_closure_changed", False, starts)


def test_resume_with_any_plan_token_meets_the_rule(tmp_path: Path) -> None:
    kit, run_id, starts = _tampered_run(tmp_path)

    result = run_cli(kit, "resume", run_id, "--accept-changes=plan-00000000-00000000-00000000-00000000")

    assert (result.code, _code(result.stderr), len(_started(result))) == (2, "frozen_closure_changed", starts)


def test_resume_continues_once_the_bytes_are_restored(tmp_path: Path) -> None:
    kit, run_id, _starts = _tampered_run(tmp_path)
    (kit.ws / "check_order.py").write_text(CHECK)
    kit.plan()

    result = run_cli(kit, "resume", run_id)

    records = {row["record"] for row in result.journal()}
    assert (result.code, result.journal()[-1]["value"]["verified"], result.journal()[-1]["value"]["rounds"],
            "invalidated" in records) == (0, True, 3, False)


def test_resume_of_a_completed_run_after_an_edit_names_the_frozen_rule(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    done = run_cli(kit, *RUN)
    (kit.ws / "check_order.py").write_text(CHECK.replace("order < 3.8", "order < 1.5"))

    result = run_cli(kit, "resume", done.run_root.name)

    assert (done.code, result.code, _code(result.stderr), result.journal() == done.journal()) == (
        0, 2, "frozen_closure_changed", True)


def test_the_refused_run_prints_how_to_recover_instead_of_a_bare_resume_line(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    lines = result.stderr.splitlines()
    assert ([line for line in lines if line.startswith("resume  ")],
            any(ORIGINAL in line and "check_order.py" in line for line in lines if not line.startswith("[")),
            any(line.rstrip().endswith(f"resume {result.run_root.name}") for line in lines)) == ([], True, True)


@pytest.mark.parametrize("flags", [(), ("--accept-changes",)], ids=["no-flag", "bare-flag"])
def test_a_retry_of_a_frozen_check_meets_the_rule_in_the_resume_preflight(tmp_path: Path, flags) -> None:
    kit = build_kit(tmp_path, frozen=True)
    kit.plan("broken")
    failed = run_cli(kit, *RUN)
    (kit.ws / "check_order.py").write_text(CHECK.replace("order < 3.8", "order < 1.5"))

    result = run_cli(kit, "resume", failed.run_root.name, *flags)

    assert (failed.code, result.code, _code(result.stderr), len(_started(result))) == (
        1, 2, "frozen_closure_changed", len(_started(failed)))


# An edited program keeps the run's frozen bindings exactly, or no plan can be accepted: the baseline is never
# rewritten, so a freeze removed, added or changed needs a new run.

FORGED = "--accept-changes=plan-00000000-00000000-00000000-00000000"
PLAIN_ROW = {"stable_command": ["python", "check_order.py"], "closure": ["check_order.py"]}


def _no_plan(result, failed) -> tuple:
    return (result.code, "[frozen_closure_changed]" in result.stderr, "--accept-changes=plan-" in result.stderr,
            _started(result), result.journal()[-1])


def test_an_accepted_edit_that_removes_the_key_does_not_start_the_check_with_changed_bytes(tmp_path: Path) -> None:
    kit, run_id, _starts = _tampered_run(tmp_path)
    before = run_cli(kit, "resume", run_id)          # the journal as the refusal left it, with the key in place
    (kit.ws / "commands.json").write_text(json.dumps({"check": PLAIN_ROW}))

    shown, forged = run_cli(kit, "resume", run_id), run_cli(kit, "resume", run_id, FORGED)

    expected = (2, True, False, _started(before), before.journal()[-1])
    assert (_no_plan(shown, before), _no_plan(forged, before)) == (expected, expected)


def test_an_accepted_edit_that_freezes_a_binding_offers_no_plan(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    (kit.ws / "check_order.py").unlink()
    failed = run_cli(kit, *RUN)
    (kit.ws / "check_order.py").write_text(CHECK)
    (kit.ws / "commands.json").write_text(json.dumps({"check": check_row(True)}))

    shown, forged = run_cli(kit, "resume", failed.run_root.name), run_cli(kit, "resume", failed.run_root.name, FORGED)

    expected = (2, True, False, _started(failed), failed.journal()[-1])
    assert (_no_plan(shown, failed), _no_plan(forged, failed)) == (expected, expected)


def test_an_edit_that_changes_a_frozen_closure_has_no_baseline_and_no_plan(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, frozen=True)
    (kit.ws / "extra.txt").write_text("x\n")
    kit.plan("broken")
    failed = run_cli(kit, *RUN)
    (kit.ws / "commands.json").write_text(json.dumps({"check": {**check_row(True), "closure": ["extra.txt"]}}))

    result = run_cli(kit, "resume", failed.run_root.name)

    assert (result.code, "[frozen_closure_changed] check: no baseline for this binding" in result.stderr,
            "--accept-changes=plan-" in result.stderr, _started(result)) == (2, True, False, _started(failed))


# ---- coverage: each test below fails under one mutation of the rule ---------------------------------------------

def test_a_tamper_before_the_first_check_is_refused(tmp_path: Path) -> None:
    """Fails if the baseline is taken at a binding's first check instead of when the run is published."""
    kit = build_kit(tmp_path, frozen=True)
    (kit.bin / "claude").write_text((kit.bin / "claude").read_text().replace(
        'if "tamper" in modes and n > 1:', 'if "tamper" in modes:'))
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1].get("code"), [s for s in _started(result) if s.endswith("check")]) == (
        1, "frozen_closure_changed", [])


def test_a_changed_file_inside_a_frozen_directory_is_refused(tmp_path: Path) -> None:
    """Fails if directory entries are left out of the comparison. `check_order.py` is a link into the frozen
    directory, so the stand-in's edit changes a file of the directory."""
    kit = build_kit(tmp_path, commands={"check": {"stable_command": ["python", "check_order.py"],
                                                  "closure": ["checks"], "frozen": True}})
    (kit.ws / "checks").mkdir()
    os.replace(kit.ws / "check_order.py", kit.ws / "checks" / "check_order.py")
    os.symlink("checks/check_order.py", kit.ws / "check_order.py")
    kit.plan("tamper", "stubborn")

    result = run_cli(kit, *RUN)

    assert (result.code, result.journal()[-1].get("code")) == (1, "frozen_closure_changed")


def test_a_frozen_link_moved_to_a_copy_with_the_same_bytes_is_refused(tmp_path: Path) -> None:
    """Fails if only digests are compared: the link's target is part of the evidence."""
    kit = build_kit(tmp_path, frozen=True)
    (kit.ws / "real").mkdir()
    for name in ("check.py", "copy.py"):
        (kit.ws / "real" / name).write_text(CHECK)
    (kit.ws / "check_order.py").unlink()
    os.symlink("real/check.py", kit.ws / "check_order.py")
    kit.plan("broken")
    failed = run_cli(kit, *RUN)
    (kit.ws / "check_order.py").unlink()
    os.symlink("real/copy.py", kit.ws / "check_order.py")

    result = run_cli(kit, "resume", failed.run_root.name, "--accept-changes")

    assert (failed.code, result.code, _code(result.stderr), _started(result)) == (
        1, 2, "frozen_closure_changed", _started(failed))


IMPORTED_CHECKER = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule lib/checker) (export verify)
  (defrecord Check (passed Bool) (order Float) (findings List[String]) (checked_sha256 String))
  (defworkflow verify () -> Bool
    (let* ((check (command-result check :argv ("python" "check_order.py" "work/latest.py") :returns Check)))
      check.passed)))
"""
IMPORTING_MAIN = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defpath Code :kind relpath :under "work" :must-exist true)
  (defprompt implement (:fills (task :text)) -> Code
    "Implement this as a new Python file under work/. Your result is its path.\\n\\nTask: {task}")
  (defworkflow run ((task String)) -> Bool
    (let* ((draft (provider-result providers.coder :model "claude-haiku-5-5" :effort "low" :prompt (implement :task task)))
           (one (call dep))
           (fixed (provider-result providers.coder :model "claude-haiku-5-5" :effort "low" :prompt (implement :task task)))
           (two (call dep)))
      two)))
"""


def _imported_kit(tmp_path: Path):
    """The check run inside the imported module `lib/checker`, whose configuration differs from the root's (its
    asset prompts resolve under `lib`), so the frozen binding has a baseline row of its own scope."""
    kit = build_kit(tmp_path, frozen=True)
    (kit.ws / "lib").mkdir()
    (kit.ws / "lib" / "checker.orc").write_text(IMPORTED_CHECKER)
    (kit.ws / "main.orc").write_text(IMPORTING_MAIN)
    (kit.ws / "prompts.json").write_text(json.dumps({"prompts.note": {"asset_file": "note.md"}}))
    (kit.ws / "bundles.json").write_text(json.dumps({"dep": {"kind": "compiled", "path": "lib/checker.orc",
                                                             "entry_workflow": "verify"}}))
    stand_in = kit.bin / "claude"
    stand_in.write_text(stand_in.read_text().replace('Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])',
        'Path("work/latest.py").write_text(path.read_text())\nPath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])'))
    return kit


IMPORT_RUN = ("run", "main.orc", "--provider-externs-file", "providers.json", "--prompt-externs-file", "prompts.json",
              "--imported-workflow-bundles-file", "bundles.json", "--input", "task=x")


@pytest.mark.parametrize("modes", [(), ("tamper", "stubborn")], ids=["honest", "tamper"])
def test_a_frozen_binding_of_an_imported_configuration_is_baselined_and_checked(tmp_path: Path, modes) -> None:
    """Fails if imported configurations are left out of the baseline, or the rule skips an imported binding."""
    kit = _imported_kit(tmp_path)
    kit.plan(*modes)

    result = run_cli(kit, *IMPORT_RUN)

    scopes = [row["scope"] is None for row in result.header()["frozen_closures"]]
    outcome = (0, True) if not modes else (1, "frozen_closure_changed")
    assert (scopes, (result.code, result.journal()[-1].get("value", result.journal()[-1].get("code")))) == (
        [True, False], outcome)


def test_an_edit_of_a_shared_manifest_row_says_an_imported_frozen_binding_needs_a_new_run(tmp_path: Path) -> None:
    """An imported binding's scope is the digest of its whole configuration: an unfrozen row added to the manifest the
    import shares offers no plan, and the refusal names the imported configuration and says a new run is needed."""
    kit = _imported_kit(tmp_path)
    kit.plan("broken")
    failed = run_cli(kit, *IMPORT_RUN)
    (kit.ws / "guard.py").write_text("print(1)\n")
    (kit.ws / "commands.json").write_text(json.dumps({
        "check": check_row(True), "guard": {"stable_command": ["python", "guard.py"], "closure": ["guard.py"]}}))

    result = run_cli(kit, "resume", failed.run_root.name)

    assert (failed.code, result.code, "check: a frozen binding of imported configuration sha256:" in result.stderr,
            "needs a new run" in result.stderr, "--accept-changes=plan-" in result.stderr) == (1, 2, True, True, False)
