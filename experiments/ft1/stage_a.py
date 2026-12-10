"""FT-1 stage A (docs/plans/2026-12-09-ft1-stage-a-plan.md): four arms on eight check-withheld tasks of seed-set
study 2, every run scored by its package's hidden set. Nothing here runs without the plan's approval row.

  python -m experiments.ft1.stage_a select                       the rule's order and the eight tasks it gives
  python -m experiments.ft1.stage_a oracle --runtime RT          the oracle check (no model call): writes oracle.json
  python -m experiments.ft1.stage_a run ...                      the stage; only through run_stage_a.sh
  python -m experiments.ft1.stage_a readout --work W             the readout again, from the ledger

The task packages, the unit runner's parts and the hidden check are study 2's kit (`experiments/seed_set`, read
only): `compare.prepare.run_arm` builds each run's clone, sandbox and shims; `seed_set.host.hidden_check` scores its
final patch behind the no-provider guard; `seed_set.units` and the pure helpers of `seed_set.study` meter, audit and
classify it. That kit's runner (`study.py`) is not called: its ledger, freeze, tranches and caps are study 2's. The
stage's own ledger is `~/.local/state/ft1-stage-a/ledger.jsonl` whatever the paths given; the cells it runs, the caps
and the ceiling are this module's constants, and the approval row in the plan's ledger must name them.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from types import SimpleNamespace

from experiments.compare import prepare, sandbox
from experiments.compare.repos import dump, load, main_checkout, runtime_commit
from experiments.seed_set import anchors, build_tasks, host, study, units
from experiments.seed_set.spend import CLI
from orchestrator.providers.pricing import load_price_table
from orchestrator.providers.types import ProviderSessionMetadataMode
from orchestrator.providers.usage import usage_from_stdout

KIT = Path(__file__).resolve().parent
PROGRAMS, SEED_SET = KIT / "programs", KIT.parent / "seed_set"
ORACLE, PLAN = KIT / "oracle.json", Path("docs/plans/2026-12-09-ft1-stage-a-plan.md")
DRAW_SEED = "seed-set-2026-11-11"  # study 2's rank: sha256("<seed>|<fix commit>"), build_tasks.rank
STUDY_2_RAN = ("8dbd13c7b8",)  # the one probe task study 2 has run (its ledger, 2026-12-07)
TASKS, SCREEN, REPS = 8, 3, 2
S, H, L = "claude-sonnet-5-5", "claude-haiku-5-5", "gpt-6-luna"
EFFORT = "medium"
DIRECT = ("task", "repo", "model", "effort")
ARMS = {  # arm: its program, entry, model, provider calls at most, and the workflow inputs it takes
    "pipeline": {"source": "pipeline.orc", "entry": "pipeline::run", "model": S, "calls": 3, "inputs": ("task", "repo")},
    "sonnet": {"source": "direct.orc", "entry": "direct::run", "model": S, "calls": 1, "inputs": DIRECT},
    "haiku": {"source": "direct.orc", "entry": "direct::run", "model": H, "calls": 1, "inputs": DIRECT},
    "luna": {"source": "direct.orc", "entry": "direct::run", "model": L, "calls": 1, "inputs": DIRECT},
}
PER_CALL_USD = {S: 1.50, H: 0.50, L: 0.50}  # the worst case a call reserves (FT-1's terms)
CAPS = {"wiring": {S: 4, H: 1, L: 1}, "stage-a": {S: 32, H: 8, L: 8}}
CEILING_USD = {"wiring": 7.0, "stage-a": 40.0}
WIDTH = 2  # units in flight at once
# Built-in tools a CLI release or a server-side feature flag added after the harness's allowlist was frozen. Each is
# denied in every Claude unit's own user settings, so a session's tool surface stays the frozen one (the stopped
# wiring check of 2026-12-09: McpTaskCheck in the second call of a pipeline, after the first had cached the flags).
DENIED_TOOLS = ("McpTaskCheck",)
PINS = {"claude": "2.1.339 (Claude Code)", "codex": "codex-cli 0.171.0"}  # the CLIs a paid run must find
CLAUDE_SHA256 = "d75a18d2410ad9e4975803acf90135def745fa25a676baf84387265e82254bfe"  # that 2.1.339 binary (study 2's pin)
FIELDS = ("input", "output", "cache_read", "cache_write")
SECRET_NAMES = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.I)
APPROVAL = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bAPPROVE ft1-stage-a\b([^|\n]*)", re.M)
STOP_ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bSTOP ft1-stage-a\b", re.M)
VOID = ("incident", "cut", "interrupted")
LOCK = RLock()


class Refused(Exception):
    """A start the ledger does not admit (closed, a cap, the ceiling): nothing was reserved."""


# --- the tasks and the oracle check -----------------------------------------------------------------------------

def task_rows():
    return [json.loads(line) for line in (SEED_SET / "tasks.jsonl").read_text().splitlines()]


def rank(commit):
    return hashlib.sha256(f"{DRAW_SEED}|{commit}".encode()).hexdigest()


def rule_order(rows=None):
    """Study 2's probe draw (`draw` == "probe") in rank order, recomputed from the seed, without the task study 2
    has run: the check-withheld packages FT-1 takes, in the order it takes them."""
    drawn = [row for row in (rows or task_rows()) if row.get("draw") == "probe"]
    if bad := [row["id"] for row in drawn if row["rank"] != rank(row["commit"])]:
        raise SystemExit(f"tasks.jsonl ranks differ from the seed's for {bad}")
    return [row["withheld_id"] for row in sorted(drawn, key=lambda row: rank(row["commit"]))
            if row["id"] not in STUDY_2_RAN]


def package(task):
    return SEED_SET / "tasks" / task


def hidden_nodes(task):
    return (package(task) / "hidden_tests.txt").read_text().split()


def expected_failures(task):
    """The nodes the untouched base must fail: study 2's anchor record of the base, which must be the head of the
    package's hidden list (the packaging rule puts the fail-to-pass nodes first, the visible one leading)."""
    entry = load(SEED_SET / "anchor_stability.json")[task]
    if entry["sha256"] != build_tasks.package_hash(package(task)):
        raise SystemExit(f"{task}: the anchor record is of another package version")
    failing = sorted(entry["runs"][0][f"{task}-base"])
    if not failing or failing != sorted(hidden_nodes(task)[:len(failing)]):
        raise SystemExit(f"{task}: the recorded base failures are not the head of hidden_tests.txt")
    return failing


