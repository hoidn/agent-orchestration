"""A provider call's timeout from a name: it reaches the launch and the `policy` part, and a value below 1 refuses
the step before its `started` record.

Through the public CLI with a stand-in `codex` on a closed PATH. Assertions are on exit codes, diagnostic codes,
memo records, attempt directories and the stand-in's launch log, never on prompt or message text.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from tests.agent_session_shims import closed_path

SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt ask (:fills (q :text)) -> Result "Answer {q}.")
  (defworkflow run ((message String) (limit Int)) -> Result
    (provider-result providers.review :model "m" :effort "low" :timeout-sec TIMEOUT :prompt (ask :q message))))'''

# Stand-in provider: logs each launch in calls.log; hangs when SHIM_HANG is set, else returns {"ok": true}.
SHIM = r"""import os, sys, time
from pathlib import Path
sys.stdin.buffer.read()
with Path("calls.log").open("a") as stream:
    stream.write("launched\n")
if os.environ.get("SHIM_HANG"):
    time.sleep(30)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}')
"""
PRE_CHANGE = Path(__file__).parent / "fixtures" / "provider_timeout_literal_pre_change"


def _install_shim(root: Path, shim: str) -> None:
    binary = root / "bin" / "codex"
    binary.parent.mkdir(parents=True)
    binary.write_text(f"#!{sys.executable}\n" + shim, encoding="utf-8")
    binary.chmod(0o700)


def _workspace(root: Path, timeout: str) -> Path:
    _install_shim(root, SHIM)
    (root / "main.orc").write_text(SOURCE.replace("TIMEOUT", timeout), encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.review": "codex"}), encoding="utf-8")
    return root


def _env(root: Path) -> dict[str, str]:
    return {**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(Path(__file__).parents[1]),
           "PYTHONDONTWRITEBYTECODE": "1"}


def _orchestrator(root: Path, *argv: str, hang: bool = False) -> subprocess.CompletedProcess[str]:
    env = _env(root)
    env.pop("SHIM_HANG", None)
    if hang:
        env["SHIM_HANG"] = "1"
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=root, env=env,
                          capture_output=True, text=True, check=False, timeout=120)


def _run(root: Path, limit: int, *, hang: bool = False) -> subprocess.CompletedProcess[str]:
    return _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                         "--input", "message=hi", "--input", f"limit={limit}", hang=hang)


def _records(root: Path, record: str) -> list[dict]:
    rows = [json.loads(line) for memo in (root / ".orchestrate" / "runs").glob("*/memo.jsonl")
            for line in memo.read_text(encoding="utf-8").splitlines()]
    return [row for row in rows if row["record"] == record]


def _launches(root: Path) -> int:
    log = root / "calls.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_timeout_from_an_input_reaches_the_launch_and_the_policy_part(tmp_path):
    hung = _workspace(tmp_path / "hung", "limit")
    timed_out = _run(hung, 1, hang=True)
    (step,) = json.loads(_orchestrator(hung, "report", "--format", "json").stdout)["steps"]
    assert (timed_out.returncode, step["error"]["code"], step["error"]["exit_info"]["error"]["context"]["timeout_sec"]) \
        == (1, "provider_timeout", 1), timed_out.stderr

    roots = [_workspace(tmp_path / name, timeout) for name, timeout in (("named", "limit"), ("literal", "60"),
                                                                       ("other", "limit"))]
    assert [_run(root, limit).returncode for root, limit in zip(roots, (60, 60, 61))] == [0, 0, 0]
    named, literal, other = (_records(root, "committed")[0]["input_parts"]["policy"] for root in roots)
    assert (named == literal, named == other) == (True, False)


def test_nonpositive_timeout_refuses_before_started(tmp_path):
    root = _workspace(tmp_path, "limit")

    refused = _run(root, 0)

    attempts = list((root / ".orchestrate" / "runs").glob("*/effects/*/attempt-*"))
    assert (refused.returncode, "[provider_timeout_nonpositive]" in refused.stderr, _records(root, "started"),
            attempts, _launches(root)) == (1, True, [], [], 0), refused.stderr


def test_nonpositive_timeout_recovery_offers_a_new_run_or_an_edit_not_resume(tmp_path):
    root = _workspace(tmp_path, "limit")

    lines = _run(root, 0).stderr.splitlines()

    fresh = [line for line in lines if line.startswith("    ") and " run main.orc " in line]
    assert (len(fresh), "--input limit=0" in fresh[0], any("--accept-changes" in line for line in lines),
            [line for line in lines if line.startswith("resume ") or "about [" in line]) == (1, True, True, []), lines


def _printed(lines: list[str], word: str) -> list[str]:
    """The indented commands of a refusal's recovery lines whose subcommand is `word`."""
    return [line for line in lines if line.startswith("    ") and f" -m orchestrator {word} " in line]


