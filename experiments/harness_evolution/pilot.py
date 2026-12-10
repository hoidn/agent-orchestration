"""Harness evolution, experiment 2 (docs/plans/2026-12-09-harness-evolution-plan.md, section 3): eight harness programs
on twelve oracle-checked check-withheld tasks of seed-set study 2, three trials a cell, every run scored by its
package's hidden set. Nothing here runs without the plan's approval row.

  python -m experiments.harness_evolution.pilot select                 the rule's order per tier and its first tasks
  python -m experiments.harness_evolution.pilot oracle --runtime RT    the oracle check (no model call): pilot_oracle.json
  python -m experiments.harness_evolution.pilot run ...                the pilot; only through run_pilot.sh
  python -m experiments.harness_evolution.pilot readout --work W       the read-out again, from the ledger

This is FT-1 stage A's launcher (`experiments.ft1.stage_a`, read only) with other tasks, other programs, three trials a
cell and units that may run two CLIs. Everything of it that does not depend on FT-1's own constants is imported from
it: the oracle check of one task, the ledger's events, the pause and stop rules, the approval's launch checks, the
collection, the hidden-set scoring and the wiring gate. What is written here is what differs: the task rule, the
programs and their call maxima per model, the caps, the reservation of calls per model, the unit's preparation and
binding check for one or two CLIs, the session audit and metering of a unit that holds both CLIs' sessions, and the
read-out. A unit is prepared by the comparison harness's own `prepare.run_arm` with a providers file holding the
bindings of the CLIs its program names and nothing else (written under the work root at launch); its launch
environment carries `COMPARE_CLAUDE_MODELS=claude-haiku-5-5` when the program names Claude Code (the empty string,
which denies Claude in the unit, when it does not), `COMPARE_CODEX_MODELS=gpt-6-luna` when it names Codex (absent when
it does not; the shims pass it to the model guard as `ORC_ALLOWED_CODEX_MODELS`, since these programs take no
`model` input from which `run_arm` would write it into the command) and `COMPARE_MAX_CALLS` at the unit's cap.

The ledger is `~/.local/state/hevo-e2b/ledger.jsonl` whatever the paths given; the cells, caps and ceiling are this
module's constants, and the approval row in the plan's ledger must name them. `hevo-e2` holds the first wiring cell
alone (`FIRST`): it ran once, its first call was killed at the call limit and its gate stopped that ledger. It is
never run again; the read-out takes it from that ledger, and its worst case counts against this one's ceiling.
"""

import argparse
import hashlib
import json
import math
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import NormalDist
from types import SimpleNamespace

from experiments.compare import prepare, scan
from experiments.compare.repos import dump, load, main_checkout, runtime_commit
from experiments.ft1 import stage_a
from experiments.ft1.stage_a import Refused, closed, committed_usd, events, record, rows
from experiments.seed_set import anchors, build_tasks, study, units
from experiments.seed_set.spend import CLI
from orchestrator.providers.pricing import load_price_table

KIT = Path(__file__).resolve().parent
PROGRAMS, SEED_SET = KIT / "pilot_programs", KIT.parent / "seed_set"
ORACLE, PLAN = KIT / "pilot_oracle.json", Path("docs/plans/2026-12-09-harness-evolution-plan.md")
BRANCH_WORKTREE = Path(".worktrees/px-hevo")  # the plan's authoritative copy until the branch is merged (its section 7)
ORDER_SEED = "harness-evolution-pilot-2026-12-09"  # order within a tier: sha256("<seed>|<fix commit>")
QUOTAS = {"T3": 2, "T2": 6, "T1": 4}  # passing tasks per tier, in this order
SETS = ("ladder", "drawn")  # study 2's sets a task may come from, when no draw names it
TRIALS = 3
H, L = "claude-haiku-5-5", "gpt-6-luna"
EFFORT = "medium"
CALLS = {  # the plan's table: provider calls at most per model; the program names the CLI of each model listed
    "single": {H: 1}, "single_luna": {L: 1}, "check_repair": {H: 3}, "check_repair_luna": {L: 3},
    "plan_check_repair": {H: 4}, "review_luna": {H: 2, L: 1}, "retry": {H: 3}, "takeover": {H: 2, L: 1},
}
CONTRASTS = (("check_repair", "single"), ("check_repair_luna", "single_luna"), ("plan_check_repair", "check_repair"),
             ("review_luna", "single"), ("retry", "single"), ("takeover", "retry"), ("single_luna", "single"))
WIRING, WIRING_TASK = "review_luna", "0877dcf095-withheld"  # the wiring cell, trial 0: both CLIs in one unit
STATE = "hevo-e2b"  # the run ledger's directory under ~/.local/state, and the name the plan's approval rows carry
FIRST, FIRST_STATE, FIRST_USD = ("4da856acda-withheld", WIRING, 0), "hevo-e2", 0.50  # the first wiring cell (above)
PER_CALL_USD = 0.50  # the worst case a call reserves, either model (FT-1's)
CLAUDE_WINDOW = 0.90  # the coordinating session's condition: no Claude start once a call reports this seven-day use
WINDOW = re.compile(r'"rate_limit_event".*?"utilization":\s*([0-9.]+)')
CAPS = {"wiring": dict(CALLS[WIRING]),  # the pilot's: every cell at its most, less the first wiring cell's
        "pilot": {H: 540 - CALLS[WIRING][H], L: 216 - CALLS[WIRING][L]}}