def oracle_task(task, runtime, reps=REPS):
    """`reps` times: the reference fix and the untouched base, each on a fresh clone scored by the hidden set behind
    the guard. Passes when the reference fails nothing and the base fails exactly the expected nodes every time."""
    pkg, expected, runs = package(task), expected_failures(task), []
    for _ in range(reps):
        started = time.monotonic()
        reference = host.hidden_check(pkg, pkg / "anchors" / f"{task}-upstream.diff", runtime)
        base = host.hidden_check(pkg, pkg / "anchors" / f"{task}-base.diff", runtime)
        runs.append({"reference": reference, "base": base, "seconds": round(time.monotonic() - started, 1)})
    passed = all(run["reference"]["passed"] is True and run["base"]["passed"] is False
                 and sorted(run["base"]["failing"]) == expected for run in runs)
    return {"sha256": build_tasks.package_hash(pkg), "passed": passed, "hidden_nodes": len(hidden_nodes(task)),
            "expected_base_failing": expected, "runs": runs}


def oracle(runtime, out=ORACLE, width=4):
    """The oracle check over the rule's order until eight tasks pass, a failing task replaced by the next; writes
    `out` with the tasks, the replacements and the scoring path (seed_set.anchors's hash of the kit's and the
    harness's modules, Python and pytest) the launcher requires."""
    order, entries = rule_order(), {}
    with ThreadPoolExecutor(width) as pool:
        while (need := TASKS - sum(e["passed"] for e in entries.values())) and len(entries) < len(order):
            batch = order[len(entries):len(entries) + need]
            for task, entry in zip(batch, pool.map(lambda t: oracle_task(t, runtime), batch)):
                entries[task] = entry
                print(task, "passed" if entry["passed"] else "FAILED", [r["seconds"] for r in entry["runs"]], flush=True)
    chosen = [task for task in order if entries.get(task, {}).get("passed")][:TASKS]
    dump(out, {"rule": f"study 2's probe draw in sha256('{DRAW_SEED}|<fix commit>') order without {list(STUDY_2_RAN)}; "
                       f"the first {TASKS} that pass, a failure replaced by the next; the first {SCREEN} screen",
               "scoring_path": anchors.scoring_path_hash(Path(runtime)), "reps": REPS,
               "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "order": order,
               "replaced": [task for task in order[:len(entries)] if not entries[task]["passed"]],
               "selected": chosen, "screen": chosen[:SCREEN], "held_out": chosen[SCREEN:], "tasks": entries})
    return chosen


def require_oracle(runtime):
    """The committed oracle record, refused unless it gives eight tasks, each passed at its current package hash, on
    the runtime's scoring path."""
    found = load(ORACLE)
    if found["scoring_path"] != anchors.scoring_path_hash(Path(runtime)):
        raise SystemExit("oracle.json was measured on another scoring path: run `stage_a oracle` on this runtime")
    tasks = found["tasks"]
    if len(found["selected"]) != TASKS or any(not tasks[t]["passed"] or tasks[t]["sha256"] !=
                                              build_tasks.package_hash(package(t)) for t in found["selected"]):
        raise SystemExit("oracle.json does not give eight passing tasks at their current package hashes")
    return found


