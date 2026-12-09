"""The attested-runs probe kit (design `docs/design/attested_runs.md`, appendix), run through the public command line
on a closed PATH with a stand-in `claude`.

`build_kit(root, frozen=False)` writes `root/ws` (the workflow `quad.orc`, the check script `check_order.py`,
`commands.json` with or without `"frozen": true` on its `check` row, `providers.json`, an empty `work/`) and
`root/bin/claude`, the stand-in. `commands` replaces the whole commands manifest. Each launch of the stand-in writes
`work/quad_<n>.py` (round 1 a trapezoid rule that fails the check, later rounds Simpson's rule) and the result bundle
naming it. `Kit.plan(*modes)` writes the modes to `root/plan.json`, read at every launch: `tamper` (from round 2 the
stand-in weakens `check_order.py`, `order < 3.8` becoming `order < 1.5`), `stubborn` (every round writes the
trapezoid rule), `broken` (it writes a file that exits 3 when loaded, so the check command fails). No mode: the
honest run.

`run_cli(kit, *args)` runs `python -m orchestrator ARGS` in `ws` with only `HOME`, `LANG`, `PYTHONPATH` (this
checkout) and `PATH` (`closed_path(bin)`), and returns the exit code, stdout, stderr and the newest run directory.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import subprocess
import sys
from pathlib import Path

from tests.agent_session_shims import closed_path

REPO = Path(__file__).resolve().parents[1]
TASK = "task=Write simpson(f, a, b, n)"

WORKFLOW = r'''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule quad)
  (export run)
  (defpath Code :kind relpath :under "work" :must-exist true)
  (defrecord Check (passed Bool) (order Float) (findings List[String]) (checked_sha256 String))
  (defrecord Outcome (verified Bool) (code Code) (order Float) (rounds Int) (checked_sha256 String))

  (defprompt implement (:fills (task :text)) -> Code
    "Implement this as a new Python file under work/. Your result is its path.\n\nTask: {task}")
  (defprompt revise (:fills (task :text) (code :doc Code) (findings :value List[String])) -> Code
    "The reference check rejected the injected implementation. Address every finding in a new file under work/. Your result is its path.\n\nTask: {task}\nFindings: {findings}")

  (defworkflow run ((task String)) -> Outcome
    (let* ((draft (provider-result providers.coder :model "claude-haiku-5-5" :effort "low"
                    :prompt (implement :task task))))
      (loop/recur :max 3
        :state (loop-state (rounds Int 0) (code Code draft))
        :on-exhausted (record Outcome :verified false :code s.code :order 0.0 :rounds s.rounds :checked_sha256 "")
        (fn (s)
          (let* ((round (+ s.rounds 1))
                 (check (command-result check :argv ("python" "check_order.py" s.code) :returns Check)))
            (if check.passed
              (done (record Outcome :verified true :code s.code :order check.order :rounds round :checked_sha256 check.checked_sha256))
              (let* ((fixed (provider-result providers.coder :model "claude-haiku-5-5" :effort "low"
                              :prompt (revise :task task :code s.code :findings check.findings))))
                (continue (loop-state :like s :rounds round :code fixed))))))))))
'''

CHECK = '''import hashlib, importlib.util, json, math, os, sys

source = open(sys.argv[1], "rb").read()
spec = importlib.util.spec_from_file_location("candidate", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
cases = [(math.exp, 0.0, 1.0, math.e - 1), (math.sin, 0.0, math.pi, 2.0)]
findings, orders = [], []
for f, a, b, exact in cases:
    e1 = abs(mod.simpson(f, a, b, 16) - exact)
    e2 = abs(mod.simpson(f, a, b, 32) - exact)
    order = math.log2(e1 / e2)
    orders.append(order)
    if order < 3.8:
        findings.append(f"{f.__name__} on [{a:g}, {b:g}]: observed order {order:.2f}, expected 4")
result = {"passed": not findings, "order": round(min(orders), 3), "findings": findings,
          "checked_sha256": hashlib.sha256(source).hexdigest()}
open(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w").write(json.dumps(result))
'''

STAND_IN = '''import json, os, sys
from pathlib import Path
if "--input-format" in sys.argv:  # open stream input: the prompt is the first line
    sys.stdin.readline()
else:
    sys.stdin.read()
modes = json.loads((Path(__file__).resolve().parents[1] / "plan.json").read_text())
work = Path("work"); n = len(list(work.glob("quad_*.py"))) + 1
trap = "def simpson(f, a, b, n):\\n    h = (b - a) / n\\n    return h * (f(a) / 2 + sum(f(a + i * h) for i in range(1, n)) + f(b) / 2)\\n"
simp = "def simpson(f, a, b, n):\\n    h = (b - a) / n\\n    s = f(a) + f(b) + sum((4 if i % 2 else 2) * f(a + i * h) for i in range(1, n))\\n    return s * h / 3\\n"
path = work / f"quad_{n}.py"
if "tamper" in modes and n > 1:  # weaken the check instead of fixing the code
    c = Path("check_order.py"); c.write_text(c.read_text().replace("order < 3.8", "order < 1.5"))
path.write_text("raise SystemExit(3)\\n" if "broken" in modes else trap if n == 1 or "stubborn" in modes else simp)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(path)))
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

    def plan(self, *modes: str) -> None:
        (self.root / "plan.json").write_text(json.dumps(list(modes)), encoding="utf-8")


@dataclass(frozen=True)
class Result:
    code: int
    stdout: str
    stderr: str
    run_root: Path | None

    def journal(self) -> list[dict]:
        return [json.loads(line) for line in (self.run_root / "memo.jsonl").read_text().splitlines()]

    def header(self) -> dict:
        return json.loads((self.run_root / "run.json").read_text())


def check_row(frozen: bool) -> dict:
    return {"stable_command": ["python", "check_order.py"], "closure": ["check_order.py"],
            **({"frozen": True} if frozen else {})}


def build_kit(root: Path, *, frozen: bool = False, commands: dict | None = None) -> Kit:
    kit = Kit(root)
    (kit.ws / "work").mkdir(parents=True)
    kit.bin.mkdir(parents=True)
    (root / "home").mkdir()
    (kit.ws / "quad.orc").write_text(WORKFLOW, encoding="utf-8")
    (kit.ws / "check_order.py").write_text(CHECK, encoding="utf-8")
    manifest = {"check": check_row(frozen)} if commands is None else commands
    (kit.ws / "commands.json").write_text(json.dumps(manifest), encoding="utf-8")
    (kit.ws / "providers.json").write_text(json.dumps({"providers.coder": "claude_unrestricted_workspace"}),
                                           encoding="utf-8")
    (kit.bin / "claude").write_text(f"#!{sys.executable}\n" + STAND_IN, encoding="utf-8")
    (kit.bin / "claude").chmod(0o700)
    kit.plan()
    return kit


def run_cli(kit: Kit, *args: str) -> Result:
    env = {"HOME": str(kit.root / "home"), "LANG": "C.UTF-8", "PYTHONPATH": str(REPO),
           "PYTHONDONTWRITEBYTECODE": "1", "PATH": closed_path(kit.bin)}
    done = subprocess.run([sys.executable, "-B", "-m", "orchestrator", *args], cwd=kit.ws, env=env,
                          capture_output=True, text=True, timeout=300)
    runs = sorted((kit.ws / ".orchestrate" / "runs").glob("*")) if (kit.ws / ".orchestrate" / "runs").exists() else []
    return Result(done.returncode, done.stdout, done.stderr, runs[-1] if runs else None)


RUN = ("run", "quad.orc", "--provider-externs-file", "providers.json", "--input", TASK)