CEILING_USD = {"wiring": 2.0, "pilot": 180.0 - FIRST_USD}
WIDTH = 4  # units in flight at once
APPROVAL = re.compile(rf"^\|\s*\d{{4}}-\d{{2}}-\d{{2}}\s*\|[^|\n]*\bAPPROVE {STATE}\b([^|\n]*)", re.M)
STOP_ROW = re.compile(rf"^\|\s*\d{{4}}-\d{{2}}-\d{{2}}\s*\|[^|\n]*\bSTOP {STATE}\b", re.M)
DRAWS, BOOTSTRAP_SEED, LEVELS, POWER = 2000, "hevo-e2-readout", (0.05, 0.1), 0.8
if any("fable" in model.lower() for calls in CALLS.values() for model in calls):
    raise SystemExit("a program of the table names a Fable model")  # at import, whatever python -O does to asserts


def clis_of(program):
    return sorted({CLI[model] for model in CALLS[program]})


def cap_of(program):
    return sum(CALLS[program].values())


def cell_name(cell):
    return "/".join(map(str, cell))


# --- the tasks and the oracle check -----------------------------------------------------------------------------

def rank(commit):
    return hashlib.sha256(f"{ORDER_SEED}|{commit}".encode()).hexdigest()


def checkable(task):
    """Whether FT-1's oracle check can read the package's anchor record: `stage_a.expected_failures` refuses a
    record of another package version and one whose base failures are not the head of the hidden list."""
    try:
        stage_a.expected_failures(task)
    except SystemExit:
        return False
    return True


def eligible(row, stability):
    """A check-withheld package of study 2's ladder or drawn set that no draw names and that is not rejected, of a
    tier the quotas take, with both anchor diffs and an anchor record FT-1's oracle check can read (`checkable`)."""
    task = row.get("withheld_id")
    return bool(row.get("set") in SETS and not row.get("draw") and task and not row.get("rejected")
                and row.get("tier") in QUOTAS and task in stability and checkable(task)
                and all((stage_a.package(task) / "anchors" / f"{task}-{kind}.diff").is_file()
                        for kind in ("upstream", "base")))


def kept_apart(tasks):
    """Refuse any task in FT-1's oracle order or in a row with a draw (study 2's tranches): the pilot shares none."""
    rows_ = stage_a.task_rows()
    taken = set(load(stage_a.ORACLE)["order"]) | {row["withheld_id"] for row in rows_ if row.get("draw")}
    if shared := sorted(set(tasks) & taken):
        raise SystemExit(f"{shared} are FT-1's or a study 2 draw's: the pilot takes none of them")


def rule_order(rows_=None):
    """{tier: the eligible packages in sha256('<ORDER_SEED>|<fix commit>') order}, tiers in the quotas' order."""
    stability = load(SEED_SET / "anchor_stability.json")
    found = [row for row in (rows_ or stage_a.task_rows()) if eligible(row, stability)]
    order = {tier: [row["withheld_id"] for row in sorted(found, key=lambda row: rank(row["commit"]))
                    if row["tier"] == tier] for tier in QUOTAS}
    kept_apart([task for tasks in order.values() for task in tasks])
    return order


def tier_of(task):
    return next(row["tier"] for row in stage_a.task_rows() if row.get("withheld_id") == task)


def oracle(runtime, out=ORACLE, quotas=QUOTAS, only=None, width=4):
    """FT-1's oracle check (`stage_a.oracle_task`) down each tier's order until its quota passes, a failing task
    replaced by the next of its tier; writes `out` in FT-1's record shape. `only` (with `quotas` to match) limits the
    check to those tasks: a rehearsal's. Refuses a tier with fewer eligible tasks than its quota, and one whose
    eligible tasks run out before the quota passes (after writing the record)."""
    order, entries = rule_order(), {}
    if only:
        order = {tier: [task for task in tasks if task in only] for tier, tasks in order.items()}
    if short := [tier for tier, need in quotas.items() if len(order[tier]) < need]:
        raise SystemExit(f"fewer eligible tasks than the quota in {short}")
    with ThreadPoolExecutor(width) as pool:
        for tier, need in quotas.items():
            while (left := need - sum(entries[t]["passed"] for t in order[tier] if t in entries)) > 0 and \
                    (batch := [t for t in order[tier] if t not in entries][:left]):
                for task, entry in zip(batch, pool.map(lambda t: stage_a.oracle_task(t, runtime), batch)):
                    entries[task] = entry
                    print(task, "passed" if entry["passed"] else "FAILED", [r["seconds"] for r in entry["runs"]],
                          flush=True)
    selected = [task for tier, need in quotas.items()
                for task in [t for t in order[tier] if entries.get(t, {}).get("passed")][:need]]
    dump(out, {"rule": f"study 2's ladder and drawn packages without a draw, not rejected, with an anchor record "
                       f"FT-1's oracle check can read, of tiers {list(QUOTAS)}, in "
                       f"sha256('{ORDER_SEED}|<fix commit>') order per tier; the first {quotas} that pass, a failure "
                       f"replaced by the next of its tier", "quotas": quotas,
               "scoring_path": anchors.scoring_path_hash(Path(runtime)), "reps": stage_a.REPS,
               "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "order": order,
               "replaced": [task for tasks in order.values() for task in tasks if entries.get(task, {}).get("passed")
                            is False], "selected": selected, "tasks": entries})
    if len(selected) < sum(quotas.values()):
        raise SystemExit(f"only {len(selected)} tasks pass; the quotas ask {quotas}")
    return selected