def _shell(root: Path, line: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(line.strip(), shell=True, cwd=root, env=_env(root), capture_output=True, text=True,
                          check=False, timeout=120)


def test_nonpositive_default_continues_by_the_printed_run_after_the_edit(tmp_path):
    root = _workspace(tmp_path, "limit")
    source = root / "main.orc"
    source.write_text(source.read_text().replace("(limit Int)", "(limit Int :default 0)"), encoding="utf-8")

    lines = _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                          "--input", "message=hi").stderr.splitlines()
    source.write_text(source.read_text().replace(":default 0", ":default 5"), encoding="utf-8")
    (fresh,) = _printed(lines, "run")

    assert ([line for line in lines if "--accept-changes" in line and ":default" not in line],
            _shell(root, fresh).returncode, _launches(root)) == ([], 0, 1), lines


LIMIT_FROM_A_STEP = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defrecord Limits (sec Int))
  (defprompt ask (:fills (q :text)) -> Result "Answer {q}.")
  (defworkflow run ((message String)) -> List[Result]
    (let* ((limits (command-result read-limits :argv ("python" "limits.py") :returns Limits)))
      (list/map-effect ((x (list 5 limits.sec))) :max 2
        (provider-result providers.review :model "m" :timeout-sec x :prompt (ask :q message))))))'''
READ_LIMITS = '''import json, os
from pathlib import Path
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"sec": int(Path("sec.txt").read_text())}))
'''


def test_nonpositive_value_from_a_step_names_both_steps_and_continues_by_invalidate(tmp_path):
    root = _workspace(tmp_path, "x")
    (root / "main.orc").write_text(LIMIT_FROM_A_STEP, encoding="utf-8")
    (root / "limits.py").write_text(READ_LIMITS, encoding="utf-8")
    (root / "sec.txt").write_text("0", encoding="utf-8")
    (root / "commands.json").write_text(json.dumps(
        {"read-limits": {"stable_command": ["python", "limits.py"], "closure": ["limits.py"]}}), encoding="utf-8")

    lines = _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                          "--command-boundaries-file", "commands.json", "--input", "message=hi").stderr.splitlines()
    (invalidate,) = [line for line in _printed(lines, "invalidate") if line.endswith("'workflow:main::run / limits'")]
    (resume,) = _printed(lines, "resume")
    (root / "sec.txt").write_text("5", encoding="utf-8")
    continued = [_shell(root, line).returncode for line in (invalidate, resume)]

    # The first item launched before the refusal and runs again after `invalidate`, with the second.
    refused_step = [line for line in lines if line.startswith("workflow:main::run / ") and "launched nothing" in line]
    assert (len(refused_step), continued, _launches(root)) == (1, [0, 0], 3), lines


def test_editable_timeout_from_own_never_repeat_commit_keeps_c8_invalidation(tmp_path):
    root = _workspace(tmp_path, "x")
    (root / "main.orc").write_text(LIMIT_FROM_A_STEP, encoding="utf-8")
    (root / "limits.py").write_text(READ_LIMITS, encoding="utf-8")
    (root / "sec.txt").write_text("0", encoding="utf-8")
    (root / "commands.json").write_text(json.dumps({"read-limits": {
        "stable_command": ["python", "limits.py"], "closure": ["limits.py"], "must_not_repeat": True}}))

    refused = _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                            "--command-boundaries-file", "commands.json", "--input", "message=hi", "--editable")

    assert refused.returncode == 1 and _launches(root) == 1, refused.stderr
    invalidate = next(line for line in _printed(refused.stderr.splitlines(), "invalidate")
                      if line.endswith("'workflow:main::run / limits'"))
    resume = next(line for line in _printed(refused.stderr.splitlines(), "resume"))
    (root / "sec.txt").write_text("5", encoding="utf-8")
    assert _shell(root, invalidate).returncode == 0
    continued = _shell(root, resume)
    assert continued.returncode == 0 and _launches(root) == 3, continued.stderr


def test_editable_timeout_checks_each_candidate_around_later_never_repeat_commit(tmp_path):
    root = _workspace(tmp_path, "x")
    source = LIMIT_FROM_A_STEP.replace(
        ":returns Limits)))",
        ':returns Limits)) (barrier (command-result gate :argv ("python" "gate.py") :returns Limits)))',
    )
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "limits.py").write_text(READ_LIMITS, encoding="utf-8")
    (root / "gate.py").write_text(READ_LIMITS, encoding="utf-8")
    (root / "sec.txt").write_text("0", encoding="utf-8")
    (root / "commands.json").write_text(json.dumps({
        "read-limits": {"stable_command": ["python", "limits.py"], "closure": ["limits.py"]},
        "gate": {"stable_command": ["python", "gate.py"], "closure": ["gate.py"], "must_not_repeat": True},
    }))
    refused = _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                            "--command-boundaries-file", "commands.json", "--input", "message=hi", "--editable")

    assert refused.returncode == 1 and _launches(root) == 1, refused.stderr
    lines = refused.stderr.splitlines()
    invalidations = _printed(lines, "invalidate")
    assert len(invalidations) == 1 and "workflow:main::run / loop:#1[1] / else / #1'" in invalidations[0], lines
    resume = next(line for line in _printed(lines, "resume"))
    fresh = next(line for line in _printed(lines, "run"))
    (root / "sec.txt").write_text("5", encoding="utf-8")
    invalidated = _shell(root, invalidations[0])
    retried = _shell(root, resume)
    assert invalidated.returncode == 0, invalidated.stderr
    assert retried.returncode == 1 and "[provider_timeout_nonpositive]" in retried.stderr, retried.stderr
    rerun = _shell(root, fresh)
    assert rerun.returncode == 0 and _launches(root) == 4, rerun.stderr


def test_editable_timeout_from_a_coordinator_does_not_offer_c8_invalidation(tmp_path):
    from tests.test_workflow_evaluated_run_ref import _public_fixture

    root = tmp_path / "parent"
    root.mkdir()
    parent, _controller, refs = _public_fixture(
        root, child_body="0", returns="Int",
        definitions='(defrecord Answer (ok Bool)) (defprompt ask (:fills) -> Answer "Confirm.")',
        body=lambda call: f'(let* ((limit {call}) (result (provider-result providers.review :model "m" '
                      ':timeout-sec limit.value :prompt (ask)))) result.ok)')
    _workspace(parent, "x")
    refused = _orchestrator(parent, "run", "controller.orc", "--provider-externs-file", "providers.json",
                            "--run-ref-root", str(refs), "--editable")

    assert refused.returncode == 1 and _launches(parent) == 0, refused.stderr
    lines = refused.stderr.splitlines()
    assert not _printed(lines, "invalidate")
    assert not _printed(lines, "resume")
    fresh = next(line for line in _printed(lines, "run"))
    rerun = _shell(parent, fresh)
    assert rerun.returncode == 1 and _launches(parent) == 0, rerun.stderr


def test_editable_timeout_scans_past_blockers_before_candidate_display_cap(tmp_path):
    from tests.test_workflow_evaluated_run_ref import _public_fixture
    from tests.test_workflow_evaluated_script_fix_retry import tree_bytes

    root = tmp_path / "parent"
    root.mkdir()
    parent, _controller, refs = _public_fixture(
        root, child_body="0", returns="Int",
        definitions='(defrecord Answer (ok Bool)) (defprompt ask (:fills) -> Answer "Confirm.")',
        body=lambda call: f'(let* ((limit {call}) (a (command-result read-a :argv ("python" "a.py") :returns Int)) '
                      '(b (command-result read-b :argv ("python" "b.py") :returns Int)) '
                      '(seconds (command-result read-limits :argv ("python" "limits.py") :returns Int)) '
                      '(x (+ limit.value a b seconds)) (result (provider-result providers.review '
                      ':model "m" :timeout-sec x :prompt (ask)))) result.ok)')
    _workspace(parent, "x")
    (parent / "sec.txt").write_text("0", encoding="utf-8")
    read_int = (
        'import os\nfrom pathlib import Path\n'
        'Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(Path("sec.txt").read_text())\n'
    )
    for name in ("a", "b", "limits"):
        (parent / f"{name}.py").write_text(read_int, encoding="utf-8")
    (parent / "commands.json").write_text(json.dumps({
        "read-a": {"stable_command": ["python", "a.py"], "closure": ["a.py"]},
        "read-b": {"stable_command": ["python", "b.py"], "closure": ["b.py"]},
        "read-limits": {"stable_command": ["python", "limits.py"], "closure": ["limits.py"]},
    }), encoding="utf-8")

    refused = _orchestrator(parent, "run", "controller.orc", "--provider-externs-file", "providers.json",
                            "--run-ref-root", str(refs), "--editable", "--command-boundaries-file", "commands.json")

    assert refused.returncode == 1 and _launches(parent) == 0, refused.stderr
    state_before = tree_bytes(parent / ".orchestrate")
    refs_before = tree_bytes(refs)
    lines = refused.stderr.splitlines()
    actions = _printed(lines, "invalidate")
    assert len(actions) == 1 and actions[0].endswith("'workflow:controller::run / a'"), lines
    resume = next(line for line in _printed(lines, "resume"))
    (parent / "sec.txt").write_text("5", encoding="utf-8")

    invalidated = _shell(parent, actions[0])
    continued = _shell(parent, resume)

    assert invalidated.returncode == 0, invalidated.stderr
    assert continued.returncode == 0 and _launches(parent) == 1, continued.stderr
    assert state_before != tree_bytes(parent / ".orchestrate")
    assert refs_before == tree_bytes(refs)


MAP_OVER = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt ask (:fills (q :text)) -> Result "Answer {q}.")
  (defworkflow run ((message String) (limit Int)) -> List[Result]
    (list/map-effect ((x (list 5 ITEM))) :max 2
      (provider-result providers.review :model "m" :timeout-sec x :prompt (ask :q message)))))'''


