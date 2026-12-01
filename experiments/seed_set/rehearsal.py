"""Zero-spend rehearsal of the second seed-set study (its plan, Task 13, item 2) on the real task packages and the
draw, on stand-ins and on its own ledger, along one of four paths (`--path`):

- `pass`: the smoke refused before the arm probe's outcome; the probe in the draw's order, one command a task
  launching its Haiku and Sonnet runs together, a later task refused before the earlier ones settled, a usage limit
  on the first task's Haiku run (cut, starts closed, reopened by `resume-after-limit`; the pair is void and its cut
  slot not run again), the readout refused while slots are open and with `--incomplete` while the ceiling still
  admits a pair, then its pass and a second readout refused; the smoke on the smoke task's check-withheld package
  and its check; the calibration on the first `--calibration-tasks` chosen tasks (its stage count, a first pool lost
  to a judging fault and rebuilt once, the early look, one hidden test hanging past the kit's bound, the retests)
  and its readout.
- `miss`: both arms fix the same probe tasks: a miss and a stop.
- `floor`: Sonnet fixes two probe tasks and Haiku none: "tasks too hard for both arms" and a stop.
- `ceiling`: every Sonnet call is priced at USD 0.45 (`SONNET_USAGE`): the probe's USD 6 ceiling refuses a start
  before 12 pairs have started, an `--incomplete` that is not exactly the unstarted tail is refused, the tail named
  ends the readout incomplete without a hidden check, and a stop.

After a stop the smoke, the calibration and another probe pair are each refused, and no start follows the stop in
the ledger. Each path reports what it saw in ROOT/rehearsal.json; nothing asserts the expected outcome for it.

Every provider is the scripted `claude` of tests/experiments/seed_set_offline_support.py behind the comparison
harness's real shims, sandbox and model guard; no model is called. The criterion pins that stand-in and sets the
plan's priced ceilings and per-call worst cases (`TERMS`). On the `pass` and `ceiling` paths the stand-in Sonnet
fixes every drawn task and Haiku every second one in rank order (the second, fourth, ...); on the smoke task Haiku
fixes from its second attempt. A start the load guard refuses (`units.require_quiet`) is tried again every minute, as
an operator would; with `--no-load-guard` the rehearsal's starts skip that guard (its stand-in runs are not timed, and
the guard has tests of its own), and rehearsal.json records `load_guard: off`. The process runs with an empty HOME, no provider credentials (a stand-in login file holds only the
expiry every start checks), a closed PATH behind the Thread M no-provider stubs, and a ledger under ROOT/state (the
study's own ledger is never opened).

  PATH=<checkout>/experiments/thread_m/no_provider:$PATH PYTHONPATH=<checkout> \\
      python -m experiments.seed_set.rehearsal ROOT --path pass|miss|floor|ceiling [--calibration-tasks N]
          [--no-load-guard]
      # ROOT: new; the probe's hidden checks take about an hour, the pass path's calibration about two more

The setup makes ROOT/runtime, a worktree of this checkout's HEAD, and runs the stages from it (working directory
and PYTHONPATH): the freeze refuses study modules loaded from anywhere else. The agents' trees and the pools live
in a private directory under the harness tests' sandbox-visible cache (the sandbox binds its own /tmp), with the
stand-in CLI and its plan, named in ROOT/study.json and deleted at the end; ROOT itself may be under /tmp.

`--cli-init-check CLI --approval ROW` is the guarded real-CLI check of the tool allowlist instead (below).
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from experiments.compare import sandbox
from experiments.compare.repos import dump, load
from experiments.seed_set import layout, probing, reaper, rules, spend, study, units
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import OUTSIDE_SANDBOX_MOUNTS, open_up, write_test_sandbox_config
from tests.experiments.seed_set_offline_support import (
    CODEX_STUB, STUB, stand_in_codex_login, stand_in_login, stand_in_terms,
)

CHECKOUT = Path(__file__).resolve().parents[2]
GUARD = CHECKOUT / "experiments" / "thread_m" / "no_provider"
H, S, ARM = spend.HAIKU, spend.SONNET, layout.ARM_PROBE
PATHS = ("pass", "miss", "floor", "ceiling")
# the plan's priced ceilings and worst cases (section 3 and section 4); the stand-in prices Haiku at USD 0.0036 a call
# and Sonnet at USD 0.067, or at USD 0.45 with `SONNET_USAGE` (2 + 403 + 5 + 40 thousandths at the table's rates)
TERMS = {"ceiling_usd": {ARM: 6.0, "smoke": 7.5, "calibration": 32.5}, "per_call_usd": {H: 0.5, S: 1.0},
         "largest_call_usd": {H: 0.0036, S: 0.45}}
SONNET_USAGE = {"inputTokens": 1000, "outputTokens": 40300, "cacheReadInputTokens": 50000,
                "cacheCreationInputTokens": 10000}
LOAD_WAIT_SEC, LOAD_TRIES = 60, 240  # the load guard's refusal: tried again every minute for up to four hours


def git(*args):
    subprocess.run(["git", *map(str, args)], check=True, capture_output=True)


def fixes(path, index):
    """{model: its first fixing attempt, or None for never} of the stand-ins on the draw's `index`-th task."""
    if path == "miss":
        return dict.fromkeys((H, S), 1 if index % 2 == 0 else None)
    if path == "floor":
        return {H: None, S: 1 if index < 2 else None}
    return {H: 1 if index % 2 == 1 else None, S: 1}