def require_oracle(runtime, mode):
    """The committed oracle record, refused unless measured on the runtime's scoring path, each selected task passed
    at its current package hash, kept apart from FT-1 and study 2, and (live) exactly the quotas. A rehearsal's
    record may be limited to fewer tasks, never to more."""
    found = load(ORACLE)
    if found["scoring_path"] != anchors.scoring_path_hash(Path(runtime)):
        raise SystemExit("pilot_oracle.json was measured on another scoring path: run `pilot oracle` on this runtime")
    selected, tasks = found["selected"], found["tasks"]
    if any(not tasks[t]["passed"] or tasks[t]["sha256"] != build_tasks.package_hash(stage_a.package(t))
           for t in selected):
        raise SystemExit("pilot_oracle.json holds a task not passed at its current package hash")
    counts = Counter(map(tier_of, selected))
    full = found.get("quotas") == QUOTAS and counts == Counter(QUOTAS)
    if not selected or any(counts[tier] > QUOTAS.get(tier, 0) for tier in counts) or (mode == "live" and not full):
        raise SystemExit(f"pilot_oracle.json selects {dict(counts)}, not the quotas {QUOTAS}")
    kept_apart(selected)
    return found


def wiring_cell(selected):
    """`WIRING`, trial 0, on `WIRING_TASK` (a rehearsal's shorter selection: on its first task)."""
    return (WIRING_TASK if WIRING_TASK in selected else selected[0], WIRING, 0)


def cells(selected):
    """The wiring cell, then every other cell trial by trial, task by task, program by program; never `FIRST`,
    which has run."""
    first = wiring_cell(selected)
    return [first] + [cell for trial in range(TRIALS) for task in selected for program in CALLS
                      if (cell := (task, program, trial)) not in (first, FIRST)]


# --- the ledger and the approval ----------------------------------------------------------------------------------

def state_dir():
    return Path.home() / ".local" / "state" / STATE


def reserve(ledger, scope, cell, calls):
    """Record a start reserving `calls` ({model: calls at most}), or refuse it: closed, a cell that has started,
    past a model's call cap, or past the priced ceiling at `PER_CALL_USD` a call."""
    with stage_a.LOCK:
        entries = rows(ledger)
        if why := closed(entries):
            raise Refused(why)
        starts = events(entries, "start")
        if cell in starts:
            raise Refused(f"{cell} has started before; no cell runs twice")
        for model, n in calls.items():
            used = sum(row["calls"].get(model, 0) for row in starts.values())
            if used + n > CAPS[scope][model]:
                raise Refused(f"{cell}: {model} would pass its cap of {CAPS[scope][model]} calls ({used} reserved)")
        usd = sum(calls.values()) * PER_CALL_USD
        if (committed := committed_usd(entries)) + usd > CEILING_USD[scope] + 1e-9:
            raise Refused(f"{cell}: USD {committed:.4f} committed and USD {usd:g} more would pass the "
                          f"{scope} ceiling of USD {CEILING_USD[scope]:g}")
        return record(ledger, "start", cell=cell, calls=dict(calls), usd_reserved=usd)


def caps_text(scope):
    caps = CAPS[scope]
    return f"caps=haiku:{caps[H]},luna:{caps[L]} ceiling=USD{CEILING_USD[scope]:g}"


def approval(text, commit):
    """(scope, row) of the last `APPROVE hevo-e2b scope=<wiring|pilot> runtime=<commit, 9 or more hex> caps=...` row
    of the plan's ledger naming this runtime's commit and exactly the kit's caps for that scope. Refused without
    one, or after a `STOP hevo-e2b` row."""
    if STOP_ROW.search(text):
        raise SystemExit(f"the plan's ledger holds a STOP {STATE} row: nothing starts")
    if not (found := APPROVAL.findall(text)):
        raise SystemExit(f"the plan's ledger holds no `APPROVE {STATE}` row: the pilot is not approved")
    terms = found[-1]
    scope = re.search(r"\bscope=(wiring|pilot)\b", terms)
    named = re.search(r"\bruntime=([0-9a-f]{9,40})\b", terms)
    if not scope or not named or not commit.startswith(named.group(1)):
        raise SystemExit(f"the approval row names no scope or another runtime than {commit}: {terms.strip()}")
    if caps_text(scope.group(1)) not in terms:
        raise SystemExit(f"the approval row's caps differ from the kit's `{caps_text(scope.group(1))}`")
    return scope.group(1), terms.strip()


def plan_path(runtime):
    main = main_checkout(runtime)
    return main / PLAN if (main / PLAN).is_file() else main / BRANCH_WORKTREE / PLAN


def price_table(runtime):
    table = load_price_table(Path(runtime) / "orchestrator" / "providers" / "price_table.json")
    if missing := sorted({H, L} - set(table["models"])):
        raise SystemExit(f"no price row for {missing}: nothing starts")
    return table


def context(runtime, work, plan, mode):
    runtime, work = Path(runtime).resolve(), Path(work).resolve()
    if not KIT.is_relative_to(runtime):
        raise SystemExit(f"run the runtime's own kit ({runtime / 'experiments/harness_evolution'}), not {KIT}")
    stage_a.require_clean_environment()
    stage_a.require_sandbox()
    commit = runtime_commit(runtime)
    scope, row = approval((plan_path(runtime) if mode == "live" else Path(plan)).read_text(), commit)
    found = require_oracle(runtime, mode)
    return SimpleNamespace(runtime=runtime, work=work, units=work / "units", commit=commit, scope=scope, row=row,
                           mode=mode, table=price_table(runtime), selected=found["selected"], state=state_dir(),
                           ledger=state_dir() / "ledger.jsonl")