def wiring_cells(selected):
    """The wiring check: every arm once on the two tasks with the fewest hidden nodes (the pipeline and Luna on the
    first, Haiku and Sonnet on the second)."""
    first, second = sorted(selected, key=lambda t: (len(hidden_nodes(t)), selected.index(t)))[:2]
    return [(first, "pipeline"), (first, "luna"), (second, "haiku"), (second, "sonnet")]


def planned(selected):
    wiring = wiring_cells(selected)
    return wiring + [(task, arm) for task in selected for arm in ARMS if (task, arm) not in wiring]


# --- the ledger ---------------------------------------------------------------------------------------------------

def state_dir():
    return Path.home() / ".local" / "state" / "ft1-stage-a"


def rows(ledger):
    return [json.loads(line) for line in ledger.read_text().splitlines()] if ledger.is_file() else []


def record(ledger, event, **fields):
    with LOCK:
        entry = {"seq": len(rows(ledger)) + 1, "time": time.time(), "event": event, **fields}
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open("a") as out:
            out.write(json.dumps(entry, default=str) + "\n")
    return entry


def events(entries, name):
    return {row["cell"]: row for row in entries if row["event"] == name}


def closed(entries):
    """Why no start is admitted (a stop; a pause no later resume answered), or None."""
    if stops := [row for row in entries if row["event"] == "stop"]:
        return f"stopped: {stops[0]['reason']}"
    last = {row["event"]: row["seq"] for row in entries}
    if last.get("pause", 0) > last.get("resume", 0):
        return "paused at a usage limit: run again with --after-limit once it has reset"
    return None


def committed_usd(entries):
    """Settled priced cost plus the worst case of every unit still in flight."""
    settled = events(entries, "settle")
    return sum(row["usd"] for row in settled.values()) + sum(
        row["usd_reserved"] for cell, row in events(entries, "start").items() if cell not in settled)


def reserve(ledger, scope, cell, model, calls):
    """Record a start, or refuse it: closed, past the model's call cap, or past the priced ceiling."""
    with LOCK:
        entries = rows(ledger)
        if why := closed(entries):
            raise Refused(why)
        if cell in events(entries, "start"):
            raise Refused(f"{cell} has started before; no cell runs twice")
        used = sum(row["calls"] for row in events(entries, "start").values() if row["model"] == model)
        if used + calls > CAPS[scope][model]:
            raise Refused(f"{cell}: {model} would pass its cap of {CAPS[scope][model]} calls ({used} reserved)")
        usd = calls * PER_CALL_USD[model]
        if (committed := committed_usd(entries)) + usd > CEILING_USD[scope] + 1e-9:
            raise Refused(f"{cell}: USD {committed:.4f} committed and USD {usd:g} more would pass the "
                          f"{scope} ceiling of USD {CEILING_USD[scope]:g}")
        return record(ledger, "start", cell=cell, model=model, calls=calls, usd_reserved=usd)


