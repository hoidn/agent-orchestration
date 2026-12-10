"""Experiment 1 of the harness-evolution plan (docs/plans/2026-12-09-harness-evolution-plan.md, section 2): the
proposer smoke. Five authors each make 30 proposals, one run of `mutator.orc` each, in a fresh workspace holding the
parent seed, the other two seeds as examples, `NOTES.md` and three failed stand-in runs of the parent. No task is run
and no quality is claimed: compile outcomes, digests and priced cost only.

  python -m experiments.harness_evolution.proposer.smoke inputs --work W [--sets N]    the frozen inputs (no model)
  python -m experiments.harness_evolution.proposer.smoke run --runtime RT --work W --scope first5|rest --mode ...
                                                                                        only through run_proposer.sh
  python -m experiments.harness_evolution.proposer.smoke readout --work W              the frozen read-out

`inputs` runs each seed on the kit's stand-in world (`world.run_trial`, tasks of both families interleaved, trials
0, 1, 2, ...) until 3 x N failed runs (exit 0, hidden verifier failed) are found; set k of a seed is its failed runs
3k..3k+2, written as `W/inputs/<seed>/<k>/trials.md` with `W/inputs/manifest.json` (a sha256 per file). The visible
check's report shown for a run is `dev_check.py` run on the run's final tree.

`run` starts the jobs of a scope (`first5`: each author's first five, `rest`: the others) in the fixed order of `jobs`,
`WIDTH` at a time, under the plan's approval row; the run ledger is `~/.local/state/hevo-e1/ledger.jsonl` whatever the
paths given (start, settle, pause, resume, stop, stop_author, agy_usage, launch events). A job that has a start never
runs again. Exit 0 nothing left to start, 4 paused at a usage limit (`--after-limit` answers it), 5 stopped or refused.

Depends on: `experiments.ft1.stage_a` (the ledger helpers, the lock, the clean-environment and ChatGPT-login checks),
`experiments.compare.repos`, `experiments.mutants.check` (`outcome`, `compiled`, `read_source`, `_committed`), this
package's `world`, `census` (`drawn_mutants`) and `operators` (`VENDORS`), `experiments.seed_set.units.LIMIT_TEXT`,
the runtime's price table and `orchestrator.providers.usage.summed_usage`, and the CLIs `claude`, `codex` and `agy` on
PATH (stand-ins in a rehearsal).
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump, load, main_checkout, runtime_commit
from experiments.ft1.stage_a import (LOCK, Refused, closed, committed_usd, events, exclusive, record,
                                     require_chatgpt_login, require_clean_environment, rows)
from experiments.harness_evolution import census
from experiments.harness_evolution.operators import VENDORS
from experiments.harness_evolution.paths import SEEDS
from experiments.harness_evolution.world import default_world, run_trial
from experiments.mutants.check import _committed, compiled, outcome, read_source
from experiments.mutants.operators import _head, _lists, _operand
from experiments.seed_set.units import LIMIT_TEXT
from orchestrator.providers.pricing import load_price_table, prices_model
from orchestrator.providers.usage import summed_usage
from orchestrator.workflow_lisp.form_registry import registered_form_heads
from orchestrator.workflow_lisp.reader import read_sexpr_text
from orchestrator.workflow_lisp.sexpr import StringAtom, SymbolAtom

KIT = Path(__file__).resolve().parent
PLAN = Path("docs/plans/2026-12-09-harness-evolution-plan.md")
SEED_ORDER = ("single", "plan_check_repair", "candidates_select")
SETS, PER_SET, FIRST = 10, 3, 5
AUTHORS = {  # author: CLI, model id, effort, the price-table row its calls are priced by, worst case a call reserves
    "opus": {"cli": "claude", "model": "claude-opus-5-5", "effort": "high", "price_row": "claude-opus-5-5",
             "reserve": 2.00},
    "astra": {"cli": "codex", "model": "gpt-6.2-astra", "effort": "high", "price_row": "gpt-6.2-astra",
              "reserve": 2.00},
    "carbon": {"cli": "agy", "model": "gemini-4-carbon-high", "effort": "high", "price_row": "gemini-4-carbon",
               "reserve": 3.00},  # 1.50 until the first five calls, which metered up to 2.10 (the plan's ledger)
    "haiku": {"cli": "claude", "model": "claude-haiku-5-5", "effort": "medium", "price_row": "claude-haiku-5-5",
              "reserve": 0.30},
    "luna": {"cli": "codex", "model": "gpt-6-luna", "effort": "medium", "price_row": "gpt-6-luna", "reserve": 0.30},
}
assert not [a for a in AUTHORS.values() if "fable" in (a["model"] + a["price_row"]).lower()], "no Fable model"
STRONG = ("opus", "astra", "carbon")
CAPS = {"first5": FIRST, "rest": SETS * len(SEED_ORDER)}  # calls an author
CEILING_USD = {"first5": 20.0, "rest": 80.0}  # priced, the whole ledger's
WIDTH, WALL_SEC, ERRORS_IN_A_ROW, QUOTA_FLOOR, QUOTA_EVERY = 2, 1200, 3, 15.0, 5
SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.I)
APPROVAL = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bAPPROVE hevo-e1\b([^|\n]*)", re.M)
STOP_ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bSTOP hevo-e1\b", re.M)
QUOTA = re.compile(r"^Gemini Models\t(Weekly|Five Hour) Limit Remaining\t(\d+(?:\.\d+)?)%", re.M)
TRANSCRIPTS = ("stdout.txt", "stderr.txt", "activity.txt")  # an attempt's output files (prompt.txt is not one)
DECLARATIONS = ("defprompt", "defrecord", "defunion", "defenum", "defpath", "defproc")
COMPILE = threading.Lock()  # the compiler runs in this process; one compile at a time


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- the frozen inputs (no model) ---------------------------------------------------------------------------------

def task_order(world):
    """The world's tasks with the two families interleaved: plan00, check00, plan01, ..."""
    by = {family: [t for t, row in world["tasks"].items() if row["family"] == family] for family in ("plan", "check")}
    return [task for pair in zip(by["plan"], by["check"]) for task in pair]