def providers_files(work):
    """{CLIs: path} of providers files holding the pilot's bindings for each CLI set the programs name, and only
    those: `sandbox.prepare_unit` copies a login, mounts a CLI and declares it for every CLI the file binds (written
    under the work root, outside `run_arm`'s root, which refuses an arm's file inside it)."""
    bindings, out = load(PROGRAMS / "providers.json"), {}
    for clis in {tuple(clis_of(program)) for program in CALLS}:
        path = Path(work) / "providers" / f"{'-'.join(clis)}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        dump(path, {name: profile for name, profile in bindings.items() if profile.split("_")[0] in clis})
        out[clis] = path
    return out


# --- one cell -----------------------------------------------------------------------------------------------------

def launch_env(clis, calls, home=None, withheld=None):
    """study 2's unit environment (`study.launch_env`) for the CLIs a program names: the Claude list Haiku, or empty
    (Claude denied) without Claude Code; the Codex list Luna with Codex, else absent; `COMPARE_MAX_CALLS` at `calls`."""
    env = study.launch_env(H if "claude" in clis else L, calls, home, withheld)
    env.pop("COMPARE_CODEX_MODELS", None)
    return env | ({"COMPARE_CODEX_MODELS": L} if "codex" in clis else {})


def expected_binding(program):
    clis = clis_of(program)
    claude = "claude" in clis
    return {"providers": clis, "claude_model": H if claude else None, "command_claude": [H] if claude else [],
            "command_codex": [], "env_claude": H if claude else "", "env_codex": L if "codex" in clis else None,
            "env_calls": str(cap_of(program))}


def binding(records, unit, env):
    """What a prepared unit is bound to: its declaration's CLIs, the record's Claude model (when it declares Claude
    Code), the model lists its command sets and its launch environment's."""
    words = shlex.split((records / "command.sh").read_text())
    providers = load(unit["sandbox"]["declaration"])["providers"]
    return {"providers": providers, "claude_model": unit["claude_model"] if "claude" in providers else None,
            "command_claude": [w.partition("=")[2] for w in words if w.startswith("COMPARE_CLAUDE_MODELS=")],
            "command_codex": [w.partition("=")[2] for w in words if w.startswith("COMPARE_CODEX_MODELS=")],
            "env_claude": env.get("COMPARE_CLAUDE_MODELS"), "env_codex": env.get("COMPARE_CODEX_MODELS"),
            "env_calls": env.get("COMPARE_MAX_CALLS")}


def prepare_cell(ctx, task, program):
    """The run's clone, sandbox, shims and command (`prepare.run_arm`) for the CLIs the program names, the check's
    boundaries copied in and ignored, the runtime's --max-cost-usd at the unit's worst case at each model's highest
    tier, and its launch environment; refused (SystemExit) when what the unit is bound to differs from the program's
    table. A unit that fails here after its login was copied loses that copy and its tree."""
    clis, cap = clis_of(program), cap_of(program)
    spec = prepare.ArmSpec(PROGRAMS / f"{program}.orc", f"{program}::run", PROGRAMS, ctx.providers[tuple(clis)],
                           ("task", "repo"), command_boundaries=PROGRAMS / "commands.json")
    records = prepare.run_arm(stage_a.package(task), program, ctx.units, ctx.runtime, spec=spec,
                              environment=launch_env(clis, cap), skills="codex" not in clis, deny_web=True)
    unit = load(records / "record.json")
    try:
        units.disable_resume(records / "resume.sh")
        candidate = Path(unit["candidates"][0])
        for name in study.BOUNDARIES:
            shutil.copyfile(SEED_SET / "programs" / name, candidate / name)
        with (candidate / ".git" / "info" / "exclude").open("a") as exclude:
            exclude.write("".join(f"/{name}\n" for name in study.BOUNDARIES))
        units.cap_command(records / "command.sh", sum(n * PER_CALL_USD * stage_a.tier_ratio(ctx.table, model)
                                                      for model, n in CALLS[program].items()))
        env = launch_env(clis, cap, records / "host-home",
                         withheld=study.stage_withheld(stage_a.package(task), records))
        if (bound := binding(records, unit, env)) != expected_binding(program):
            raise SystemExit(f"{records}: bound to {bound}, not {expected_binding(program)}")
    except BaseException:
        units.forget_credentials(unit["sandbox"]["home"])
        units.remove_tree(unit["tree"], ctx.work)
        raise
    return records, env


def claude_window(units_root):
    """The highest seven-day utilization any Claude call of this stage has reported in a rate-limit event."""
    return max((float(value) for path in Path(units_root).glob("records/*/*/calls/*/stdout.txt")
                for value in WINDOW.findall(path.read_text(errors="replace"))), default=0.0)


