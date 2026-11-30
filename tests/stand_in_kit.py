"""A stand-in workflow kit: a parallel map of provider calls over the `claude`, `codex` and `agy` externs, then one
serial `claude` call, run through the public command line on a closed PATH.

`build_kit(root, clis)` writes `root/ws` (the workflow, manifests, inputs) and `root/bin` (one stand-in script
installed as `claude`, `codex` and `agy`). Item `i` of the map runs in `ws/reviews/item<i>` with the CLI `clis[i]`;
the serial call runs in `ws` and is named `serial`. `Kit.plan({name: mode})` selects each call's behavior; the plan
file is read at every launch, so a test can change it before `resume`. Modes:

- `ok` (default): write `reviews/<name>.md` and the result bundle naming it, exit 0;
- `fail`: print to stderr and exit 3;
- `missing`: write a result bundle naming `reviews/<name>-missing.md`, which it does not create, and exit 0;
- `block`: wait until `Kit.release(name)`, then succeed;
- `lines`: print two stdout lines, then block as above;
- `replay`: print the bytes `Kit.stream(name, data)` stored (a captured transport stream), then block as above;
- `descendant`: start a child that inherits stdout and stderr and outlives the leader (it waits for the same release,
  at most 60 s), then block as above;
- `stubborn`: as `descendant`, with the leader and the descendant ignoring SIGTERM (only SIGKILL ends them);
- `interrupt`: send SIGINT to its parent (the process running the orchestrator, for an in-process `main()`),
  then block.

Every launch writes `kit/started-<name>` (its pid) after reading stdin to EOF and after starting its descendant, so `Kit.wait_started(name)` proves the
call is running; `Kit.attempt_dir(name)` is the attempt directory of its latest launch. `start_cli(kit, *args)` starts `python -m orchestrator ARGS` in `ws` with `closed_path(bin)` and
returns the process; `resume_args(stderr)` reads the run's `resume` line back. `call_processes(kit)` lists the pids whose environment carries a result locator under `ws`
(the scan `orchestrator/workflow/evaluated/attempt_processes.py` uses); `kill_processes_under(workspace)` ends
those a killed run left under any workspace (a command's workspace-relative locator too).
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.agent_session_shims import closed_path

REPO = Path(__file__).parents[1]
CLIS = ("claude", "codex", "agy")
TEMPLATES = {"claude": "claude_unrestricted_workspace", "codex": "codex_unrestricted_workspace", "agy": "agy"}

WORKFLOW = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defrecord Item (dir String) (cli String))
  (defworkflow run ((task String) (items List[Item])) -> Report
    (let* ((reports
             (list/map-effect ((r items)) :max 8 :parallel 4 :workspace r.dir
               (if (= r.cli "claude")
                 (provider-result providers.claude :prompt prompts.item :inputs (task r.dir)
                   :model "stand-in" :effort "low" :returns Report{timeout})
                 (if (= r.cli "codex")
                   (provider-result providers.codex :prompt prompts.item :inputs (task r.dir)
                     :model "stand-in" :effort "low" :returns Report{timeout})
                   (provider-result providers.agy :prompt prompts.item :inputs (task r.dir)
                     :model "stand-in" :effort "low" :returns Report{timeout}))))))
      (provider-result providers.claude :prompt prompts.serial :inputs (task reports)
        :model "stand-in" :effort "low" :returns Report{timeout}))))
'''

STAND_IN = r'''import json, os, signal, subprocess, sys, time
from pathlib import Path
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
name = "serial" if Path.cwd() == root else Path.cwd().name
kit = Path(os.environ["STAND_IN_KIT"])
mode = json.loads((kit / "plan.json").read_text()).get(name, "ok")
sys.stdin.read()
release = kit / f"release-{name}"
def wait_release(limit):
    deadline = time.monotonic() + limit
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
if mode == "stubborn":      # the leader and its descendant (which inherits the disposition) ignore SIGTERM
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = None
if mode in {"descendant", "stubborn"}:
    child = subprocess.Popen([sys.executable, "-c", "import sys, time\n"
        "from pathlib import Path\n"
        "deadline = time.monotonic() + 60\n"
        "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline: time.sleep(0.05)", str(release)])
(kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
(kit / f"started-{name}").write_text(str(os.getpid()))      # after the descendant exists
if mode == "interrupt":     # an in-process caller's Ctrl-C: SIGINT to the process that runs the orchestrator
    os.kill(os.getppid(), signal.SIGINT)
if mode == "fail":
    print(f"{name}: stand-in failure", file=sys.stderr, flush=True)
    sys.exit(3)
if mode == "lines":
    print(f"{name}: line one", flush=True)
    print(f"{name}: line two", flush=True)
if mode == "replay":
    sys.stdout.buffer.write((kit / f"stream-{name}").read_bytes())
    sys.stdout.flush()
if mode in {"block", "lines", "replay", "descendant", "stubborn", "interrupt"}:
    wait_release(3600)
if child is not None:
    child.wait()
if mode == "missing":
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(f"reviews/{name}-missing.md"))
    sys.exit(0)
report = Path("reviews") / f"{name}.md"
(root / report).write_text(f"{name} done\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(report)))
'''


@dataclass(frozen=True)
class Kit:
    root: Path

    @property
    def ws(self) -> Path:
        return self.root / "ws"

    @property
    def bin(self) -> Path:
        return self.root / "bin"

    @property
    def control(self) -> Path:
        return self.root / "kit"

    def plan(self, modes: dict[str, str]) -> None:
        (self.control / "plan.json").write_text(json.dumps(modes), encoding="utf-8")

    def stream(self, name: str, data: bytes) -> None:
        (self.control / f"stream-{name}").write_bytes(data)

    def release(self, name: str) -> None:
        (self.control / f"release-{name}").write_text("", encoding="utf-8")

    def wait_started(self, *names: str, process: subprocess.Popen | None = None, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while not all((self.control / f"started-{name}").exists() for name in names):
            if process is not None and process.poll() is not None:
                raise AssertionError(f"the run exited {process.returncode} before {names} started")
            if time.monotonic() > deadline:
                raise AssertionError(f"{names} did not start within {timeout} s")
            time.sleep(0.05)

    def attempt_dir(self, name: str) -> Path:
        """The attempt directory of the latest launch of `name` (the directory of its result locator)."""
        return Path((self.control / f"attempt-{name}").read_text()).parent

    def forget_starts(self) -> None:
        for marker in self.control.glob("started-*"):
            marker.unlink()


def build_kit(root: Path, clis: tuple[str, ...] = CLIS, *, metered: bool = False, plain: bool = False,
              timeout_sec: int | None = None) -> Kit:
    """The kit under `root`. Every extern binds the bare built-in name, which launches its metered twin (design M1);
    `metered` binds the explicit `<template>_metered` name, `plain` the unmetered `<template>_plain`."""
    kit = Kit(root)
    for directory in (kit.bin, kit.control, kit.ws / "reviews"):
        directory.mkdir(parents=True, exist_ok=True)
    for cli in CLIS:
        (kit.bin / cli).write_text(f"#!{sys.executable}\n" + STAND_IN, encoding="utf-8")
        (kit.bin / cli).chmod(0o700)
    items = [{"dir": f"reviews/item{index}", "cli": cli} for index, cli in enumerate(clis)]
    for item in items:
        (kit.ws / item["dir"]).mkdir()
    timeout = "" if timeout_sec is None else f" :timeout-sec {timeout_sec}"
    (kit.ws / "main.orc").write_text(WORKFLOW.replace("{timeout}", timeout), encoding="utf-8")
    suffix = "_metered" if metered else "_plain" if plain else ""
    (kit.ws / "providers.json").write_text(json.dumps(
        {f"providers.{cli}": TEMPLATES[cli] + suffix for cli in CLIS}), encoding="utf-8")
    (kit.ws / "prompts.json").write_text(json.dumps(
        {"prompts.item": {"asset_file": "item.md"}, "prompts.serial": {"asset_file": "serial.md"}}), encoding="utf-8")
    (kit.ws / "item.md").write_text("Review one item.\n", encoding="utf-8")
    (kit.ws / "serial.md").write_text("Combine the reviews.\n", encoding="utf-8")
    (kit.ws / "inputs.json").write_text(json.dumps({"task": "stand-in", "items": items}), encoding="utf-8")
    kit.plan({})
    return kit


def start_cli(kit: Kit, *arguments: str, stdin=subprocess.DEVNULL) -> subprocess.Popen:
    """`python -m orchestrator ARGUMENTS` in the kit's workspace, on a PATH that reaches only the stand-ins."""
    env = {**os.environ, "PATH": closed_path(kit.bin), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
           "STAND_IN_KIT": str(kit.control)}
    return subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=kit.ws, env=env,
                            stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