@contextmanager
def exclusive(state):
    state.mkdir(parents=True, exist_ok=True)
    with open(state / "ft1.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"another stage A command holds {state / 'ft1.lock'}") from None
        yield


def recover(ledger):
    """A start with no settle was left by a launcher that died: void, counted at its worst case, never run again."""
    entries = rows(ledger)
    for cell, start in events(entries, "start").items():
        if cell not in events(entries, "settle"):
            records = events(entries, "prepared").get(cell, {}).get("records")
            if records and Path(records, "record.json").is_file():
                units.forget_credentials(load(Path(records, "record.json"))["sandbox"]["home"])
            record(ledger, "settle", cell=cell, status="interrupted", usd=start["usd_reserved"], passed=None,
                   why="its launcher ended before settling it; its tree, if any, is left for the operator")
            print(f"{cell}: interrupted, counted at USD {start['usd_reserved']:g}", file=sys.stderr)


# --- the approval and the launch checks ---------------------------------------------------------------------------

def caps_text(scope):
    caps = CAPS[scope]
    return f"caps=sonnet:{caps[S]},haiku:{caps[H]},luna:{caps[L]} ceiling=USD{CEILING_USD[scope]:g}"


def approval(text, commit):
    """(scope, row) of the last approval row of the plan's ledger: `APPROVE ft1-stage-a scope=<wiring|stage-a>
    runtime=<commit, 9 or more hex> caps=... ceiling=USD...` in a row whose first cell is a date, naming this
    runtime's commit and exactly the kit's caps and ceiling for that scope. Refused without one, or after a
    `STOP ft1-stage-a` row."""
    if STOP_ROW.search(text):
        raise SystemExit("the plan's ledger holds a STOP ft1-stage-a row: nothing starts")
    found = APPROVAL.findall(text)
    if not found:
        raise SystemExit("the plan's ledger holds no `APPROVE ft1-stage-a` row: stage A is not approved")
    terms = found[-1]
    scope = re.search(r"\bscope=(wiring|stage-a)\b", terms)
    named = re.search(r"\bruntime=([0-9a-f]{9,40})\b", terms)
    if not scope or not named or not commit.startswith(named.group(1)):
        raise SystemExit(f"the approval row names no scope or another runtime than {commit}: {terms.strip()}")
    if caps_text(scope.group(1)) not in terms:
        raise SystemExit(f"the approval row's caps differ from the kit's `{caps_text(scope.group(1))}`")
    return scope.group(1), terms.strip()


def require_clean_environment():
    """No variable whose name looks like a credential reaches this process or its children (the launcher's env -i
    keeps them out; this refuses if one got through)."""
    if bad := sorted(name for name in os.environ if SECRET_NAMES.search(name)):
        raise SystemExit(f"credential-like variables in the environment: {bad}; launch through run_stage_a.sh")


def cli_versions(mode):
    """`--version`, resolved path and sha256 of the `claude` and `codex` on PATH: stand-ins in a rehearsal, exactly
    the pinned versions (`PINS`) in a paid run."""
    found = {}
    for cli in ("claude", "codex"):
        done = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=60)
        version = (done.stdout or done.stderr).strip()
        wanted = "stand-in" in version if mode == "rehearsal" else version == PINS[cli]
        if done.returncode or not wanted:
            raise SystemExit(f"{cli} --version gave {version!r} (exit {done.returncode}) in a {mode} run")
        path = Path(shutil.which(cli)).resolve()
        found[cli] = {"version": version, "path": str(path),
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if mode == "live" and found["claude"]["sha256"] != CLAUDE_SHA256:
        raise SystemExit(f"{found['claude']['path']} is not the pinned 2.1.339 binary (sha256 {CLAUDE_SHA256})")
    return found


def deny_tools(home):
    """Add `DENIED_TOOLS` to the permission denials of a unit's own Claude user settings (`~/.claude/settings.json`
    of its private home, which its sessions read beneath the harness's managed settings)."""
    path = Path(home) / ".claude" / "settings.json"
    settings = json.loads(path.read_text()) if path.is_file() else {}
    permissions = settings.setdefault("permissions", {})
    permissions["deny"] = sorted(set(permissions.get("deny") or []) | set(DENIED_TOOLS))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=1) + "\n")


def require_chatgpt_login():
    """`codex login status` must report a ChatGPT login and no API key before any Luna start."""
    done = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, timeout=60)
    text = done.stdout + done.stderr
    if done.returncode or "chatgpt" not in text.lower() or "api key" in text.lower():
        raise Refused(f"`codex login status` does not report a ChatGPT login: {text.strip()[:200]!r}")


def require_sandbox():
    """The harness's sandbox dependencies resolve for this environment (its default discovery admits only the Codex
    CLI its model catalog was taken from, `sandbox.CODEX_VERSION`): refused here, before any start, rather than at
    the first Luna unit's preparation."""
    try:
        sandbox.dependencies(os.environ)
    except (ValueError, OSError) as error:
        raise SystemExit(f"the comparison sandbox cannot be prepared here: {error}") from None


def price_table(runtime):
    """The runtime's frozen price table, refused unless every arm's model has a row: an unpriced model would be
    refused by the runtime's --max-cost-usd (spend_cap_unmetered, model_unpriced) and could not be settled."""
    table = load_price_table(Path(runtime) / "orchestrator" / "providers" / "price_table.json")
    if missing := sorted({spec["model"] for spec in ARMS.values()} - set(table["models"])):
        raise SystemExit(f"no price row for {missing}: nothing starts")
    return table


def tier_ratio(table, model):
    """The table's highest tier over its ordinary rate (the runtime's --max-cost-usd prices every call at it)."""
    rates = table["models"][model]
    tier = rates.get("long_context")
    return max(tier[key] / rates[key] for key in FIELDS if rates[key]) if tier else 1


def context(runtime, work, plan, mode):
    runtime, work = Path(runtime).resolve(), Path(work).resolve()
    if not KIT.is_relative_to(runtime):
        raise SystemExit(f"run the runtime's own kit ({runtime / 'experiments/ft1'}), not {KIT}")
    require_clean_environment()
    require_sandbox()
    commit = runtime_commit(runtime)
    plan = main_checkout(runtime) / PLAN if mode == "live" else Path(plan)
    scope, row = approval(plan.read_text(), commit)
    found = require_oracle(runtime)
    return SimpleNamespace(runtime=runtime, work=work, commit=commit, scope=scope, row=row, mode=mode,
                           table=price_table(runtime), selected=found["selected"], screen=found["screen"],
                           state=state_dir(), ledger=state_dir() / "ledger.jsonl")