def candidates(world, trials=100):
    for trial in range(trials):
        for task in task_order(world):
            yield task, trial
    raise SystemExit(f"fewer failed runs than needed within {trials} trials of every task")


def check_report(ws):
    """The visible check (the stand-in task's `dev_check.py`) run on a finished run's tree."""
    bundle = ws.parent / "check.json"
    subprocess.run([sys.executable, "dev_check.py"], cwd=ws, check=True, timeout=60,
                   env={"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(bundle), "PATH": "/usr/bin:/bin"})
    return json.loads(bundle.read_text())


def shown_run(seed, source, world, task, trial, scratch):
    """One stand-in run of the seed, as trials.md shows it, or None when it passed or did not exit 0."""
    root = scratch / f"{seed}-{task}-{trial}"
    try:
        done = run_trial(root, source, seed, world, task, trial)
        if done["exit"] != 0 or done["passed"]:
            return None
        ws = root / "ws"
        (run_root,) = (ws / ".orchestrate" / "runs").iterdir()
        steps = [f"{i}. `{row['identity']}` ({row['effect_class']}): {json.dumps(row.get('value'), sort_keys=True)}"
                 for i, row in enumerate(_committed(run_root), 1)]
        return "\n".join([f"Task: stand-in task {task}", "", "Steps, in journal order:", *steps, "",
                          f"Visible check, last report: {json.dumps(check_report(ws), sort_keys=True)}", "",
                          "Hidden verifier: failed"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def failed_runs(seed, need, world, workers=4):
    """The first `need` failed runs of the seed in `candidates` order, as (task, trial, text)."""
    source, order, found = read_source(SEEDS / f"{seed}.orc"), candidates(world), []
    with tempfile.TemporaryDirectory(prefix="hevo-inputs-") as scratch, ThreadPoolExecutor(workers) as pool:
        while len(found) < need:
            batch = list(islice(order, workers))
            shown = pool.map(lambda c: shown_run(seed, source, world, *c, Path(scratch)), batch)
            found += [(task, trial, text) for (task, trial), text in zip(batch, shown) if text]
    return found[:need]


def build_inputs(work, sets=SETS):
    """`W/inputs/<seed>/<k>/trials.md` for k < sets and `manifest.json`. Refused when the inputs exist (frozen)."""
    out, world = Path(work) / "inputs", default_world()
    if out.exists():
        raise SystemExit(f"{out} exists: the inputs are frozen once built")
    picked = {}
    for seed in SEED_ORDER:
        runs = failed_runs(seed, sets * PER_SET, world)
        picked[seed] = [[task, trial] for task, trial, _ in runs]
        for k in range(sets):
            body = [f"## Failed run {i + 1}\n\n{text}\n" for i, (_, _, text) in enumerate(runs[k * PER_SET:][:PER_SET])]
            path = out / seed / str(k) / "trials.md"
            path.parent.mkdir(parents=True)
            path.write_text("# Three failed runs of this program\n\n" + "\n".join(body))
    files = {path.relative_to(out).as_posix(): sha256(path) for path in sorted(out.rglob("trials.md"))}
    dump(out / "manifest.json", {"world_seed": world["seed"], "sets": sets, "runs": picked, "files": files})
    return out / "manifest.json"


# --- the jobs and the ledger --------------------------------------------------------------------------------------

def jobs():
    """Every job in the fixed order: for k, for seed, for author; each author's jobs numbered 1 to 30."""
    numbered, found = Counter(), []
    for k in range(SETS):
        for seed in SEED_ORDER:
            for author in AUTHORS:
                numbered[author] += 1
                n = numbered[author]
                found.append({"id": f"{author}/{n:02d}", "author": author, "n": n, "seed": seed, "k": k})
    return found


def scoped(scope, only=()):
    return [job for job in jobs() if (job["n"] <= FIRST) == (scope == "first5") and (not only or job["author"] in only)]


def state_dir():
    return Path.home() / ".local" / "state" / "hevo-e1"


def stopped(entries):
    return {row["author"] for row in entries if row["event"] == "stop_author"}


def reserve(ledger, scope, job):
    """Record a start, or refuse it: a Fable model, closed, started before, past the author's call cap, or past the
    ceiling."""
    author = job["author"]
    if "fable" in AUTHORS[author]["model"].lower():
        raise Refused(f"{job['id']}: no model id containing fable is launched")
    with LOCK:
        entries = rows(ledger)
        if why := closed(entries):
            raise Refused(why)
        started = events(entries, "start")
        if job["id"] in started:
            raise Refused(f"{job['id']} has started before; no job runs twice")
        used = sum(row["author"] == author for row in started.values())
        if used + 1 > CAPS[scope]:
            raise Refused(f"{job['id']}: {author} would pass its cap of {CAPS[scope]} calls ({used} started)")
        usd = AUTHORS[author]["reserve"]
        if (committed := committed_usd(entries)) + usd > CEILING_USD[scope] + 1e-9:
            raise Refused(f"{job['id']}: USD {committed:.4f} committed and USD {usd:g} more would pass the "
                          f"{scope} ceiling of USD {CEILING_USD[scope]:g}")
        return record(ledger, "start", cell=job["id"], author=author, model=AUTHORS[author]["model"],
                      usd_reserved=usd)


def recover(ledger):
    """A start with no settle was left by a launcher that died: counted at its reservation, never run again."""
    entries = rows(ledger)
    settled = events(entries, "settle")
    for cell, start in events(entries, "start").items():
        if cell not in settled:
            record(ledger, "settle", cell=cell, author=start["author"], status="interrupted",
                   usd=start["usd_reserved"], why="its launcher ended before settling it")


def errors_in_a_row(ledger, author):
    """`ERRORS_IN_A_ROW` jobs in a row by one author that gave no result (`error` or `timeout`: a CLI that fails or
    hangs each time, on a dialog nobody answers for one) end that author's part."""
    with LOCK:
        entries = rows(ledger)
        mine = sorted((row for row in events(entries, "settle").values() if row.get("author") == author),
                      key=lambda row: row["cell"])
        last = mine[-ERRORS_IN_A_ROW:]
        if len(last) == ERRORS_IN_A_ROW and all(row["status"] in ("error", "timeout") for row in last) \
                and author not in stopped(entries):
            record(ledger, "stop_author", author=author, reason=f"{ERRORS_IN_A_ROW} error or timeout jobs in a row",
                   cells=[row["cell"] for row in last])


# --- the approval and the launch checks ---------------------------------------------------------------------------

def caps_text(scope):
    return "caps=" + ",".join(f"{author}:{CAPS[scope]}" for author in AUTHORS) + f" ceiling=USD{CEILING_USD[scope]:g}"


def approval(text, commit, scope):
    """The last `APPROVE hevo-e1 scope=<scope> runtime=<commit, 9 or more hex> caps=...` row of the plan's ledger (a
    row whose first cell is a date), naming this runtime's commit and exactly the kit's caps text for the scope.
    Refused without one, or after a `STOP hevo-e1` row."""
    if STOP_ROW.search(text):
        raise SystemExit("the plan's ledger holds a STOP hevo-e1 row: nothing starts")
    found = [terms for terms in APPROVAL.findall(text) if re.search(rf"\bscope={scope}(\s|$)", terms)]
    if not found:
        raise SystemExit(f"the plan's ledger holds no `APPROVE hevo-e1 scope={scope}` row: not approved")
    terms = found[-1]
    named = re.search(r"\bruntime=([0-9a-f]{9,40})\b", terms)
    if not named or not commit.startswith(named.group(1)):
        raise SystemExit(f"the approval row names another runtime than {commit}: {terms.strip()}")
    if not re.search(re.escape(caps_text(scope)) + r"(\s|$)", terms):
        raise SystemExit(f"the approval row's caps differ from the kit's `{caps_text(scope)}`")
    return terms.strip()


def plan_path(runtime, mode, plan):
    if mode == "rehearsal":
        return Path(plan)
    main = main_checkout(runtime)
    return main / PLAN if (main / PLAN).is_file() else main / ".worktrees" / "px-hevo" / PLAN


def price_table(runtime):
    """The runtime's price table, refused unless every author's price row is in it."""
    table = load_price_table(Path(runtime) / "orchestrator" / "providers" / "price_table.json")
    if missing := sorted({a["price_row"] for a in AUTHORS.values() if not prices_model(table, a["price_row"])}):
        raise SystemExit(f"no price row for {missing}: nothing starts")
    return table


def cli_versions(mode):
    """`--version` of `claude`, `codex` and `agy` on PATH: stand-ins in a rehearsal, never stand-ins in a paid run."""
    found = {}
    for cli in ("claude", "codex", "agy"):
        done = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=60)
        found[cli] = (done.stdout or done.stderr).strip()
        if done.returncode or (("stand-in" in found[cli]) != (mode == "rehearsal")):
            raise SystemExit(f"{cli} --version gave {found[cli]!r} (exit {done.returncode}) in a {mode} run")
    return found


def require_inputs(work, todo):
    """The frozen inputs: every file of the manifest at its digest, and every job's set among them."""
    root = Path(work) / "inputs"
    if not (root / "manifest.json").is_file():
        raise SystemExit(f"no {root / 'manifest.json'}: build the inputs first (`smoke inputs --work W`)")
    files = load(root / "manifest.json")["files"]
    if changed := [rel for rel, digest in files.items() if not (root / rel).is_file() or sha256(root / rel) != digest]:
        raise SystemExit(f"inputs changed since the manifest: {changed}")
    if missing := sorted({job["id"] for job in todo if f"{job['seed']}/{job['k']}/trials.md" not in files}):
        raise SystemExit(f"no inputs for {missing}")


def context(runtime, work, plan, mode, scope, only=()):
    runtime, work = Path(runtime).resolve(), Path(work).resolve()
    if not KIT.is_relative_to(runtime):
        raise SystemExit(f"run the runtime's own kit ({runtime / 'experiments/harness_evolution/proposer'}), not {KIT}")
    require_clean_environment()
    commit = runtime_commit(runtime)
    row = approval(plan_path(runtime, mode, plan).read_text(), commit, scope)
    table = price_table(runtime)
    clis = cli_versions(mode)
    try:
        require_chatgpt_login()
    except Refused as error:
        raise SystemExit(str(error)) from None
    require_inputs(work, scoped(scope, only))
    return SimpleNamespace(runtime=runtime, work=work, commit=commit, scope=scope, row=row, mode=mode, table=table,
                           clis=clis, only=only, state=state_dir(), ledger=state_dir() / "ledger.jsonl",
                           child_env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, carbon_starts=0)


def cap_of(table, author):
    """The runtime's --max-cost-usd for an author's run: its reservation when the model id itself is priced; None
    otherwise (the runtime refuses an unpriced model under a cap before the call)."""
    spec = AUTHORS[author]
    return spec["reserve"] if prices_model(table, spec["model"]) else None


def opened(ctx, after_limit):
    """Settle what a dead launcher left, answer a pause with the owner's reading, refuse while closed, record the
    launch: the approval, the runtime, the CLIs' versions, the environment's variable names and the child's."""
    recover(ctx.ledger)
    if after_limit is not None:
        if not (closed(rows(ctx.ledger)) or "").startswith("paused"):
            raise SystemExit("--after-limit answers an open usage-limit pause; there is none")
        record(ctx.ledger, "resume", reading=after_limit)
    if why := closed(rows(ctx.ledger)):
        raise SystemExit(why)
    caps = {author: cap_of(ctx.table, author) for author in AUTHORS}
    record(ctx.ledger, "launch", scope=ctx.scope, approval=ctx.row, runtime=ctx.commit, mode=ctx.mode, clis=ctx.clis,
           only=list(ctx.only), environment=sorted(os.environ), child_environment=sorted(ctx.child_env),
           max_cost_usd=caps, uncapped_note="an author whose model id has no price row runs without --max-cost-usd: "
           "its reservation, the call's 900 s limit and the wall-clock guard bound it", load=os.getloadavg()[0])


# --- the Gemini quota ---------------------------------------------------------------------------------------------

def agy_quota():
    """(ok, reading) of `agy usage`: ok when both Gemini figures parse and none is below `QUOTA_FLOOR`."""
    try:
        done = subprocess.run(["agy", "usage"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, {"error": str(error)}
    remaining = {}
    for kind, value in QUOTA.findall(done.stdout):
        remaining[kind] = min(float(value), remaining.get(kind, 100.0))
    ok = done.returncode == 0 and set(remaining) == {"Weekly", "Five Hour"} and min(remaining.values()) >= QUOTA_FLOOR
    return ok, {"exit": done.returncode, "remaining": remaining, "output": (done.stdout + done.stderr)[-2000:]}


def carbon_gate(ctx):
    """Before the first `carbon` start of an invocation and every fifth after it, read and record `agy usage`; a
    reading below the floor or one that does not parse ends carbon's part. Whether this carbon job may start."""
    with LOCK:
        if "carbon" in stopped(rows(ctx.ledger)):
            return False
        if ctx.carbon_starts % QUOTA_EVERY == 0:
            ok, reading = agy_quota()
            record(ctx.ledger, "agy_usage", before_carbon_start=ctx.carbon_starts + 1, **reading)
            if not ok:
                record(ctx.ledger, "stop_author", author="carbon", reading=reading,
                       reason=f"a Gemini quota below {QUOTA_FLOOR:g}% or an `agy usage` that does not parse")
                return False
        ctx.carbon_starts += 1
        return True


# --- one job ------------------------------------------------------------------------------------------------------

def build_call(work, job):
    """A fresh `W/calls/<author>/<nn>/`: `ws/` with parent.orc, examples/, NOTES.md, trials.md and an empty out/;
    `src/` with mutator.orc and the author's providers file as providers.json."""
    call = Path(work) / "calls" / job["author"] / f"{job['n']:02d}"
    ws, src = call / "ws", call / "src"
    call.mkdir(parents=True)
    for directory in (ws, ws / "examples", ws / "out", src):
        directory.mkdir()
    shutil.copyfile(SEEDS / f"{job['seed']}.orc", ws / "parent.orc")
    for other in SEED_ORDER:
        if other != job["seed"]:
            shutil.copyfile(SEEDS / f"{other}.orc", ws / "examples" / f"{other}.orc")
    shutil.copyfile(KIT / "NOTES.md", ws / "NOTES.md")
    shutil.copyfile(Path(work) / "inputs" / job["seed"] / str(job["k"]) / "trials.md", ws / "trials.md")
    shutil.copyfile(KIT / "mutator.orc", src / "mutator.orc")
    shutil.copyfile(KIT / f"providers.{AUTHORS[job['author']]['cli']}.json", src / "providers.json")
    return call


def run_argv(call, author, cap):
    spec = AUTHORS[author]
    argv = [sys.executable, "-P", "-m", "orchestrator", "run", "--no-chat", "--quiet",
            str(call / "src" / "mutator.orc"), "--entry-workflow", "mutator::run", "--input", "parent=parent.orc",
            "--input", "trials=trials.md", "--input", "notes=NOTES.md", "--input", f"model={spec['model']}",
            "--input", f"effort={spec['effort']}"]
    return argv + (["--max-cost-usd", f"{cap:g}"] if cap is not None else [])


def descendants(pid):
    """Every live descendant of `pid`, read from /proc (the runtime starts each provider in its own session)."""
    children = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        children.setdefault(int(fields[1]), []).append(int(stat.parent.name))
    found, todo = [], [pid]
    while todo:
        found += (kids := children.get(todo.pop(), []))
        todo += kids
    return found


def kill_tree(pid):
    """SIGKILL the process group of `pid` and of every descendant (collected first, so none is missed)."""
    groups = set()
    for each in [pid, *descendants(pid)]:
        try:
            groups.add(os.getpgid(each))
        except ProcessLookupError:
            pass
    for group in groups - {os.getpgid(0)}:
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass


def launch(argv, call, env, limit_sec=WALL_SEC):
    """The run with cwd `ws/`, in its own process group, output to `stdout.txt` and `stderr.txt`; its whole tree
    killed past `limit_sec`. (exit code, whether the guard killed it)."""
    with open(call / "stdout.txt", "wb") as out, open(call / "stderr.txt", "wb") as err:
        process = subprocess.Popen(argv, cwd=call / "ws", env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                   start_new_session=True)
        try:
            return process.wait(timeout=limit_sec), False
        except subprocess.TimeoutExpired:
            kill_tree(process.pid)
            return process.wait(), True


def run_job(ctx, job):
    """Reserve, build the workspace, run under the wall-clock guard, settle; returns the settle event."""
    author = job["author"]
    reserve(ctx.ledger, ctx.scope, job)
    started = time.monotonic()
    try:
        call = build_call(ctx.work, job)
    except OSError as error:
        return record(ctx.ledger, "settle", cell=job["id"], author=author, status="error", usd=0.0,
                      why=f"workspace: {error}")
    code, timed_out = launch(run_argv(call, author, cap_of(ctx.table, author)), call, ctx.child_env)
    facts = settle(ctx, job, call, code, timed_out) | {"wall_sec": round(time.monotonic() - started, 1)}
    return record(ctx.ledger, "settle", cell=job["id"], author=author, records=str(call), **facts)


def run_root(ws):
    runs = sorted((ws / ".orchestrate" / "runs").glob("*")) if (ws / ".orchestrate" / "runs").is_dir() else []
    return runs[0] if len(runs) == 1 else None


def terminal_row(root):
    memo = root / "memo.jsonl" if root else None
    found = [json.loads(line) for line in memo.read_text().splitlines() if line] if memo and memo.is_file() else []
    return next((row for row in reversed(found) if row.get("record") == "terminal"), None)


def attempts(root):
    return sorted(path.parent for path in root.glob("effects/*/attempt-*/prompt.txt")) if root else []


def last_line(path):
    lines = [line for line in path.read_text(errors="replace").splitlines() if line.strip()] if path.is_file() else []
    return lines[-1][:300] if lines else "no output"


def classify(terminal, timed_out, call):
    """(status, why) by section 2's table, before the usage-limit scan."""
    if timed_out:
        return "timeout", f"past the {WALL_SEC} s wall-clock guard"
    if terminal is None:
        return "error", f"no terminal record: {last_line(call / 'stderr.txt')}"
    if terminal.get("outcome") == "completed":
        child = (terminal.get("value") or {}).get("child")
        if isinstance(child, str) and (call / "ws" / child).is_file():
            return "ok", None
        return "invalid", "completed without the program file"
    code, message = terminal.get("code"), str(terminal.get("message"))[:300]
    if code == "provider_timeout":
        return "timeout", message
    return ("invalid" if code == "provider_result_invalid" else "error"), f"{code}: {message}"


def outputs(call, tried):
    """The run's captured output and its attempts' transcripts."""
    return [call / "stdout.txt", call / "stderr.txt", *(attempt / name for attempt in tried for name in TRANSCRIPTS)]


def found_in(paths, pattern):
    return any(pattern.search(path.read_text(errors="replace")) for path in paths if path.is_file())


def metered(tried, table, price_row):
    """Priced usage of the run's attempts. Every attempt must have complete reported usage (else `unmetered`); a row
    is priced by the model it reports when the table has it, else by the author's price row when the reported name
    starts with it (`declared_row`), else the job is `unpriced`."""
    usages = [load(a / "usage.json") if (a / "usage.json").is_file() else None for a in tried]
    models = summed_usage(usages, table)["models"]
    if bad := [a.name for a, u in zip(tried, usages) if not (isinstance(u, dict) and u.get("status") == "reported"
                                                               and u.get("complete") is True)]:
        return {"metering": "unmetered", "usd_metered": None, "tokens": None, "models": models, "unmetered": bad}
    mapped, declared, unpriced = [], set(), set()
    for usage in usages:
        new_rows = []
        for row in usage["rows"]:
            model = row.get("model")
            if not prices_model(table, model) and isinstance(model, str) and model.startswith(price_row):
                declared.add(model)
                row = {**row, "model": price_row}
            elif not prices_model(table, model):
                unpriced.add(str(model))
            new_rows.append(row)
        mapped.append({**usage, "rows": new_rows})
    facts = {"models": models, "priced_by": "declared_row" if declared else "reported_model",
             "declared_for": sorted(declared)}
    if unpriced:
        return facts | {"metering": "unpriced", "usd_metered": None, "tokens": None, "unpriced": sorted(unpriced)}
    total = summed_usage(mapped, table)
    return facts | {"metering": "complete", "usd_metered": round(total["cost_usd"] or 0.0, 6),
                    "tokens": total["tokens"]}


def compiled_child(path, seed):
    """The child compiled as `<seed>.orc` in a temporary copy of the kit's seeds."""
    text = path.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    with COMPILE, tempfile.TemporaryDirectory(prefix="hevo-child-") as scratch:
        work = Path(scratch) / "seeds"
        shutil.copytree(SEEDS, work)
        (work / f"{seed}.orc").write_text(text, encoding="utf-8")
        result = outcome(work, seed)
    facts = {"child_sha256": hashlib.sha256(text.encode()).hexdigest(), "child_lines": text.count("\n")}
    if result[0] == "compiles":
        return facts | {"compile": "compiles", "digest": result[1]}
    return facts | {"compile": result[0], "codes": list(result[1:])}


def settle(ctx, job, call, code, timed_out):
    spec, root = AUTHORS[job["author"]], run_root(call / "ws")
    terminal, tried = terminal_row(root), attempts(root)
    status, why = classify(terminal, timed_out, call)
    if status != "ok" and found_in(outputs(call, tried), LIMIT_TEXT):
        status, why = "cut", f"a usage-limit line in the output ({why})"
        record(ctx.ledger, "pause", cell=job["id"], limit=why)
    facts = {"status": status, "why": why, "exit": code, "seed": job["seed"], "k": job["k"], "calls": len(tried),
             "compiler_seen": found_in(outputs(call, tried), re.compile(r"orchestrator compile")),
             **metered(tried, ctx.table, spec["price_row"])}
    if status == "ok":
        facts |= compiled_child(call / "ws" / terminal["value"]["child"], job["seed"])
    exact = status != "cut" and facts["metering"] == "complete"
    facts["usd"] = facts["usd_metered"] if exact else spec["reserve"]
    stops(ctx, job["id"], facts)
    return facts


def stops(ctx, cell, facts):
    """A model id containing `fable`, usage of an unpriced model, or a call that ended normally (`ok`, `invalid`)
    without complete usage stops the tranche. A call killed at its limit, failed or cut has no usage for a known reason:
    it counts at its reservation and stops nothing (the plan's section 1, "Binding on every live call")."""
    named = facts["models"]["served"] + facts["models"]["requested"]
    if fable := [model for model in named if "fable" in model.lower()]:
        record(ctx.ledger, "stop", reason=f"{cell}: a model id containing fable: {fable}")
    if facts["metering"] == "unpriced":
        record(ctx.ledger, "stop", reason=f"{cell}: usage of an unpriced model {facts['unpriced']}")
    if facts["metering"] == "unmetered" and facts["status"] in ("ok", "invalid"):
        record(ctx.ledger, "stop", reason=f"{cell}: a call ended normally without complete usage {facts['unmetered']}")


# --- the stage ----------------------------------------------------------------------------------------------------

def run_jobs(ctx, todo):
    """Start `todo` `WIDTH` at a time in order, one author's jobs one after another (so that "in a row" is exact);
    a stopped author's jobs are skipped; after the first refusal nothing more starts. The refusals."""
    refusals, turns = [], {author: threading.Lock() for author in AUTHORS}

    def one(job):
        with turns[job["author"]]:
            with LOCK:
                halted = job["author"] in stopped(rows(ctx.ledger))
            if refusals or halted or (job["author"] == "carbon" and not carbon_gate(ctx)):
                return
            try:
                run_job(ctx, job)
            except Refused as error:
                refusals.append(str(error))
                return
            errors_in_a_row(ctx.ledger, job["author"])
    with ThreadPoolExecutor(WIDTH) as pool:
        list(pool.map(one, todo))
    return refusals


def run(runtime, work, plan, mode, scope, after_limit=None, only=()):
    """The scope's jobs under the approval. Exit 0 when nothing is left to start, 4 while paused, 5 after a stop or a
    refusal."""
    ctx = context(runtime, work, plan, mode, scope, only)
    with exclusive(ctx.state):
        opened(ctx, after_limit)
        started = events(rows(ctx.ledger), "start")
        refusals = run_jobs(ctx, [job for job in scoped(scope, only) if job["id"] not in started])
        if ctx.carbon_starts:
            ok, reading = agy_quota()
            record(ctx.ledger, "agy_usage", after_carbon_starts=ctx.carbon_starts, **reading)
    for line in refusals:
        print(f"refused: {line}", file=sys.stderr)
    why = closed(rows(ctx.ledger)) or ""
    if why:
        print(why, file=sys.stderr)
    return 4 if why.startswith("paused") else 5 if refusals or why else 0


# --- the read-out -------------------------------------------------------------------------------------------------

def wilson(k, n, z=1.96):
    if not n:
        return None
    p, d = k / n, 1 + z * z / n
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    centre = (p + z * z / (2 * n)) / d
    return [round(centre - half, 4), round(centre + half, 4)]


def neighbourhood(work):
    """The three seeds' digests and those of every mutation of `operators.OPERATORS` and `crossover` on them,
    compiled once and cached as `W/neighbourhood.json`."""
    cache = Path(work) / "neighbourhood.json"
    if cache.is_file():
        return load(cache)
    sources = {seed: read_source(SEEDS / f"{seed}.orc") for seed in SEED_ORDER}
    drawn, errors = census.drawn_mutants(sources)
    results, seeds = compiled(SEEDS, sources, drawn)
    built = [r["outcome"][1] for r in results if r["outcome"][0] == "compiles"]
    found = {"seeds": seeds, "mutants": len(drawn), "compiled": len(built), "operator_errors": errors,
             "digests": sorted(set(built) | set(seeds.values()))}
    dump(cache, found)
    return found


def declarations(root):
    return {(_head(form), form.items[1].value): form for form in _lists(root)
            if _head(form) in DECLARATIONS and len(form.items) > 1 and isinstance(form.items[1], SymbolAtom)}


def heads(root):
    return {_head(form) for form in _lists(root)} & set(registered_form_heads())


def commands(root):
    return {form.items[1].value for form in _lists(root) if _head(form) == "command-result" and len(form.items) > 1
            and isinstance(form.items[1], SymbolAtom)}


def strings(form):
    return [item.value for item in form.items if isinstance(item, StringAtom)]


def features(parent, child):
    """What a proposal holds that its parent does not, read with the repository's reader."""
    p, c = read_sexpr_text(parent, source_path="<parent>"), read_sexpr_text(child, source_path="<child>")
    pd, cd = declarations(p), declarations(c)
    seeds = [read_sexpr_text(read_source(SEEDS / f"{seed}.orc"), source_path=seed) for seed in SEED_ORDER]
    workers = {model for models in VENDORS.values() for model in models}
    models = {site.value for form in _lists(c) if isinstance(site := _operand(form, ":model"), StringAtom)}
    return {"declarations_added": sorted(" ".join(key) for key in cd.keys() - pd.keys()),
            "declarations_removed": sorted(" ".join(key) for key in pd.keys() - cd.keys()),
            "new_forms": sorted(heads(c) - set().union(*map(heads, seeds))),
            "new_commands": sorted(commands(c) - set(load(SEEDS / "commands.json"))),
            "prompts_changed": sorted(name for head, name in cd.keys() & pd.keys()
                                      if head == "defprompt" and strings(cd[head, name]) != strings(pd[head, name])),
            "provider_calls": sum(_head(form) == "provider-result" for form in _lists(c)),
            "models_outside_workers": sorted(models - workers)}


def proposal(work, job, row, hood, started):
    found = {key: job[key] for key in ("id", "author", "seed", "k")}
    if row is None:
        return found | {"status": "in flight" if job["id"] in started else "not run"}
    found |= {key: row.get(key) for key in ("status", "compile", "digest", "codes", "usd", "wall_sec",
                                            "compiler_seen", "metering", "why")}
    if row.get("compile") == "compiles":
        digest = row["digest"]
        found["class"] = ("parent" if digest == hood["seeds"][job["seed"]] else
                          "neighbourhood" if digest in hood["digests"] else "novel")
        if found["class"] == "novel":
            child = Path(row["records"]) / "ws" / "out" / "child.orc"
            found["features"] = features(read_source(SEEDS / f"{job['seed']}.orc"), read_source(child))
    return found


def author_row(mine):
    ran = [p for p in mine if p["status"] not in ("not run", "in flight")]
    built = [p for p in ran if p.get("compile") == "compiles"]
    novel = {p["digest"] for p in built if p["class"] == "novel"}
    usd = round(sum(p["usd"] or 0 for p in ran), 6)
    return {"calls": len(ran), "by_status": dict(Counter(p["status"] for p in mine)),
            "compiled": len(built), "compiled_share": round(len(built) / len(ran), 4) if ran else None,
            "compiled_share_wilson95": wilson(len(built), len(ran)),
            "refused": dict(Counter(" ".join(p["codes"]) for p in ran if p.get("compile") not in (None, "compiles"))),
            "distinct": len({p["digest"] for p in built}),
            "equal_to_parent": sum(p["class"] == "parent" for p in built),
            "in_neighbourhood": sum(p["class"] != "novel" for p in built),
            "novel": sum(p["class"] == "novel" for p in built), "novel_distinct": len(novel), "novel_digests": novel,
            "usd": usd, "usd_per_call": round(usd / len(ran), 6) if ran else None,
            "usd_per_compiled": round(usd / len(built), 6) if built else None,
            "usd_per_novel_distinct": round(usd / len(novel), 6) if novel else None,
            "wall_sec": round(sum(p["wall_sec"] or 0 for p in ran), 1),
            "compiler_seen": sum(bool(p.get("compiler_seen")) for p in ran)}


def readout(work, ledger):
    """The frozen read-out of section 2. Refused when any ledger record holds a model id containing `fable`."""
    entries = rows(ledger)
    if fable := [row["seq"] for row in entries if "fable" in json.dumps(row).lower()]:
        raise SystemExit(f"ledger records {fable} hold a model id containing `fable`: no read-out")
    hood, settled, started = neighbourhood(work), events(entries, "settle"), events(entries, "start")
    proposals = [proposal(work, job, settled.get(job["id"]), hood, started) for job in jobs()]
    authors = {author: author_row([p for p in proposals if p["author"] == author]) for author in AUTHORS}
    for author, row in authors.items():
        others = set().union(*(authors[a]["novel_digests"] for a in AUTHORS if a != author))
        row["novel_distinct_unique"] = len(row["novel_digests"] - others)
    every = set().union(*(row["novel_digests"] for row in authors.values()))
    for row in authors.values():
        row["novel_digests"] = sorted(row["novel_digests"])
    priced = [a for a in STRONG if authors[a]["usd_per_novel_distinct"] is not None]
    return {"note": "Compile outcomes, digests and priced cost: measure-free figures; no task ran, no quality claim.",
            "neighbourhood": {key: hood[key] for key in ("mutants", "compiled", "seeds")}
            | {"digests": len(hood["digests"])},
            "authors": authors, "novel_distinct_all": len(every),
            "stage1_proposer": min(priced, key=lambda a: authors[a]["usd_per_novel_distinct"]) if priced else None,
            "usd_committed": round(committed_usd(entries), 4), "closed": closed(entries),
            "stopped_authors": sorted(stopped(entries)), "proposals": proposals}


def markdown(found):
    def fmt(value):
        return "-" if value is None else f"{value:.4f}" if isinstance(value, float) else str(value)
    lines = ["# Proposer smoke read-out", "", found["note"], "",
             "| author | calls | by status | compiled (95%) | distinct | =parent | in neighbourhood | novel (distinct, "
             "unique) | USD | USD a call | USD a compiled | USD a distinct novel | wall s | ran the compiler |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for author, a in found["authors"].items():
        lines.append(f"| {author} | {a['calls']} | {a['by_status']} | {a['compiled']} {a['compiled_share_wilson95']} | "
                     f"{a['distinct']} | {a['equal_to_parent']} | {a['in_neighbourhood']} | {a['novel']} "
                     f"({a['novel_distinct']}, {a['novel_distinct_unique']}) | {fmt(a['usd'])} | "
                     f"{fmt(a['usd_per_call'])} | {fmt(a['usd_per_compiled'])} | {fmt(a['usd_per_novel_distinct'])} | "
                     f"{a['wall_sec']} | {a['compiler_seen']} |")
    lines += ["", "Refusals by code: " + "; ".join(f"{a}: {r['refused']}" for a, r in found["authors"].items()), "",
              "Novel proposals:", ""]
    lines += [f"- {p['id']} ({p['seed']}): {json.dumps(p['features'])}"
              for p in found["proposals"] if p.get("features")]
    lines += ["", f"Stage 1 proposer (lowest USD per distinct novel compiled proposal among {', '.join(STRONG)}): "
              f"{found['stage1_proposer'] or 'none'}. Distinct novel over all authors: {found['novel_distinct_all']}.",
              f"Committed: USD {found['usd_committed']:.4f}. Closed: {found['closed'] or 'no'}. "
              f"Authors stopped: {found['stopped_authors'] or 'none'}.", ""]
    return "\n".join(lines)


def write_readout(work, ledger):
    found = readout(work, ledger)
    out = Path(work) / "results"
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "readout.json", found)
    (out / "readout.md").write_text(markdown(found))
    print(markdown(found))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    built = sub.add_parser("inputs")
    built.add_argument("--work", type=Path, required=True)
    built.add_argument("--sets", type=int, default=SETS, help="sets of three failed runs a seed (a test's fewer)")
    go = sub.add_parser("run")
    go.add_argument("--runtime", type=Path, required=True)
    go.add_argument("--work", type=Path, required=True)
    go.add_argument("--scope", choices=("first5", "rest"), required=True)
    go.add_argument("--mode", choices=("live", "rehearsal"), required=True)
    go.add_argument("--plan", type=Path, help="a rehearsal's plan copy; a live run reads the plan as section 7 says")
    go.add_argument("--after-limit", help="the owner's meter reading after a usage limit's reset")
    go.add_argument("--only", nargs="*", default=(), choices=tuple(AUTHORS), help="a rehearsal's authors")
    sub.add_parser("readout").add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "inputs":
            print(build_inputs(args.work, args.sets))
        elif args.command == "readout":
            write_readout(args.work, state_dir() / "ledger.jsonl")
        else:
            if args.mode == "live" and (args.only or args.plan):
                raise SystemExit("--only and --plan are a rehearsal's; a live run takes neither")
            return run(args.runtime, args.work, args.plan, args.mode, args.scope, args.after_limit, tuple(args.only))
    except SystemExit as error:
        if not isinstance(error.code, str):
            raise
        print(f"refused: {error.code}", file=sys.stderr)
        return 5 if args.command == "run" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
