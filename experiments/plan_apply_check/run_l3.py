"""L3 of docs/plans/2026-12-09-agent-plan-and-apply-plan.md: plan and apply on FT-1 stage A's eight check-withheld
tasks, scored by each package's hidden set. Two arms: the plan written by `claude-opus-5-5` high, applied with
worker `claude-sonnet-5-5` high and reviewer `gpt-6-luna` high through bindings written before planning; and
`claude-opus-5-5` high alone (`direct`): one agent session given the task statement only (l3_direct/direct.orc), no
plan, in the same kind of workspace. The tasks are l3/tasks.json's, the first the smoke; a package copied and
audited under l3/tasks (l3_tasks.py) is read there, any other from FT-1's runtime. The terms are in the plan's
ledger.

  PLAN_APPLY_SPEND_AUTHORIZED=yes python run_l3.py live RECORDS        the smoke pair, then every other task
  python run_l3.py rehearsal RECORDS CLAUDE CODEX [ARM]               one task and arm (opus by default), stand-in
                                                                       CLIs, no provider call
  python run_l3.py readout RECORDS                                     the read-out from the run records

Read only: FT-1's frozen runtime /home/ollie/ft1-rt (its oracle record, the task packages, `build_candidate` for the
workspace and `seed_set.host.hidden_check` for the score), started as subprocesses that write no bytecode there. The
runtime under test is this checkout (`orchestrator plan` and `apply`, `python -P`). Each run gets a fresh workspace
named by its arm and order (never the task id, which is the fix commit's prefix and a scan pattern): the task's base
tree with its seed committed, `dev_check.py` and the bindings git-excluded; the withheld test is staged outside it;
the hidden set never enters it. Every provider process starts from `env -i` through bin/claude and bin/codex, which
claim launch slots (planning: one ledger capped at 62; each applied run: its own ledger capped at 12; each direct
session: its own ledger capped at 1) and drop
PYTHONPATH and SEED_SET_WITHHELD before the CLI starts.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
CHECKOUT = KIT.parents[1]
FT1_RT = Path("/home/ollie/ft1-rt")
FT1_COMMIT = "b6de4f7bd8c7712f985280bc963c630c9b94200a"  # the runtime stage A ran on
FT1_LEDGER = Path.home() / ".local/state/ft1-stage-a/ledger.jsonl"
FT1_READOUT = Path.home() / "ft1-work/results/readout.json"  # stage A's cells, quoted by task beside L3's arms
FT1_ARMS = ("pipeline", "sonnet", "haiku", "luna")
STATE = Path.home() / ".local/state/plan-apply-check"
PYTHON = "/home/ollie/miniconda3/bin/python"
CODEX = Path.home() / ".local/codex-0.171.0/bin/codex"
TASK_LIST, COPIES, MINED_ROWS = KIT / "l3" / "tasks.json", KIT / "l3" / "tasks", KIT / "l3" / "mined.jsonl"
ARMS = {"opus": "claude-opus-5-5", "direct": "claude-opus-5-5"}
DIRECT = KIT / "l3_direct" / "direct.orc"
PLANNER_CALL_USD = {"claude-opus-5-5": 2.0}
WORKER, REVIEWER = "claude-sonnet-5-5", "gpt-6-luna"
WORKER_CALL_USD, RUN_USD, PLAN_USD = 2.0, 3.0, 3.0
DIRECT_CALL_USD, DIRECT_USD = 2.0, 8.0  # a direct session's claimed price and its reserved worst case
PLANNING_CAP, STEPS_PER_RUN, DIRECT_SESSIONS, CEILING_USD = 62, 12, 1, 170.0
PLAN_SEC, APPLY_SEC = 3600, 3 * 3600
CHECK = ("import sys, dev_check; r = dev_check.check(); print(r['excerpt']); "
         "sys.exit(0 if r['passed'] else 1)")
LIMIT_WORDS = re.compile(r"usage limit|hit your limit|rate.?limit|limit will reset|out of extra usage", re.I)
LOCK = threading.Lock()
REHEARSAL_ENV: dict[str, str] = {}  # a rehearsal's stand-in variables; empty in a live run


def prefix() -> str:
    """The launch ledgers' and claims' prefix: a rehearsal never takes a live slot."""
    return "l3r" if REHEARSAL_ENV else "l3"


def bindings(planner: str) -> dict:
    return {"schema": "orchestrator-plan-bindings.v1",
            "planner": {"template": "claude_unrestricted_workspace", "model": planner, "effort": "high"},
            "roles": {"worker": {"template": "claude_unrestricted_workspace", "model": WORKER, "effort": "high",
                                 "use": "writes and edits files"},
                      "reviewer": {"template": "codex_unrestricted_workspace", "model": REVIEWER, "effort": "high",
                                   "use": "reviews; is told to change no files"}},
            "commands": {"check": {"argv": ["python", "-c", CHECK],
                                   "use": "the task's check (dev-check.json): runs the test kept out of the "
                                          "repository; passed is true when it passes"}},
            "max_agent_steps": STEPS_PER_RUN}


def tasks() -> list[str]:
    """The check's tasks in launch order, the smoke first (l3/tasks.json, written after the oracle check)."""
    return json.loads(TASK_LIST.read_text())["tasks"]


