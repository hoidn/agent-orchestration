"""The first hour, end to end, with `orchestrator` installed in a fresh environment outside the checkout.

`test_tutorial_blocks_run_as_written` executes docs/tutorial_first_pipeline.md as written: an HTML comment before
a fenced block marks it. `<!-- file: NAME -->` writes the block to NAME; `<!-- run -->` runs the block's `$ `
lines and expects exit 0; `<!-- run: exit N -->` expects N from the last one; `<!-- run: printed -->` says the
block's commands are some of the ones the previous block printed, in their printed order (its `resume` line or its
indented recovery commands), with `<run id>` for the run id, and runs the printed ones. The headline exit test uses
only what the CLI printed.

The environment (built once per module): a copy of `orchestrator/`, `pyproject.toml` and `LICENSE.md` installed
non-editable into a virtual environment that sees this interpreter's packages, so no network is needed;
commands run with its `bin` first on PATH, PYTHONPATH unset, in an empty directory.
"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

import pytest
from orchestrator.workflow.evaluated.views import effect_label
from tests.agent_session_shims import closed_path
from tests.dashboard_html import panel, step_rows, summary
from tests.stand_in_kit import kill_processes_under

REPO = Path(__file__).resolve().parents[1]
TUTORIAL = REPO / "docs" / "tutorial_first_pipeline.md"
MARK = re.compile(r"<!-- (?:file: (?P<file>\S+)|run(?:: (?P<options>[^>]+?))?) -->")
RUN_ID = "<run id>"
TIMEOUT = 120


@dataclass(frozen=True)
class Block:
    file: str | None
    options: tuple[str, ...]
    body: str

    @property
    def commands(self) -> list[str]:
        return [line[2:] for line in self.body.splitlines() if line.startswith("$ ")]

    @property
    def shown(self) -> list[str]:
        return [line for line in self.body.splitlines() if not line.startswith("$ ")]

    @property
    def exit_code(self) -> int:
        codes = [int(option.split()[1]) for option in self.options if option.startswith("exit ")]
        return codes[0] if codes else 0


def tutorial_blocks(text: str) -> list[Block]:
    """The marked fenced blocks, in document order."""
    lines = text.splitlines()
    blocks = []
    for index, line in enumerate(lines):
        match = MARK.fullmatch(line.strip())
        if match is None:
            continue
        fence = re.match(r"`{3,}", lines[index + 1])
        assert fence, f"tutorial line {index + 2}: a marker must be followed by a fenced block"
        end = lines.index(fence.group(), index + 2)
        options = tuple(option.strip() for option in (match["options"] or "").split(",") if option.strip())
        blocks.append(Block(match["file"], options, "\n".join(lines[index + 2:end]) + "\n"))
    return blocks


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The environment of every command: the fresh install's `bin` first on PATH and no PYTHONPATH."""
    root = tmp_path_factory.mktemp("first-hour-env")
    assert not root.resolve().is_relative_to(REPO)
    source, venv = root / "src", root / "venv"
    shutil.copytree(REPO / "orchestrator", source / "orchestrator", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "LICENSE.md"):
        shutil.copyfile(REPO / name, source / name)
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(venv)], check=True, timeout=TIMEOUT)
    subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "--quiet", "--no-index", "--no-deps",
                    "--no-build-isolation", str(source)], check=True, env=env, cwd=root, timeout=TIMEOUT)
    env["PATH"] = closed_path(venv / "bin")
    located = subprocess.run(["python", "-c", "import orchestrator; print(orchestrator.__file__)"], cwd=root,
                             env=env, capture_output=True, text=True, check=True, timeout=TIMEOUT).stdout.strip()
    assert Path(located).resolve().is_relative_to(venv.resolve()), located
    return env


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    assert not tmp_path.resolve().is_relative_to(REPO)
    return tmp_path


def sh(command: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["sh", "-c", command], cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT)


def rows(stderr: str, word: str) -> list[str]:
    """What follows `word` on the lines it starts, after any indent (`run`, `start`, `failed`, `stderr:`, `|`)."""
    lines = [line.lstrip() for line in stderr.splitlines()]
    return [line[len(word):].strip() for line in lines if line.split(" ", 1)[0] == word]


