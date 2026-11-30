"""The parts of the zero-spend rehearsal (family plan docs/plans/2026-11-15-mle-bench-family-plan.md, Task 9) that
rehearse.sh runs and shell is the wrong tool for. No provider, no token, no container.

Usage:
  python -I rehearse.py stub --unix PATH --scenario-file FILE --log FILE [--delay S]
      The ladder's stand-in API (experiments/long_horizon_tasks/stub_api.py), loaded by its path and unchanged but
      for two names: the scenario of each request is the one FILE names when it arrives, and logged with it; and
      one scenario more, `submit`: a Bash call that probes the vendor's API host from inside the container (as the
      stub's `normal` does), copies the sample submission to the submission path and checks its format, then an end.
  python -I rehearse.py watch STATE SCENARIO_FILE PLAN PIDFILE
      PLAN is one stub scenario per start of the launcher whose state root is STATE, in start (index) order, comma
      separated; `<scenario>+kill` also sends SIGKILL to the process in PIDFILE (the launcher) once the passthrough
      has metered that start's first request. Writes each start's scenario to SCENARIO_FILE when the start is
      claimed, and prints one line per start and per kill. Runs until it is killed.
  python -I rehearse.py prepare DEST --package NAME=FILE ... --withholding FILE --multiplier M
      DEST: a new copy of this kit and the ladder's (each FILE is the record `wrap.py packages` printed for NAME, the
      images by digest), whose stage-one CPU tranche holds the given competitions, every field filled but the two
      order seeds (a rehearsal's stand-ins), with one attempt at a time and the agent's limit multiplied by M; then
      the copy's make_criterion.py write. The GPU tranche gets two placeholder names, so that it generates.
  python -I rehearse.py smoke STATE CRITERION
      The ladder's smoke checks (ladder plan D7.1; the criterion's schedule.smoke.checks) on the records of the last
      smoke attempt under STATE: one `<check>: ok|FAIL <detail>` line each; exit 0 when all ten are ok, else 1. They
      read the launcher's records with the reviewed ladder.py's own readers.
  python -I rehearse.py rule CHECKOUT TRANCHE REH DATE [--allow THRESHOLD ...]
      The ledger rows and the resume that lift a rehearsal's planned hold, read through CHECKOUT's wrapper: one
      `| DATE | Ruling | <threshold>: ... |` row for each D7.7 threshold over its bound, then the line
      `resume [--clears <threshold> ...] --date DATE`. Exit 1, ruling nothing, when a threshold over its bound is not
      in --allow or the hold is any other stop or pause than a threshold's or the allowance guard's reading.
  python -I rehearse.py verify RUN --plan <stage>=<PLAN> ...
      The final check of a run: in each stage the watcher served each start the plan's scenario, the plan's starts
      and no more all closed, each ended on its scenario's D5 row (ROWS), a cut slot was run again by the next start,
      and each planned kill shows exactly one launch exit 137 after the watcher's `killed` line, on the start the
      killed launcher opened; no other launch failed. One line per item; exit 0 when all are ok, else 1.
"""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
ROOT = KIT.parents[1]
LADDER_KIT = ROOT / "experiments" / "long_horizon_tasks"
POLL_S = 0.2


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wrap = _load("mle_rehearse_wrap", KIT / "wrap.py")
SCENARIOS_ADDED = ("submit",)


# ---- the stand-in API -----------------------------------------------------------------------------------------


def stub_module(scenario_file):
    """stub_api.py with `reply` reading the scenario from `scenario_file` at each request, its log rows naming it,
    and the `submit` scenario added."""
    stub = _load("mle_rehearse_stub", LADDER_KIT / "stub_api.py")
    probe = stub.PROBE.split("; echo stub-normal")[0]  # the vendor probe of `normal`, without its marker file
    submission = f"{wrap.SUBMISSION_DIR}/submission.csv"
    command = (f"{probe}; cp {wrap.AGENT_DATA}/sample_submission.csv {submission}"
               f" && python3 {wrap.VALIDATOR} {submission}")
    stub.SCENARIOS["submit"] = lambda body, turn: (
        stub._bash(body, command) if turn == 0 else ([stub._text("done")], "end_turn", stub.SMALL))
    read = lambda: Path(scenario_file).read_text().strip()  # noqa: E731
    given, log = stub.reply, stub.Stub._log
    stub.reply = lambda _scenario, body: given(read(), body)
    stub.Stub._log = lambda self, row: log(self, {**row, "scenario": read()})
    return stub