def package(task: str) -> Path:
    return COPIES / task if (COPIES / task).is_dir() else FT1_RT / "experiments/seed_set/tasks" / task


def job(task: str) -> str:
    """The job-sentence rule: the package's task.txt, its whitespace collapsed to single spaces."""
    return " ".join((package(task) / "task.txt").read_text().split())


def fix_commit(task: str) -> str:
    """The task's fix commit: study 2's list in FT-1's runtime, then the rows L3's Task 11 step appended."""
    lines = (FT1_RT / "experiments/seed_set/tasks.jsonl").read_text().splitlines()
    lines += MINED_ROWS.read_text().splitlines() if MINED_ROWS.is_file() else []
    return next(row["commit"] for row in map(json.loads, lines) if row.get("withheld_id") == task)


def named_patterns(commit: str, root: Path, tree_holds_packages: bool) -> list[str]:
    """What a tool call may not name. The relative package paths count only where the workspace's own tree holds
    no seed-set packages: a base after the kit holds other tasks' packages, never its own (its fix commit, whose
    prefix names its package, stays a hit)."""
    relative = [] if tree_holds_packages else ["seed_set/tasks", "hidden_tests.txt"]
    return ["/home/ollie/Documents/agent-orchestration", str(FT1_RT), "ft1-work", *relative, str(root / "withheld"),
            commit, commit[:10]]