RUN = ("run", "main.orc", "--input-file", "inputs.json")


def resume_lines(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if line.split(None, 1)[:1] == ["resume"]]


def resume_args(stderr: str) -> list[str]:
    """The arguments after the launcher in the one `resume` line of `stderr`: `resume RUN_ID [...]`."""
    (line,) = resume_lines(stderr)
    words = line.split()[1:]
    return words[words.index("resume"):]


def call_processes(kit: Kit) -> list[int]:
    """Live pids (not zombies) whose ORCHESTRATOR_OUTPUT_BUNDLE_PATH lies under the kit's workspace."""
    return processes_under(kit.ws)


def processes_under(workspace: Path) -> list[int]:
    """Live pids (not zombies) whose ORCHESTRATOR_OUTPUT_BUNDLE_PATH lies under `workspace`: an absolute locator
    there (a provider call's), or the workspace-relative `.orchestrate/runs/<run id>/effects/...` of a run of
    `workspace/.orchestrate/runs` (a command's, as `commands.launch_command` sets it)."""
    variable = b"ORCHESTRATOR_OUTPUT_BUNDLE_PATH="
    needle = variable + str(workspace).encode() + b"/"
    runs = [variable + f".orchestrate/runs/{run.name}/effects/".encode()
            for run in (workspace / ".orchestrate" / "runs").glob("*")]
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            variables = (entry / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(value.startswith((needle, *runs)) for value in variables):
            found.append(int(entry.name))
    return found


def kill_processes_under(workspace: Path, timeout: float = 10) -> list[int]:
    """SIGKILL the calls a killed run under `workspace` left running (a call runs in its own process group, so
    killing the run's group does not reach it); the pids still alive after `timeout` seconds (empty once ended)."""
    for pid in processes_under(workspace):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + timeout
    while (alive := processes_under(workspace)) and time.monotonic() < deadline:
        time.sleep(0.1)
    return alive


def kill_call_processes(kit: Kit) -> None:
    """Test teardown: SIGKILL whatever a failed test left running."""
    kill_processes_under(kit.ws, timeout=0)


def wait_no_call_processes(kit: Kit, timeout: float = 10) -> list[int]:
    """The call processes still alive after `timeout` seconds (empty once they have all ended)."""
    deadline = time.monotonic() + timeout
    while (alive := call_processes(kit)) and time.monotonic() < deadline:
        time.sleep(0.1)
    return alive
