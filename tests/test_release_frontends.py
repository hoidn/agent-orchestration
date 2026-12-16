"""Exercise the public frontends together without network or vendor tools."""

import json
from pathlib import Path
import shutil

from tests.test_executor_retirement_cutoff import cli


EXAMPLES = Path("workflows/examples")
MANIFEST = ("--command-boundaries-file", str(EXAMPLES / "python_command_loop.commands.json"))

# Independent authoring catches changes to the Python generator that recompiling
# its own output would miss. Internal binding names and source spans may differ.
DIRECT = """(workflow-lisp
  (:language "0.1") (:target-dsl "2.40")
  (defmodule counter) (export run)
  (defworkflow run ((limit Int)) -> Int
    (loop/recur :max limit :state 0 :on-exhausted count
      (fn (count)
        (if (= count 2)
          (done count)
          (continue (command-result work
            :argv ("python" "workflows/examples/python_command_loop_tool.py" count)
            :returns Int)))))))
"""


def _success(root, *args):
    result = cli(root, *args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _contract(build):
    program = json.loads(Path(build["artifact_paths"]["closed_program"]).read_text())
    return {key: program[key] for key in ("target", "params", "result", "configuration")}


def test_command_loop_release_contract(tmp_path):
    source = Path(__file__).resolve().parents[1] / EXAMPLES
    dest = tmp_path / EXAMPLES
    dest.mkdir(parents=True)
    for name in ("python_command_loop.py", "python_command_loop.commands.json", "python_command_loop_tool.py"):
        shutil.copyfile(source / name, dest / name)
    (tmp_path / "counter.orc").write_text(DIRECT)
    python = (str(EXAMPLES / "python_command_loop.py"), "--entry-workflow", "run", *MANIFEST)
    direct = ("counter.orc", *MANIFEST)

    generated = _success(tmp_path, "py", "check", *python)
    compiled = _success(tmp_path, "compile", *direct)
    assert _contract(generated) == _contract(compiled)

    for limit, expected in ((0, 0), (3, 2)):
        value = ("--input", f"limit={limit}")
        assert _success(tmp_path, "py", "run", *python, *value) == expected
        assert _success(tmp_path, "run", *direct, *value) == expected


def test_release_refuses_a_retired_entry_before_publication(tmp_path):
    (tmp_path / "counter.orc").write_text(DIRECT.replace('"2.40"', '"2.39"'))
    result = cli(tmp_path, "compile", "counter.orc")
    assert result.returncode == 2
    assert "[workflow_execution_target_retired]" in result.stderr
    assert not (tmp_path / ".orchestrate").exists()