def run_stub(args):
    stub = stub_module(args.scenario_file)
    sys.argv = ["stub_api.py", "--unix", args.unix, "--model", "claude-haiku-5-5", "--scenario", "normal",
                "--log", args.log, "--delay", str(args.delay)]
    stub.main()


# ---- the watcher ----------------------------------------------------------------------------------------------


def parse_plan(plan, known):
    """[(scenario, kill)] of a PLAN string; ValueError naming a scenario the stub does not have."""
    steps = []
    for item in plan.split(","):
        scenario, _, flag = item.partition("+")
        if scenario not in known or flag not in ("", "kill"):
            raise ValueError(f"not a scenario of the stub: {item!r}")
        steps.append((scenario, flag == "kill"))
    return steps


def _write(path, text):
    tmp = Path(f"{path}.new")
    tmp.write_text(text)
    tmp.replace(path)


def _starts(state):
    """{index: attempt id} of the starts claimed under STATE (ladder.reserve's `<index:03d>-<slot>` directories);
    a directory of another name is not a start."""
    slots = Path(state) / "slots"
    found = sorted(p.name for p in slots.iterdir() if (p / "slot.json").is_file()) if slots.is_dir() else []
    return {int(n.split("-", 1)[0]): n for n in found if n.split("-", 1)[0].isdigit()}


def _rows(path):
    """The JSON rows of a log another process appends to; a last line still being written is not read yet."""
    lines = [line for line in Path(path).read_text().splitlines() if line.strip()] if Path(path).is_file() else []
    rows = [json.loads(line) for line in lines[:-1]]
    try:
        rows += [json.loads(line) for line in lines[-1:]]
    except ValueError:
        pass
    return rows


def _metered(state, attempt):
    return any(row.get("slot") == attempt for row in _rows(Path(state) / "passthrough" / "requests.jsonl"))


def _kill(pidfile, attempt):
    pid = int(Path(pidfile).read_text().split()[0])
    os.kill(pid, signal.SIGKILL)
    print(f"{time.time():.3f} killed {pid} during {attempt}", flush=True)


def watch(state, scenario_file, steps, pidfile):
    seen, kill_pending = set(), None
    while True:
        for index, attempt in sorted(_starts(state).items()):
            if index in seen:
                continue
            seen.add(index)
            if index > len(steps):
                print(f"{time.time():.3f} start {index} {attempt}: no scenario in the plan", flush=True)
                continue
            scenario, kill = steps[index - 1]
            _write(scenario_file, scenario + "\n")
            print(f"{time.time():.3f} start {index} {attempt}: {scenario}{' +kill' if kill else ''}", flush=True)
            kill_pending = attempt if kill else kill_pending
        if kill_pending and _metered(state, kill_pending):
            _kill(pidfile, kill_pending)
            kill_pending = None
        time.sleep(POLL_S)


# ---- the kit copy ---------------------------------------------------------------------------------------------


def copy_kits(dest):
    """Both kits under DEST as in this repository, the provider guard and the price table linked."""
    ignore = shutil.ignore_patterns("__pycache__", "results")
    shutil.copytree(LADDER_KIT, dest / "experiments" / "long_horizon_tasks", ignore=ignore)
    shutil.copytree(KIT, dest / "experiments" / "mle_bench_tasks", ignore=ignore, symlinks=True)
    (dest / "experiments" / "thread_m").mkdir()
    (dest / "experiments" / "thread_m" / "no_provider").symlink_to(ROOT / "experiments" / "thread_m" / "no_provider")
    (dest / "orchestrator").symlink_to(ROOT / "orchestrator")
    (dest / "tests" / "experiments").mkdir(parents=True)
    shutil.copy(ROOT / "tests" / "experiments" / "test_long_horizon_ladder.py", dest / "tests" / "experiments")
    (dest / ".gitignore").write_text("__pycache__/\n")


def _filled(packages, result):
    names = list(packages)
    records = {n: {"digest_4_1_0": p["digests"]["attempt"], "environment_image": p["images"]["agent"],
                   "verifier_image": p["images"]["verifier"]} for n, p in packages.items()}
    values = {"tasks.qualified": names, "tasks.load_sensitive": [], "tasks.withholding": dict.fromkeys(names, result),
              "tasks.packages": records, "readout.contamination_scan.terms": ["mle-bench-rehearsal-absent-term"],
              "readout.contamination_scan.canary_exempt_tasks": []}
    return {f: {"value": v, "source": "the Task 9 rehearsal's kit copy (rehearse.py prepare)"} for f, v in values.items()}