def identities(stderr: str, word: str) -> set[str]:
    return {row.split("  attempt ")[0] for row in rows(stderr, word)}


def printed_commands(stderr: str) -> list[str]:
    """The commands a step printed (its `resume` line, or the indented commands of its recovery lines), each
    without its leading `cd <workspace> && `, as the tutorial runs them from the workspace."""
    printed = rows(stderr, "resume") + [line.strip() for line in stderr.splitlines() if line.startswith("    cd ")]
    return [command.split(" && ", 1)[1] for command in printed]


@dataclass
class Step:
    block: Block
    returncode: int
    stdout: str
    stderr: str


def in_order(commands: list[str], printed: list[str]) -> bool:
    """Whether `commands` are some of `printed`, in the order printed."""
    remaining = iter(printed)
    return bool(commands) and all(command in remaining for command in commands)


def run_block(block: Block, previous: Step | None, run_id: str | None, cwd: Path, env: dict[str, str]) -> Step:
    commands = [command.replace(RUN_ID, run_id or RUN_ID) for command in block.commands]
    if "printed" in block.options:
        assert previous is not None and in_order(commands, printed_commands(previous.stderr)), (commands, previous)
    results = [sh(command, cwd, env) for command in commands]
    for command, result in zip(commands[:-1], results):
        assert result.returncode == 0, (command, result.stderr)
    last = results[-1]
    return Step(block, last.returncode, last.stdout, "".join(result.stderr for result in results))


def ended(lines: list[str]) -> list[str]:
    """The outcomes of the `ended` lines."""
    return [line.split()[1] for line in lines if line.startswith("ended ")]


def last_shown(block: Block) -> list[str]:
    """The last shown line before any `ended` line (stdout's result, printed before that stderr line)."""
    return [line for line in block.shown if not line.startswith("ended ")][-1:]


def check_step(step: Step, previous: Step | None) -> None:
    assert step.returncode == step.block.exit_code, (step.block.commands, step.stderr)
    if step.returncode == 1:
        assert rows(step.stderr, "failed") and rows(step.stderr, "resume"), step.stderr
    if "printed" in step.block.options and previous is not None and previous.returncode == 1:
        assert not identities(step.stderr, "start") & identities(previous.stderr, "commit"), step.stderr
    if last_shown(step.block)[:1] and last_shown(step.block)[0].startswith("{"):
        assert step.stdout.splitlines()[-1:] == last_shown(step.block), step.stdout
    assert ended(step.block.shown) == ended(step.stderr.splitlines()), step.stderr
    check_digest(step)


def check_digest(step: Step) -> None:
    """A shown `program_digest` line is one the compiler printed."""
    stale = [line for line in step.block.shown if '"program_digest"' in line and line not in step.stdout]
    printed = [line.strip() for line in step.stdout.splitlines() if '"program_digest"' in line]
    assert not stale, (f"docs/tutorial_first_pipeline.md shows {stale[0].strip()} but the compiler printed "
                       f"{printed}: re-capture the tutorial's console blocks from a clean run")


def run_tutorial(env: dict[str, str], workspace: Path) -> tuple[Step | None, str | None]:
    """Every marked block of the tutorial in `workspace`, each checked; the last step and the run id it last named."""
    previous, run_id = None, None
    for block in tutorial_blocks(TUTORIAL.read_text(encoding="utf-8")):
        if block.file is not None:
            (workspace / block.file).write_text(block.body, encoding="utf-8")
            continue
        step = run_block(block, previous, run_id, workspace, env)
        check_step(step, previous)
        run_id = next((row.split()[0] for row in reversed(rows(step.stderr, "run"))), run_id)
        previous = step
    return previous, run_id


def test_tutorial_blocks_run_as_written(installed: dict[str, str], workspace: Path) -> None:
    previous, _run_id = run_tutorial(installed, workspace)

    assert previous is not None and last_shown(previous.block)[0].startswith("{")  # the final step shows its result