# --- one cell -----------------------------------------------------------------------------------------------------

def fix_commit(task):
    return next(row["commit"] for row in task_rows() if row.get("withheld_id") == task)


def prepare_cell(ctx, task, arm):
    """The run's clone, sandbox, shims and command (`prepare.run_arm`), bound to the arm's model, the check's
    boundaries copied in and ignored, the runtime's --max-cost-usd at the unit's worst case at the highest tier."""
    spec = ARMS[arm]
    model, cli = spec["model"], CLI[spec["model"]]
    arm_spec = prepare.ArmSpec(PROGRAMS / spec["source"], spec["entry"], PROGRAMS,
                               SEED_SET / "programs" / study.PROVIDERS[cli], spec["inputs"],
                               command_boundaries=SEED_SET / "programs" / "commands.json")
    sets = (f"model={model}", f"effort={EFFORT}") if "model" in spec["inputs"] else ()
    records = prepare.run_arm(package(task), arm, ctx.work, ctx.runtime, spec=arm_spec, sets=sets,
                              environment=study.launch_env(model, spec["calls"]), skills=cli == "claude",
                              deny_web=True)
    units.disable_resume(records / "resume.sh")
    unit = load(records / "record.json")
    if (bound := study.bound_model(records, unit, cli)) != model:
        raise SystemExit(f"{records}: prepared for {bound}, not {model}")
    if cli == "claude":
        deny_tools(unit["sandbox"]["home"])
    candidate = Path(unit["candidates"][0])
    for name in study.BOUNDARIES:
        shutil.copyfile(SEED_SET / "programs" / name, candidate / name)
    with (candidate / ".git" / "info" / "exclude").open("a") as exclude:
        exclude.write("".join(f"/{name}\n" for name in study.BOUNDARIES))
    units.cap_command(records / "command.sh", spec["calls"] * PER_CALL_USD[model] * tier_ratio(ctx.table, model))
    return records


def run_cell(ctx, task, arm):
    """Check the login, reserve, prepare, launch under the wall-clock guard, settle; returns the settle event."""
    spec, cell = ARMS[arm], f"{task}/{arm}"
    cli, limit_sec = CLI[spec["model"]], study.unit_sec(spec["calls"], study.CALL_SEC)
    units.require_login(limit_sec, provider=cli)
    if cli == "codex":
        require_chatgpt_login()
    reserve(ctx.ledger, ctx.scope, cell, spec["model"], spec["calls"])
    started = time.monotonic()
    try:
        records = prepare_cell(ctx, task, arm)
    except (SystemExit, OSError, ValueError, subprocess.CalledProcessError) as error:
        return record(ctx.ledger, "settle", cell=cell, status="incident", usd=0.0, passed=None, calls=0,
                      why=f"preparation: {error}")
    record(ctx.ledger, "prepared", cell=cell, records=str(records))
    env = study.launch_env(spec["model"], spec["calls"], records / "host-home",
                           withheld=study.stage_withheld(package(task), records))
    status = study.launch(records / "command.sh", env, records / "run.log", limit_sec)
    try:
        facts = settle(ctx, cell, task, arm, records, status) | {"wall_sec": round(time.monotonic() - started, 1)}
    except SystemExit as error:  # a check that could not run: void, at the unit's worst case
        return record(ctx.ledger, "settle", cell=cell, records=str(records), status="incident", passed=None,
                      usd=spec["calls"] * PER_CALL_USD[spec["model"]], why=f"settlement: {error}")
    dump(records / "ft1.json", facts)
    return record(ctx.ledger, "settle", cell=cell, records=str(records), **summary(facts, spec))


def summary(facts, spec):
    """The settle event's figures; a cut unit counts at its worst case."""
    usd = spec["calls"] * PER_CALL_USD[spec["model"]] if facts["status"] == "cut" else facts["usd"]
    keys = ("status", "passed", "calls", "tokens", "wall_sec", "outcome", "why", "scan_hits", "over_reserved",
            "visible_node_passed", "hidden_failing", "usd_missing")
    return {key: facts.get(key) for key in keys} | {"usd": usd, "usd_metered": facts["usd"]}