def _asserted_sources(lines: list[str]) -> list[str]:
    """Lines that state, rather than suppose, where the timeout came from."""
    return [line for line in lines if "comes from the result" in line and not line.startswith("if ")]


def test_nonpositive_map_item_written_in_the_source_continues_by_the_edit(tmp_path):
    root = _workspace(tmp_path, "x")
    (root / "main.orc").write_text(MAP_OVER.replace("ITEM", "0"), encoding="utf-8")
    lines = _run(root, 5).stderr.splitlines()
    (root / "main.orc").write_text(MAP_OVER.replace("ITEM", "6"), encoding="utf-8")

    planned = _orchestrator(root, "resume", json.loads(_orchestrator(root, "report", "--format", "json").stdout)
                            ["run"]["run_id"]).stderr.splitlines()
    accepted = _shell(root, next(line for line in planned if "--accept-changes=" in line and line.startswith("    ")))

    assert (_asserted_sources(lines), any("edit it" in line for line in lines), accepted.returncode) \
        == ([], True, 0), lines


def test_editable_dynamic_source_timeout_requires_a_fresh_run(tmp_path):
    root = _workspace(tmp_path, "x")
    (root / "main.orc").write_text(MAP_OVER.replace("ITEM", "0"), encoding="utf-8")
    refused = _orchestrator(root, "run", "main.orc", "--provider-externs-file", "providers.json",
                            "--input", "message=hi", "--input", "limit=5", "--editable")
    assert refused.returncode == 1 and "[provider_timeout_nonpositive]" in refused.stderr, refused.stderr
    lines = refused.stderr.splitlines()
    assert not any("--accept-changes" in line for line in lines)
    fresh = next(line for line in _printed(lines, "run"))

    (root / "main.orc").write_text(MAP_OVER.replace("ITEM", "6"), encoding="utf-8")
    rerun = _shell(root, fresh)

    assert rerun.returncode == 0 and _launches(root) > 0, rerun.stderr