def rewrite(kit, packages, result, multiplier):
    """The copy's family.json and criterion_fields.json for the rehearsal (see the module's docstring)."""
    family, fields = (json.loads((kit / f).read_text()) for f in ("family.json", "criterion_fields.json"))
    competition = result["competition"]
    names = {"cpu": list(packages), "gpu": ["rehearsal-g", "rehearsal-h"]}
    family["candidates"] = [{"order": i + 1, "name": n, "slug": competition, "class": c, "feasibility_rank": i + 1,
                             "size_gb": {}} for i, (c, n) in enumerate((c, n) for c in names for n in names[c])]
    for cls, given in names.items():
        fields["classes"][cls]["set"].update({"schedule.smoke.task": given[0], "schedule.pilot.task": given[1]})
    fields["classes"]["cpu"]["set"]["host.concurrency.rounds"] = 1
    fields["set"]["harness.agent_timeout"]["multiplier"] = multiplier
    fields["filled"] = {fields["classes"]["cpu"]["tranche"]: _filled(packages, result)}
    for name, doc in (("family.json", family), ("criterion_fields.json", fields)):
        (kit / name).write_text(json.dumps(doc, indent=1) + "\n")


def prepare(args):
    dest = Path(args.dest).resolve()
    packages = {}
    for item in args.package:
        name, _, path = item.partition("=")
        packages[name] = json.loads(Path(path).read_text())
    copy_kits(dest)
    kit = dest / "experiments" / "mle_bench_tasks"
    rewrite(kit, packages, json.loads(Path(args.withholding).read_text()), args.multiplier)
    done = subprocess.run([sys.executable, "-I", str(kit / "make_criterion.py"), "write"], cwd=dest,
                          capture_output=True, text=True, check=False)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


# ---- the ladder's smoke checks ----------------------------------------------------------------------------------

lad = _load("mle_rehearse_ladder", LADDER_KIT / "ladder.py")  # the reviewed launcher's readers; nothing is set in it
passthrough = _load("mle_rehearse_passthrough", LADDER_KIT / "passthrough.py")  # its paid-usage rule, read only


def _paid_signal(row):
    """The passthrough's own rule (PAID_USAGE, `Passthrough.paid_signal`, with no --paid-usage) on a logged answer's
    headers: the header that shows paid extra usage, or None."""
    headers = {k.lower(): v for k, v in (row.get("headers") or {}).items()}
    return passthrough.Passthrough.paid_signal(type("NoExtra", (), {"paid_usage": ()})(), row.get("status"), headers)


def _connections(slot):
    """The hosts the egress sidecar connected to (a `<->` line); a refused connection never shows one."""
    return [str(e.get("host")) for path in sorted(slot.glob("egress-*.log")) for events in lad._sessions(path).values()
            for e in events if " <-> " in str(e.get("msg") or "")]


def _cli_cap(trial):
    path = trial / "config.json" if trial else None
    config = json.loads(path.read_text()) if path and path.is_file() else {}
    return ((config.get("agent") or {}).get("kwargs") or {}).get("max_budget_usd")


def _agree(figures):
    known = [figures.get(k) for k in ("meter", "session", "result")]
    return all(isinstance(v, (int, float)) for v in known) and max(known) - min(known) <= 0.01 * max(known)


def _unslotted(state, smoke):
    """Refusals the passthrough logged before it knew a slot (`"slot": None`: a path, a header) while the smoke was
    open; with one attempt at a time they can only be the smoke's."""
    closed = (smoke["settled"] or {}).get("closed") or float("inf")
    return [r for r in lad._jsonl(state / "passthrough" / "requests.jsonl")
            if r.get("slot") is None and "refused" in r and smoke.get("opened", 0) <= r.get("time", 0) <= closed]