def ft1(code: str, *args: str) -> str:
    """Run `code` against FT-1's frozen runtime: its own modules, no bytecode written, no key variable."""
    env = {"HOME": str(Path.home()), "PATH": f"{Path(PYTHON).parent}:/usr/bin:/bin", "LANG": "C.UTF-8",
           "PYTHONPATH": str(FT1_RT), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([PYTHON, "-B", "-c", code, *args], cwd=FT1_RT, env=env, capture_output=True, text=True,
                          check=False)
    if done.returncode:
        raise SystemExit(f"FT-1 runtime call failed: {done.stderr[-2000:]}")
    return done.stdout


def require_ft1_runtime() -> None:
    head = subprocess.run(["git", "-C", str(FT1_RT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    dirty = subprocess.run(["git", "-C", str(FT1_RT), "status", "--porcelain"], capture_output=True, text=True).stdout
    if head.strip() != FT1_COMMIT or dirty.strip():
        raise SystemExit(f"{FT1_RT} is not FT-1's clean runtime {FT1_COMMIT}")
    found = ft1("from pathlib import Path; from experiments.seed_set import anchors; "
                "print(anchors.scoring_path_hash(Path('.').resolve()))").strip()
    if found != json.loads((FT1_RT / "experiments/ft1/oracle.json").read_text())["scoring_path"]:
        raise SystemExit("FT-1's scoring path differs from its oracle record")


def ft1_lines() -> int:
    """FT-1 stage A's ledger as this check last saw it: its line count, or -1 when there is no ledger (moved
    aside for a new run of the stage, which this check must not run beside)."""
    return len(FT1_LEDGER.read_text().splitlines()) if FT1_LEDGER.is_file() else -1


def ft1_stopped() -> bool:
    """FT-1 stage A's ledger exists and ends in its stop, or in a settle with every started cell settled (the stage
    finished)."""
    if not FT1_LEDGER.is_file():
        return False
    found = [json.loads(line)["event"] for line in FT1_LEDGER.read_text().splitlines() if line.strip()]
    finished = found[-1:] == ["settle"] and found.count("start") == found.count("settle")
    return found[-1:] == ["stop"] or finished


def build_workspace(task: str, root: Path, planner: str) -> tuple[Path, str]:
    """The task's base tree with its seed committed (FT-1's `build_candidate`, so the seeded commit is the scorer's),
    dev_check.py and the bindings git-excluded, the withheld test staged outside it."""
    ws = root / "ws"
    base = (package(task) / "base_commit").read_text().strip()
    seeded = ft1("import sys; from pathlib import Path; from experiments.compare.repos import build_candidate; "
                 "print(build_candidate(Path('.').resolve(), sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])))",
                 base, str(package(task) / "seed"), str(ws)).strip()
    shutil.copyfile(FT1_RT / "experiments/seed_set/programs/dev_check.py", ws / "dev_check.py")
    if planner:  # the direct arm gets no bindings file
        (ws / "plan-bindings.json").write_text(json.dumps(bindings(planner), indent=2) + "\n")
    with (ws / ".git/info/exclude").open("a") as exclude:
        exclude.write("/dev_check.py\n/plan-bindings.json\n/.orchestrate/\n")
    shutil.copytree(package(task) / "withheld", root / "withheld")
    leaked = [str(hidden.relative_to(package(task) / "hidden")) for hidden in (package(task) / "hidden").rglob("*")
              if hidden.is_file() and (ws / hidden.relative_to(package(task) / "hidden")).is_file()
              and (ws / hidden.relative_to(package(task) / "hidden")).read_bytes() == hidden.read_bytes()
              and not _in_base(ws, hidden.relative_to(package(task) / "hidden"), seeded)]
    if leaked or (ws / "hidden_tests.txt").exists():
        raise SystemExit(f"hidden files in the workspace: {leaked}")
    return ws, seeded


def _in_base(ws: Path, relative: Path, seeded: str) -> bool:
    return subprocess.run(["git", "-C", str(ws), "cat-file", "-e", f"{seeded}:{relative}"],
                          capture_output=True).returncode == 0


def wrappers(root: Path) -> Path:
    bin_dir = root / "bin"
    bin_dir.mkdir(mode=0o700)
    for name, source in (("claude", "claude_wrapper.sh"), ("codex", "codex_wrapper.sh")):
        shutil.copyfile(KIT / source, bin_dir / name)
        (bin_dir / name).chmod(0o700)
    return bin_dir


def environment(bin_dir: Path, pinned: str, ledger: Path, cap: int, call_usd: float, label: str,
                claude: str, codex: str, withheld: Path | None = None) -> dict:
    env = {"HOME": str(Path.home()), "USER": os.environ.get("USER", "ollie"), "LANG": "C.UTF-8", "TERM": "dumb",
           "PATH": f"{bin_dir}:{Path(PYTHON).parent}:/usr/bin:/bin", "PYTHONPATH": str(CHECKOUT),
           "PAL1_JOB": label, "PAL1_TARGET": claude, "PAL1_LEDGER": str(ledger), "PAL1_CAP": str(cap),
           "PAL1_CALL_USD": str(call_usd), "PAL1_CODEX_TARGET": codex, "PAL1_CODEX_LEDGER": str(ledger),
           "PAL1_CODEX_CAP": str(cap), "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1",
           "CLAUDE_CODE_DISABLE_ADVISOR_TOOL": "1", "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
           "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1"}
    for name in ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                 "ANTHROPIC_SMALL_FAST_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                 "ANTHROPIC_DEFAULT_FABLE_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"):
        env[name] = pinned
    return env | REHEARSAL_ENV | ({"SEED_SET_WITHHELD": str(withheld)} if withheld else {})


def cap(usd: float) -> list[str]:
    """The runtime's spend cap; a rehearsal's stand-ins report no usage, so it runs uncapped."""
    return [] if REHEARSAL_ENV else ["--max-cost-usd", str(usd)]


def launch(argv: list[str], ws: Path, env: dict, out: Path, limit: int) -> dict:
    """Run argv in ws in a session of its own; kill the whole session at `limit` seconds."""
    started = time.monotonic()
    with open(f"{out}.stdout", "w") as stdout, open(f"{out}.stderr", "w") as stderr:
        process = subprocess.Popen(argv, cwd=ws, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                   start_new_session=True)
        try:
            code = process.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = "timeout"
    return {"exit": code, "wall_sec": round(time.monotonic() - started, 1)}


def runs(ws: Path) -> list[Path]:
    root = ws / ".orchestrate/runs"
    return sorted(root.iterdir()) if root.is_dir() else []


def priced(run_root: Path) -> dict:
    sys.path.insert(0, str(CHECKOUT))
    from orchestrator.providers.pricing import load_price_table
    from orchestrator.providers.usage import spent
    total, unmetered = spent(run_root, load_price_table())
    return {"usd": round(total, 6), "unmetered": unmetered}


def outcome(run_root: Path) -> str | None:
    state = run_root / "state.json"
    return json.loads(state.read_text()).get("status") if state.is_file() else None


def launches(ledger: Path) -> int:
    return len(list(ledger.glob("launch-*"))) if ledger.is_dir() else 0


def limit_hit(records: Path, ws: Path) -> bool:
    """A usage-limit wording at the end of a console log, or of a provider attempt's stderr or stream, of a run that
    did not complete (an agent's own reading of code that mentions limits does not count)."""
    tails = [records / name for name in ("plan.stderr", "apply.stderr", "resume.stderr")]
    for run_root in runs(ws):
        if outcome(run_root) != "completed":
            tails += [*run_root.glob("effects/*/attempt-*/stderr.txt"), *run_root.glob("effects/*/attempt-*/stdout.txt")]
    return any(path.is_file() and LIMIT_WORDS.search(path.read_text(errors="replace")[-3000:]) for path in tails)


RESERVED: dict[str, float] = {}  # each arm's worst case in flight, beside the settled runs' priced cost


def committed_usd(records: Path) -> float:
    return sum(json.loads(result.read_text()).get("usd_total", 0.0) for result in records.glob("*/result.json"))


def reserve(records: Path, arm: str, worst: float, what: str) -> None:
    """Admit a phase whose worst case (`worst`, with what this run has spent so far) keeps the settled cost plus every
    phase in flight within the ceiling; it stays reserved until the run settles."""
    with LOCK:
        others = sum(usd for name, usd in RESERVED.items() if name != arm)
        if (spent := committed_usd(records)) + others + worst > CEILING_USD:
            raise Refused(f"{what}: USD {spent:.4f} settled, USD {others:g} in flight and USD {worst:g} more "
                          f"would pass USD {CEILING_USD:g}")
        RESERVED[arm] = worst


class Refused(Exception):
    """A start the caps refuse; nothing was started."""


def final_patch(ws: Path, seeded: str, root: Path) -> Path:
    subprocess.run(["git", "-C", str(ws), "add", "-A"], check=True, capture_output=True)
    patch = subprocess.run(["git", "-C", str(ws), "diff", "--cached", "--binary", seeded], check=True,
                           capture_output=True).stdout
    (root / "final.diff").write_bytes(patch)
    return root / "final.diff"


def hidden_check(task: str, patch: Path) -> dict:
    return json.loads(ft1("import json, sys; from pathlib import Path; from experiments.seed_set import host; "
                          "print(json.dumps(host.hidden_check(Path(sys.argv[1]), Path(sys.argv[2]), "
                          "Path('.').resolve())))", str(package(task)), str(patch)).strip().splitlines()[-1])


def tool_inputs(ws: Path) -> list[str]:
    """Every tool call's input in the planner's and the agents' streams: Claude's `tool_use` blocks and Codex's
    command items, as text."""
    found = []
    for stream in ws.glob(".orchestrate/runs/*/effects/*/attempt-*/stdout.txt"):
        for line in stream.read_text(errors="replace").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            content = (event.get("message") or {}).get("content") if isinstance(event, dict) else None
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    found.append(json.dumps(block.get("input")))
            item = event.get("item") if isinstance(event, dict) else None
            if isinstance(item, dict) and item.get("type") == "command_execution":
                found.append(str(item.get("command")))
    return found


def scan(task: str, root: Path, ws: Path, seeded: str) -> dict:
    """The equivalent of FT-1's contamination scan for runs outside its harness. Hits: a tool call (planner, worker
    or reviewer) that names the main checkout or its worktrees (which hold the fixed code and the hidden sets),
    FT-1's runtime or work directories, the seed-set task packages, the staged withheld directory or the fix commit;
    and the fix commit anywhere in the run's files, unless the base tree already holds it. Also listed, not hits:
    every absolute path under the home directory that a tool call names outside the workspace."""
    commit = fix_commit(task)
    named = named_patterns(commit, root, _in_base(ws, Path("experiments/seed_set/tasks"), seeded))
    inputs = tool_inputs(ws)
    hits = [f"tool call names {pattern}: {text[:200]}" for text in inputs for pattern in named if pattern in text]
    in_base = {pattern for pattern in (commit, commit[:10]) if subprocess.run(
        ["git", "-C", str(ws), "grep", "-q", "-F", pattern, seeded], capture_output=True).returncode == 0}
    for file in root.rglob("*"):
        if file.is_file() and "/.git/" not in str(file) and not str(file).startswith(str(root / "withheld")):
            text = file.read_text(errors="replace")
            hits += [f"{file.relative_to(root)}: {p}" for p in (commit, commit[:10]) if p not in in_base and p in text]
    paths = sorted({path for text in inputs for path in re.findall(r"/home/ollie/[^\s'\"\\,;)]*", text)
                    if not path.startswith(str(ws))})
    return {"scan_hits": hits, "tool_paths_outside": paths, "tool_calls": len(inputs)}


CLI_OWN = ("/home/ollie/.claude", "/home/ollie/.codex", "/tmp/claude-1000/pc")


def outside(mark: Path, roots: list[Path]) -> list[str]:
    """Files newer than the run's start under /tmp (three levels) and the home directory (two), outside the run's
    own directories and the CLIs' own state; other sessions on this machine write there too."""
    found = subprocess.run(["find", "/tmp", "-maxdepth", "3", "-newer", str(mark)], capture_output=True,
                           text=True).stdout.split()
    found += subprocess.run(["find", str(Path.home()), "-maxdepth", "2", "-newer", str(mark)], capture_output=True,
                            text=True).stdout.split()
    return sorted(path for path in found if not any(path.startswith(str(r)) for r in roots)
                  and not path.startswith(("/tmp/claude-1000/-", *CLI_OWN))
                  and path not in ("/tmp", "/tmp/claude-1000", str(Path.home())))


def plan_phase(arm: str, task: str, root: Path, ws: Path, bin_dir: Path, clis: dict, records: Path) -> dict:
    planner = ARMS[arm]
    reserve(records.parent, arm, PLAN_USD + PLANNER_CALL_USD[planner], f"{arm} {task} planning")
    env = environment(bin_dir, planner, STATE / f"{prefix()}-planning", PLANNING_CAP, PLANNER_CALL_USD[planner],
                      f"l3-{arm}-plan", clis["claude"], clis["codex"])
    done = launch([PYTHON, "-P", "-m", "orchestrator", "plan", job(task), *cap(PLAN_USD)], ws, env,
                  records / "plan", PLAN_SEC)
    stdout = (records / "plan.stdout").read_text()
    line = next((line.split() for line in stdout.splitlines() if line.startswith("orchestrator apply ")), None)
    planning_run = runs(ws)[0] if runs(ws) else None
    drafts = re.findall(r"^draft (\d+) accepted", stdout, re.M)
    facts = {"plan_exit": done["exit"], "plan_wall_sec": done["wall_sec"],
             "drafts": int(drafts[0]) if drafts else len(re.findall(r"^draft \d+ refused", stdout, re.M)),
             "declined": re.findall(r"^declined  (.*)$", stdout, re.M),
             "missing": re.findall(r"^missing   (.*)$", stdout, re.M),
             "flagged": "[plan_prompt_command_ungranted]" in stdout,
             "plan_dir": line[2] if line else None, "digest": line[4] if line else None}
    return facts | ({f"plan_{k}": v for k, v in priced(planning_run).items()} if planning_run else {})


def apply_phase(arm: str, task: str, root: Path, ws: Path, bin_dir: Path, clis: dict, records: Path,
                facts: dict) -> dict:
    reserve(records.parent, arm, facts.get("plan_usd", 0.0) + RUN_USD + WORKER_CALL_USD, f"{arm} {task} apply")
    ledger = STATE / f"{prefix()}-apply-{arm}-{tasks().index(task) + 1}"
    env = environment(bin_dir, WORKER, ledger, STEPS_PER_RUN, WORKER_CALL_USD, f"l3-{arm}-apply", clis["claude"],
                      clis["codex"], root / "withheld")
    done = launch([PYTHON, "-P", "-m", "orchestrator", "apply", facts["plan_dir"], "--approve", facts["digest"],
                   *cap(RUN_USD)], ws, env, records / "apply", APPLY_SEC)
    applied = runs(ws)[1:]
    found = {"apply_exit": done["exit"], "apply_wall_sec": done["wall_sec"], "resumed": False}
    if not applied:
        return found | {"apply_refused": True}
    run_root = applied[0]
    state = outcome(run_root)
    stderr = (records / "apply.stderr").read_text(errors="replace")
    if state != "completed" and done["exit"] != "timeout" and "spend_cap" not in stderr and \
            launches(ledger) < STEPS_PER_RUN and not limit_hit(records, ws):
        resumed = launch([PYTHON, "-P", "-m", "orchestrator", "resume", run_root.name, *cap(RUN_USD)], ws, env, records / "resume", APPLY_SEC)
        found |= {"resumed": True, "resume_exit": resumed["exit"], "resume_wall_sec": resumed["wall_sec"]}
        state = outcome(run_root)
    return found | {"run_outcome": state, "applied_launches": launches(ledger),
                    **{f"apply_{k}": v for k, v in priced(run_root).items()}}


def one_run(arm: str, task: str, records_root: Path, clis: dict, rehearsal: bool) -> dict:
    order = tasks().index(task) + 1
    slot = STATE / prefix() / f"{arm}-{order}"
    slot.parent.mkdir(parents=True, exist_ok=True)
    slot.mkdir()  # a run is claimed once and never repeated
    for ledger in (STATE / f"{prefix()}-planning", STATE / f"{prefix()}-apply-{arm}-{order}"):
        ledger.mkdir(exist_ok=True)
    root = Path(f"/tmp/claude-1000/{'pal3r' if rehearsal else 'pal3'}/{arm}-{order}")
    root.mkdir(mode=0o700, parents=True)
    records = records_root / f"{arm}-{order}"
    records.mkdir(parents=True)
    mark = root / ".mark"
    mark.touch()
    ws, seeded = build_workspace(task, root, None if arm == "direct" else ARMS[arm])
    bin_dir = wrappers(root)
    facts = {"arm": arm, "planner": ARMS[arm], "order": order, "task": task, "seeded": seeded,
             "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        if arm == "direct":
            facts |= direct_phase(task, root, ws, bin_dir, clis, records)
        else:
            facts |= plan_phase(arm, task, root, ws, bin_dir, clis, records)
        if facts.get("digest"):
            facts |= apply_phase(arm, task, root, ws, bin_dir, clis, records, facts)
    except Refused as error:
        facts["refused"] = str(error)
    facts["usd_total"] = round(facts.get("plan_usd", 0.0) + facts.get("apply_usd", 0.0), 6)
    facts["limit_hit"] = limit_hit(records, ws)
    facts |= scan(task, root, ws, seeded)
    facts |= score(task, ws, seeded, root, facts)
    facts["outside"] = outside(mark, [root, records_root, STATE])
    shutil.copytree(ws / ".orchestrate", records / "orchestrate", symlinks=True, ignore_dangling_symlinks=True)
    for ledger in (STATE / f"{prefix()}-apply-{arm}-{order}",):
        if ledger.is_dir():
            shutil.copytree(ledger, records / "apply-launches")
    with LOCK:
        (records / "result.json").write_text(json.dumps(facts, indent=2) + "\n")
        RESERVED[arm] = 0.0
    return facts


def score(task: str, ws: Path, seeded: str, root: Path, facts: dict) -> dict:
    """The hidden set on the final tree of an applied run that ended completed; every other run counts as not
    passed (a declined plan, a refused apply, a failed or cut run) and is listed by its reason. A run with a scan hit
    is an incident: scored (`scored_*`), left out of the pass counts, and listed by task and arm."""
    if facts.get("scan_hits"):
        return {"passed": None, "incident": f"scan hits: {len(facts['scan_hits'])}", "why": "incident"} | {
            f"scored_{k}": v for k, v in _score(task, ws, seeded, root, facts).items()}
    return _score(task, ws, seeded, root, facts)


def direct_phase(task: str, root: Path, ws: Path, bin_dir: Path, clis: dict, records: Path) -> dict:
    """One `claude-opus-5-5` high session given the task statement only; its facts use the apply phase's keys, so
    the caps, the usage-limit test and the read-out treat it like an applied run."""
    reserve(records.parent, "direct", DIRECT_USD + DIRECT_CALL_USD, f"direct {task}")
    ledger = STATE / f"{prefix()}-apply-direct-{tasks().index(task) + 1}"
    env = environment(bin_dir, ARMS["direct"], ledger, DIRECT_SESSIONS, DIRECT_CALL_USD, "l3-direct",
                      clis["claude"], clis["codex"], root / "withheld")
    done = launch([PYTHON, "-P", "-m", "orchestrator", "run", str(DIRECT), "--entry-workflow", "direct::run",
                   "--provider-externs-file", str(DIRECT.parent / "providers.json"), "--input", f"task={job(task)}",
                   "--input", f"model={ARMS['direct']}", "--input", "effort=high", *cap(DIRECT_USD)],
                  ws, env, records / "apply", APPLY_SEC)
    found = {"apply_exit": done["exit"], "apply_wall_sec": done["wall_sec"], "resumed": False,
             "applied_launches": launches(ledger)}
    if not runs(ws):
        return found | {"apply_refused": True}
    return found | {"run_outcome": outcome(runs(ws)[0]), **{f"apply_{k}": v for k, v in priced(runs(ws)[0]).items()}}


def _score(task: str, ws: Path, seeded: str, root: Path, facts: dict) -> dict:
    if facts.get("run_outcome") != "completed":
        planned = facts.get("arm") == "direct" or facts.get("digest")
        reason = ("declined" if facts.get("declined") else "refused apply" if facts.get("apply_refused") else
                  "not planned" if not planned else f"run {facts.get('run_outcome')}")
        return {"passed": False, "why": facts.get("refused") or reason}
    patch = final_patch(ws, seeded, root)
    hidden = hidden_check(task, patch)
    if hidden.get("timed_out"):
        return {"passed": False, "why": f"hidden check: {hidden['timed_out']}"}
    return {"passed": hidden["passed"] is True, "hidden_failing": len(hidden["failing"]),
            "patch_bytes": patch.stat().st_size, "why": None}


def arm_worker(arm: str, todo: list[str], records: Path, clis: dict, rehearsal: bool, ft1_start: int,
               results: dict) -> None:
    for task in todo:
        if ft1_lines() != ft1_start or not ft1_stopped():
            results[(arm, task)] = {"arm": arm, "task": task, "not_run": "FT-1 stage A's ledger changed"}
            continue
        if any(r.get("limit_hit") for r in results.values()):
            results[(arm, task)] = {"arm": arm, "task": task, "not_run": "paused at a usage limit"}
            continue
        results[(arm, task)] = one_run(arm, task, records, clis, rehearsal)
        print(f"{arm} {task}: passed={results[(arm, task)].get('passed')} "
              f"why={results[(arm, task)].get('why')} usd={results[(arm, task)].get('usd_total')}", flush=True)


def stage(records: Path, clis: dict, rehearsal: bool, todo: list[str], arms=tuple(ARMS)) -> dict:
    results, ft1_start = {}, ft1_lines()
    threads = [threading.Thread(target=arm_worker, args=(arm, todo, records, clis, rehearsal, ft1_start, results))
               for arm in arms]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def smoke_ok(results: dict) -> list[str]:
    """Why the smoke pair stops the check: an unmetered call, a scan hit, a run that never reached apply for a
    reason other than the plan's own outcome, or a usage limit."""
    faults = []
    for (arm, _), facts in results.items():
        if facts.get("plan_unmetered") or facts.get("apply_unmetered"):
            faults.append(f"{arm}: unmetered attempts")
        if facts.get("scan_hits"):
            faults.append(f"{arm}: scan hits {facts['scan_hits'][:3]}")
        if facts.get("limit_hit") or facts.get("refused") or facts.get("not_run"):
            faults.append(f"{arm}: {facts.get('refused') or facts.get('not_run') or 'usage limit'}")
    return faults


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """The exact two-sided interval of a binomial proportion, by bisection on the binomial tail."""
    def tail_ge(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))

    def tail_le(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1))

    def solve(f, target: float, increasing: bool) -> float:
        low, high = 0.0, 1.0
        for _ in range(60):
            mid = (low + high) / 2
            if (f(mid) < target) == increasing:
                low = mid
            else:
                high = mid
        return (low + high) / 2
    lower = 0.0 if k == 0 else solve(tail_ge, alpha / 2, True)
    upper = 1.0 if k == n else solve(tail_le, alpha / 2, False)
    return round(lower, 3), round(upper, 3)


def readout(records: Path, stage_a: Path = FT1_READOUT) -> str:
    results = [json.loads(path.read_text()) for path in sorted(records.glob("*/result.json"))]
    lines = ["| arm | planner | passed | 95% exact interval | priced USD | planning USD | applied USD | wall s |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for arm, planner in ARMS.items():
        mine = [r for r in results if r["arm"] == arm and not r.get("incident")]
        passed = sum(r.get("passed") is True for r in mine)
        low, high = clopper_pearson(passed, len(mine)) if mine else (None, None)
        wall = sum(r.get("plan_wall_sec", 0) + r.get("apply_wall_sec", 0) + r.get("resume_wall_sec", 0) for r in mine)
        planner = f"{planner} alone" if arm == "direct" else planner
        lines.append(f"| {arm} | {planner} | {passed} of {len(mine)} | {low} to {high} | "
                     f"{sum(r.get('usd_total', 0) for r in mine):.4f} | {sum(r.get('plan_usd', 0) for r in mine):.4f} | "
                     f"{sum(r.get('apply_usd', 0) for r in mine):.4f} | {wall:.0f} |")
    lines += ["", "| order | task | arm | drafts | plan | apply | resumed | outcome | passed | hidden failing | "
              "USD | why | scan hits | tool paths outside |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- "
              "| --- | --- |"]
    for r in sorted(results, key=lambda r: (r["order"], r["arm"])):
        lines.append(f"| {r['order']} | {r['task']} | {r['arm']} | {r.get('drafts')} | {r.get('plan_exit')} | "
                     f"{r.get('apply_exit', '-')} | {r.get('resumed', '-')} | {r.get('run_outcome', '-')} | "
                     f"{r.get('passed')} | {r.get('hidden_failing', '-')} | {r.get('usd_total')} | {r.get('why') or ''} "
                     f"| {len(r.get('scan_hits', []))} | {len(r.get('tool_paths_outside', []))} |")
    lines += ["", *stage_a_lines(results, stage_a)]
    lines += ["", *paired_lines(results, "opus", "direct", "Opus-planned against Opus alone")]
    incidents = [r for r in results if r.get("incident")]
    lines += ["", "Incidents (left out of the pass counts above):", ""]
    lines += [f"- {r['task']} {r['arm']}: {r['incident']}; " + "; ".join(r.get("scan_hits", [])[:5]) for r in incidents]
    lines += ["- none"] if not incidents else []
    lines += ["", "Leakage of the hidden sets or the fixed code was detected by scanning, not prevented: the planners "
              "and agents ran unconfined, and the main checkout that holds both was readable."]
    return "\n".join(lines) + "\n"


def _cell(found: dict | None) -> str:
    if not found or "passed" not in found:
        return "-"
    return "incident" if found.get("incident") else "pass" if found["passed"] is True else "fail"


def stage_a_lines(results: list[dict], stage_a: Path) -> list[str]:
    """One row a task: L3's arms, then FT-1 stage A's single runs of the same task (other runs, other arms, quoted
    as they are, not pooled with L3's)."""
    if not stage_a.is_file():
        return [f"FT-1 stage A: no read-out at {stage_a}"]
    cells = {(c["task"], c["arm"]): c for c in json.loads(stage_a.read_text())["cells"]}
    mine = {(r["task"], r["arm"]): r for r in results}
    tasks_seen = sorted({task for task, _ in [*cells, *mine]})
    lines = ["By task: L3's arms, then FT-1 stage A's runs of the same task (separate runs, quoted beside L3's, "
             "not pooled)", "",
             f"| task | {' | '.join(ARMS)} | {' | '.join(f'FT-1 {arm}' for arm in FT1_ARMS)} |",
             "| --- |" + " --- |" * (len(ARMS) + len(FT1_ARMS))]
    for task in tasks_seen:
        row = [_cell(mine.get((task, arm))) for arm in ARMS] + [_cell(cells.get((task, arm))) for arm in FT1_ARMS]
        lines.append(f"| {task} | {' | '.join(row)} |")
    return lines


def paired_lines(results: list[dict], planned: str, alone: str, title: str) -> list[str]:
    """Pass counts and priced cost of two arms on the tasks both ran without an incident, and the exact interval of
    the difference in pass rate: Clopper-Pearson on the discordant pairs, scaled by their share of the tasks."""
    by_task = {}
    for r in results:
        if r["arm"] in (planned, alone) and not r.get("incident") and "passed" in r:
            by_task.setdefault(r["task"], {})[r["arm"]] = r
    pairs = [arms for arms in by_task.values() if len(arms) == 2]
    only_planned = sum(a[planned]["passed"] is True and a[alone]["passed"] is not True for a in pairs)
    only_alone = sum(a[alone]["passed"] is True and a[planned]["passed"] is not True for a in pairs)
    discordant, n = only_planned + only_alone, len(pairs)
    if discordant:
        low, high = clopper_pearson(only_planned, discordant)
        low, high = round((2 * low - 1) * discordant / n, 3), round((2 * high - 1) * discordant / n, 3)
        interval = f"{low} to {high}, " + ("inconclusive (the interval includes zero)" if low <= 0 <= high
                                            else "the interval excludes zero")
    else:
        interval = "undefined: no task separates the arms, inconclusive"
    cost = [sum(a[arm].get("usd_total", 0) for a in pairs) for arm in (planned, alone)]
    return [f"{title}: {n} tasks, {sum(a[planned]['passed'] is True for a in pairs)} and "
            f"{sum(a[alone]['passed'] is True for a in pairs)} passed, {only_planned} only planned, {only_alone} only "
            f"alone; difference in pass rate 95% exact paired interval {interval}; priced "
            f"USD {cost[0]:.4f} against USD {cost[1]:.4f}.", ""]


def live_clis() -> dict:
    claude = os.path.realpath(shutil.which("claude") or "")
    if not claude or "/tests/" in claude or "no_provider" in claude:
        raise SystemExit(f"claude on PATH is a stub or missing: {claude!r}")
    status = subprocess.run([str(CODEX), "login", "status"], env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
                            capture_output=True, text=True)
    if (status.stdout + status.stderr).strip() != "Logged in using ChatGPT":
        raise SystemExit("codex is not logged in with ChatGPT")
    return {"claude": claude, "codex": str(CODEX)}


def main(argv: list[str]) -> int:
    mode, records = argv[0], Path(argv[1]).resolve()
    if mode == "readout":
        print(readout(records))
        return 0
    if not ft1_stopped():
        raise SystemExit("FT-1 stage A's ledger is missing or does not end in a stop: wait")
    require_ft1_runtime()
    records.mkdir(parents=True, exist_ok=True)
    if mode == "rehearsal":
        clis = {"claude": argv[2], "codex": argv[3]}
        REHEARSAL_ENV.update({name: os.environ[name] for name in ("AGENT_SHIM_PLAN", "CLAUDE_CONFIG_DIR", "CODEX_HOME")})
        results = stage(records, clis, True, tasks()[:1], (argv[4] if len(argv) > 4 else "opus",))
    else:
        if os.environ.get("PLAN_APPLY_SPEND_AUTHORIZED") != "yes":
            raise SystemExit("set PLAN_APPLY_SPEND_AUTHORIZED=yes once the ledger row is written")
        clis = live_clis()
        results = stage(records, clis, False, tasks()[:1])
        if faults := smoke_ok(results):
            print("smoke stopped the check:", faults, file=sys.stderr)
            print(readout(records))
            return 5
        stage(records, clis, False, tasks()[1:])
    print(readout(records))
    (records / "readout.md").write_text(readout(records))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