def test_nonpositive_map_item_from_an_input_continues_by_the_printed_run(tmp_path):
    root = _workspace(tmp_path, "x")
    (root / "main.orc").write_text(MAP_OVER.replace("ITEM", "limit"), encoding="utf-8")
    lines = _run(root, 0).stderr.splitlines()

    fresh = [line.replace("limit=0", "limit=5") for line in _printed(lines, "run")]

    assert (_asserted_sources(lines), len(fresh), [_shell(root, line).returncode for line in fresh]) \
        == ([], 1, [0]), lines


def test_run_recorded_with_a_literal_timeout_is_read_only(tmp_path):
    """A run the package recorded before the operand: step `one` committed, step `two` failed; never regenerated."""
    for name in ("main.orc", "providers.json"):
        shutil.copy2(PRE_CHANGE / name, tmp_path / name)
    _install_shim(tmp_path, (PRE_CHANGE / "codex_shim.py").read_text(encoding="utf-8"))
    shutil.copytree(PRE_CHANGE / "runs", tmp_path / ".orchestrate" / "runs")
    (run_id,) = [path.name for path in (tmp_path / ".orchestrate" / "runs").iterdir()]

    from tests.test_release_recovery import _snapshot

    before = _snapshot(tmp_path)
    refused = _orchestrator(tmp_path, "resume", run_id)
    assert refused.returncode == 2 and "[run_target_retired]" in refused.stderr, refused.stderr
    assert _snapshot(tmp_path) == before and _launches(tmp_path) == 0


def test_literal_timeout_resumes_after_the_second_call_fails(tmp_path, monkeypatch):
    _install_shim(tmp_path, (PRE_CHANGE / "codex_shim.py").read_text(encoding="utf-8"))
    shutil.copy2(PRE_CHANGE / "providers.json", tmp_path / "providers.json")
    source = (PRE_CHANGE / "main.orc").read_text().replace('(:target-dsl "2.40")', '(:target-dsl "2.41")', 1)
    (tmp_path / "main.orc").write_text(source)
    monkeypatch.setenv("SHIM_FAIL_CALL", "2")
    failed = _orchestrator(tmp_path, "run", "main.orc", "--provider-externs-file", "providers.json", "--input", "message=hi")
    assert failed.returncode == 1 and _launches(tmp_path) == 2, failed.stderr
    (tmp_path / "calls.log").unlink()
    (run_id,) = [path.name for path in (tmp_path / ".orchestrate" / "runs").iterdir()]
    monkeypatch.delenv("SHIM_FAIL_CALL")
    resumed = _orchestrator(tmp_path, "resume", run_id)

    assert (resumed.returncode, _launches(tmp_path), [row["attempt"] for row in _records(tmp_path, "committed")]) \
        == (0, 1, [1, 2]), resumed.stderr