def run_cell(ctx, cell):
    """Check each named CLI's login, reserve, prepare, launch under the wall-clock guard, settle; the settle event.
    A cell that calls Claude does not start once a Claude call has reported `CLAUDE_WINDOW` or more: it is left
    unstarted (a `held` row), and the cells of the other vendor go on."""
    task, program, _ = cell
    name, clis, cap = cell_name(cell), clis_of(program), cap_of(program)
    if "claude" in clis and (used := claude_window(ctx.units)) >= CLAUDE_WINDOW:
        return record(ctx.ledger, "held", cell=name, why=f"Claude seven-day utilization {used} >= {CLAUDE_WINDOW}")
    limit_sec = study.unit_sec(cap, study.CALL_SEC)
    for cli in clis:
        units.require_login(limit_sec, provider=cli)
    if "codex" in clis:
        stage_a.require_chatgpt_login()
    reserve(ctx.ledger, ctx.scope, name, CALLS[program])
    started = time.monotonic()
    try:
        records, env = prepare_cell(ctx, task, program)
    except (SystemExit, OSError, ValueError, subprocess.CalledProcessError) as error:
        return record(ctx.ledger, "settle", cell=name, status="incident", usd=0.0, passed=None, calls=0,
                      why=f"preparation: {error}")
    record(ctx.ledger, "prepared", cell=name, records=str(records))
    status = study.launch(records / "command.sh", env, records / "run.log", limit_sec)
    try:
        facts = settle(ctx, name, task, program, records, status) | {"wall_sec": round(time.monotonic() - started, 1)}
    except (SystemExit, OSError) as error:  # a check that could not run: void, at the unit's worst case
        return record(ctx.ledger, "settle", cell=name, records=str(records), status="incident", passed=None,
                      usd=cap * PER_CALL_USD, why=f"settlement: {type(error).__name__}: {error}")
    dump(records / "hevo.json", facts)
    return record(ctx.ledger, "settle", cell=name, records=str(records), **summary(facts, program))


SUMMARY_KEYS = ("status", "passed", "calls", "calls_by_cli", "tokens", "wall_sec", "outcome", "why", "policy",
                "sessions", "scan_hits", "scan_codex_model_hits", "over_reserved", "visible_node_passed",
                "hidden_failing", "usd_missing")


def summary(facts, program):
    """The settle event's figures; a cut unit counts at its worst case."""
    usd = cap_of(program) * PER_CALL_USD if facts["status"] == "cut" else facts["usd"]
    return {key: facts.get(key) for key in SUMMARY_KEYS} | {"usd": usd, "usd_metered": facts["usd"]}


def made_by_cli(records):
    """{CLI: physical calls} from each call's `provider.txt` (a call the shim refused has no prompt and reached none)."""
    return dict(Counter(units.provider(call) for call in units.calls(records) if (call / "prompt.txt").is_file()))


def over_cap(program, made):
    most = {CLI[model]: n for model, n in CALLS[program].items()}
    return sum(made.values()) > cap_of(program) or any(n > most.get(cli, 0) for cli, n in made.items())


def settle(ctx, cell, task, program, records, status):
    unit = load(records / "record.json")
    units.forget_credentials(unit["sandbox"]["home"])
    made = made_by_cli(records)
    facts = {"calls": sum(made.values()), "calls_by_cli": made, "exit": status}
    if over_cap(program, made):
        record(ctx.ledger, "stop", reason=f"{cell}: calls {made}, more than its table's {CALLS[program]}")
    facts |= collected(records, status, stage_a.fix_commit(task))
    if "codex" in clis_of(program):
        facts["scan_codex_model_hits"] = codex_scan_hits(records)
    facts |= stage_a.limits(ctx, cell, records, unit["sandbox"]["home"], facts)
    facts |= audited(ctx, cell, records, unit, made, program)
    facts |= stage_a.scored(ctx, task, facts)
    facts |= priced(ctx, cell, records, program, facts)
    if why := units.remove_tree(unit["tree"], ctx.work):
        facts["tree_left"] = why
    status_of = "cut" if facts.get("cut") else "incident" if facts.get("incident") else "observed"
    return facts | {"status": status_of, "why": facts.get("incident") or (facts.get("cut") or {}).get("rule"),
                    "passed": facts.get("passed") if status_of == "observed" else None}


def collected(records, status, fix):
    """FT-1's collection (`stage_a.collected`), and what it makes of a collection the harness refuses when
    `prepare.collect` raises an OSError instead: it reads the prompt of every call directory, and a call the shim's
    cap refused has none. The settlement then goes on (audit, metering, the tree's removal)."""
    try:
        return stage_a.collected(records, status, fix)
    except OSError as error:
        if status == "timeout":
            return {"outcome": "failed", "failure": {"code": "wall_clock_timeout"}}
        return {"incident": f"collect: {type(error).__name__}: {error}; "
                            f"{units.provider_incident(records) or 'no provider error line'}"}


def codex_scan_hits(records):
    """The scan's model hits naming `gpt-6-luna` in a unit that runs it: `prepare.scan` expects the Codex model of the
    run's `model` input, which these programs do not take, so it counts every Luna session as another model's. The
    session audit (`audited`) is the policy check; this count is recorded beside the scan's total, not subtracted."""
    hits = load(records / "record.json").get("scan", {}).get("hits", [])
    return sum(hit["pattern"] == scan.FORBIDDEN_MODEL and hit["text"] == f"model: {L}" for hit in hits)