def stand_in_plan(rows, tasks, path):
    """The stand-in's plan over the draw's packages and the smoke's, every one check-withheld (its visible check is
    not the agent's to run)."""
    drawn = [row["withheld_id"] for row in sorted(rows, key=lambda row: row["rank"])
             if row.get("draw") in ("probe", "calibration")]
    found = {task: fixes(path, k) for k, task in enumerate(drawn)}
    found |= {row["withheld_id"]: {H: 2, S: 1} for row in rows if row.get("draw") == "smoke"}
    entries = {task: {"marker": (tasks / task / "task.txt").read_text().strip(),
                      "patch": (tasks / task / "anchors" / f"{task}-upstream.diff").read_text(),
                      "visible": [sys.executable, "-c", ""], "fix": fix} for task, fix in found.items()}
    # the stub takes the first marker in its prompt, so longest first
    plan = {"tasks": dict(sorted(entries.items(), key=lambda item: -len(item[1]["marker"])))}
    return plan | ({"usage": {S: SONNET_USAGE}} if path == "ceiling" else {})


def install_stand_ins(fakebin, home):
    """The stand-in `claude` and `codex` as executables in `fakebin`, and in `home` a stand-in login per CLI: the
    expiry every unit's start reads (rulings R16 and L-R3), no real token."""
    for name, stub in (("claude", STUB), ("codex", CODEX_STUB)):
        (fakebin / name).write_text(stub)
        (fakebin / name).chmod(0o755)
    stand_in_login(home / ".claude")
    stand_in_codex_login(home / ".codex")