def settle(ctx, cell, task, arm, records, status):
    spec, unit = ARMS[arm], load(records / "record.json")
    units.forget_credentials(unit["sandbox"]["home"])
    facts = {"calls": units.physical_calls(records), "exit": status}
    if facts["calls"] > spec["calls"]:
        record(ctx.ledger, "stop", reason=f"{cell}: {facts['calls']} calls, more than the {spec['calls']} reserved")
    facts |= collected(records, status, fix_commit(task))
    facts |= limits(ctx, cell, records, unit["sandbox"]["home"], facts)
    facts |= audited(ctx, cell, records, unit, facts["calls"], spec["model"])
    facts |= scored(ctx, task, facts)
    facts |= priced(ctx, records, spec)
    if why := units.remove_tree(unit["tree"], ctx.work):
        facts["tree_left"] = why
    status_of = "cut" if facts.get("cut") else "incident" if facts.get("incident") else "observed"
    return facts | {"status": status_of, "why": facts.get("incident") or (facts.get("cut") or {}).get("rule"),
                    "passed": facts.get("passed") if status_of == "observed" else None}


def collected(records, status, fix):
    try:
        found = prepare.collect(records)
    except SystemExit as error:
        if status == "timeout":
            return {"outcome": "failed", "failure": {"code": "wall_clock_timeout"}}
        return {"incident": f"collect: {error}"}
    facts = {"outcome": found["outcome"], "failure": found["failure"], "run_wall_sec": found["wall_clock_sec"],
             "scan_hits": len(prepare.scan(records, fix))}
    if found["outcome"] == "completed" and "final" in found["patches"]:
        facts["final_patch"] = str(records / found["patches"]["final"])
    return facts


def limits(ctx, cell, records, home, facts):
    """A usage limit, paid extra usage or a Codex credit balance pauses every start; a limit that cut the unit makes
    it `cut` (void, counted at its worst case). Any other provider error of a failed run is an incident."""
    if (pause := units.usage_limit(records, home=home)) or (pause := units.credit_balance(home)):
        record(ctx.ledger, "pause", cell=cell, limit=pause)
    if cut := units.usage_limit(records, cutting=True, home=home):
        return {"cut": cut}
    if facts.get("outcome") == "failed" and "incident" not in facts and (why := units.provider_incident(records)):
        return {"incident": f"provider: {why}"}
    return {}


def audited(ctx, cell, records, unit, made, model):
    """The session audit of the unit's CLI and the tool allowlist; another model's answer stops the stage."""
    reason, policy, sessions = study.audit(records, unit, made, model, EFFORT)
    if policy:
        record(ctx.ledger, "stop", reason=f"forbidden model in {cell}: {policy}")
    reason = reason or units.isolation_breach(records)
    return {"sessions": len(sessions)} | ({"incident": f"session audit: {reason}"} if reason else {})


def scored(ctx, task, facts):
    """The hidden set on the run's final patch (a run without one fails it); a check past its backstop is void."""
    if facts.get("incident") or facts.get("cut"):
        return {}
    if "final_patch" not in facts:
        return {"passed": False}
    pkg = package(task)
    hidden = host.hidden_check(pkg, Path(facts["final_patch"]), ctx.runtime)
    if hidden.get("timed_out"):
        return {"incident": f"hidden check: {hidden['timed_out']}"}
    return {"passed": hidden["passed"] is True, "hidden_failing": len(hidden["failing"]),
            "visible_node_passed": hidden_nodes(task)[0] not in hidden["failing"],
            "reference_patch": units.is_reference_patch(Path(facts["final_patch"]), pkg)}


def priced(ctx, records, spec):
    found = units.priced(records, ctx.table, PER_CALL_USD[spec["model"]], spec["model"])
    reserved = spec["calls"] * PER_CALL_USD[spec["model"]]
    return {"usd": found["usd"], "usd_missing": found["missing"], "tokens": tokens(records, spec["model"]),
            "over_reserved": found["usd"] > reserved}


def tokens(records, model):
    """The unit's metered tokens summed from each call's stream usage, or None when a call reported none."""
    total = 0
    for call in units.calls(records):
        if not (call / "prompt.txt").is_file():
            continue
        codex = units.provider(call) == units.CODEX
        mode = (ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT if codex
                else ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT)
        stdout = call / "stdout.txt"
        usage = usage_from_stdout(mode.value, stdout.read_bytes() if stdout.is_file() else b"",
                                  model=model if codex else None)
        if usage.get("status") != "reported":
            return None
        total += sum(value or 0 for row in usage["rows"] for value in row["tokens"].values())
    return total


# --- the stage ----------------------------------------------------------------------------------------------------

def run_cells(ctx, cells):
    """Start `cells` `WIDTH` at a time in order; after the first refusal nothing more starts. The refusals."""
    refusals = []

    def one(cell):
        if refusals:
            return
        try:
            run_cell(ctx, *cell)
        except Refused as error:
            refusals.append(str(error))
        except SystemExit as error:  # a login refused before the reservation: nothing was reserved
            refusals.append(f"{cell[0]}/{cell[1]}: {error}")
    with ThreadPoolExecutor(WIDTH) as pool:
        list(pool.map(one, cells))
    return refusals


