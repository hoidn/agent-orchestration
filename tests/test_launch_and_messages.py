"""Failure messages and launching a run (design run_operator_visibility E1 to E4), through the public command line
with stand-in providers on a closed PATH."""
from __future__ import annotations

import json
import re
import signal
from pathlib import Path

import pytest

from orchestrator.contracts.output_contract import ContractViolation, OutputContractError
from tests.stand_in_kit import RUN, build_kit, start_cli


def _failed_missing_target_run(tmp_path: Path):
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "missing"})
    process = start_cli(kit, *RUN, "--no-chat")
    _, stderr = process.communicate(timeout=120)
    assert process.returncode == 1, stderr
    return kit, stderr


def test_a_missing_relpath_target_names_the_value_on_the_console(tmp_path: Path) -> None:
    _, stderr = _failed_missing_target_run(tmp_path)

    assert "reviews/item0-missing.md" in stderr, stderr


def test_report_names_the_value_of_a_missing_relpath_target(tmp_path: Path) -> None:
    kit, _ = _failed_missing_target_run(tmp_path)

    report = start_cli(kit, "report", "--format", "md")
    stdout, stderr = report.communicate(timeout=120)

    assert "reviews/item0-missing.md" in stdout, (stdout, stderr)


def test_a_long_offending_value_is_shortened_to_one_line() -> None:
    value = "line\n" * 200
    message = str(OutputContractError([ContractViolation("missing_target", "relpath target does not exist",
                                                         {"value": value})]))

    assert ("line" in message, "\n" not in message, len(message) < 200) == (True, True, True), message


@pytest.mark.parametrize("cap", [-1, float("nan"), float("inf")])
def test_the_sdk_refuses_a_spend_cap_the_flag_refuses(tmp_path: Path, cap: float) -> None:
    from orchestrator.py import run

    with pytest.raises(ValueError, match="max_cost_usd"):
        run(tmp_path / "absent.py", max_cost_usd=cap)


def test_a_run_without_input_flags_binds_inputs_json_beside_the_source(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    process = start_cli(kit, "run", "main.orc")
    stdout, stderr = process.communicate(timeout=120)

    assert (process.returncode, stdout.splitlines()[-1:]) == (0, ['"reviews/serial.md"']), stderr


def test_the_using_line_names_the_default_input_file(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    process = start_cli(kit, "run", "main.orc", "--dry-run")
    _, stderr = process.communicate(timeout=120)

    assert "using inputs.json beside main.orc" in stderr.splitlines(), stderr


def _kit_with_unreadable_default_inputs(tmp_path: Path):
    """The kit with its inputs moved to `other.json` and `inputs.json` beside the source made invalid JSON."""
    kit = build_kit(tmp_path, ("claude",))
    (kit.ws / "other.json").write_text((kit.ws / "inputs.json").read_text())
    (kit.ws / "inputs.json").write_text("not json")
    return kit


def test_an_input_file_flag_leaves_inputs_json_beside_the_source_unread(tmp_path: Path) -> None:
    kit = _kit_with_unreadable_default_inputs(tmp_path)
    process = start_cli(kit, "run", "main.orc", "--dry-run", "--input-file", "other.json")
    _, stderr = process.communicate(timeout=120)

    assert process.returncode == 0, stderr


def test_an_input_flag_leaves_inputs_json_beside_the_source_unread(tmp_path: Path) -> None:
    kit = _kit_with_unreadable_default_inputs(tmp_path)
    process = start_cli(kit, "run", "main.orc", "--dry-run", "--input", "task=only")
    _, stderr = process.communicate(timeout=120)

    # `items` is missing: a binding error naming it, not the JSON error that reading inputs.json would give
    assert (process.returncode, "items" in stderr) == (2, True), stderr


def _summary(stderr: str) -> tuple[str, str, bool]:
    """The first two columns of the last stderr line, and whether its last column is the run root of the `run`
    line."""
    (run_line,) = [line for line in stderr.splitlines() if line.startswith("run ")]
    columns = stderr.splitlines()[-1].split(None, 3)
    return columns[0], (columns + [""])[1], columns[-1] == run_line.split("  ")[-1]


def test_a_completed_run_ends_with_its_outcome_and_run_root(tmp_path: Path) -> None:
    _, stderr = start_cli(build_kit(tmp_path, ("claude",)), *RUN).communicate(timeout=120)

    assert _summary(stderr) == ("ended", "completed", True), stderr


def test_a_failed_run_ends_with_its_outcome_after_the_resume_line(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "fail"})
    _, stderr = start_cli(kit, *RUN, "--no-chat").communicate(timeout=120)

    assert _summary(stderr) == ("ended", "failed", True), stderr


def test_an_interrupted_run_ends_with_its_outcome(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "block"})
    process = start_cli(kit, *RUN, "--no-chat")
    kit.wait_started("item0", process=process)
    process.send_signal(signal.SIGINT)
    _, stderr = process.communicate(timeout=120)

    assert _summary(stderr) == ("ended", "interrupted", True), stderr


