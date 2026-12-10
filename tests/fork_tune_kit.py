"""The fork-and-tune fixture: a pipeline of three provider sites and a check, run on stand-ins on a closed PATH.

`build(root)` writes `root/ws` (the program `pipe.orc`, its manifests, prompts, inputs, the check script and the file
`src/app.txt` holding `todo`) and `root/bin` (one stand-in installed as `claude` and `codex`). The pipeline `PIPE`:

- `plan`, `change`, `docs`: provider sites on `providers.claude` at `claude-sonnet-5-5` effort `high`;
- `report`: the command `python check.py`, whose result `Check` has the `Bool` field `passed` (true when
  `src/app.txt` holds `correct`);
- the value: `DONE` with the docs summary when the check passed, else `FAILED` with its excerpt.

The stand-in finds its role by the marker `ROLE=<role>` in its prompt (read from stdin) and its model by `--model`.
At `change` it writes `correct` to `src/app.txt`, at `docs` it writes `docs.md`, at `plan` `plan.md`. A flaw per
model and role comes from `kit/flaws.json` (`Kit.flaws({model: {role: flaw}})`): `nothing` (write no file), `wrong`
(write `wrong` where the step writes `correct`), `break` (at `docs`: also overwrite `src/app.txt` with `broken`),
`rewrite_plan_prompt` (also rewrite the prompt `plan` read), `flaky` (`break` on every call after the first of that
role, counted in `kit/`), `mark` (write `cheap` where the step writes its role) and `wrong_if_marked` (`wrong` when
`plan.md` holds `cheap`): a cheap planner and a cheap coder that pass alone and fail together.
`Kit.tokens({role: (input, output)})` overrides the token counts per role.
With `--output-format stream-json` (Claude) or `--json` (Codex) it prints that vendor's transport with fixed token
counts per model (`TOKENS`), so every attempt is priced from the packaged table. A call launched with its input kept
open (`--input-format`, `run` without `--no-chat`) answers its first input line as one turn. Every launch appends
`{tool, role, model, effort, cwd}` to `kit/calls.jsonl`.

Variants of `PIPE` for the fork's cases: `LOOP` (the coding site `round` inside a loop the run passes twice),
`REPAIR` (a provider site `repair` reached only when the check fails), `INPUT_MODEL` (the coding step's model is the
input `model`), `SHARED` (one model literal in a procedure that two sites call), `PARALLEL` (the coding step in a
parallel map). For `tune`'s check: `RENAMED` (the check site `gate`, its record `Verdict`), `TWO_CHECKS` (a
second check site `again`), `NO_CHECK` (no command site). `build(..., linked=True)` writes `link.txt`, holding the absolute path of `src/app.txt`, and a check
that reads the app through it; `build(..., outside=True)` puts `pipe.orc` outside the workspace, in `root/source`.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.agent_session_shims import closed_path

REPO = Path(__file__).parents[1]
PARENT_MODEL = "claude-sonnet-5-5"

PIPE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule pipe) (export run)
  (defrecord Note (summary String))
  (defrecord Check (passed Bool) (excerpt String))
  (defunion Outcome (DONE (summary String)) (FAILED (excerpt String)))
  (defworkflow run ((task String)) -> Outcome
    (let* ((plan (provider-result providers.claude :prompt prompts.plan :inputs (task)
                   :model "claude-sonnet-5-5" :effort "high" :returns Note))
           (change (provider-result providers.claude :prompt prompts.change :inputs (task plan)
                     :model "claude-sonnet-5-5" :effort "high" :returns Note))
           (docs (provider-result providers.claude :prompt prompts.docs :inputs (task change)
                   :model "claude-sonnet-5-5" :effort "high" :returns Note))
           (report (command-result check :argv ("python" "check.py") :returns Check)))
      (if report.passed
        (variant Outcome DONE :summary docs.summary)
        (variant Outcome FAILED :excerpt report.excerpt)))))
'''

CHECK = '''import json, os
from pathlib import Path
text = Path("src/app.txt").read_text()
passed = text == "correct\\n"
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(
    {"passed": passed, "excerpt": "src/app.txt is right" if passed else "src/app.txt is wrong"}))
'''

CHANGE = '''           (change (provider-result providers.claude :prompt prompts.change :inputs (task plan)
                     :model "claude-sonnet-5-5" :effort "high" :returns Note))'''
LOOP = PIPE.replace(CHANGE, '''           (change (loop/recur ((n 0)) :max 2 :on-exhausted n
                     (let* ((round (provider-result providers.claude :prompt prompts.change :inputs (task n)
                                     :model "claude-sonnet-5-5" :effort "high" :returns Note)))
                       (if (>= n 1) (done (+ n 1)) (continue (+ n 1))))))''')
REPAIR = PIPE.replace('''        (variant Outcome FAILED :excerpt report.excerpt)''', '''        (let* ((repair (provider-result providers.claude :prompt prompts.change :inputs (task)
                         :model "claude-sonnet-5-5" :effort "high" :returns Note)))
          (variant Outcome FAILED :excerpt report.excerpt))''')
INPUT_MODEL = PIPE.replace("((task String))", '((task String) (model String :default "claude-sonnet-5-5"))').replace(
    CHANGE, CHANGE.replace(':model "claude-sonnet-5-5"', ":model model"))
SHARED = PIPE.replace("  (defworkflow run", '''  (defproc coded ((task String)) -> Note
    (provider-result providers.claude :prompt prompts.change :inputs (task)
      :model "claude-sonnet-5-5" :effort "high" :returns Note))
  (defworkflow run''').replace(CHANGE, '''           (change (coded task))
           (again (coded task))''')
PARALLEL = PIPE.replace(CHANGE, '''           (change (list/map-effect ((part (list "a" "b"))) :max 2 :parallel 2
                     :workspace (string/concat "parts/" part)
                     (provider-result providers.claude :prompt prompts.change :inputs (task part)
                       :model "claude-sonnet-5-5" :effort "high" :returns Note)))''')

RENAMED = PIPE.replace("Check", "Verdict").replace("(report ", "(gate ").replace("report.", "gate.")
TWO_CHECKS = PIPE.replace('''           (report (command-result check :argv ("python" "check.py") :returns Check)))''',
                          '''           (report (command-result check :argv ("python" "check.py") :returns Check))
           (again (command-result check :argv ("python" "check.py") :returns Check)))''')
NO_CHECK = PIPE.replace('''
           (report (command-result check :argv ("python" "check.py") :returns Check)))
      (if report.passed
        (variant Outcome DONE :summary docs.summary)
        (variant Outcome FAILED :excerpt report.excerpt)))))''', ''')
      (variant Outcome DONE :summary docs.summary))))''')

CHECK_LINKED = CHECK.replace('Path("src/app.txt").read_text()', 'Path(Path("link.txt").read_text().strip()).read_text()')

# (input, output) tokens a stand-in reports per call, by model.
TOKENS = {"claude-sonnet-5-5": (1000, 200), "claude-haiku-5-5": (1000, 200), "gpt-6-luna": (1000, 200)}

STAND_IN = r'''import json, os, re, sys
from pathlib import Path
argv, tool = sys.argv[1:], Path(sys.argv[0]).name
kit = Path(os.environ["FORK_TUNE_KIT"])
prompt = sys.stdin.readline() if "--input-format" in argv else sys.stdin.read()   # open input: the first turn
role = re.search(r"ROLE=(\w+)", prompt).group(1)
model = argv[argv.index("--model") + 1] if "--model" in argv else None
effort = (argv[argv.index("--effort") + 1] if "--effort" in argv else
          next((a.split("=", 1)[1] for a in argv if a.startswith("model_reasoning_effort=")), None))
with (kit / "calls.jsonl").open("a") as log:
    log.write(json.dumps({"tool": tool, "role": role, "model": model, "effort": effort, "cwd": os.getcwd()}) + "\n")
flaw = json.loads((kit / "flaws.json").read_text()).get(model, {}).get(role)
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
writes = {"plan": "plan.md", "change": "src/app.txt", "docs": "docs.md"}
seen = kit / f"seen-{role}"
if flaw == "flaky":
    flaw = "break" if seen.exists() else None
    seen.write_text("")
if flaw == "wrong_if_marked":
    flaw = "wrong" if (root / "plan.md").exists() and (root / "plan.md").read_text() == "cheap\n" else None
if flaw != "nothing":
    text = "correct\n" if role == "change" else role + "\n"
    (root / writes[role]).write_text("wrong\n" if flaw == "wrong" else "cheap\n" if flaw == "mark" else text)
if flaw == "rewrite_plan_prompt":       # a later step rewrites a file an earlier step's input bound
    (root / "prompts/plan.md").write_text("ROLE=plan\nrewritten\n")
if flaw == "break":
    (root / "src/app.txt").write_text("broken\n")
tokens_in, tokens_out = TOKENS.get(model, (1000, 200))
if (kit / "tokens.json").exists():
    tokens_in, tokens_out = json.loads((kit / "tokens.json").read_text()).get(role, (tokens_in, tokens_out))
def line(row):
    sys.stdout.write(json.dumps(row) + "\n")
if tool == "claude" and "stream-json" in argv:
    sid = "00000000-0000-4000-8000-0000000000f1"
    line({"type": "system", "subtype": "init", "session_id": sid})
    line({"type": "assistant", "session_id": sid, "message": {"id": "msg_0", "model": model,
          "content": [{"type": "text", "text": role}], "usage": {"input_tokens": tokens_in,
          "output_tokens": tokens_out, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}})
    line({"type": "result", "subtype": "success", "is_error": False, "result": role, "session_id": sid,
          "modelUsage": {model: {"inputTokens": tokens_in, "outputTokens": tokens_out,
          "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}})
elif tool == "codex" and "--json" in argv:
    line({"type": "thread.started", "thread_id": "00000000-0000-4000-8000-0000000000f2"})
    line({"type": "turn.started"})
    line({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": role}})
    line({"type": "turn.completed", "usage": {"input_tokens": tokens_in, "cached_input_tokens": 0,
          "cache_write_input_tokens": 0, "output_tokens": tokens_out, "reasoning_output_tokens": 0}})
else:
    sys.stdout.write(role + "\n")
sys.stdout.flush()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"summary": f"{role} by {model}"}))
'''

SITE = "workflow:pipe::run / {}"
MANIFESTS = ("--provider-externs-file", "providers.json", "--prompt-externs-file", "prompts.json",
             "--command-boundaries-file", "commands.json", "--input-file", "inputs.json")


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

    def flaws(self, flaws: dict[str, dict[str, str]]) -> None:
        (self.control / "flaws.json").write_text(json.dumps(flaws), encoding="utf-8")

    def stand_in(self, old: str, new: str, *more: str) -> None:
        """Install the stand-in with `old` replaced by `new` (once), and each further `old, new` pair of `more`, as
        `claude` and `codex`: a behaviour one test needs and the kit's stand-in lacks."""
        body, pairs = STAND_IN, [(old, new), *zip(more[::2], more[1::2])]
        for before, after in pairs:
            assert before in body
            body = body.replace(before, after, 1)
        for cli in ("claude", "codex"):
            (self.bin / cli).write_text(f"#!{sys.executable}\nTOKENS = {TOKENS!r}\n" + body, encoding="utf-8")

    def tokens(self, tokens: dict[str, tuple[int, int]]) -> None:
        (self.control / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")

    def calls(self) -> list[dict]:
        path = self.control / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def env(self) -> dict[str, str]:
        return {**os.environ, "PATH": closed_path(self.bin), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
                "FORK_TUNE_KIT": str(self.control)}

    def orc(self, *argv: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        """`python -m orchestrator ARGV` in `cwd` (default: the workspace), on the stand-ins' closed PATH."""
        return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *argv], cwd=cwd or self.ws, env=self.env(),
                              capture_output=True, text=True, check=False, timeout=180)

    @property
    def source(self) -> Path:
        """The program: `ws/pipe.orc`, or `source/pipe.orc` for a kit built with `outside=True`."""
        inside = self.ws / "pipe.orc"
        return inside if inside.exists() else self.root / "source" / "pipe.orc"

    def run(self, *extra: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return self.orc("run", str(self.source), "--no-chat", *MANIFESTS, *extra, cwd=cwd)

    def run_ids(self, workspace: Path | None = None) -> list[str]:
        runs = (workspace or self.ws) / ".orchestrate" / "runs"
        return sorted(path.name for path in runs.iterdir()) if runs.is_dir() else []


def build(root: Path, source: str = PIPE, *, linked: bool = False, outside: bool = False) -> Kit:
    kit = Kit(root)
    for directory in (kit.bin, kit.control, kit.ws / "src", kit.ws / "prompts", root / "source",
                      kit.ws / "parts" / "a", kit.ws / "parts" / "b"):
        directory.mkdir(parents=True, exist_ok=True)
    for cli in ("claude", "codex"):
        (kit.bin / cli).write_text(f"#!{sys.executable}\nTOKENS = {TOKENS!r}\n" + STAND_IN, encoding="utf-8")
        (kit.bin / cli).chmod(0o700)
    ws = kit.ws
    (root / "source" if outside else ws).joinpath("pipe.orc").write_text(source, encoding="utf-8")
    (ws / "check.py").write_text(CHECK_LINKED if linked else CHECK, encoding="utf-8")
    if linked:
        (ws / "link.txt").write_text(str(ws / "src" / "app.txt") + "\n", encoding="utf-8")
    (ws / "src" / "app.txt").write_text("todo\n", encoding="utf-8")
    (ws / "providers.json").write_text(json.dumps({"providers.claude": "claude_unrestricted_workspace",
                                                   "providers.codex": "codex_unrestricted_workspace"}))
    (ws / "prompts.json").write_text(json.dumps({f"prompts.{role}": {"asset_file": f"prompts/{role}.md"}
                                                 for role in ("plan", "change", "docs")}))
    (root / "source" / "prompts").mkdir()
    for role in ("plan", "change", "docs"):     # beside the program, where an outside program looks for them too
        for base in (ws, root / "source"):
            (base / "prompts" / f"{role}.md").write_text(f"ROLE={role}\nDo the {role} step.\n", encoding="utf-8")
    (ws / "commands.json").write_text(json.dumps({"check": {"stable_command": ["python", "check.py"],
                                                            "closure": ["check.py"]}}))
    (ws / "inputs.json").write_text(json.dumps({"task": "make the app"}))
    kit.flaws({})
    return kit


def outcome(result: subprocess.CompletedProcess[str], workspace: Path) -> str | None:
    """The variant of the run's terminal value in `workspace` (one run there), or None without a completed one."""
    (memo,) = workspace.glob(".orchestrate/runs/*/memo.jsonl")
    rows = [json.loads(line) for line in memo.read_text().splitlines()]
    terminal = rows[-1] if rows and rows[-1]["record"] == "terminal" else None
    return None if terminal is None or terminal["outcome"] != "completed" else terminal["value"]["variant"]


def tree_digest(path: Path) -> str:
    """A digest of every entry under `path`: relative name, kind, mode, and content or link target."""
    digest = hashlib.sha256()
    for entry in sorted(path.rglob("*")):
        info = entry.lstat()
        digest.update(f"{entry.relative_to(path)}\0{info.st_mode}\0".encode())
        if entry.is_symlink():
            digest.update(os.readlink(entry).encode())
        elif entry.is_file():
            digest.update(entry.read_bytes())
    return digest.hexdigest()


# At `docs`, while `kit/sleep` exists, the stand-in marks `kit/started-docs` and sleeps: a step to stop a run in.
SLEEPY = '''if role == "docs" and (kit / "sleep").exists():
    import time
    (kit / "started-docs").write_text("")
    time.sleep(20)
if flaw == "break":'''


def in_another_namespace_at(path: Path) -> list[int]:
    """Pids of processes whose working directory is `path` in a mount namespace other than this one."""
    mine, found = os.readlink("/proc/self/ns/mnt"), []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if os.readlink(entry / "cwd") == str(path) and os.readlink(entry / "ns" / "mnt") != mine:
                    found.append(int(entry.name))
            except OSError:
                continue
    return found


def wait_for(path: Path, process: subprocess.Popen, what: str) -> None:
    deadline = time.monotonic() + 120
    while not path.exists():
        assert time.monotonic() < deadline and process.poll() is None, f"{what} did not start"
        time.sleep(0.1)