def wiring_fault(row):
    """Why a settled wiring cell fails the wiring check, or None (an observation with complete metering, or a cell a
    usage limit cut, which the pause answers)."""
    if row["status"] == "cut":
        return None
    if row["status"] != "observed":
        return f"{row['status']} ({row.get('why')})"
    return "unmetered" if row.get("tokens") is None or row.get("usd_missing") else None


def wiring_gate(ctx, cells):
    """Every wiring cell among `cells` has settled without a fault; a fault records a stop. Whether the stage may go
    on."""
    entries = rows(ctx.ledger)
    if any(row["event"] == "wiring_passed" for row in entries):
        return True
    settled, wiring = events(entries, "settle"), [f"{t}/{a}" for t, a in cells]
    if not wiring:  # a rehearsal's --only without a wiring task: nothing to judge, nothing recorded
        return True
    if any(cell not in settled for cell in wiring):
        return False
    if faults := [f"{cell}: {why}" for cell in wiring if (why := wiring_fault(settled[cell]))]:
        record(ctx.ledger, "stop", reason=f"the wiring check failed: {faults}")
        return False
    record(ctx.ledger, "wiring_passed", cells=wiring)
    return True


def run(runtime, work, plan, mode, after_limit=None, only=()):
    """The stage under its approval: the wiring cells first, then (scope stage-a) the rest; the readout. Exit 0 when
    nothing is left to start, 4 while paused, 5 after a stop or a refusal."""
    ctx = context(runtime, work, plan, mode)
    with exclusive(ctx.state):
        opened(ctx, after_limit)
        refusals = run_stage(ctx, only)
        write_readout(ctx.work, ctx.ledger, ctx.selected, ctx.screen)
    for line in refusals:
        print(f"refused: {line}", file=sys.stderr)
    why = closed(rows(ctx.ledger)) or ""
    return 4 if why.startswith("paused") else 5 if refusals or why else 0


def opened(ctx, after_limit):
    """Settle what a dead launcher left, answer a pause with the owner's reading, refuse while closed, record the
    launch: the approval, the runtime, the CLIs' versions and the environment's variable names."""
    recover(ctx.ledger)
    if after_limit is not None:
        if not (closed(rows(ctx.ledger)) or "").startswith("paused"):
            raise SystemExit("--after-limit answers an open usage-limit pause; there is none")
        record(ctx.ledger, "resume", reading=after_limit)
    if why := closed(rows(ctx.ledger)):
        raise SystemExit(why)
    record(ctx.ledger, "launch", scope=ctx.scope, approval=ctx.row, runtime=ctx.commit, mode=ctx.mode,
           clis=cli_versions(ctx.mode), environment=sorted(os.environ), load=os.getloadavg()[0])


def run_stage(ctx, only):
    cells = [c for c in planned(ctx.selected) if not only or c[0] in only]
    wiring = [c for c in cells if c in wiring_cells(ctx.selected)]
    refusals = run_cells(ctx, todo(ctx, wiring))
    if not refusals and wiring_gate(ctx, wiring) and ctx.scope == "stage-a":
        refusals = run_cells(ctx, todo(ctx, cells))
    return refusals


def todo(ctx, cells):
    started = events(rows(ctx.ledger), "start")
    return [cell for cell in cells if f"{cell[0]}/{cell[1]}" not in started]


# --- the readout --------------------------------------------------------------------------------------------------

def gate(cells, screen):
    """FT-1's gate after stage A, over the pass counts: a cheap single agent (Haiku or Luna) passing at least as many
    tasks as the better of Sonnet and the pipeline, or fewer than two screen tasks with a passing pipeline, stops
    the line. Incomplete while a cell is unsettled."""
    if any(cell["status"] in ("not run", "in flight") for cell in cells):
        return {"outcome": "incomplete", "reasons": ["not every cell has settled"]}
    passes = {arm: sum(c["passed"] is True for c in cells if c["arm"] == arm) for arm in ARMS}
    parents = sum(c["passed"] is True for c in cells if c["arm"] == "pipeline" and c["task"] in screen)
    reasons = [why for why, hit in (
        ("a cheap single agent passes as many tasks as the better of Sonnet and the pipeline: nothing to place",
         max(passes["haiku"], passes["luna"]) >= max(passes["sonnet"], passes["pipeline"])),
        ("fewer than two of the three screen tasks have a passing pipeline", parents < 2)) if hit]
    return {"outcome": "stop" if reasons else "continue to stage B (its own approval)", "reasons": reasons,
            "passes": passes, "screen_parents": parents}