def test_the_summary_line_reads_its_elapsed_time_as_hours_minutes_seconds(tmp_path: Path) -> None:
    _, stderr = start_cli(build_kit(tmp_path, ("claude",)), *RUN).communicate(timeout=120)

    assert re.fullmatch(r"\d+:\d\d:\d\d", (stderr.splitlines()[-1].split(None, 3) + ["", "", ""])[2]), stderr


def test_quiet_drops_the_summary_line(tmp_path: Path) -> None:
    _, stderr = start_cli(build_kit(tmp_path, ("claude",)), *RUN, "--quiet").communicate(timeout=120)

    assert not any(line.startswith("ended") for line in stderr.splitlines()), stderr


def test_a_resume_refused_under_an_edited_script_prints_no_summary_line(tmp_path: Path) -> None:
    from tests.test_workflow_evaluated_script_fix_retry import refuses_without_writes, run_four, write_four_steps
    write_four_steps(tmp_path)
    assert run_four(tmp_path).returncode == 0
    (tmp_path / "s2.py").write_text((tmp_path / "s2.py").read_text() + "# edited\n")

    refused = refuses_without_writes(tmp_path, "effect_input_diverged")  # the run stays completed, byte for byte

    assert not any(line.startswith("ended") for line in refused.stderr.splitlines()), refused.stderr


def test_a_resume_refused_after_it_continued_the_run_ends_failed(tmp_path: Path, monkeypatch, capfd) -> None:
    import sys
    from orchestrator.cli.main import main
    from orchestrator.workflow.evaluated import run_ref
    from tests.agent_session_shims import closed_path
    from tests.test_workflow_evaluated_script_fix_retry import BAD, fix, run_four, run_id, write_four_steps
    write_four_steps(tmp_path, {"s3": BAD})
    assert run_four(tmp_path).returncode == 1
    fix(tmp_path, "s3")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", closed_path(Path(sys.executable).parent))

    def cleanup_fails(*_args, **_kwargs):
        raise ValueError("cleanup failed after the terminal")

    monkeypatch.setattr(run_ref, "retry_evaluated_cleanup", cleanup_fails)

    exit_code = main(["resume", run_id(tmp_path)])
    stderr = capfd.readouterr().err

    assert (exit_code, stderr.splitlines()[-1].split()[:2]) == (2, ["ended", "failed"]), stderr


def test_an_offending_value_with_unicode_line_separators_stays_one_line_and_readable() -> None:
    message = str(OutputContractError([ContractViolation("missing_target", "relpath target does not exist",
                                                         {"value": "café\u2028a\u0085b\u2029c"})]))

    assert (len(message.splitlines()), "café" in message) == (1, True), message


def _broken_kit(tmp_path: Path, broken: str):
    """The kit with `prompts.item`'s asset file removed (`prompt`) or made a directory (`prompt-directory`), or
    `providers.codex` bound to no template (`template`)."""
    kit = build_kit(tmp_path, ("claude",))
    if broken.startswith("prompt"):
        (kit.ws / "item.md").unlink()
        if broken == "prompt-directory":
            (kit.ws / "item.md").mkdir()
    else:
        providers = json.loads((kit.ws / "providers.json").read_text())
        (kit.ws / "providers.json").write_text(json.dumps({**providers, "providers.codex": "no_such_template"}))
    return kit


EARLY_CHECKS = {"run": RUN, "dry-run": (*RUN, "--dry-run")}