def codex_audit_beside_claude(home, tree, records, made):
    """`units.audit_rollouts` for a unit that also runs Claude Code: the same rollout checks from its own parts
    (`scan.model_hits` against Luna, `scan.model_policy`, `units.rollout_reason`), without its rule that any Claude
    session fails a Codex unit; the unit's Claude sessions are audited by `units.audit_sessions` against Haiku."""
    paths = units.rollouts(home)
    try:
        hits = list(scan.model_hits(paths, L))
    except SystemExit as error:
        return f"unreadable session: {error}", None, paths
    if policy := scan.model_policy(hits):
        return f"a session answered by another model: {hits[0]['text']}", policy, paths
    return units.rollout_reason(paths, tree, records, made, EFFORT), None, paths


def audited(ctx, cell, records, unit, made, program):
    """The session audit of each CLI the program names, with that CLI's own call count, and the tool allowlist.
    Another model's answer and an isolation breach stop the pilot; any audit failure is an incident."""
    home, tree, clis = unit["sandbox"]["home"], unit["tree"], clis_of(program)
    found = {}  # CLI: (failure reason or None, policy hit or None, its session files)
    if "claude" in clis:
        found["claude"] = units.audit_sessions(home, tree, made.get("claude", 0), H)
    if "codex" in clis and "claude" in clis:
        found["codex"] = codex_audit_beside_claude(home, tree, records, made.get("codex", 0))
    elif "codex" in clis:
        found["codex"] = units.audit_rollouts(home, tree, records, made.get("codex", 0), L, EFFORT)
    elif paths := units.rollouts(home):
        found["codex"] = (f"Codex sessions in a unit that names no Codex: {paths}", None, paths)
    reason = next((r for r, _, _ in found.values() if r), None)
    policy = next((p for _, p, _ in found.values() if p), None)
    if policy:
        record(ctx.ledger, "stop", reason=f"forbidden model in {cell}: {policy}")
    if breach := units.isolation_breach(records):
        record(ctx.ledger, "stop", reason=f"isolation breach in {cell}: {breach}")
    reason = reason or breach
    return {"sessions": {cli: len(paths) for cli, (_, _, paths) in found.items()}, "policy": policy} | (
        {"incident": f"session audit: {reason}"} if reason else {})


def priced(ctx, cell, records, program, facts):
    """Each call priced from its own stream by the frozen table (a Codex call as Luna: `units.priced` passes the
    model to Codex calls only), tokens likewise (`stage_a.tokens`). A call without complete usage counts at its
    worst case (`units.priced`) and is listed. In a run that completed, such a call means the metering is broken:
    the cell is an incident and the pilot stops (the plan's section 1). In a run that failed (a call killed at its
    time limit, a provider failure) or that a limit cut, the missing usage is explained and nothing stops."""
    found = units.priced(records, ctx.table, PER_CALL_USD, L)
    out = {"usd": found["usd"], "usd_missing": found["missing"], "tokens": stage_a.tokens(records, L),
           "over_reserved": found["usd"] > cap_of(program) * PER_CALL_USD}
    if found["missing"] and not facts.get("cut") and facts.get("outcome") == "completed":
        record(ctx.ledger, "stop", reason=f"{cell}: calls {found['missing']} without complete metering")
        out["incident"] = facts.get("incident") or f"unmetered: calls {found['missing']} without complete usage"
    return out


# --- the pilot ----------------------------------------------------------------------------------------------------

def run_cells(ctx, todo_cells):
    """Start the cells `WIDTH` at a time in order; after the first refusal nothing more starts. The refusals."""
    refusals = []

    def one(cell):
        if refusals:
            return
        try:
            run_cell(ctx, cell)
        except Refused as error:
            refusals.append(str(error))
        except SystemExit as error:  # a login refused before the reservation: nothing was reserved
            refusals.append(f"{cell_name(cell)}: {error}")
    with ThreadPoolExecutor(WIDTH) as pool:
        list(pool.map(one, todo_cells))
    return refusals


def todo(ctx, wanted):
    started = events(rows(ctx.ledger), "start")
    return [cell for cell in wanted if cell_name(cell) not in started]


def run_stage(ctx, only):
    """The wiring cell first if it has not run, FT-1's wiring gate on it, then (scope pilot) every other cell."""
    planned = [cell for cell in cells(ctx.selected) if not only or cell_name(cell) in only]
    wiring = [cell for cell in planned if cell == wiring_cell(ctx.selected)]
    refusals = run_cells(ctx, todo(ctx, wiring))
    # FT-1's gate names a cell "<task>/<arm>"; a pilot cell is "<task>/<program>/<trial>"
    if not refusals and stage_a.wiring_gate(ctx, [(t, f"{p}/{k}") for t, p, k in wiring]) and ctx.scope == "pilot":
        refusals = run_cells(ctx, todo(ctx, planned))
    return refusals


def run(runtime, work, plan, mode, after_limit=None, only=()):
    """The pilot under its approval; the read-out. Exit 0 when nothing is left to start, 4 while paused, 5 after a
    stop or a refusal."""
    ctx = context(runtime, work, plan, mode)
    with stage_a.exclusive(ctx.state):
        ctx.providers = providers_files(ctx.work)
        stage_a.opened(ctx, after_limit)
        refusals = run_stage(ctx, only)
        write_readout(ctx.work, ctx.ledger, ctx.selected)
    for line in refusals:
        print(f"refused: {line}", file=sys.stderr)
    why = closed(rows(ctx.ledger)) or ""
    return 4 if why.startswith("paused") else 5 if refusals or why else 0


# --- the read-out -------------------------------------------------------------------------------------------------

CELL_KEYS = ("passed", "calls", "calls_by_cli", "tokens", "usd", "wall_sec", "why", "policy")