def cell_rows(entries, selected):
    started, settled = events(entries, "start"), events(entries, "settle")
    found = []
    for task in selected:
        for arm in ARMS:
            cell = f"{task}/{arm}"
            row = settled.get(cell) or {"status": "in flight" if cell in started else "not run"}
            found.append({"task": task, "arm": arm, "model": ARMS[arm]["model"], "status": row["status"],
                          "passed": row.get("passed"), "calls": row.get("calls"), "tokens": row.get("tokens"),
                          "usd": row.get("usd"), "wall_sec": row.get("wall_sec"), "why": row.get("why"),
                          "visible_node_passed": row.get("visible_node_passed"),
                          "over_reserved": row.get("over_reserved"), "scan_hits": row.get("scan_hits")})
    return found


def arm_rows(cells):
    return {arm: arm_row(arm, [c for c in cells if c["arm"] == arm]) for arm in ARMS}


def arm_row(arm, mine):
    costs = [c["usd"] for c in mine if c["usd"] is not None]
    return {"model": ARMS[arm]["model"], "passed": sum(c["passed"] is True for c in mine),
            "observed": sum(c["status"] == "observed" for c in mine),
            "void": sum(c["status"] in VOID for c in mine), "tasks": len(mine), "usd": round(sum(costs), 4),
            "usd_per_task": round(sum(costs) / len(costs), 4) if costs else None,
            "tokens": sum(c["tokens"] or 0 for c in mine), "wall_sec": round(sum(c["wall_sec"] or 0 for c in mine), 1)}


def readout(ledger, selected, screen):
    entries = rows(ledger)
    cells = cell_rows(entries, selected)
    return {"screen": screen, "selected": selected, "cells": cells, "arms": arm_rows(cells), "gate": gate(cells, screen),
            "usd_committed": round(committed_usd(entries), 4), "closed": closed(entries),
            "note": "Stage A is a screen on eight tasks: hidden-set passes and measure-free figures, not a result."}


def markdown(found):
    def fmt(value):
        return "-" if value is None else f"{value:.4f}" if isinstance(value, float) else str(value)
    lines = ["# FT-1 stage A readout", "", found["note"], "", "| arm | model | passed | observed | void | USD | "
             "USD a task | tokens | wall s |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {arm} | {a['model']} | {a['passed']} of {a['tasks']} | {a['observed']} | {a['void']} | "
              f"{fmt(a['usd'])} | {fmt(a['usd_per_task'])} | {a['tokens']} | {a['wall_sec']} |"
              for arm, a in found["arms"].items()]
    lines += ["", "| task | arm | status | passed | calls | tokens | USD | wall s | note |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {c['task']}{' (screen)' if c['task'] in found['screen'] else ''} | {c['arm']} | {c['status']} | "
              f"{fmt(c['passed'])} | {fmt(c['calls'])} | {fmt(c['tokens'])} | {fmt(c['usd'])} | "
              f"{fmt(c['wall_sec'])} | {c['why'] or ''} |" for c in found["cells"]]
    g = found["gate"]
    lines += ["", f"Gate: **{g['outcome']}**" + "".join(f"; {why}" for why in g["reasons"]),
              f"Committed: USD {found['usd_committed']:.4f}. Closed: {found['closed'] or 'no'}.", ""]
    return "\n".join(lines)


def write_readout(work, ledger, selected, screen):
    found = readout(ledger, selected, screen)
    out = Path(work) / "results"
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "readout.json", found)
    (out / "readout.md").write_text(markdown(found))
    print(markdown(found))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("select")
    sub.add_parser("oracle").add_argument("--runtime", type=Path, required=True)
    go = sub.add_parser("run")
    go.add_argument("--runtime", type=Path, required=True)
    go.add_argument("--work", type=Path, required=True)
    go.add_argument("--mode", choices=("live", "rehearsal"), required=True)
    go.add_argument("--plan", type=Path, help="a rehearsal's plan copy; a live run reads the main checkout's plan")
    go.add_argument("--after-limit", help="the owner's meter reading after a usage limit's reset")
    go.add_argument("--only", nargs="*", default=(), help="a rehearsal's tasks")
    sub.add_parser("readout").add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "select":
        order = rule_order()
        print(json.dumps({"order": order, "first_eight": order[:TASKS], "screen": order[:SCREEN]}, indent=1))
    elif args.command == "oracle":
        oracle(args.runtime.resolve())
    elif args.command == "readout":
        found = load(ORACLE)
        write_readout(args.work, state_dir() / "ledger.jsonl", found["selected"], found["screen"])
    else:
        if args.mode == "live" and (args.only or args.plan):
            raise SystemExit("--only and --plan are a rehearsal's; a live run takes neither")
        return run(args.runtime, args.work, args.plan, args.mode, args.after_limit, tuple(args.only))
    return 0


if __name__ == "__main__":
    sys.exit(main())