def test_the_dashboard_shows_the_tutorial_s_finished_run_as_report_does(installed: dict[str, str],
                                                                        workspace: Path) -> None:
    """The run the tutorial invalidated and resumed, on a real dashboard on a loopback port: its progress leaves
    out the two invalidated steps, which keep the label `report` gives them, and the page opens on the step that
    gave the result, a command, whose tabs carry no provider-output label."""
    _previous, run_id = run_tutorial(installed, workspace)
    server = subprocess.Popen(["orchestrator", "dashboard", "--workspace", str(workspace), "--port", "0"], cwd=workspace,
                              env={**installed, "PYTHONUNBUFFERED": "1"}, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True)
    try:
        address = urlsplit(server.stdout.readline().split()[-1])
        connection = http.client.HTTPConnection(address.hostname, address.port, timeout=TIMEOUT)
        connection.request("GET", f"/runs/w0/{run_id}")
        response = connection.getresponse()
        page = response.read().decode()
    finally:
        server.terminate()
        server.wait(timeout=TIMEOUT)
    report = json.loads(sh(f"orchestrator report --run-id {run_id} --format json", workspace, installed).stdout)
    shown = [(row["name"], row["status"], row["label"]) for row in step_rows(page)]
    selected = panel(page)

    assert response.status == 200
    assert summary(page)["Steps"] == "3 of 3 done · 2 invalidated"
    assert shown == [(step["identity"], step["status"], effect_label(step)) for step in report["steps"]]
    assert (selected["identity"], "Unmasked provider output" in selected["text"]) == (
        "workflow:grow::run / loop:pads[2] / words", False)


def test_failed_run_is_diagnosed_and_resumed_from_terminal_output(installed: dict[str, str], workspace: Path) -> None:
    files = {}
    for block in tutorial_blocks(TUTORIAL.read_text(encoding="utf-8")):
        if block.file is not None:
            files.setdefault(block.file, block.body)
    for name, body in files.items():
        if name != "notes.txt":
            (workspace / name).write_text(body, encoding="utf-8")

    failed = sh("orchestrator run grow.orc --input file=notes.txt --input target=5", workspace, installed)

    assert failed.returncode == 1, failed.stderr
    (failing,) = rows(failed.stderr, "failed")
    assert failing.startswith("workflow:grow::run / ")
    (stderr_file,) = rows(failed.stderr, "stderr:")
    assert "notes.txt" in Path(stderr_file).read_text(encoding="utf-8")
    assert any("notes.txt" in line for line in rows(failed.stderr, "|"))
    (resume,) = rows(failed.stderr, "resume")
    (workspace / "notes.txt").write_text(files["notes.txt"], encoding="utf-8")
    resumed = sh(resume, workspace, installed)
    assert resumed.returncode == 0, resumed.stderr
    assert resumed.stdout.splitlines()[-1] == '{"pads":2,"reached":true}'


# Phase 3a: a failed step is retried after its script is fixed; a self-written or killed one needs the flag.

def four_steps(root: Path, s3: str) -> None:
    from tests.test_workflow_evaluated_script_fix_retry import write_four_steps
    write_four_steps(root, {"s3": s3})


def fix_s3(root: Path) -> None:
    from tests.test_workflow_evaluated_script_fix_retry import fix
    fix(root, "s3")


def runs_tree(root: Path) -> dict[str, bytes]:
    from tests.test_workflow_evaluated_script_fix_retry import tree_bytes
    return tree_bytes(root / ".orchestrate")


RUN_FOUR = "orchestrator run main.orc --command-boundaries-file commands.json --input n=1"
STEP_IDS = {step: f"workflow:main::run / {label}" for step, label in zip(("s1", "s2", "s3", "s4"), "abcd")}


def log(root: Path) -> list[str]:
    return (root / "log.txt").read_text(encoding="utf-8").split()


def refused_then_accepted(root: Path, env: dict[str, str], resume: str) -> None:
    before, dispatched = runs_tree(root), log(root)
    refused = sh(resume, root, env)
    assert refused.returncode == 2, refused.stderr
    assert refused.stderr.splitlines()[0].startswith("[effect_input_diverged] "), refused.stderr
    assert (runs_tree(root), log(root)) == (before, dispatched)
    (accept,) = [command for command in printed_commands(refused.stderr) if command.endswith(" --accept-changes")]
    accepted = sh(accept, root, env)
    assert accepted.returncode == 0, accepted.stderr
    assert identities(accepted.stderr, "start") == {STEP_IDS["s3"], STEP_IDS["s4"]}
    assert accepted.stdout.splitlines()[-1] == "5"