def first_rows(first):
    """The first wiring cell's start and settle rows in its own ledger `first` (none without that ledger)."""
    if first is None or not Path(first).is_file():
        return []
    return [row for row in rows(first) if row.get("cell") == cell_name(FIRST) and row["event"] in ("start", "settle")]


def cell_rows(entries, selected):
    started, settled = events(entries, "start"), events(entries, "settle")
    found = []
    for task, program, trial in cells(selected) + [FIRST] * (FIRST[0] in selected):
        name = cell_name((task, program, trial))
        row = settled.get(name) or {"status": "in flight" if name in started else "not run"}
        found.append({"cell": name, "task": task, "program": program, "trial": trial, "status": row["status"],
                      **{key: row.get(key) for key in CELL_KEYS}})
    return found


def fable_named(entries):
    """Settled cells whose audit named a Fable model (the policy names its pattern first; the reason the model)."""
    return [row["cell"] for row in events(entries, "settle").values()
            if str(row.get("policy") or "").startswith(scan.FABLE)
            or re.search(r"model: \S*fable", str(row.get("why") or ""), re.I)]


def wilson(passes, n, z=1.96):
    if not n:
        return None
    p, d = passes / n, 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(centre - half, 4), round(centre + half, 4)]


def mean_of(values):
    values = [v for v in values if v is not None]
    return round(statistics.fmean(values), 4) if values else None


def by_task(mine):
    """{task: (passes, observed trials)} over a program's observed cells (void cells are left out)."""
    found = {}
    for cell in mine:
        if cell["status"] == "observed":
            passes, k = found.get(cell["task"], (0, 0))
            found[cell["task"]] = (passes + (cell["passed"] is True), k + 1)
    return found


def unbiased(rate):
    """k/(k-1) p(1-p): the unbiased trial variance of one task from its k observed trials (k >= 2)."""
    passes, k = rate
    return k / (k - 1) * (passes / k) * (1 - passes / k)


def task_variance(rates):
    """The variance of the true pass rate across tasks: the variance of the observed task rates less the trial noise
    in them (floored at 0), over the tasks with two or more observed trials; None with fewer than two such tasks."""
    full = [r for r in rates.values() if r[1] > 1]
    if len(full) < 2:
        return None
    noise = statistics.fmean(unbiased(r) / r[1] for r in full)
    return round(max(0.0, statistics.variance([passes / k for passes, k in full]) - noise), 4)


def program_row(program, mine):
    observed = [c for c in mine if c["status"] == "observed"]
    settled = [c for c in mine if c["status"] not in ("not run", "in flight")]
    passes = sum(c["passed"] is True for c in observed)
    calls = sum((Counter(c["calls_by_cli"] or {}) for c in settled), Counter())
    trial = [unbiased(r) for r in by_task(mine).values() if r[1] > 1]
    return {"calls_at_most": CALLS[program], "passed": passes, "observed": len(observed),
            "rate": round(passes / len(observed), 4) if observed else None, "wilson95": wilson(passes, len(observed)),
            "calls": dict(calls), "tokens_per_unit": mean_of(c["tokens"] for c in observed),
            "usd_per_unit": mean_of(c["usd"] for c in observed),
            "wall_sec_per_unit": mean_of(c["wall_sec"] for c in observed),
            "cut": sum(c["status"] == "cut" for c in mine),
            "void": [c["cell"] for c in mine if c["status"] in stage_a.VOID],
            "trial_variance": round(statistics.fmean(trial), 4) if trial else None,
            "task_variance": task_variance(by_task(mine))}


def trials_needed(delta, s2_trial, level):
    """Paired task-trials on these tasks for a one-sided test at `level` with 80% power to detect `delta`."""
    if delta <= 0:
        return "not resolvable"
    if s2_trial is None:
        return None
    z = NormalDist().inv_cdf(1 - level) + NormalDist().inv_cdf(POWER)
    return max(1, math.ceil(z * z * s2_trial / delta ** 2))


def interval(diffs):
    """The 95% percentile interval of the mean difference over tasks resampled with replacement (fixed seed)."""
    rng, n = random.Random(BOOTSTRAP_SEED), len(diffs)
    means = sorted(statistics.fmean(rng.choices(diffs, k=n)) for _ in range(DRAWS))
    return [round(means[int(0.025 * DRAWS)], 4), round(means[int(0.975 * DRAWS) - 1], 4)]


def contrast(cells_, a, b, usd):
    """`a` - `b`: the paired difference in pass rate over the tasks both observed, its interval, the trial variance
    of one paired task-trial and the variance of the difference across tasks (power.py's `components`, k trials
    per task and program, as observed), and the paired task-trials a race needs at each level with its priced cost."""
    ra, rb = (by_task([c for c in cells_ if c["program"] == p]) for p in (a, b))
    tasks = sorted(set(ra) & set(rb))
    if not tasks:
        return {"a": a, "b": b, "tasks": 0}
    diffs = [ra[t][0] / ra[t][1] - rb[t][0] / rb[t][1] for t in tasks]
    delta, both = statistics.fmean(diffs), [t for t in tasks if ra[t][1] > 1 and rb[t][1] > 1]
    s2_trial = statistics.fmean(unbiased(ra[t]) + unbiased(rb[t]) for t in both) if both else None
    s2_task = None
    if len(both) > 1:
        noise = statistics.fmean(unbiased(ra[t]) / ra[t][1] + unbiased(rb[t]) / rb[t][1] for t in both)
        s2_task = max(0.0, statistics.variance([diffs[tasks.index(t)] for t in both]) - noise)
    needed = {str(level): trials_needed(delta, s2_trial, level) for level in LEVELS}
    pair_usd = usd[a] + usd[b] if usd[a] is not None and usd[b] is not None else None
    return {"a": a, "b": b, "tasks": len(tasks), "difference": round(delta, 4), "interval95": interval(diffs),
            "s2_trial": None if s2_trial is None else round(s2_trial, 4),
            "s2_task": None if s2_task is None else round(s2_task, 4), "trials_needed": needed,
            "race_usd": {level: round(n * pair_usd, 2) if isinstance(n, int) and pair_usd is not None else None
                         for level, n in needed.items()}}