def setup(root, path):
    root.mkdir()
    OUTSIDE_SANDBOX_MOUNTS.mkdir(parents=True, exist_ok=True)
    outside = Path(tempfile.mkdtemp(dir=OUTSIDE_SANDBOX_MOUNTS))  # what the sandbox must see: not under /tmp
    main, runtime, home, fakebin = root / "main", root / "runtime", root / "home", outside / "fakebin"
    head = subprocess.run(["git", "-C", str(CHECKOUT), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.strip()
    git("clone", "-q", "--shared", "--no-checkout", CHECKOUT, main)
    git("-C", main, "worktree", "add", "-q", "--detach", runtime, head)  # the committed runner and packages
    for directory in (home, fakebin, root / "freeze"):
        directory.mkdir()
    install_stand_ins(fakebin, home)
    tasks_file = runtime / "experiments" / "seed_set" / "tasks.jsonl"
    plan = outside / "stub-plan.json"
    dump(plan, stand_in_plan([json.loads(line) for line in tasks_file.read_text().splitlines()],
                             tasks_file.parent / "tasks", path))
    os.environ.update(PATH=f"{GUARD}{os.pathsep}{closed_path(fakebin)}", HOME=str(home),
                      CODEX_HOME=str(home / ".codex"), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                      SEED_SET_STUB_PLAN=str(plan))
    os.environ["COMPARE_SANDBOX"] = str(write_test_sandbox_config(  # discovered against the empty HOME
        fakebin, root / "sandbox.json", readonly_files=(plan,), environment_names=("SEED_SET_STUB_PLAN",)))
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                "CLAUDE_CODE_OAUTH_TOKEN_FILE", spend.AUTHORIZATION):
        os.environ.pop(key, None)
    criterion = root / "freeze" / "judge-calibration.json"
    dump(criterion, {"judges": [H, S], "rubric": layout.RUBRIC, "primary": [], "secondary": []})
    dump(root / "study.json", {"work": str(outside / "work"), "pools": str(outside / "pools"), "outside": str(outside)})
    s = study_at(root)
    dump(s.frozen, {"sha256": rules.required_hashes(s), "rehearsal": "stand-in providers only",
                    "spend": stand_in_terms(fakebin, **TERMS)})
    return s


def study_at(root):
    paths, runtime = load(root / "study.json"), root / "runtime"
    return layout.Study(runtime, Path(paths["work"]), Path(paths["pools"]), root / "results",
                        runtime / "experiments" / "seed_set" / "tasks.jsonl", root / "freeze" / "judge-calibration.json",
                        root / "state")


def tranche(name):
    os.environ[spend.AUTHORIZATION] = name


def quietly(start):
    """`start()`, tried again every `LOAD_WAIT_SEC` while the load guard refuses it."""
    for _ in range(LOAD_TRIES):
        try:
            return start()
        except SystemExit as error:
            if "5-minute load average" not in str(error):
                raise
            time.sleep(LOAD_WAIT_SEC)
    raise SystemExit(f"the load guard refused every try for {LOAD_TRIES} minutes")


def refusal(start):
    """The refusal `start` meets (past the load guard's), or "started"."""
    try:
        quietly(start)
    except SystemExit as error:
        return str(error)
    return "started"


def stand_in(plan_file, **values):
    """Set keys of the stand-in's plan, in place: the sandbox binds the same file."""
    Path(plan_file).write_text(json.dumps(load(plan_file) | values))


def plan_file():
    return Path(os.environ["SEED_SET_STUB_PLAN"])


def pools(s, name, kind, tasks):
    for task in tasks:  # one pool on disk at a time
        study.build_pools(s, name, kind, [task])
        study.judge(s, name, kind, [task])
        if layout.current_pool(s, task, kind).exists():
            study.summarize_pools(s, kind, [task])


def pair(s, task):
    """One probe command: `task`'s Haiku and Sonnet runs launched together; its refusal (or "started") and the arms
    whose starts it added to the ledger."""
    tranche(ARM)
    before = len(spend.starts(spend.rows(s.ledger)))
    answer = refusal(lambda: study.candidates(s, ARM, None, [task]))
    return {"answer": answer, "started": [row["arm"] for row in spend.starts(spend.rows(s.ledger))[before:]]}


def smoke_start(s):
    tranche("smoke")
    return refusal(lambda: study.candidates(s, "smoke", "direct", layout.tranche_tasks(s, "smoke")))


def unstarted(s, tasks):
    """The probe's planned slots ("<task>/<arm>") with no start in the ledger, in the frozen order."""
    started = {(row.get("task"), row.get("arm")) for row in spend.starts(spend.rows(s.ledger)) if row["tranche"] == ARM}
    return [f"{t}/{a}" for t in tasks for a in layout.PLANNED[ARM] if (t, a) not in started]


def arm_probe(s, cut=False):
    """The probe's pairs in the draw's order, stopping at the first the ceiling refuses; with `cut`, a usage limit
    on the first task's Haiku run, lifted and reopened after it. The refusals met on the way, per task the command's
    answer, and the readout refusals before the outcome."""
    tasks = layout.tranche_tasks(s, ARM)
    out = {"tasks": tasks, "smoke_before_the_outcome": smoke_start(s), "out_of_order": pair(s, tasks[1]),
           "readout_with_slots_open": refusal(lambda: probing.arm_probe_readout(s)), "commands": {}}
    for k, task in enumerate(tasks):
        if cut and k == 0:
            reset = int(time.time())
            stand_in(plan_file(), usage_limit={"task": task, "model": H, "reset": reset})
        out["commands"][task] = pair(s, task)
        if cut and k == 0:
            stand_in(plan_file(), usage_limit={})
            out["closed_after_the_cut"] = pair(s, tasks[1])
            out["resume_seq"] = spend.resume_after_limit(s.ledger, reset, 0.0, 0.0, time.time())["seq"]
            out["cut_pair_again"] = pair(s, task)
        if k == 1:
            out["incomplete_within_the_ceiling"] = refusal(
                lambda: probing.arm_probe_readout(s, unstarted(s, tasks), "rehearsal: within the ceiling"))
        if "priced ceiling" in out["commands"][task]["answer"]:
            break
    return out | {"pairing": pairing(s)}


def pairing(s):
    """From the ledger's start and settle times: the probe tasks started, those whose two runs overlapped, and the
    overlaps of two runs of one arm or of two tasks (none is due)."""
    rows = spend.rows(s.ledger)
    ends = {row["unit"]: row["time"] for row in rows if row.get("event") == "settle"}
    runs = [(row["task"], row["arm"], row["time"], ends.get(row["unit"], float("inf")))
            for row in spend.starts(rows) if row["tranche"] == ARM]
    together = [(a, b) for k, a in enumerate(runs) for b in runs[k + 1:] if overlap(a, b)]
    return {"tasks_started": len({run[0] for run in runs}), "runs_started": len(runs),
            "pairs_in_flight_together": sum(a[0] == b[0] for a, b in together),
            "one_arm_overlaps": sum(a[1] == b[1] for a, b in together),
            "two_task_overlaps": sum(a[0] != b[0] for a, b in together)}


def overlap(a, b):
    """Whether two runs' (task, arm, start, end) intervals overlap."""
    return a[2] < b[3] and b[2] < a[3]


def readout_once(s, incomplete=(), reason=None):
    """The probe's readout, then a second one (refused: the outcome is final)."""
    out = probing.arm_probe_readout(s, list(incomplete), reason)
    figures = {k: out.get(k) for k in ("verdict", "pairs", "valid_runs", "sonnet_passes", "haiku_passes",
                                       "reference_patches", "incomplete_slots")}
    return figures | {"invalid": {f"{t}/{a}": slot["why"] for t, row in out["tasks"].items() for a, slot in row.items()
                                  if not slot["valid"]},
                      "second_readout": refusal(lambda: probing.arm_probe_readout(s))}


def after_the_stop(s, next_task):
    """What may still start after a probe that ends in a stop: none of the smoke, the calibration and another pair."""
    tranche("calibration")
    calibration = refusal(lambda: rules.enforce(s, "calibration"))
    out = {"stop": (spend.latest(spend.rows(s.ledger), "stop") or {}).get("reason"), "smoke": smoke_start(s),
           "calibration": calibration, "probe_pair": pair(s, next_task)}
    rows = spend.rows(s.ledger)
    stop = spend.latest(rows, "stop") or {"seq": float("inf")}
    return out | {"starts_after_the_stop": sum(row["seq"] > stop["seq"] for row in spend.starts(rows))}


def smoke(s):
    tranche("smoke")
    (task,) = layout.tranche_tasks(s, "smoke")
    for arm in layout.PLANNED["smoke"]:
        quietly(lambda: study.candidates(s, "smoke", arm, [task]))
    pools(s, "smoke", "first", [task])
    return {"task": task, "check": rules.smoke_check(s)}


def judging_fault(s, task):
    """`task`'s first pool judged by a stand-in Haiku judge answering a score token outside the rubric (the runtime's
    `provider_result_invalid`, a judging fault), then rebuilt once from the same records and judged by both judges."""
    study.build_pools(s, "calibration", "first", [task])
    stand_in(plan_file(), bad_rating=H)
    study.judge(s, "calibration", "first", [task])
    study.summarize_pools(s, "first", [task])
    stand_in(plan_file(), bad_rating=None)
    recorded = (s.pools / task / "first" / "records" / layout.FAULT).is_file()
    pools(s, "calibration", "first", [task])
    judges = sorted(f"{row['model']} {Path(row['unit'].partition('#')[0]).name}" for row in spend.starts(
        spend.rows(s.ledger)) if row["kind"] == "judge" and f"/{task}/" in row["unit"])
    return {"task": task, "fault_recorded": recorded, "judges": judges,
            "summarized": (s.results / "pools" / f"{task}-first" / "results.json").is_file()}


def calibration(s, count, pids):
    tranche("calibration")
    tasks = layout.tranche_tasks(s, "calibration")[:count]
    hung = hang_one_hidden_test(s, tasks[0], pids)
    for arm in layout.PLANNED["calibration"]:
        quietly(lambda: study.candidates(s, "calibration", arm, tasks))
    stage = rules.stage_count(s)
    relaunch = quietly(lambda: study.candidates(s, "calibration", "direct", tasks))  # every planned run started
    early = tasks[:rules.EARLY_TASKS]
    pools(s, "calibration", "first", early[:1])
    fault = judging_fault(s, early[1])
    pools(s, "calibration", "first", early[2:])
    look = rules.early_look(s)
    pools(s, "calibration", "first", tasks[rules.EARLY_TASKS:])
    pools(s, "calibration", "retest", tasks[:layout.RETESTS["calibration"]])
    stand_in(plan_file(), conftest_sleep=None)
    return {"tasks": tasks, "stage_count": stage, "relaunched": len(relaunch), "judging_fault": fault,
            "early_look": look["passed"], "hidden_hang": hang_result(s, *hung, pids)}


HANG_SEC = 300  # past host.HIDDEN_TEST_SEC (240 s), inside the 600 s backstop of a clone


def hang_one_hidden_test(s, task, pids):
    """The stand-in Sonnet's code on `task` makes one of its hidden tests (the second, past the check's first pytest)
    sleep `HANG_SEC` in host-side checks; returns (task, the test's node id)."""
    nodes = [line.strip() for line in (layout.task_dir(s, task) / "hidden_tests.txt").read_text().splitlines()
             if "::" in line]
    node = nodes[min(1, len(nodes) - 1)]
    pids.mkdir(mode=0o700)
    stand_in(plan_file(), conftest_sleep={"seconds": HANG_SEC, "pids": str(pids), "task": task, "model": S,
                                          "node": node})
    return task, node


def hang_result(s, task, node, pids):
    """Per pool of `task`: summarised with the Sonnet clone's failing hidden tests, or its incident; how many times
    the test hung, and the hanging processes still alive (none is due)."""
    found = {}
    for directory in sorted((s.results / "pools").glob(f"{task}-*")):
        found[directory.name] = ({"sonnet_hidden_failed": [c["hidden_failed"] for c in load(directory / "results.json")[
            "clones"].values() if c["arm"] == "direct_sonnet"]} if (directory / "results.json").is_file()
            else {"incident": load(directory / "incident.json")["reason"]})
    hung = [int(name) for name in os.listdir(pids)]
    return {"task": task, "node": node, "pools": found, "times_hung": len(hung),
            "still_running": [pid for pid in hung if reaper.stat(pid)]}


def pass_path(root, s, count):
    out = {"probe": arm_probe(s, cut=True)}
    out["readout"] = readout_once(s)
    out["smoke"] = smoke(s)
    out["calibration"] = calibration(s, count, root / "hang-pids")
    report = study.write_readout(s)
    gates_ = report["calibration"] or {}
    return out | {"decision": gates_.get("decision"), "anchor_failures": report["anchor_failures"],
                  "judge_checks": gates_.get("judge_checks"), "gate_checks": gates_.get("gate_checks"),
                  "identity_hits": {p.parent.name: len(load(p)["hits"])
                                    for p in (s.results / "pools").glob("*/identity-scan.json")}}


def stop_path(s):
    """The miss and floor paths: every pair, the readout, then what may start after its stop."""
    out = {"probe": arm_probe(s)}
    out["readout"] = readout_once(s)
    return out | {"after_the_stop": after_the_stop(s, out["probe"]["tasks"][-1])}


def ceiling_path(s):
    """The pairs until the ceiling refuses one, an `--incomplete` short of the tail (refused), the tail named, then
    what may start after its stop."""
    out = {"probe": arm_probe(s)}
    tasks, reason = out["probe"]["tasks"], "rehearsal: the priced ceiling refused a pair"
    tail = unstarted(s, tasks)
    out["incomplete_short_of_the_tail"] = refusal(lambda: probing.arm_probe_readout(s, tail[1:], reason))
    out["readout"] = readout_once(s, tail, reason)
    out["hidden_checks_run"] = sum("hidden" in load(path) for path in layout.study_runs(s))
    return out | {"after_the_stop": after_the_stop(s, tail[0].split("/")[0] if tail else tasks[-1])}


# The real-CLI check of the study-2 tool allowlist (plan Task 5; review ruling 12): one session of the pinned CLI in
# a study-2 unit whose sandbox has no network (`network=False`: bwrap's `--unshare-net`), killed at its first
# `system/init` event. A guarded step: it runs only with `--approval`, the plan's ledger row in which the coordinator
# approved it, and only once a probe in such a namespace can neither connect nor resolve.
INIT_ARGV = ["-p", "--output-format", "stream-json", "--verbose", "--model", H, "--effort", "medium",
             "--permission-mode", "bypassPermissions"]
SHIM = CHECKOUT / "experiments" / "compare" / "shim" / "claude"
NETLESS = """import socket, sys
for attempt in (lambda: socket.create_connection(("1.1.1.1", 443), 3), lambda: socket.getaddrinfo("example.com", 443)):
    try:
        attempt()
    except OSError:
        continue
    sys.exit("the network is reachable in an unshared namespace")
"""
INIT_WAIT_SEC = 120


def require_no_network():
    """Refuse unless a probe in bwrap's `--unshare-net` namespace, the one the unit's sandbox gets, can neither
    connect nor resolve."""
    probe = subprocess.run(["bwrap", "--dev-bind", "/", "/", "--unshare-net", "--", sys.executable, "-I", "-c",
                            NETLESS], capture_output=True, text=True)
    if probe.returncode:
        raise SystemExit(f"init check: no session starts: {probe.stderr.strip()[-500:]}")


def cli_init_check(root, approval, cli, environment=None):
    """The guarded real-CLI step: refused without `approval` (the ledger row naming it), while the network probe
    reaches anything (`require_no_network`) or when the sandbox would run another CLI than `cli` (the pin). In ROOT
    (new, outside /tmp, which the sandbox replaces) it prepares one study-2 unit (`deny_web`) without a network with
    the CLI the environment's PATH names, runs the harness's `claude` shim, kills the session at its first
    `system/init` event (`first_init`), removes the unit's credential copy and writes ROOT/cli-init-check.json.
    Refused unless the init event lists nothing foreign (`units.foreign` against the study-2 allowlist) and neither
    web tool."""
    if not (approval or "").strip():
        raise SystemExit("the CLI init check runs only with --approval: the plan's ledger row that approves it")
    require_no_network()
    environment = dict(os.environ if environment is None else environment)
    root = Path(root)
    tree, records = root / "tree", root / "records"
    (tree / "tmp").mkdir(parents=True)
    records.mkdir()
    native = sandbox.prepare_unit(tree, records, homes=root / "homes", environment=environment, claude_model=H,
                                  deny_web=True, network=False)
    try:
        if load(native["declaration"])["claude"] != str(Path(cli).resolve()):
            raise SystemExit(f"the sandbox would run {load(native['declaration'])['claude']}, not the pin {cli}")
        init = first_init(tree, records, native["declaration"], environment)
    finally:
        units.forget_credentials(root / "homes")
    tools = init.get("tools") or []
    out = {"approval": approval, "cli": str(Path(cli).resolve()), "init": init, "tools": tools,
           "foreign": units.foreign(init, sandbox.allowed_tools({"deny_web": True})),
           "web_tools_listed": [tool for tool in sandbox.WEB_TOOLS if tool in tools]}
    dump(root / "cli-init-check.json", out)
    if out["foreign"] or out["web_tools_listed"]:
        raise SystemExit(f"the init event lists {out['foreign']}: the allowlist does not hold")
    return out


def first_init(tree, records, declaration, environment):
    """The first `system/init` event the shim's session prints; the session's process group is killed at that
    event, or after `INIT_WAIT_SEC` (refused)."""
    env = {**environment, "COMPARE_ROOT": str(records), "COMPARE_TREE": str(tree), "COMPARE_BASE": "0" * 40,
           "COMPARE_SANDBOX": str(declaration), "COMPARE_CLAUDE_MODELS": H, "COMPARE_MAX_CALLS": "1"}
    session = subprocess.Popen([str(SHIM), *INIT_ARGV], cwd=tree, env=env, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, start_new_session=True)
    timer = threading.Timer(INIT_WAIT_SEC, os.killpg, (session.pid, signal.SIGKILL))
    timer.start()
    try:
        session.stdin.write(b"Reply with one word.\n")
        session.stdin.close()
        for line in session.stdout:
            event = json.loads(line) if line.strip().startswith(b"{") else {}
            if (event.get("type"), event.get("subtype")) == ("system", "init"):
                return event
    finally:
        timer.cancel()
        if session.poll() is None:
            os.killpg(session.pid, signal.SIGKILL)
        session.wait()
    raise SystemExit(f"no init event (exit {session.returncode}); see {records / 'calls'}")


def main(argv=None):
    top = argparse.ArgumentParser()
    top.add_argument("root")
    top.add_argument("--path", choices=PATHS, default="pass")
    top.add_argument("--calibration-tasks", type=int, default=3, help="the pass path's calibration tasks (at least "
                     "the early look's three)")
    top.add_argument("--no-load-guard", action="store_true", help="the stand-in starts skip the load guard")
    top.add_argument("--in-runtime", action="store_true", help=argparse.SUPPRESS)
    top.add_argument("--cli-init-check", metavar="CLI", help="only the guarded real-CLI check of the allowlist, with "
                     "the pinned CLI's path (the coordinator's approval first: --approval)")
    top.add_argument("--approval", help="the plan's ledger row that approves --cli-init-check")
    a = top.parse_args(argv)
    root = Path(a.root).resolve()
    if a.cli_init_check:
        print(json.dumps(cli_init_check(root, a.approval, a.cli_init_check), indent=1))
        return
    if not a.in_runtime:  # set up, then run the stages from the runtime's own modules
        s = setup(root, a.path)
        try:
            subprocess.run([sys.executable, "-m", "experiments.seed_set.rehearsal", str(root), "--in-runtime",
                            "--path", a.path, "--calibration-tasks", str(a.calibration_tasks)]
                           + ["--no-load-guard"] * a.no_load_guard, cwd=s.runtime, check=True,
                           env={**os.environ, "PYTHONPATH": str(s.runtime)})
        finally:
            outside = Path(load(root / "study.json")["outside"])
            open_up(outside)
            shutil.rmtree(outside)
        return
    stages(root, study_at(root), a.path, a.calibration_tasks, a.no_load_guard)


def stages(root, s, path, count, no_load_guard=False):
    if no_load_guard:
        units.require_quiet = lambda: None
    rules.record_freeze(s)
    out = {"path": path, "load_guard": "off" if no_load_guard else "on"} | (
        pass_path(root, s, count) if path == "pass" else
                            ceiling_path(s) if path == "ceiling" else stop_path(s))
    os.environ.pop(spend.AUTHORIZATION, None)
    out |= {"ledger": study.ledger_report(s), "priced_usd": spend.priced(s.ledger)}
    dump(root / "rehearsal.json", out)
    print(json.dumps({k: v for k, v in out.items() if k != "ledger"}, indent=1, default=str))


if __name__ == "__main__":
    main()