def test_fixed_script_resumes_the_failed_step_and_the_one_after(installed: dict[str, str], workspace: Path) -> None:
    four_steps(workspace, "import sys\nsys.exit(3)\n")
    failed = sh(RUN_FOUR, workspace, installed)
    assert failed.returncode == 1, failed.stderr
    fix_s3(workspace)

    (resume,) = rows(failed.stderr, "resume")
    resumed = sh(resume, workspace, installed)

    assert resumed.returncode == 0, resumed.stderr
    assert rows(resumed.stderr, "start") == [f"{STEP_IDS['s3']}  attempt 2", f"{STEP_IDS['s4']}  attempt 1"]
    assert log(workspace) == ["s1", "s2", "s3", "s4"]
    (rerun,) = [line for line in resumed.stderr.splitlines() if line.startswith("[effect_rerun] ")]
    assert rerun.endswith(" changed_files=s3.py"), rerun
    assert resumed.stdout.splitlines()[-1] == "5"


def test_step_that_wrote_its_own_script_refuses_until_accepted(installed: dict[str, str], workspace: Path) -> None:
    four_steps(workspace, 'import sys\nfrom pathlib import Path\nPath(__file__).open("a").write("# mine\\n")\n'
                          'sys.exit(3)\n')
    failed = sh(RUN_FOUR, workspace, installed)
    assert failed.returncode == 1, failed.stderr
    fix_s3(workspace)

    (resume,) = rows(failed.stderr, "resume")
    refused_then_accepted(workspace, installed, resume)


def test_killed_step_with_an_edited_script_refuses_until_accepted(installed: dict[str, str], workspace: Path) -> None:
    import signal
    import time
    four_steps(workspace, 'import time\nfrom pathlib import Path\nPath("started-s3").write_text("")\ntime.sleep(60)\n')
    process = subprocess.Popen(["sh", "-c", RUN_FOUR], cwd=workspace, env=installed, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + TIMEOUT
    while not (workspace / "started-s3").exists():
        assert time.monotonic() < deadline and process.poll() is None
        time.sleep(0.05)
    os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=TIMEOUT)
    assert kill_processes_under(workspace) == []     # each command runs in its own process group
    fix_s3(workspace)
    (run_root,) = (workspace / ".orchestrate" / "runs").iterdir()

    refused_then_accepted(workspace, installed, f"orchestrator resume {run_root.name}")


# Phase 3b: an edited program is accepted with the command its refusal printed.

def accept_printed(refused: subprocess.CompletedProcess[str]) -> str:
    (command,) = [command for command in printed_commands(refused.stderr) if " --accept-changes=plan-" in command]
    return command


def refused_unchanged(root: Path, env: dict[str, str], command: str, code: str) -> subprocess.CompletedProcess[str]:
    before = runs_tree(root)
    refused = sh(command, root, env)
    assert refused.returncode == 2, refused.stderr
    assert refused.stderr.splitlines()[0].startswith(f"[{code}] "), refused.stderr
    assert runs_tree(root) == before
    return refused