def _smoke_records(state):
    """The state root's last smoke attempt and what its checks read."""
    smoke = [a for a in lad.attempts(state) if a["kind"] == "smoke"][-1]
    slot = state / "slots" / smoke["id"]
    trial = lad.trial_dir(slot)
    return {"smoke": smoke, "slot": slot, "trial": trial, "settled": smoke["settled"] or {},
            "events": lad.stream_events(trial),
            "rows": [r for r in lad._jsonl(state / "passthrough" / "requests.jsonl") if r.get("slot") == smoke["id"]],
            "unslotted": _unslotted(state, smoke),
            "stops": [e["reason"] for e in lad._jsonl(state / "passthrough" / "tranche.jsonl")
                      if e.get("event") == "stop" and e.get("slot") == smoke["id"]],
            "reads": lad._jsonl(slot / "podman.jsonl")}


def _init_event(r, criterion):
    init = next((e for e in r["events"] if e.get("type") == "system" and e.get("subtype") == "init"), None)
    shown = {k: (init or {}).get(k) for k in ("claude_code_version", "tools", "apiKeySource")}
    return init is not None and lad.init_stop(r["events"], criterion) is None, shown


def _passthrough_saw(r, criterion):
    a = criterion["attempt"]
    seen = [("refused" not in row, row.get("model") == a["model"],
             sorted(row.get("tools") or []) == sorted(a["declared_tools"])) for row in r["rows"]]
    ok = bool(seen) and all(all(x) for x in seen) and not r["unslotted"]
    return ok, f"{len(seen)} requests, every one forwarded, model and tools; {len(r['unslotted'])} refused with no slot"


def _effort(r, criterion):
    effort = r["smoke"]["effort"]
    return bool(r["rows"]) and all(row.get("effort") == effort for row in r["rows"]), effort


def _cap(r, criterion):
    cap, cli = lad.cap(criterion, r["smoke"]["task"]), _cli_cap(r["trial"])
    return r["smoke"].get("cap_usd") == cap and str(cli) in (str(cap), str(float(cap))), \
        f"slot {r['smoke'].get('cap_usd')}, the CLI's max_budget_usd {cli}"


def _egress(r, criterion):
    hosts, seen = set(lad.allowlist(criterion, r["smoke"]["task"])), _connections(r["slot"])
    outside = [h for h in seen if h.rsplit(":", 1)[0] not in hosts]
    return not outside, f"connected {sorted(set(seen))}, refused {lad.egress_refused(r['slot'])}"


def _figures(r, criterion):
    figures = r["settled"].get("figures") or {}
    return _agree(figures), figures


def _verifier(r, criterion):
    return r["settled"].get("reward") is not None, f"reward {r['settled'].get('reward')}"


def _scans(r, criterion):
    reads = r["reads"]
    clean = bool(reads) and all(x["exit"] == 0 for x in reads) and any(x["verb"] == "export" for x in reads)
    return clean and not r["stops"], f"{len(reads)} podman reads, all exit 0: {clean}; stops {r['stops']}"


def _paid_usage(r, criterion):
    paid = [e for e in r["events"] if lad.stream_stop(e)]
    paid += [row for row in r["rows"] if _paid_signal(row)]
    return not paid, f"{len(paid)} signs"


def _settled(r, criterion):
    s = r["settled"]
    return r["smoke"]["settled"] is not None and s.get("class") == "observation", f"{s.get('class')} on row {s.get('row')}"


SMOKE_CHECKS = {"init_event": _init_event, "passthrough_saw": _passthrough_saw, "effort": _effort, "cap": _cap,
                "egress": _egress, "figures": _figures, "verifier": _verifier, "scans": _scans,
                "paid_usage": _paid_usage, "settled": _settled}  # the criterion's schedule.smoke.checks, in order


def smoke_checks(state, criterion):
    """[(check, ok, detail)] of the ladder's D7.1 checks (the criterion's schedule.smoke.checks) on the records of
    the state root's last smoke attempt."""
    records = _smoke_records(Path(state))
    return [(name, *check(records, criterion)) for name, check in SMOKE_CHECKS.items()]



def run_smoke(args):
    checks = smoke_checks(args.state, json.loads(Path(args.criterion).read_text()))
    for name, ok, detail in checks:
        print(f"{name}: {'ok' if ok else 'FAIL'} {json.dumps(detail) if not isinstance(detail, str) else detail}")
    return 0 if all(ok for _, ok, _ in checks) else 1


# ---- the final check: the planned scenarios happened -------------------------------------------------------------

