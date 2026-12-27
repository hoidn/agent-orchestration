"""What `run` and `resume` print while a pipeline runs, when it fails and when it succeeds."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated.live_control import edit_client
from tests.test_live_cli import wait
from tests.test_live_edit_hold import _await_preview, _confirmation_result, _selection
from tests.workflow_evaluated_host_input_helpers import build as build_host_input
from tests.agent_session_shims import closed_path

REPO = Path(__file__).parents[1]

PIPELINE = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (total Int) (first Int))
  (defworkflow run ((n Int)) -> Result
    (let* ((a (command-result step :argv ("python" "step.py" "one" n) :returns Int))
           (b (command-result step :argv ("python" "step.py" "two" a) :returns Int))
           (c (command-result step :argv ("python" "step.py" "three" b) :returns Int)))
      (record Result :total c :first a))))
'''

STEP = '''\
import json, os, sys
from pathlib import Path
name, value = sys.argv[1], int(sys.argv[2])
if Path("fail-" + name).exists():
    print("step " + name + " is broken", file=sys.stderr)
    sys.exit(3)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(value + 1))
'''

RESULT_LINE = '{"first":2,"total":4}'
IDENTITIES = [f"workflow:main::run / {name}" for name in ("a", "b", "c")]


def env() -> dict[str, str]:
    return {
        **os.environ,
        "PATH": closed_path(Path(sys.executable).parent),
        "PYTHONPATH": str(REPO),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def cli(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=root, env=env(),
                          capture_output=True, text=True, check=False)


def shell(root: Path, command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, shell=True, cwd=root, env=env(), capture_output=True, text=True, check=False)


def write_pipeline(root: Path) -> None:
    (root / "main.orc").write_text(PIPELINE, encoding="utf-8")
    (root / "step.py").write_text(STEP, encoding="utf-8")
    (root / "commands.json").write_text(json.dumps(
        {"step": {"stable_command": ["python", "step.py"], "closure": ["step.py"]}}), encoding="utf-8")


def run_pipeline(root: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return cli(root, "run", "main.orc", "--command-boundaries-file", "commands.json", "--input", "n=1", *flags)


def printed(stderr: str, word: str) -> list[str]:
    """The lines whose first word is `word`, without that word."""
    return [line.split(None, 1)[1] for line in stderr.splitlines() if line.split(None, 1)[:1] == [word]]


def resume_command(stderr: str) -> str:
    (command,) = printed(stderr, "resume")
    return command


def effect_rows(stderr: str) -> list[tuple[str, str]]:
    rows = []
    for line in stderr.splitlines():
        word, _, rest = line.partition(" ")
        if word in {"start", "commit"}:
            rows.append((word, rest.strip().split("  ")[0]))
    return rows


def failed_run(root: Path) -> subprocess.CompletedProcess[str]:
    write_pipeline(root)
    (root / "fail-two").write_text("", encoding="utf-8")
    result = run_pipeline(root)
    assert result.returncode == 1, result.stderr
    return result


def test_run_prints_run_id_first_then_each_effect_and_the_result(tmp_path: Path) -> None:
    write_pipeline(tmp_path)

    result = run_pipeline(tmp_path)

    assert result.returncode == 0, result.stderr
    word, run_id, run_root = result.stderr.splitlines()[0].split()
    assert word == "run"
    assert Path(run_root) == tmp_path / ".orchestrate" / "runs" / run_id
    assert Path(run_root).is_dir()
    assert effect_rows(result.stderr) == [(kind, identity) for identity in IDENTITIES for kind in ("start", "commit")]
    assert result.stdout.splitlines()[-1] == RESULT_LINE


def test_failed_run_prints_the_step_its_stderr_and_the_resume_command(tmp_path: Path) -> None:
    result = failed_run(tmp_path)

    run_id = result.stderr.splitlines()[0].split()[1]
    assert printed(result.stderr, "failed")[0].startswith(IDENTITIES[1] + "  attempt 1  [command_exit_nonzero]")
    assert "| step two is broken" in result.stderr
    assert resume_command(result.stderr) == (
        f"cd {shlex.quote(str(tmp_path))} && {shlex.quote(sys.executable)} -m orchestrator resume {run_id}")
    assert result.stdout == ""


def test_the_resume_line_of_a_failed_run_continues_it_from_another_directory(tmp_path: Path) -> None:
    workspace, elsewhere = tmp_path / "ws", tmp_path / "elsewhere"
    workspace.mkdir()
    elsewhere.mkdir()
    result = failed_run(workspace)
    (workspace / "fail-two").unlink()

    resumed = shell(elsewhere, resume_command(result.stderr))

    assert (resumed.returncode, resumed.stdout.splitlines()[-1:]) == (0, [RESULT_LINE]), resumed.stderr


def test_a_failed_step_shows_its_exception_line_first_when_a_long_message_pushes_it_out_of_the_tail(
    tmp_path: Path,
) -> None:
    write_pipeline(tmp_path)
    (tmp_path / "step.py").write_text(
        'raise ValueError("\\n".join(f"detail {i}" for i in range(15)))\n', encoding="utf-8")

    shown = printed(run_pipeline(tmp_path).stderr, "|")

    assert (len(shown), shown[0], shown[-1]) == (10, "ValueError: detail 0", "detail 14")


def test_a_failed_step_after_a_handled_traceback_ends_with_its_own_last_line(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    (tmp_path / "step.py").write_text(
        "import sys, traceback\n"
        "try:\n    {}['cache']\nexcept KeyError:\n    traceback.print_exc()\n"
        "for i in range(12):\n    print(f'build step {i}', file=sys.stderr)\n"
        "print('error: link failed (exit 1)', file=sys.stderr)\nsys.exit(1)\n", encoding="utf-8")

    shown = printed(run_pipeline(tmp_path).stderr, "|")

    assert shown[-1] == "error: link failed (exit 1)"


def test_quiet_run_prints_only_the_result(tmp_path: Path) -> None:
    write_pipeline(tmp_path)

    result = run_pipeline(tmp_path, "--quiet")

    assert (result.returncode, result.stderr, result.stdout) == (0, "", RESULT_LINE + "\n")


def test_resume_prints_only_the_effects_it_runs_and_the_result(tmp_path: Path) -> None:
    failed = failed_run(tmp_path)
    (tmp_path / "fail-two").unlink()

    resumed = shell(tmp_path, resume_command(failed.stderr))

    assert resumed.returncode == 0, resumed.stderr
    assert effect_rows(resumed.stderr) == [("start", IDENTITIES[1]), ("commit", IDENTITIES[1]),
                                           ("start", IDENTITIES[2]), ("commit", IDENTITIES[2])]
    assert resumed.stdout.splitlines()[-1] == RESULT_LINE


def test_resume_prints_the_run_line_first_and_the_rerun_note_after_its_start_line(tmp_path: Path) -> None:
    failed = failed_run(tmp_path)
    (tmp_path / "fail-two").unlink()

    lines = shell(tmp_path, resume_command(failed.stderr)).stderr.splitlines()

    assert lines[0].split()[0] == "run"
    rerun = next(index for index, line in enumerate(lines) if line.startswith("[effect_rerun]"))
    assert lines[rerun - 1].split() == ["start", *IDENTITIES[1].split(), "attempt", "2"]


def test_the_printed_resume_command_works_without_python_on_path(tmp_path: Path) -> None:
    failed = failed_run(tmp_path)
    (tmp_path / "fail-two").unlink()

    resumed = subprocess.run(resume_command(failed.stderr), shell=True, cwd=tmp_path, capture_output=True, text=True,
                             env={**env(), "PATH": str(tmp_path / "no-bin")}, check=False)

    assert (resumed.returncode, resumed.stdout.splitlines()[-1:]) == (0, [RESULT_LINE]), resumed.stderr


def test_resume_accepts_quiet(tmp_path: Path) -> None:
    failed = failed_run(tmp_path)
    (tmp_path / "fail-two").unlink()

    resumed = shell(tmp_path, resume_command(failed.stderr) + " --quiet")

    assert (resumed.returncode, resumed.stderr, resumed.stdout) == (0, "", RESULT_LINE + "\n")


def test_dry_run_reports_what_it_checked(tmp_path: Path) -> None:
    write_pipeline(tmp_path)

    result = run_pipeline(tmp_path, "--dry-run")

    assert (result.returncode, result.stdout) == (0, "")
    access, checked = result.stderr.splitlines()
    assert access.startswith("[command_dry_run_access]")
    assert checked == "checked workflow:main::run  3 effect sites"


def test_suspended_run_prints_the_input_command_and_no_result(tmp_path: Path) -> None:
    build_host_input(tmp_path)

    result = cli(tmp_path, "run", "host/entry.orc", "--source-root", ".", "--command-boundaries-file", "commands.json")

    assert (result.returncode, result.stdout) == (0, "")
    (waiting,) = printed(result.stderr, "waiting")
    identity, command = waiting.split("  ")
    assert identity.startswith("workflow:host/entry::run")
    request = shell(tmp_path, command)
    assert request.returncode == 0, request.stderr
    assert "request_id" in json.loads(request.stdout)


def test_the_waiting_command_runs_from_another_directory(tmp_path: Path) -> None:
    workspace, elsewhere = tmp_path / "ws", tmp_path / "elsewhere"
    workspace.mkdir()
    elsewhere.mkdir()
    build_host_input(workspace)
    result = cli(workspace, "run", "host/entry.orc", "--source-root", ".", "--command-boundaries-file", "commands.json")
    (waiting,) = printed(result.stderr, "waiting")

    request = shell(elsewhere, waiting.split("  ")[1])

    assert "request_id" in json.loads(request.stdout or "{}"), request.stderr


WARNED = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule warn) (export run)
  (defunion Outcome (A) (B))
  (defworkflow run () -> Outcome
    (command-result emit :argv ("python" "emit.py") :returns Outcome)))
'''

EMIT = '''\
import json, os
from pathlib import Path
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"variant": "A"}))
'''


def test_run_shows_compile_warnings_unless_quiet(tmp_path: Path) -> None:
    (tmp_path / "warn.orc").write_text(WARNED, encoding="utf-8")
    (tmp_path / "emit.py").write_text(EMIT, encoding="utf-8")
    (tmp_path / "commands.json").write_text(json.dumps(
        {"emit": {"stable_command": ["python", "emit.py"], "closure": ["emit.py"]}}), encoding="utf-8")
    arguments = ("run", "warn.orc", "--command-boundaries-file", "commands.json")

    shown, quiet = cli(tmp_path, *arguments), cli(tmp_path, *arguments, "--quiet")

    assert (shown.returncode, quiet.returncode) == (0, 0), shown.stderr + quiet.stderr
    assert "warn.orc:4:3: [variant_output_without_variant_specific_fields]" in shown.stderr
    assert "variant_output_without_variant_specific_fields" not in quiet.stderr


def test_failed_step_prints_no_contract_pointer(tmp_path: Path) -> None:
    result = failed_run(tmp_path)

    assert "specs/cli.md" not in result.stderr


LOOP_WITHOUT_EXHAUSTED = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule counter) (export run)
  (defworkflow run () -> Int
    (loop/recur ((n 0)) :max 3 (if (>= n 2) (done n) (continue (+ n 1))))))
'''


def test_run_shows_the_loop_exhaustion_warning_unless_quiet(tmp_path: Path) -> None:
    (tmp_path / "counter.orc").write_text(LOOP_WITHOUT_EXHAUSTED, encoding="utf-8")

    shown, quiet = cli(tmp_path, "run", "counter.orc"), cli(tmp_path, "run", "counter.orc", "--quiet")

    assert (shown.returncode, quiet.returncode) == (0, 0), shown.stderr + quiet.stderr
    assert "counter.orc:4:5: [loop_missing_on_exhausted]" in shown.stderr
    assert (quiet.stderr, quiet.stdout) == ("", "2\n")


def test_a_broken_stderr_pipe_keeps_exit_zero_and_the_result(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "orchestrator", "run", "main.orc", "--command-boundaries-file", "commands.json",
         "--input", "n=1"], cwd=tmp_path, env=env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    process.stderr.close()

    stdout, _ = process.communicate(timeout=120)

    assert (process.returncode, stdout.splitlines()[-1:]) == (0, [RESULT_LINE])


def test_a_run_started_with_stderr_closed_runs_and_prints_the_result(tmp_path: Path) -> None:
    write_pipeline(tmp_path)

    result = shell(tmp_path, f"{sys.executable} -B -m orchestrator run main.orc --command-boundaries-file commands.json"
                             " --input n=1 2>&-")

    assert (result.returncode, result.stdout) == (0, RESULT_LINE + "\n")


SDK_RUN = '''\
from orchestrator.py import run
result = run("workflows/examples/python_command_loop.py", entry_workflow="run",
             command_boundaries_file="workflows/examples/python_command_loop.commands.json", inputs={"limit": 1})
assert result.exit_code == 0, result
'''


def test_an_sdk_run_prints_nothing_to_stdout(tmp_path: Path) -> None:
    import shutil
    examples = tmp_path / "workflows" / "examples"
    examples.mkdir(parents=True)
    for name in ("python_command_loop.py", "python_command_loop_tool.py", "python_command_loop.commands.json"):
        shutil.copyfile(REPO / "workflows" / "examples" / name, examples / name)

    result = subprocess.run([sys.executable, "-B", "-c", SDK_RUN], cwd=tmp_path, env=env(),
                            capture_output=True, text=True, check=False)

    assert (result.returncode, result.stdout) == (0, ""), result.stderr
    assert printed(result.stderr, "run") == []


PROVIDER_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (provider-result providers.review :prompt prompts.base
      :inputs (message) :model "chosen-model" :effort "low" :returns Result)))'''

UNTERMINATED_SHIM = r'''import os, sys
from pathlib import Path
sys.stdin.buffer.read()
sys.stdout.write("partial provider output without a newline"); sys.stdout.flush()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok":true}')
'''


def test_the_result_starts_its_own_line_after_unterminated_provider_output(tmp_path: Path) -> None:
    from tests.test_workflow_evaluated_providers import _fixture
    source, providers, prompts, _ = _fixture(tmp_path, PROVIDER_SOURCE)
    providers.write_text(json.dumps({"providers.review": "codex_plain"}), encoding="utf-8")     # plain-text stdout
    (tmp_path / "bin" / "codex").write_text(f"#!{sys.executable}\n" + UNTERMINATED_SHIM, encoding="utf-8")
    run_env = {**env(), "PATH": str(tmp_path / "bin") + os.pathsep + env()["PATH"]}

    result = subprocess.run(
        [sys.executable, "-B", "-m", "orchestrator", "run", str(source), "--provider-externs-file", str(providers),
         "--prompt-externs-file", str(prompts), "--input", "message=x"],
        cwd=tmp_path, env=run_env, capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    assert "partial provider output without a newline" in result.stdout
    assert result.stdout.splitlines()[-1] == '{"ok":true}'


def test_a_failed_quiet_run_still_prints_its_resume_command(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    (tmp_path / "fail-two").write_text("", encoding="utf-8")

    result = run_pipeline(tmp_path, "--quiet")

    assert result.returncode == 1
    (command,) = printed(result.stderr, "resume")
    assert shell(tmp_path, command).returncode == 1  # still failing, but the command names the run


SLOW_STEP = STEP.replace('if Path("fail-" + name).exists():',
                         'if Path("slow-" + name).exists():\n    Path("started-" + name).write_text("")\n'
                         '    import time; time.sleep(60)\nif Path("fail-" + name).exists():')


@pytest.mark.parametrize("flags", [(), ("--quiet",)])
def test_ctrl_c_during_a_step_prints_the_resume_command(tmp_path: Path, flags: tuple[str, ...]) -> None:
    import signal
    import time
    write_pipeline(tmp_path)
    (tmp_path / "step.py").write_text(SLOW_STEP, encoding="utf-8")
    (tmp_path / "slow-two").write_text("", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "orchestrator", "run", "main.orc", "--command-boundaries-file", "commands.json",
         "--input", "n=1", *flags], cwd=tmp_path, env=env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not (tmp_path / "started-two").exists():
        assert time.monotonic() < deadline and process.poll() is None
        time.sleep(0.05)

    process.send_signal(signal.SIGINT)
    _, stderr = process.communicate(timeout=60)

    assert process.returncode != 0
    (command,) = printed(stderr, "resume")
    (tmp_path / "slow-two").unlink()
    resumed = shell(tmp_path, command)
    assert resumed.returncode == 0, resumed.stderr
    assert resumed.stdout.splitlines()[-1] == RESULT_LINE


ECHO = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule echo) (export run)
  (defworkflow run ((text String)) -> String text))
'''


def test_a_result_the_terminal_cannot_encode_is_printed_escaped(tmp_path: Path) -> None:
    (tmp_path / "echo.orc").write_text(ECHO, encoding="utf-8")

    result = subprocess.run([sys.executable, "-B", "-m", "orchestrator", "run", "echo.orc", "--input", "text=café",
                             "--quiet"], cwd=tmp_path, env={**env(), "PYTHONIOENCODING": "ascii"},
                            capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1]) == "café"


def test_a_write_error_on_a_live_descriptor_leaves_the_descriptor_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    import stat
    from orchestrator.cli.progress import say
    read_end, write_end = os.pipe()
    os.set_blocking(write_end, False)
    try:
        while True:
            os.write(write_end, b"x" * 65536)
    except BlockingIOError:
        pass  # the pipe is full: the next write fails, but the descriptor is alive
    stream = open(write_end, "w", closefd=False)
    monkeypatch.setattr(sys, "stderr", stream)

    say("a line that does not fit")

    assert stat.S_ISFIFO(os.fstat(write_end).st_mode)
    os.set_blocking(read_end, False)
    while True:  # drain the pipe so the stream can be flushed and closed
        try:
            os.read(read_end, 65536)
        except BlockingIOError:
            break
    stream.close()
    os.close(write_end)
    os.close(read_end)


RECORD_INPUT = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Pair (a Int) (b Int))
  (defworkflow run ((p Pair) (n Int)) -> Int
    n))
'''


@pytest.mark.parametrize(("inputs", "named", "why"), [
    (["n=1"], "'p'", "is missing"),
    (["n=1", 'p={"a":1,"b":2}', "zz=3"], "'zz'", "declares no input"),
    (["n=1", 'p={"a":1}'], "'p'", "record fields are missing"),
    (["n=abc", 'p={"a":1,"b":2}'], "'n'", "invalid_integer"),
])
def test_an_input_binding_failure_names_the_input_and_why(tmp_path: Path, inputs: list[str], named: str,
                                                          why: str) -> None:
    (tmp_path / "main.orc").write_text(RECORD_INPUT, encoding="utf-8")

    result = cli(tmp_path, "run", "main.orc", "--dry-run", *(word for value in inputs for word in ("--input", value)))

    (line,) = [line for line in result.stderr.splitlines() if line.startswith("Validation error: ")]
    assert (result.returncode, named in line, why in line) == (2, True, True), line


PARALLEL_ITEMS = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defworkflow run () -> List[Int]
    (list/map-effect ((repo (list "a" "b"))) :max 2 :parallel 2 :workspace repo
      (command-result step :argv ("python" STEP "one" 1) :returns Int))))
'''


def test_a_parallel_item_whose_directory_is_missing_refuses_with_one_code_naming_it(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    step = json.dumps(str(tmp_path / "step.py"))
    (tmp_path / "main.orc").write_text(PARALLEL_ITEMS.replace("STEP", step), encoding="utf-8")
    (tmp_path / "commands.json").write_text(json.dumps(
        {"step": {"stable_command": ["python", str(tmp_path / "step.py")], "closure": []}}), encoding="utf-8")
    (tmp_path / "a").mkdir()

    result = cli(tmp_path, "run", "main.orc")

    codes = sorted({line[line.index("[") + 1:line.index("]")] for line in result.stderr.splitlines() if "[" in line})
    (refusal,) = [line for line in result.stderr.splitlines() if line.startswith("[")]
    assert (result.returncode, codes, str(tmp_path / "b") in refusal, "item 1" in refusal,
            printed(result.stderr, "start")) == (1, ["parallel_workspace_missing"], True, True, []), result.stderr


def notice(stderr: str) -> list[str]:
    """The `stopped` line of an earlier run and the indented lines after it."""
    lines = stderr.splitlines()
    start = next((index for index, line in enumerate(lines) if line.startswith("stopped ")), None)
    if start is None:
        return []
    return [lines[start], *(line for line in lines[start + 1:start + 3] if line.startswith("        "))]


def test_a_run_after_a_failed_run_with_commits_names_it_and_the_command_that_continues_it(tmp_path: Path) -> None:
    earlier = failed_run(tmp_path).stderr.splitlines()[0].split()[1]

    result = run_pipeline(tmp_path)

    head, reason, command = notice(result.stderr)
    assert head.startswith(f"stopped {earlier}  failed [command_exit_nonzero]  ")
    assert "  1 committed step  " in head
    assert reason.strip() == "the program is unchanged; to continue that run instead of starting over:"
    assert command.strip() == (
        f"cd {shlex.quote(str(tmp_path))} && {shlex.quote(sys.executable)} -m orchestrator resume {earlier}")
    assert result.stderr.splitlines()[0].split()[0] == "run"
    assert result.stderr.splitlines()[1] == head


def test_the_notice_says_resume_prints_a_plan_when_the_program_was_edited(tmp_path: Path) -> None:
    earlier = failed_run(tmp_path).stderr.splitlines()[0].split()[1]
    (tmp_path / "main.orc").write_text(PIPELINE.replace('"three"', '"third"'), encoding="utf-8")

    head, reason, command = notice(run_pipeline(tmp_path).stderr)

    assert head.startswith(f"stopped {earlier}  ")
    assert reason.strip() == "the program was edited since; resume prints a plan of the steps it keeps and cancels:"
    planned = shell(tmp_path, command.strip())
    assert planned.returncode == 2
    assert "[resume_program_changed]" in planned.stderr
    assert "--accept-changes=plan-" in planned.stderr


@pytest.mark.parametrize("checkout_changed", [False, True])
def test_the_notice_warns_that_editable_resume_executes_the_saved_program(tmp_path, checkout_changed):
    write_pipeline(tmp_path)
    (tmp_path / "fail-two").touch()
    earlier = run_pipeline(tmp_path, "--editable")
    assert earlier.returncode == 1, earlier.stderr
    earlier_id = earlier.stderr.splitlines()[0].split()[1]
    if checkout_changed:
        (tmp_path / "main.orc").write_text(PIPELINE.replace('"three"', '"third"'))

    head, reason, command = notice(run_pipeline(tmp_path).stderr)
    assert head.startswith(f"stopped {earlier_id}  ")
    (tmp_path / "fail-two").unlink()
    (tmp_path / "fail-third").touch()
    resumed = shell(tmp_path, command.strip())

    assert resumed.returncode == 0, resumed.stderr
    assert resumed.stdout.splitlines()[-1] == RESULT_LINE
    assert effect_rows(resumed.stderr) == [
        (kind, identity) for identity in IDENTITIES[1:] for kind in ("start", "commit")
    ]
    assert "saved program" in reason and "start work" in reason, reason


def test_the_notice_continues_the_latest_saved_program_after_a_switch(tmp_path):
    write_pipeline(tmp_path)
    source = (PIPELINE.replace('"one" n', '"one" 1').replace('"two" a', '"two" 2')
              .replace('"three" b', '"three" 3').replace(":total c", ":total 100"))
    (tmp_path / "main.orc").write_text(source)
    (tmp_path / "step.py").write_text(STEP.replace('if Path("fail-"', '''
if name == "one":
    import time
    Path("ready").touch()
    deadline = time.monotonic() + 10
    while not Path("release").exists() and time.monotonic() < deadline:
        time.sleep(.01)
if Path("fail-"'''))
    (tmp_path / "fail-two").touch()
    with subprocess.Popen(
        [sys.executable, "-B", "-m", "orchestrator", "run", "main.orc", "--editable",
         "--command-boundaries-file", "commands.json", "--input", "n=1"],
        cwd=tmp_path, env=env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as earlier:
        try:
            wait((tmp_path / "ready").is_file)
            run, = (tmp_path / ".orchestrate" / "runs").iterdir()
            generation, key = _selection(tmp_path, run, b"100")
            with edit_client(run, generation, uuid4().hex) as edit:
                assert edit("hold", key, "101")["state"] == "draining"
                (tmp_path / "release").touch()
                preview = _await_preview(edit)
                assert edit("confirm", payload=preview["token"])["state"] == "confirming"
                assert _confirmation_result(edit)["state"] == "applied"
            _, error = earlier.communicate(timeout=10)
            assert earlier.returncode == 1 and "| step two is broken" in error, error
        finally:
            if earlier.poll() is None:
                earlier.kill()

    head, reason, command = notice(run_pipeline(tmp_path).stderr)
    assert head.startswith(f"stopped {run.name}  ")
    (tmp_path / "fail-two").unlink()
    resumed = shell(tmp_path, command.strip())
    assert resumed.returncode == 0 and resumed.stdout.splitlines()[-1] == '{"first":2,"total":101}', resumed.stderr
    assert "saved program" in reason and "start work" in reason, reason


def test_the_printed_command_continues_the_earlier_run(tmp_path: Path) -> None:
    earlier = failed_run(tmp_path).stderr.splitlines()[0].split()[1]
    (_, _, command) = notice(run_pipeline(tmp_path).stderr)
    (tmp_path / "fail-two").unlink()

    resumed = shell(tmp_path, command.strip())

    assert (resumed.returncode, resumed.stdout.splitlines()[-1:]) == (0, [RESULT_LINE]), resumed.stderr
    assert resumed.stderr.splitlines()[0].split()[1] == earlier
    assert effect_rows(resumed.stderr)[0] == ("start", IDENTITIES[1])


def test_no_notice_after_a_completed_run(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    assert run_pipeline(tmp_path).returncode == 0

    assert notice(run_pipeline(tmp_path).stderr) == []


def test_no_notice_after_a_failed_run_that_committed_nothing(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    (tmp_path / "fail-one").write_text("", encoding="utf-8")
    assert run_pipeline(tmp_path).returncode == 1
    (tmp_path / "fail-one").unlink()

    assert notice(run_pipeline(tmp_path).stderr) == []


def test_no_notice_for_another_workflow(tmp_path: Path) -> None:
    failed_run(tmp_path)
    (tmp_path / "other.orc").write_text(PIPELINE, encoding="utf-8")

    other = cli(tmp_path, "run", "other.orc", "--command-boundaries-file", "commands.json", "--input", "n=1")

    assert notice(other.stderr) == [], other.stderr


@pytest.mark.parametrize("flags", [("--quiet",), ("--log-level", "error"), ("--dry-run",)])
def test_no_notice_under_quiet_log_level_error_or_dry_run(tmp_path: Path, flags: tuple[str, ...]) -> None:
    failed_run(tmp_path)

    assert notice(run_pipeline(tmp_path, *flags).stderr) == []


def _journal(run_root: Path) -> list[tuple]:
    rows = [json.loads(line) for line in (run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()]
    return [(row["record"], row.get("identity"), row.get("attempt"), row.get("value")) for row in rows]


def _digests(run_root: Path) -> tuple:
    header = json.loads((run_root / "run.json").read_text(encoding="utf-8"))
    return header["program_digest"], header["input_digest"], header["workflow_file"]


def test_the_notice_changes_no_exit_code_journal_or_digest(tmp_path: Path) -> None:
    noticed, fresh = tmp_path / "noticed", tmp_path / "fresh"
    noticed.mkdir()
    fresh.mkdir()
    failed_run(noticed)
    write_pipeline(fresh)
    (noticed / "fail-two").unlink()

    with_notice, without = run_pipeline(noticed), run_pipeline(fresh)

    assert notice(with_notice.stderr) and not notice(without.stderr)
    assert (with_notice.returncode, with_notice.stdout) == (without.returncode, without.stdout)
    roots = [Path(result.stderr.splitlines()[0].split()[2]) for result in (with_notice, without)]
    assert _journal(roots[0]) == _journal(roots[1])
    assert _digests(roots[0]) == _digests(roots[1])


@pytest.mark.parametrize("flags", [("--max-retries", "2"), ("--retry-delay", "5"),
                                   ("--max-retries", "2", "--retry-delay", "5")])
def test_retry_flags_change_nothing_for_a_run_that_does_not_fail(tmp_path: Path, flags: tuple[str, ...]) -> None:
    write_pipeline(tmp_path)
    plain = run_pipeline(tmp_path)

    flagged = run_pipeline(tmp_path, *flags)

    assert (flagged.returncode, flagged.stdout) == (plain.returncode, plain.stdout)
    roots = [Path(result.stderr.splitlines()[0].split()[2]) for result in (plain, flagged)]
    assert [row[:3] for row in _journal(roots[0])] == [row[:3] for row in _journal(roots[1])]