def test_inserted_step_before_step_two_reruns_steps_two_to_four(installed: dict[str, str], workspace: Path) -> None:
    four_steps(workspace, "import json, os, sys\nfrom pathlib import Path\nPath('log.txt').open('a').write('s3\\n')\n"
                          "Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text(json.dumps(int(sys.argv[1]) + 1))\n")
    main = workspace / "main.orc"
    (workspace / "x.py").write_text((workspace / "s1.py").read_text().replace('"s1\\n"', '"x\\n"'))
    manifest = json.loads((workspace / "commands.json").read_text())
    (workspace / "commands.json").write_text(json.dumps({**manifest, "sx": {"stable_command": ["python", "x.py"],
                                                                             "closure": ["x.py"]}}))
    first = sh(RUN_FOUR, workspace, installed)
    assert first.returncode == 0, first.stderr
    resume = f"orchestrator resume {rows(first.stderr, 'run')[0].split()[0]}"
    main.write_text(main.read_text().replace(
        "           (b ", '           (x (command-result sx :argv ("python" "x.py" a) :returns Int))\n           (b '))

    refused = refused_unchanged(workspace, installed, resume, "resume_program_changed")
    accept = accept_printed(refused)
    accepted = sh(accept, workspace, installed)

    assert accepted.returncode == 0, accepted.stderr
    assert rows(accepted.stderr, "start") == ["workflow:main::run / x  attempt 1", f"{STEP_IDS['s2']}  attempt 2",
                                              f"{STEP_IDS['s3']}  attempt 2", f"{STEP_IDS['s4']}  attempt 2"]
    assert log(workspace) == ["s1", "s2", "s3", "s4", "x", "s2", "s3", "s4"]
    assert accepted.stdout.splitlines()[-1] == "5"
    (run_root,) = (workspace / ".orchestrate" / "runs").iterdir()
    journal = [json.loads(line) for line in (run_root / "memo.jsonl").read_text().splitlines()]
    assert [row["record"] for row in journal].count("rebased") == 1
    assert len(list(run_root.glob("closed_program.*.json"))) == 1
    before = runs_tree(workspace)
    again = sh(resume, workspace, installed)
    assert again.returncode == 0 and runs_tree(workspace) == before, again.stderr
    refused_unchanged(workspace, installed, accept, "resume_preflight_failed")


DEPENDENT = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defworkflow run ((n Int)) -> Int
    (let* ((a (command-result w :argv ("python" "w.py" n) :returns Int))
           (b (command-result r :argv ("python" "r.py" a) :returns Int))
           (c (command-result s3 :argv ("python" "s3.py" b) :returns Int)))
      c)))
'''
WRITER = '''import json, os, sys
from pathlib import Path
Path("log.txt").open("a").write("a\\n")
Path("data.txt").write_text(str(int(sys.argv[1]) * 10))
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(int(sys.argv[1])))
'''
READER = '''import json, os, sys
from pathlib import Path
Path("log.txt").open("a").write("b\\n")
total = int(Path("data.txt").read_text()) + int(sys.argv[1])
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(total))
'''


def dependent(root: Path) -> None:
    (root / "main.orc").write_text(DEPENDENT)
    (root / "w.py").write_text(WRITER)
    (root / "r.py").write_text(READER)
    (root / "s3.py").write_text("import json, os, sys\nfrom pathlib import Path\nPath('log.txt').open('a').write('c\\n')\n"
                                "Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text(json.dumps(int(sys.argv[1]) + 1))\n")
    (root / "commands.json").write_text(json.dumps({name: {"stable_command": ["python", f"{script}.py"],
                                                           "closure": [f"{script}.py"]}
                                                    for name, script in (("w", "w"), ("r", "r"), ("s3", "s3"))}))


def test_file_dependence_under_an_edit_never_mixes_old_and_new_results(installed: dict[str, str],
                                                                       workspace: Path) -> None:
    project = workspace / "project"
    project.mkdir()
    dependent(project)
    first = sh(RUN_FOUR, project, installed)
    assert first.returncode == 0, first.stderr
    run_id = rows(first.stderr, "run")[0].split()[0]
    (project / "main.orc").write_text(DEPENDENT.replace('("python" "w.py" n)', '("python" "w.py" (+ n 5))'))
    clone = workspace / "clone"
    clone.mkdir()
    dependent(clone)
    (clone / "main.orc").write_text((project / "main.orc").read_text())
    fresh = sh(RUN_FOUR, clone, installed)
    assert fresh.returncode == 0, fresh.stderr
    (project / "log.txt").write_text("")

    refused = refused_unchanged(project, installed, f"orchestrator resume {run_id}", "resume_program_changed")
    accepted = sh(accept_printed(refused), project, installed)

    assert accepted.returncode == 0, accepted.stderr
    assert accepted.stdout.splitlines()[-1] == fresh.stdout.splitlines()[-1]
    assert log(project) == ["a", "b", "c"]