def readout(ledger, selected, first=None):
    """The frozen read-out. `first` is the first wiring cell's own ledger: that cell enters as the observation it is
    (its program's contrast with `single` is also given without it), and its worst case is added to the committed
    cost."""
    entries, earlier = rows(ledger), first_rows(first)
    if named := fable_named(earlier + entries):
        raise SystemExit(f"read-out refused: the audit of {named} named a Fable model")
    found = cell_rows(earlier + entries, selected)
    programs = {p: program_row(p, [c for c in found if c["program"] == p]) for p in CALLS}
    usd = {p: row["usd_per_unit"] for p, row in programs.items()}
    return {"selected": selected, "programs": programs,
            "contrasts": [contrast(found, a, b, usd) for a, b in CONTRASTS], "cells": found,
            "without_first": contrast([c for c in found if c["cell"] != cell_name(FIRST)], WIRING, "single", usd),
            "usd_committed": round(committed_usd(entries) + FIRST_USD * bool(earlier), 4), "closed": closed(entries),
            "note": "Hidden-set passes and measure-free figures on these tasks; no program is ranked or named better. "
                    "Void cells are left out of every rate and listed. A contrast whose interval includes zero is "
                    "inconclusive (insufficient statistics), not an absence of effect. " + (
                        f"{cell_name(FIRST)} is the first wiring cell, run alone before the pilot at a machine load "
                        f"of about 55 and killed at its call limit; it counts as observed." if earlier else "")}


def fmt(value):
    return "-" if value is None else f"{value:.4f}" if isinstance(value, float) else str(value)


def markdown(found):
    lines = ["# Harness evolution pilot read-out", "", found["note"], "",
             "| program | passed | rate | Wilson 95% | calls | tokens a unit | USD a unit | wall s a unit | cut | void | "
             "trial variance | task variance |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {p} | {r['passed']} of {r['observed']} | {fmt(r['rate'])} | {fmt(r['wilson95'])} | {r['calls']} | "
              f"{fmt(r['tokens_per_unit'])} | {fmt(r['usd_per_unit'])} | {fmt(r['wall_sec_per_unit'])} | {r['cut']} | "
              f"{len(r['void'])} | {fmt(r['trial_variance'])} | {fmt(r['task_variance'])} |"
              for p, r in found["programs"].items()]
    lines += ["", "| contrast | tasks | difference | 95% interval | s2 trial | s2 task | trials needed at 0.05, 0.1 | "
              "race USD |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {c['a']} - {c['b']} | {c['tasks']} | {fmt(c.get('difference'))} | {fmt(c.get('interval95'))} | "
              f"{fmt(c.get('s2_trial'))} | {fmt(c.get('s2_task'))} | {fmt(list((c.get('trials_needed') or {}).values()))} | "
              f"{fmt(list((c.get('race_usd') or {}).values()))} |" for c in found["contrasts"]]
    if (c := found["without_first"]).get("tasks"):
        lines += ["", f"{c['a']} - {c['b']} without the first wiring cell: {fmt(c['difference'])} "
                      f"{fmt(c['interval95'])} over {c['tasks']} tasks."]
    void = [cell for row in found["programs"].values() for cell in row["void"]]
    lines += ["", f"Void cells: {', '.join(void) or 'none'}.", "", "| cell | status | passed | calls | USD | wall s | note |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {c['cell']} | {c['status']} | {fmt(c['passed'])} | {fmt(c['calls_by_cli'] or c['calls'])} | "
              f"{fmt(c['usd'])} | {fmt(c['wall_sec'])} | {c['why'] or ''} |" for c in found["cells"]
              if c["status"] != "not run"]
    lines += ["", f"Committed: USD {found['usd_committed']:.4f}. Closed: {found['closed'] or 'no'}.", ""]
    return "\n".join(lines)


def write_readout(work, ledger, selected):
    found = readout(ledger, selected, Path(ledger).parent.parent / FIRST_STATE / "ledger.jsonl")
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
    go.add_argument("--cells", nargs="*", default=(), help="a rehearsal's cells, <task>/<program>/<trial>")
    sub.add_parser("readout").add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "select":
        order = rule_order()
        print(json.dumps({"order": order, "first": {tier: order[tier][:n] for tier, n in QUOTAS.items()}}, indent=1))
    elif args.command == "oracle":
        oracle(args.runtime.resolve())
    elif args.command == "readout":
        write_readout(args.work, state_dir() / "ledger.jsonl", load(ORACLE)["selected"])
    else:
        if args.mode == "live" and (args.cells or args.plan):
            raise SystemExit("--cells and --plan are a rehearsal's; a live run takes neither")
        return run(args.runtime, args.work, args.plan, args.mode, args.after_limit, tuple(args.cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