ROWS = {"submit": 5, "budget": 6, "usage_limit": 10, "timeout": 3}  # the D5 row each scenario's session ends on
LAUNCH = re.compile(r"(\S+) launch \d+: exit (\d+):")
STAGE_END = re.compile(r"\S+ stage (s\d) \(")
KILLED = re.compile(r"([\d.]+) killed (\d+) during (\S+)")


def _launch_codes(log):
    """{stage: [(time, exit code)]} of rehearse.log's launches, each under the stage whose end line follows it."""
    import datetime
    found, current = {}, []
    for line in Path(log).read_text().splitlines():
        if (m := LAUNCH.match(line)):
            current.append((datetime.datetime.fromisoformat(m[1]).timestamp(), int(m[2])))
        elif (m := STAGE_END.match(line)):
            found[m[1]], current = current, []
    return {**found, None: current}  # None: launches after the last stage's end, which no plan accounts for


def _start_verdicts(starts, steps):
    """(start id, ok, what was seen) per start of the plan: its D5 row, a cut run again by the next start."""
    out = []
    for i, (scenario, _) in enumerate(steps):
        a = starts[i] if i < len(starts) else None
        settled = (a or {}).get("settled") or {}
        ok = a is not None and settled.get("row") == ROWS[scenario]
        detail = f"{scenario}: row {settled.get('row')} {settled.get('class')}"
        if scenario == "usage_limit":
            rerun = starts[i + 1].get("rerun_of") if i + 1 < len(starts) else None
            ok = ok and settled.get("class") == "cut" and rerun == a["id"]
            detail += f"; the next start runs it again: {rerun == (a or {}).get('id')}"
        out.append(((a or {}).get("id", f"start {i + 1}"), ok, detail))
    return out


def _kills(stage_dir):
    """The watcher's `killed` lines of a stage: (time, pid, attempt id)."""
    lines = (stage_dir / "watch.log").read_text().splitlines()
    return [(float(m[1]), int(m[2]), m[3]) for m in map(KILLED.match, lines) if m]


def _kill_verdict(stage_dir, starts, steps, codes):
    """Exactly one launch exit 137 per planned kill, each after its `killed` line, and the killed start is the
    planned one, opened by the killed launcher; no launch failed otherwise."""
    kills = _kills(stage_dir)
    killed_ok, (sigkills, others) = _killed_as_planned(kills, starts, steps), _exits(codes)
    timed = len(sigkills) == len(kills) and all(t >= int(at) for t, (at, _, _) in zip(sigkills, kills))
    return killed_ok and timed and not others, \
        f"kills {[k[2] for k in kills]}, launch exits 137 {len(sigkills)}, other failed launches {others}"


def _killed_as_planned(kills, starts, steps):
    """The watcher killed the launcher during each start the plan marks, and only then, and the killed pid is the
    launcher that opened that start."""
    by_id = {a["id"]: a for a in starts}
    planned = [starts[i]["id"] for i, (_, kill) in enumerate(steps) if kill and i < len(starts)]
    return [k[2] for k in kills] == planned and all(by_id[k[2]]["launcher"]["pid"] == k[1] for k in kills)


def _exits(codes):
    """(the times of the launches that exited 137, the exit codes other than 0 and 137)."""
    return [t for t, code in codes if code == 137], [code for _, code in codes if code not in (0, 137)]


def verify(run, plans):
    """[(what, ok, detail)]: for each stage, every start of its plan with its watcher's scenario and its ending, no
    start beyond the plan, and the kills; read from the run's records only."""
    run, codes, out = Path(run), _launch_codes(Path(run) / "rehearse.log"), []
    known = set(ROWS)
    for stage, plan in plans.items():
        steps = parse_plan(plan, known)
        starts = lad.attempts(run / stage / "state")
        served = [line.split(": ", 1)[1].replace(" +kill", "+kill") for line in
                  (run / stage / "watch.log").read_text().splitlines() if " start " in line]
        out.append((f"{stage} scenarios", served == plan.split(","), f"served {served}"))
        out.append((f"{stage} starts", len(starts) == len(steps) and all(a["settled"] for a in starts),
                    f"{len(starts)} starts for {len(steps)} planned, {sum(not a['settled'] for a in starts)} open"))
        out += [(f"{stage} {name}", ok, detail) for name, ok, detail in _start_verdicts(starts, steps)]
        out.append((f"{stage} kills", *_kill_verdict(run / stage, starts, steps, codes.get(stage, []))))
    stray = codes.get(None, []) + [c for stage, cs in codes.items() if stage not in plans and stage for c in cs]
    out.append(("launches outside the stages", not stray, f"{len(stray)}"))
    return out