@pytest.mark.parametrize("broken", ["prompt", "prompt-directory"])
@pytest.mark.parametrize("command", EARLY_CHECKS)
def test_a_missing_prompt_asset_fails_before_any_call_naming_the_extern_and_path(tmp_path: Path, command,
                                                                                 broken) -> None:
    kit = _broken_kit(tmp_path, broken)
    process = start_cli(kit, *EARLY_CHECKS[command])
    _, stderr = process.communicate(timeout=120)

    assert (process.returncode, "prompts.item" in stderr, "item.md" in stderr) == (2, True, True), stderr


@pytest.mark.parametrize("command", EARLY_CHECKS)
def test_an_unknown_provider_template_fails_before_any_call_naming_the_extern_and_name(tmp_path: Path,
                                                                                       command) -> None:
    kit = _broken_kit(tmp_path, "template")
    process = start_cli(kit, *EARLY_CHECKS[command])
    _, stderr = process.communicate(timeout=120)

    assert (process.returncode, "providers.codex" in stderr, "no_such_template" in stderr) == (2, True, True), stderr


@pytest.mark.parametrize("broken", ["prompt", "prompt-directory", "template"])
def test_a_run_refused_for_an_extern_launches_nothing_and_leaves_no_run_root(tmp_path: Path, broken) -> None:
    kit = _broken_kit(tmp_path, broken)
    start_cli(kit, *RUN).communicate(timeout=120)

    assert ((kit.ws / ".orchestrate" / "runs").exists(), sorted(kit.control.glob("started-*"))) == (False, [])


@pytest.mark.parametrize("broken", ["prompt", "template"])
def test_compile_accepts_a_program_whose_externs_do_not_resolve(tmp_path: Path, broken) -> None:
    process = start_cli(_broken_kit(tmp_path, broken), "compile", "main.orc")
    _, stderr = process.communicate(timeout=120)

    assert process.returncode == 0, stderr


BUNDLE_ENTRY = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defrecord Task (text String))
  (defworkflow run ((task String)) -> Report
    (call sel-run :task (record Task :text task))))
'''

BUNDLE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule sel) (export sel-run)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defrecord Task (text String))
  (defworkflow sel-run ((task Task)) -> Report
    (provider-result providers.claude :prompt prompts.serial :inputs (task)
      :model "stand-in" :effort "low" :returns Report)))
'''


def _bundle_kit(tmp_path: Path):
    """The kit whose entry calls the compiled bundle `lib/sel.orc`, whose provider site's prompt (`prompts.serial`,
    `serial.md`) sits beside the bundle's source, where a run reads it, and not beside the entry."""
    kit = build_kit(tmp_path, ("claude",))
    (kit.ws / "lib").mkdir()
    (kit.ws / "lib" / "sel.orc").write_text(BUNDLE, encoding="utf-8")
    (kit.ws / "main.orc").write_text(BUNDLE_ENTRY, encoding="utf-8")
    (kit.ws / "serial.md").rename(kit.ws / "lib" / "serial.md")
    (kit.ws / "bundles.json").write_text(json.dumps({"sel-run": {"kind": "compiled", "path": "lib/sel.orc"}}))
    (kit.ws / "inputs.json").write_text(json.dumps({"task": "stand-in"}), encoding="utf-8")
    return kit


BUNDLE_RUN = ("run", "main.orc", "--imported-workflow-bundles-file", "bundles.json")


def test_a_bundle_whose_prompt_sits_beside_its_own_source_runs(tmp_path: Path) -> None:
    process = start_cli(_bundle_kit(tmp_path), *BUNDLE_RUN)
    stdout, stderr = process.communicate(timeout=120)

    assert (process.returncode, stdout.splitlines()[-1:]) == (0, ['"reviews/serial.md"']), stderr


def test_a_bundle_whose_prompt_is_missing_is_refused_at_launch_naming_the_extern_and_its_directory(
        tmp_path: Path) -> None:
    kit = _bundle_kit(tmp_path)
    (kit.ws / "lib" / "serial.md").unlink()
    process = start_cli(kit, *BUNDLE_RUN)
    _, stderr = process.communicate(timeout=120)

    # the bundle's directory is among the directories searched
    assert (process.returncode, "[prompt_asset_missing]" in stderr, "prompts.serial" in stderr,
            str(kit.ws / "lib") in stderr) == (2, True, True, True), stderr