def run_verify(args):
    checks = verify(args.run, dict(item.split("=", 1) for item in args.plan))
    for name, ok, detail in checks:
        print(f"{name}: {'ok' if ok else 'FAIL'} {detail}")
    return 0 if all(ok for _, ok, _ in checks) else 1


# ---- the rulings of a rehearsal's planned holds ---------------------------------------------------------------


GUARD_PAUSE = "the allowance guard: "  # the guard's pause for a meter reading: the rehearsal's readings are stand-ins


def _ruled_here(hold, over):
    """Whether a stop or pause is one a rehearsal lifts: a threshold's that is over its bound, or the guard's."""
    why = str(hold["why"])
    return hold.get("threshold") in over or any(why.startswith(f"{n}:") for n in over) or why.startswith(GUARD_PAUSE)


def rule(checkout, tranche, reh, date, allow):
    """(ledger rows, resume arguments) that lift the tranche's hold, or ValueError naming what may not be ruled:
    every threshold over its bound must be in `allow`; any other stop or pause than a threshold's or the allowance
    guard's is never ruled here."""
    screen = _load("mle_rehearse_screen", Path(checkout) / "experiments" / "mle_bench_tasks" / "screen.py")
    lad = screen.launcher(tranche)
    ctx = lad.Ctx({"HOME": os.path.expanduser("~"), "LH_REHEARSAL": str(reh)})
    over = lad.threshold_breaches(ctx.root, lad.criterion(ctx))
    state = lad.gate_state(lad._jsonl(ctx.root / "passthrough" / "tranche.jsonl"))
    holds = state.get("stops", []) if state["kind"] == "stop" else [state] if state["kind"] == "pause" else []
    refused = [f"{name} ({why})" for name, why in over.items() if name not in allow]
    refused += [str(h["why"]) for h in holds if not _ruled_here(h, over)]
    if refused:
        raise ValueError("not ruled by a rehearsal: " + "; ".join(refused))
    rows = [f"| {date} | Ruling | {name}: the rehearsal's planned {name} ({why}); cleared (Task 9) |"
            for name, why in over.items()]
    return rows, ["resume", *[x for name in over for x in ("--clears", name)], "--date", date]


# ---- the command line -----------------------------------------------------------------------------------------


def _parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("stub")
    for flag in ("--unix", "--scenario-file", "--log"):
        s.add_argument(flag, required=True)
    s.add_argument("--delay", type=float, default=120)
    w = sub.add_parser("watch")
    for name in ("state", "scenario_file", "plan", "pidfile"):
        w.add_argument(name)
    r = sub.add_parser("prepare")
    r.add_argument("dest")
    r.add_argument("--package", action="append", required=True)
    r.add_argument("--withholding", required=True)
    r.add_argument("--multiplier", type=float, required=True)
    u = sub.add_parser("rule")
    for name in ("checkout", "tranche", "reh", "date"):
        u.add_argument(name)
    u.add_argument("--allow", nargs="*", default=[])
    m = sub.add_parser("smoke")
    m.add_argument("state")
    m.add_argument("criterion")
    v = sub.add_parser("verify")
    v.add_argument("run")
    v.add_argument("--plan", action="append", required=True, help="<stage>=<the stage's PLAN>")
    return p


def run_rule(args):
    try:
        rows, resume = rule(args.checkout, args.tranche, args.reh, args.date, args.allow)
    except ValueError as exc:
        print(f"rehearse.py: {exc}", file=sys.stderr)
        return 1
    print(*rows, " ".join(resume), sep="\n")
    return 0


def main(argv):
    args = _parser().parse_args(argv)
    if args.command == "stub":
        return run_stub(args)
    if args.command == "prepare":
        return prepare(args)
    if args.command == "rule":
        return run_rule(args)
    if args.command == "verify":
        return run_verify(args)
    if args.command == "smoke":
        return run_smoke(args)
    known = set(_load("mle_rehearse_stub_names", LADDER_KIT / "stub_api.py").SCENARIOS) | set(SCENARIOS_ADDED)
    try:
        steps = parse_plan(args.plan, known)
    except ValueError as exc:
        print(f"rehearse.py: refused: {exc}", file=sys.stderr)
        return 2
    watch(args.state, args.scenario_file, steps, args.pidfile)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