def test_an_invalid_default_input_file_is_named_under_quiet(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    (kit.ws / "inputs.json").write_text("not json")
    _, stderr = start_cli(kit, "run", "main.orc", "--dry-run", "--quiet").communicate(timeout=120)

    assert "inputs.json" in stderr, stderr


def test_an_input_name_the_workflow_does_not_declare_names_the_input_file_it_came_from(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    inputs = json.loads((kit.ws / "inputs.json").read_text())
    (kit.ws / "inputs.json").write_text(json.dumps({**inputs, "bogus": 1}))
    _, stderr = start_cli(kit, "run", "main.orc", "--dry-run", "--quiet").communicate(timeout=120)

    assert ("bogus" in stderr, "inputs.json" in stderr) == (True, True), stderr


def test_an_input_flag_error_does_not_name_an_input_file(tmp_path: Path) -> None:
    kit = build_kit(tmp_path, ("claude",))
    _, stderr = start_cli(kit, *RUN, "--dry-run", "--quiet", "--input", "bogus=1").communicate(timeout=120)

    assert ("bogus" in stderr, "inputs.json" in stderr) == (True, False), stderr


PROCEDURE_ENTRY = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (import lib/util :only (Report ask)) (export run)
  (defworkflow run ((task String)) -> Report
    (ask task)))
'''

PROCEDURE_LIBRARY = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule lib/util) (export Report ask)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defproc ask ((task String)) -> Report
    (provider-result providers.claude :prompt prompts.serial :inputs (task)
      :model "stand-in" :effort "low" :returns Report)))
'''


def _procedure_kit(tmp_path: Path):
    """The kit whose entry calls the procedure `ask` of the source module `lib/util`; the procedure's prompt
    (`prompts.serial`, `serial.md`) sits beside the calling `main.orc`, where a run reads it."""
    kit = build_kit(tmp_path, ("claude",))
    (kit.ws / "lib").mkdir()
    (kit.ws / "lib" / "util.orc").write_text(PROCEDURE_LIBRARY, encoding="utf-8")
    (kit.ws / "main.orc").write_text(PROCEDURE_ENTRY, encoding="utf-8")
    (kit.ws / "inputs.json").write_text(json.dumps({"task": "stand-in"}), encoding="utf-8")
    return kit


@pytest.mark.parametrize("flags", [(), ("--dry-run",)])
def test_a_procedure_whose_prompt_sits_beside_the_calling_workflow_runs(tmp_path: Path, flags) -> None:
    process = start_cli(_procedure_kit(tmp_path), "run", "main.orc", "--source-root", ".", *flags)
    _, stderr = process.communicate(timeout=120)

    assert process.returncode == 0, stderr


def test_a_prompt_beside_no_source_is_refused_naming_the_extern_and_the_searched_directories(tmp_path: Path) -> None:
    kit = _procedure_kit(tmp_path)
    (kit.ws / "serial.md").unlink()
    process = start_cli(kit, "run", "main.orc", "--source-root", ".")
    _, stderr = process.communicate(timeout=120)

    assert (process.returncode, "prompts.serial" in stderr, str(kit.ws / "lib") in stderr) == (2, True, True), stderr


LINKED_ENTRY = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (import lib/util :as util :only (Report ask)) (export run)
  (defworkflow run ((task String)) -> Report
    (call util.ask :task task)))
'''


@pytest.mark.parametrize("flags", [(), ("--dry-run",)])
def test_a_module_whose_file_is_a_symbolic_link_finds_its_prompt_beside_the_target(tmp_path: Path, flags) -> None:
    kit = _procedure_kit(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    # `lib/util` holds a workflow, whose site reads its prompt beside its own (link-resolved) source
    (elsewhere / "util.orc").write_text(PROCEDURE_LIBRARY.replace("(defproc ask", "(defworkflow ask"), encoding="utf-8")
    (kit.ws / "lib" / "util.orc").unlink()
    (kit.ws / "lib" / "util.orc").symlink_to(elsewhere / "util.orc")
    (kit.ws / "main.orc").write_text(LINKED_ENTRY, encoding="utf-8")
    (kit.ws / "serial.md").rename(elsewhere / "serial.md")      # only beside the link's target
    process = start_cli(kit, "run", "main.orc", "--source-root", ".", *flags)
    _, stderr = process.communicate(timeout=120)

    assert process.returncode == 0, stderr
