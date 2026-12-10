"""Seed selection (docs/plans/2026-12-10-seed-selection-plan.md): the stages' cells on the frozen family, every run
scored by its package's hidden set. Nothing here spends without the plan's approval row for the stage.

  python -m experiments.seed_select.run family                         the frozen family, its split, calibration subset
  python -m experiments.seed_select.run freeze                         write family.json from L3's list (once)
  python -m experiments.seed_select.run freeze-second                  write second_family.json from L3's list (once)
  python -m experiments.seed_select.run wide --tasks T ...             each task's wide-check nodes and what was left out
  python -m experiments.seed_select.run wide-oracle --runtime RT --out F [--tasks T ...]
                                                                       the wide check on base + reference, and on base
  python -m experiments.seed_select.run replay --runtime RT --out F --patches TASK=PATCH ...
                                                                       final patches through the wide and hidden checks
  python -m experiments.seed_select.run run --stage S --runtime RT --work W --mode live|rehearsal [...]
                                                                       a stage; only through run_seed_select.sh
  python -m experiments.seed_select.run readout --stage S --work W     the stage's read-out again, from the ledger

What it reuses, read only: FT-1 stage A's launcher (`experiments.ft1.stage_a`: the ledger, the pause, resume and stop
rules, the launch checks and CLI pins, the tool denial, the collection, the usage-limit rules, the metering) and
harness evolution's pilot (`experiments.harness_evolution.pilot`: the helpers for units that hold two CLIs: binding,
collection, Codex audit beside Claude, calls by CLI, the Claude window reading). The cell functions are its own,
over a run table whose Claude model varies by program (the pilot binds every Claude call to Haiku). Packages are
L3's audited copies (`experiments/plan_apply_check/l3/tasks/`) else study 2's (`experiments/seed_set/tasks/`); a
task qualifies by L3's or FT-1's oracle record at its current package hash, on FT-1's scoring path. The ledger is
`~/.local/state/seed-select/ledger.jsonl` whatever the paths given; one ledger holds every stage, a cell's name
starts with its stage.
"""

import argparse
import ast
import hashlib
import json
import math
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from experiments.compare import pool as pooling, prepare, sandbox, scan as contamination
from experiments.compare.repos import build_candidate, dump, git, load, main_checkout, runtime_commit
from experiments.ft1 import stage_a
from experiments.ft1.stage_a import Refused, closed, committed_usd, events, record, rows
from experiments.harness_evolution import pilot
from experiments.seed_set import anchors, build_tasks, host, study, units
from experiments.seed_set.spend import CLI

KIT = Path(__file__).resolve().parent
CHECKOUT = KIT.parents[1]
PROGRAMS, SEED_SET = KIT / "programs", KIT.parent / "seed_set"
L3 = KIT.parent / "plan_apply_check" / "l3"
FT1_ORACLE, FAMILY = KIT.parent / "ft1" / "oracle.json", KIT / "family.json"
SECOND_FAMILY = KIT / "second_family.json"
PLAN, BRANCH_WORKTREE = Path("docs/plans/2026-12-10-seed-selection-plan.md"), Path(".worktrees/px-seed-select")
H, L, S = "claude-haiku-5-5", "gpt-6-luna", "claude-sonnet-5-5"
EFFORT = "medium"
CALLS = {  # the plan's run table: provider calls at most per model; models are literals in each program
    "direct_haiku": {H: 1}, "direct_luna": {L: 1}, "plan_implement": {H: 2}, "check_repair": {H: 3},
    "review_fix": {H: 2, L: 1}, "retry": {H: 3}, "best_of_2": {H: 2, L: 1}, "test_first": {H: 3},
    "direct_sonnet": {S: 1}, "check_repair_luna": {L: 3},  # the reference arm and a Luna placement point
}
CANDIDATES = tuple(CALLS)[:8]  # the search arms (the plan's section 4)
BOUNDARIES = {"dev_check.py": SEED_SET / "programs", "reset_clone.py": SEED_SET / "programs",
              "wide_check.py": PROGRAMS, "ws.py": PROGRAMS}  # copied into each clone, excluded from its patch
WIDE = "wide-check.json"
SMOKE = "4618696441-withheld"  # outside the family (screened out of L3); Luna failed its visible node in FT-1
AGENT_VIEWS_IMPORT_TASK = "4da856acda-withheld"
AGENT_VIEWS_IMPORT_PATH = Path("tests/test_workflow_evaluated_agent_observation.py")
AGENT_VIEWS_IMPORT_SHA256 = "b9fb17e48caaa6c6f24547759880c6b44a632b85ebbfc69b08c60cc795e3c944"
AGENT_VIEWS_IMPORT = b"from orchestrator.workflow.evaluated.agent_views import AgentViews\n"
AGENT_VIEWS_IMPORT_TEST = (
    b"def test_agent_views_open_one_handle_per_agent_with_turn_and_idle_boundaries(tmp_path) -> None:\n"
)
SPLIT_SEED, CALIBRATION_SEED, CALIBRATION_SIZE = "seed-select-2026-12-10", "seed-select-calibration", 20
PER_CALL_USD = {H: 0.50, L: 0.50, S: 1.50}  # the worst case a call reserves (FT-1's)
CEILING_USD = {"s1": 2.0, "s2": 5.0, "s2l": 4.0, "s3": 8.0, "s4": 25.0}
STAGES = tuple(CEILING_USD)
TERMINAL = {"observed", "incident", "cut", "interrupted", "excluded"}
WIRING_STAGES = ("s1", "s3")  # every cell an observation with complete metering, or the line stops
S3_PROGRAMS = (*CANDIDATES, "direct_sonnet")
FREEZE_AT = datetime(2026, 12, 16, 4, tzinfo=timezone.utc).timestamp()  # 12-15 20:00 PST
SECOND_FREEZE_AT = FREEZE_AT + 7 * 86400  # 12-22 20:00 PST
L3_REF = "refs/heads/pivot/plan-apply-l3"
L3_TASKS_SOURCE = "experiments/plan_apply_check/l3/tasks.json"
L3_ORACLE_SOURCE = "experiments/plan_apply_check/l3/oracle.json"
L3_MINED_SOURCE = "experiments/plan_apply_check/l3/mined.jsonl"
SEED_TASKS_SOURCE = "experiments/seed_set/tasks.jsonl"
FT1_ORACLE_SOURCE = "experiments/ft1/oracle.json"
CLAUDE_STOP, CODEX_STOP, S2L_CODEX_AT_MOST = 0.85, 85.0, 60.0  # seven-day utilization; weekly used percent
STATE, WIDTH = "seed-select", 4
APPROVAL = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bAPPROVE seed-select\b([^|\n]*)", re.M)
STOP_ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bSTOP seed-select\b", re.M)
if any("fable" in model.lower() for calls in CALLS.values() for model in calls):
    raise SystemExit("a program of the table names a Fable model")


# --- the tasks ----------------------------------------------------------------------------------------------------

def package(task):
    return L3 / "tasks" / task if (L3 / "tasks" / task).is_dir() else SEED_SET / "tasks" / task


def stage_task_withheld(task, records):
    """Stage a copy of this task's withheld files, applying only its reviewed collection-time import relocation."""
    staged = study.stage_withheld(package(task), records)
    if task != AGENT_VIEWS_IMPORT_TASK or staged is None:
        return staged
    target = staged / AGENT_VIEWS_IMPORT_PATH
    if not target.is_file():
        return staged
    source = target.read_bytes()
    if hashlib.sha256(source).hexdigest() != AGENT_VIEWS_IMPORT_SHA256:
        return staged
    if source.count(AGENT_VIEWS_IMPORT) != 1 or source.count(AGENT_VIEWS_IMPORT_TEST) != 1:
        raise RuntimeError(f"{target}: reviewed AgentViews import relocation no longer matches its pinned structure")
    source = source.replace(AGENT_VIEWS_IMPORT, b"", 1)
    source = source.replace(AGENT_VIEWS_IMPORT_TEST,
                            AGENT_VIEWS_IMPORT_TEST + b"    " + AGENT_VIEWS_IMPORT, 1)
    target.write_bytes(source)
    return staged


def task_rows():
    """Study 2's task list, then the rows L3's mining step appended (when it has)."""
    paths = [SEED_SET / "tasks.jsonl", L3 / "mined.jsonl"]
    return [json.loads(line) for path in paths if path.is_file() for line in path.read_text().splitlines() if line]


def row_of(task):
    found = [row for row in task_rows() if row.get("withheld_id") == task]
    if not found:
        raise SystemExit(f"{task}: in no task list")
    return found[-1]


def oracle_entry(task):
    """L3's oracle record of the task, else FT-1's: refused unless it passed at the package's current hash."""
    records = load(FT1_ORACLE)["tasks"] if FT1_ORACLE.is_file() else {}
    if (l3_oracle := L3 / "oracle.json").is_file():
        records |= load(l3_oracle)
    entry = records.get(task)
    if not entry or not entry["passed"] or entry["sha256"] != build_tasks.package_hash(package(task)):
        raise SystemExit(f"{task}: no passing oracle record at its current package hash")
    return entry


def hidden_nodes(task):
    return (package(task) / "hidden_tests.txt").read_text().split()


def family():
    return frozen_family()["tasks"]


def frozen_family():
    frozen = pinned_family()
    for task in frozen["tasks"]:
        if frozen["packages"].get(task) != build_tasks.package_hash(package(task)):
            raise SystemExit(f"{task}: the frozen package changed")
    return frozen


def pinned_family():
    """Read the published family identity and membership without checking mutable working-tree package copies."""
    if not FAMILY.is_file():
        raise SystemExit(f"no {FAMILY.name}: the family is frozen by `freeze` at 2026-12-15 20:00 PST")
    frozen = load(FAMILY)
    if frozen.get("identity") != family_identity(frozen):
        raise SystemExit("the frozen family's identity changed")
    tasks = frozen.get("tasks")
    if not isinstance(tasks, list) or not tasks or any(not isinstance(task, str) for task in tasks):
        raise SystemExit("the frozen family's task membership is invalid")
    members = set(tasks)
    if len(members) != len(tasks):
        raise SystemExit("the frozen family's task membership is duplicated")
    for key in ("packages", "tiers", "sides"):
        value = frozen.get(key)
        if not isinstance(value, dict) or set(value) != members:
            raise SystemExit(f"the frozen family's {key} membership differs from its tasks")
    if any(tier not in ("T1", "T2", "T3", "T4") for tier in frozen["tiers"].values()):
        raise SystemExit("the frozen family's tier schema is invalid")
    if any(side not in ("search", "held-out") for side in frozen["sides"].values()):
        raise SystemExit("the frozen family's side schema is invalid")
    return frozen


def family_identity(frozen):
    return hashlib.sha256(json.dumps({k: v for k, v in frozen.items() if k != "identity"},
                                     sort_keys=True).encode()).hexdigest()


def l3_ref_commit_at(cutoff):
    """Resolve the official L3 branch tip from its local reflog, as of the fixed cutoff."""
    try:
        current = git(CHECKOUT, "rev-parse", "--verify", L3_REF)
        output = git(CHECKOUT, "reflog", "show", "--format=%H%x09%gD", "--date=unix", L3_REF)
    except SystemExit as exc:
        raise SystemExit(f"cannot resolve {L3_REF} cutoff history: {exc}") from None
    entries = []
    for row in output.splitlines():
        pieces = row.split("\t", 1)
        match = re.search(r"@\{(\d+)\}$", pieces[1]) if len(pieces) == 2 else None
        if not match or not re.fullmatch(r"[0-9a-f]{40}", pieces[0]):
            raise SystemExit(f"ambiguous {L3_REF} reflog format; refusing a cutoff freeze")
        entries.append((pieces[0], int(match.group(1))))
    if not entries or entries[0][0] != current:
        raise SystemExit(f"ambiguous or unavailable {L3_REF} reflog; refusing a cutoff freeze")
    if any(newer[1] < older[1] for newer, older in zip(entries, entries[1:])):
        raise SystemExit(f"non-monotone {L3_REF} reflog; refusing an ambiguous cutoff freeze")
    cutoff_second = int(cutoff)
    selected = next(((commit, timestamp) for commit, timestamp in entries if timestamp <= cutoff_second), None)
    if selected is None:
        raise SystemExit(f"{L3_REF} has no reflog entry before the cutoff; refusing an unpinned freeze")
    return selected[0]


def l3_source_bytes(commit, path, optional=False):
    try:
        return git(CHECKOUT, "show", f"{commit}:{path}", raw=True)
    except SystemExit as exc:
        if optional:
            return None
        raise SystemExit(f"cutoff commit {commit} does not publish {path}: {exc}") from None


def l3_source_file_digests(commit):
    paths = (L3_TASKS_SOURCE, L3_ORACLE_SOURCE, L3_MINED_SOURCE, SEED_TASKS_SOURCE, FT1_ORACLE_SOURCE)
    return {path: hashlib.sha256(data).hexdigest()
            for path in paths if (data := l3_source_bytes(commit, path, optional=path != L3_TASKS_SOURCE)) is not None}


def l3_package(commit, task):
    if not task or Path(task).name != task or task in (".", ".."):
        raise SystemExit(f"unsafe task id in L3's published list: {task!r}")
    for base in ("experiments/plan_apply_check/l3/tasks", "experiments/seed_set/tasks"):
        root = f"{base}/{task}"
        listing = git(CHECKOUT, "ls-tree", "-r", "-z", "--full-tree", commit, "--", root, raw=True)
        rows = []
        for entry in listing.split(b"\0"):
            if not entry:
                continue
            meta, raw_path = entry.split(b"\t", 1)
            mode, object_type, object_id = meta.split(b" ", 2)
            if object_type != b"blob" or mode not in (b"100644", b"100755"):
                raise SystemExit(f"{task}: unsupported package entry at the cutoff commit")
            relative = raw_path.decode("utf-8").removeprefix(root + "/")
            content = git(CHECKOUT, "cat-file", "blob", object_id.decode("ascii"), raw=True)
            rows.append(f"{relative}\0{hashlib.sha256(content).hexdigest()}\n")
        if rows:
            return root, hashlib.sha256("".join(sorted(rows)).encode()).hexdigest()
    raise SystemExit(f"{task}: package is absent from the published L3 cutoff commit")


def l3_task_rows(commit):
    rows = []
    for path in (SEED_TASKS_SOURCE, L3_MINED_SOURCE):
        data = l3_source_bytes(commit, path, optional=True)
        if data is None:
            continue
        try:
            rows.extend(json.loads(line) for line in data.decode("utf-8").splitlines() if line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit(f"{path} is not valid task metadata at the cutoff: {exc}") from None
    return rows


def l3_task_row(rows, task):
    matches = [row for row in rows if row.get("withheld_id") == task]
    if not matches:
        raise SystemExit(f"{task}: L3 published this task without its qualified metadata row")
    return matches[-1]


def l3_oracle_records(commit):
    l3_data = l3_source_bytes(commit, L3_ORACLE_SOURCE, optional=True)
    ft1_data = l3_source_bytes(commit, FT1_ORACLE_SOURCE, optional=True)
    try:
        l3_records = json.loads(l3_data) if l3_data is not None else {}
        ft1_records = json.loads(ft1_data).get("tasks", {}) if ft1_data is not None else {}
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError) as exc:
        raise SystemExit(f"oracle evidence is not valid at the cutoff: {exc}") from None
    return ft1_records | l3_records


def l3_inventory(cutoff):
    commit = l3_ref_commit_at(cutoff)
    source = l3_source_bytes(commit, L3_TASKS_SOURCE)
    try:
        published = json.loads(source)["tasks"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise SystemExit(f"{L3_TASKS_SOURCE} is not a valid published L3 task list: {exc}") from None
    if not isinstance(published, list) or any(not isinstance(task, str) for task in published):
        raise SystemExit(f"{L3_TASKS_SOURCE} must publish a list of task IDs")
    if not published or len(published) != len(set(published)):
        raise SystemExit("the L3 publication needs a nonempty, unique task list")
    rows, oracles = l3_task_rows(commit), l3_oracle_records(commit)
    packages, package_sources, tiers = {}, {}, {}
    for task in published:
        package_source, package_digest = l3_package(commit, task)
        oracle = oracles.get(task)
        if not oracle or not oracle.get("passed") or oracle.get("sha256") != package_digest:
            raise SystemExit(f"{task}: published list and cutoff oracle/package qualification diverge; ask the L3 operator")
        tier = l3_task_row(rows, task).get("tier")
        if tier not in ("T1", "T2", "T3", "T4"):
            raise SystemExit(f"{task}: cutoff metadata has no supported L3 tier; ask the L3 operator")
        packages[task], package_sources[task], tiers[task] = package_digest, package_source, tier
    return {"commit": commit, "tasks": published, "source_bytes": source, "packages": packages,
            "package_sources": package_sources, "tiers": tiers, "source_files": l3_source_file_digests(commit)}


def publish_once(path, value, refusal):
    path = Path(path)
    if path.exists():
        raise SystemExit(refusal)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        json.dump(value, out)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.link(temporary, path)
    except FileExistsError:
        raise SystemExit(refusal) from None
    finally:
        temporary.unlink()


def freeze():
    """Publish the official L3 task list resolved from its reflog at the first cutoff, once."""
    if time.time() < FREEZE_AT:
        raise SystemExit("family freeze cannot precede 2026-12-15 20:00 PST")
    if FAMILY.exists():
        raise SystemExit(f"{FAMILY} exists: the family is frozen once")
    inventory = l3_inventory(FREEZE_AT)
    tasks, tiers = inventory["tasks"], inventory["tiers"]
    frozen = {"frozen_at": time.time(), "source": L3_TASKS_SOURCE,
              "sha256": hashlib.sha256(inventory["source_bytes"]).hexdigest(), "tasks": tasks,
              "packages": inventory["packages"], "package_sources": inventory["package_sources"],
              "tiers": tiers, "tier_groups": [["T1", "T2"], ["T3", "T4"]],
              "split_seed": SPLIT_SEED, "calibration_seed": CALIBRATION_SEED,
              "sides": split_from_tiers(tasks, tiers),
              "calibration": sorted(tasks, key=lambda t: rank(CALIBRATION_SEED, t))[:CALIBRATION_SIZE],
              "source_ref": L3_REF, "source_commit": inventory["commit"],
              "source_cutoff": FREEZE_AT,
              "source_files": inventory["source_files"]}
    frozen["identity"] = family_identity(frozen)
    publish_once(FAMILY, frozen, f"{FAMILY} exists: the family is frozen once")


def freeze_second():
    """Publish only newly listed, oracle-qualified L3 tasks as held-out, once, even when the delta is empty."""
    if time.time() < SECOND_FREEZE_AT:
        raise SystemExit("second family freeze cannot precede 2026-12-22 20:00 PST")
    if SECOND_FAMILY.exists():
        raise SystemExit(f"{SECOND_FAMILY} exists: the second family is frozen once")
    parent = pinned_family()
    inventory = l3_inventory(SECOND_FREEZE_AT)
    parent_tasks = set(parent["tasks"])
    omitted = [task for task in parent["tasks"] if task not in inventory["tasks"]]
    changed = [task for task in parent["tasks"] if task in inventory["packages"]
               and inventory["packages"][task] != parent["packages"].get(task)]
    if changed:
        raise SystemExit(f"first-family package bytes changed in the second cutoff publication {changed}; "
                         "preserve the first cohorts and ask the L3 operator")
    tasks = [task for task in inventory["tasks"] if task not in parent_tasks]
    packages = {task: inventory["packages"][task] for task in tasks}
    package_sources = {task: inventory["package_sources"][task] for task in tasks}
    frozen = {"schema": "seed-select-second-family-v1", "frozen_at": time.time(),
              "parent_family_identity": parent["identity"], "tasks": tasks,
              "packages": packages, "package_sources": package_sources,
              "sides": dict.fromkeys(tasks, "held-out"), "omitted_parent_tasks": omitted,
              "source_ref": L3_REF,
              "source_commit": inventory["commit"], "source_cutoff": SECOND_FREEZE_AT,
              "source": L3_TASKS_SOURCE,
              "sha256": hashlib.sha256(inventory["source_bytes"]).hexdigest(),
              "source_files": inventory["source_files"]}
    frozen["identity"] = family_identity(frozen)
    publish_once(SECOND_FAMILY, frozen, f"{SECOND_FAMILY} exists: the second family is frozen once")


def rank(seed, task):
    return hashlib.sha256(f"{seed}|{task}".encode()).hexdigest()


def split(tasks):
    frozen = frozen_family()
    return {task: frozen["sides"][task] for task in tasks}


def split_from_tiers(tasks, tiers):
    """{task: "search" | "held-out"}: per tier group (T1 and T2, T3 and T4) in sha256('<SPLIT_SEED>|<id>') order,
    position i goes to the search side when i mod 5 is 1 or 3 (the plan's section 3)."""
    sides = {}
    for group in (("T1", "T2"), ("T3", "T4")):
        mine = sorted((t for t in tasks if tiers[t] in group), key=lambda t: rank(SPLIT_SEED, t))
        sides |= {t: "search" if i % 5 in (1, 3) else "held-out" for i, t in enumerate(mine)}
    if missing := sorted(set(tasks) - set(sides)):
        raise SystemExit(f"{missing}: of no tier group")
    return sides


def calibration(tasks):
    return [task for task in frozen_family()["calibration"] if task in tasks]


# --- the wide check -----------------------------------------------------------------------------------------------

def test_functions(source):
    """{name: ast dump} of every test function in `source` (None: an absent file)."""
    if source is None:
        return {}
    def members(body, prefix=()):
        found = {}
        for node in body:
            if isinstance(node, ast.ClassDef):
                found.update(members(node.body, (*prefix, node.name)))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                found["::".join((*prefix, node.name))] = ast.dump(node)
        return found
    return members(ast.parse(source).body)


def placed_test_functions(task, repo, base, path):
    shown = subprocess.run(["git", "-C", str(repo), "show", f"{base}:{path}"], capture_output=True, text=True)
    source = shown.stdout if shown.returncode == 0 else None
    for folder in ("seed", "withheld"):
        overlay = package(task) / folder / path
        if overlay.is_file():
            source = overlay.read_text()
    hidden_file = package(task) / "hidden" / path
    in_placed = test_functions(source)
    in_hidden = test_functions(hidden_file.read_text()) if hidden_file.is_file() else in_placed
    return in_placed, in_hidden


def wide_nodes(task, repo=CHECKOUT):
    """Full existing-controls tail, available after base -> seed -> approved withheld placement.

    Hidden source is read only for the host's identity check; nothing is copied out of hidden.
    An unavailable or changed control refuses the wide check instead of silently narrowing it.
    """
    base = (package(task) / "base_commit").read_text().strip()
    failing = set(oracle_entry(task)["expected_base_failing"])
    kept, left, files = [], [], {}
    for node in (n for n in hidden_nodes(task) if n not in failing):
        path, *names = node.split("::")
        name = "::".join(part.split("[")[0] for part in names)
        if path not in files:
            files[path] = placed_test_functions(task, repo, base, path)
        in_base, in_hidden = files[path]
        same = name in in_base and in_base[name] == in_hidden.get(name)
        (kept if same else left).append(node)
    if left:
        raise SystemExit(f"{task}: existing-controls tail unavailable through the approved fixture: {left}")
    return kept, left


def install_boundaries(clone, nodes):
    """Copy the four boundaries into `clone`, write `wide-check.json` naming `nodes`, and exclude all five from the
    clone's patch."""
    clone = Path(clone)
    for name, source in BOUNDARIES.items():
        shutil.copyfile(source / name, clone / name)
    (clone / WIDE).write_text(json.dumps({"nodes": list(nodes)}))
    with (clone / ".git" / "info" / "exclude").open("a") as exclude:
        exclude.write("".join(f"/{name}\n" for name in (*BOUNDARIES, WIDE)))


def _wide_check(task, patch, runtime, nodes):
    """The wide check on `patch` (empty: the untouched seeded tree) in a fresh clone; its CheckReport."""
    pkg = package(task)
    base = git(runtime, "rev-parse", "--verify", (pkg / "base_commit").read_text().strip() + "^{commit}")
    with tempfile.TemporaryDirectory(prefix="seed-select-wide-") as box:
        clone = Path(box) / "candidate"
        build_candidate(Path(runtime), base, pkg / "seed", clone)
        if Path(patch).stat().st_size and subprocess.run(["git", "-C", str(clone), "apply", "--binary", str(patch)],
                                                         capture_output=True).returncode:
            return {"passed": False, "failing": ["the patch does not apply"], "excerpt": ""}
        install_boundaries(clone, nodes)
        sys.path.insert(0, str(clone))
        try:
            import wide_check  # noqa: PLC0415 (the clone's copy, as the program runs it)
            records = Path(box) / "records"
            records.mkdir()
            return wide_check.check(clone, stage_task_withheld(task, records))
        finally:
            sys.path.remove(str(clone))


def wide_check(task, patch, runtime, nodes):
    """`_wide_check` behind the host guard (no provider, an empty home); a check that hangs past it is recorded."""
    argv = [sys.executable, "-m", "experiments.seed_select.run", "_wide", task, str(patch), str(runtime),
            json.dumps(nodes)]
    done, attempts = host.guarded(argv, timeout=host.CHECK_SEC + 900)
    if attempts:
        return {"passed": False, "failing": ["provider attempt"], "excerpt": ""}
    if done.returncode == "timeout":
        return {"passed": None, "failing": ["the wide check hung"], "excerpt": ""}
    if done.returncode:
        raise SystemExit(f"wide check of {task} failed to run: {done.stderr[-2000:]}")
    return json.loads(done.stdout.splitlines()[-1])


def wide_oracle(runtime, tasks, out, width=4):
    """Qualified wide evidence; a failed/unexecutable check never permits a narrow fallback."""
    def one(task):
        nodes, left = wide_nodes(task, runtime)
        pkg, started = package(task), time.monotonic()
        reference = wide_check(task, pkg / "anchors" / f"{task}-upstream.diff", runtime, nodes)
        base = wide_check(task, pkg / "anchors" / f"{task}-base.diff", runtime, nodes)
        assertions = check_assertions(reference) and check_assertions(base)
        return task, {"nodes": nodes, "left_out": left, "reference": reference["passed"], "base": base["passed"],
                      "binding": wide_binding(task, runtime), "reference_assertions": check_assertions(reference),
                      "base_assertions": check_assertions(base), "reference_excerpt": reference.get("excerpt"),
                      "base_excerpt": base.get("excerpt"),
                      "reference_failing": reference["failing"], "seconds": round(time.monotonic() - started, 1),
                      "wide": reference["passed"] is True and base["passed"] is False and assertions}
    with ThreadPoolExecutor(width) as pool:
        found = dict(pool.map(one, tasks))
    dump(out, {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "runtime": runtime_commit(Path(runtime)),
               "tasks": found})
    return found


def check_assertions(report):
    """Only a pytest assertion run qualifies; collection/setup errors and timeouts fail closed."""
    excerpt = report.get("excerpt", "")
    if re.search(r"(?m)^(?:ERROR \S+::|ERROR collecting |INTERNALERROR\b|.*\b[1-9]\d* errors?(?: in |[ =]*$)|no tests ran\b)",
                 excerpt):
        return False
    if report.get("passed") is True:
        return re.search(r"\b[1-9]\d* passed\b", excerpt) is not None
    assertion_exit = any(re.search(r" exited 1$", failure) for failure in report.get("failing", []))
    return report.get("passed") is False and assertion_exit and re.search(r"\b[1-9]\d* failed\b", excerpt) is not None \
        and re.search(r"(?m)^FAILED \S+::", excerpt) is not None


def wide_binding(task, runtime):
    digest = hashlib.sha256()
    for source in (PROGRAMS / "wide_check.py", SEED_SET / "programs/dev_check.py"):
        digest.update(source.name.encode() + b"\0" + source.read_bytes())
    return {"runtime": runtime_commit(Path(runtime)), "package": build_tasks.package_hash(package(task)),
            "check": digest.hexdigest(), "scoring": anchors.scoring_path_hash(Path(runtime))}


def checked_nodes(task, record=None, runtime=CHECKOUT):
    """Require exact runtime/package/check/node identities and qualified assertion results."""
    if record is None:
        raise SystemExit(f"{task}: a qualified wide oracle record is required")
    entry = load(record).get("tasks", {}).get(task, {})
    if entry.get("binding") != wide_binding(task, runtime) or entry.get("nodes") != wide_nodes(task, runtime)[0] \
            or entry.get("left_out") != [] or entry.get("wide") is not True \
            or entry.get("reference") is not True or entry.get("base") is not False \
            or entry.get("reference_assertions") is not True or entry.get("base_assertions") is not True:
        raise SystemExit(f"{task}: wide oracle evidence missing, unqualified, or changed: {record}")
    return entry["nodes"]


# --- the stages: cells, caps, approval ----------------------------------------------------------------------------

def stage_tasks(stage):
    return [SMOKE] if stage in WIRING_STAGES else family()


def observed_settlements(entries):
    """Read current scan verdicts without repeating settled cells or rewriting the ledger."""
    found = events(entries, "settle")
    for cell, row in found.items():
        if row.get("status") == "observed" and (why := scan_disposition(row)):
            pending = why.startswith("pending:")
            found[cell] = row | {"status": "scan pending" if pending else "excluded", "passed": None, "why": why}
    return found


def scan_disposition(row):
    if not row.get("records"):
        return "pending: scan records unavailable" if row.get("scan_hits") else None
    records = Path(row["records"])
    if not (records / "record.json").is_file():
        return "pending: scan records unavailable"
    unit = load(records / "record.json")
    if "scan" not in unit:
        return "pending: the collected run has no scan"
    scan = unit["scan"]
    if not row.get("policy") and (row.get("sessions") or {}).get("codex", 0) > 0:
        scan = scan | {"hits": [hit for hit in scan["hits"] if not (
            hit["pattern"] == contamination.FORBIDDEN_MODEL and hit["text"] == f"model: {L}")]}
    try:
        return pooling.exclusion(scan, unit["calls"], f"prepare.py scan --run {records}")
    except SystemExit as error:
        return f"pending: {error}"


def screen(entries, tasks):
    """{task: {"runs": [luna, haiku, haiku] passes (None: not settled or void), "sonnet": pass or None, "band"}}: the
    plan's frozen difficulty rule over the S2 and S4 cells."""
    settled = observed_settlements(entries)
    started = events(entries, "start")

    def status(cell):
        return settled.get(cell, {}).get("status", "in flight" if cell in started else "not run")

    def passed(cell):
        row = settled.get(cell)
        return row["passed"] if row and row["status"] == "observed" else None
    found = {}
    for task in tasks:
        names = [f"s2/{task}/direct_luna/0", *[f"s4/{task}/direct_haiku/{k}" for k in (0, 1)]]
        runs = [passed(name) for name in names]
        statuses = [status(name) for name in names]
        terminal = all(state in TERMINAL for state in statuses)
        sonnet_status = status(f"s4/{task}/direct_sonnet/0")
        sonnet = passed(f"s4/{task}/direct_sonnet/0")
        found[task] = {"runs": runs, "sonnet": sonnet, "band": screen_band(runs, statuses, sonnet, sonnet_status),
                       "run_statuses": statuses, "sonnet_status": sonnet_status,
                       "screen_terminal": terminal and (runs != [False, False, False] or sonnet_status in TERMINAL)}
    return found


def screen_band(runs, statuses, sonnet, sonnet_status):
    if "scan pending" in statuses:
        return "pending: scan adjudication"
    if not all(state in TERMINAL for state in statuses):
        return "pending: unfinished screen"
    if None in runs:
        return "in band (a void screen run; extremes require all three)"
    if all(runs):
        return "too easy"
    if any(runs) or sonnet is True:
        return "in band"
    if sonnet is False:
        return "too hard"
    if sonnet_status == "scan pending":
        return "pending: scan adjudication"
    return "unresolved: void Sonnet run" if sonnet_status in TERMINAL else "pending: its Sonnet run"


def all_fail_cells(entries, tasks):
    """S4's Sonnet runs for the band rule: every task outside the calibration subset whose screen runs all failed."""
    subset = set(calibration(tasks))
    return [(t, "direct_sonnet", 0) for t, row in screen(entries, tasks).items()
            if t not in subset and row["runs"] == [False, False, False]]


def cells(stage, tasks, entries=()):
    if stage == "s1":
        return [(SMOKE, "direct_luna", 0), (SMOKE, "check_repair_luna", 0)]
    if stage == "s2":
        return [(t, "direct_luna", 0) for t in tasks]
    if stage == "s2l":
        sides = split(tasks)
        return [(t, "check_repair_luna", 0) for t in tasks if sides[t] == "search"]
    if stage == "s3":
        return [(SMOKE, program, 0) for program in S3_PROGRAMS]
    if stage == "s4":
        return ([(t, "direct_haiku", k) for k in (0, 1) for t in tasks]
                + [(t, "direct_sonnet", 0) for t in calibration(tasks)] + all_fail_cells(list(entries), tasks))
    raise SystemExit(f"no stage {stage}")


def cell_name(stage, cell):
    return "/".join((stage, *map(str, cell)))


def caps(stage, tasks):
    """{model: calls}: every planned cell at its most; S4 adds room for the band rule's Sonnet runs, a fifth of the
    family at most."""
    found = Counter({H: 0, L: 0, S: 0})
    for _, program, _ in cells(stage, tasks):
        found.update(CALLS[program])
    if stage == "s4":
        found[S] += len(tasks) // 5
    if stage in ("s1", "s2", "s2l"):
        found[L] = min(found[L], {"s1": 4, "s2": 45, "s2l": 54}[stage])
    return dict(found)


def caps_text(stage, tasks):
    found = caps(stage, tasks)
    return (f"caps=haiku:{found[H]},luna:{found[L]},sonnet:{found[S]},judge-haiku:0,judge-sonnet:0 "
            f"ceiling=USD{CEILING_USD[stage]:g}")


def approval(text, stage, commit, tasks):
    """The last `APPROVE seed-select scope=<stage> runtime=<commit, 9 or more hex> caps=... ceiling=...` row of the
    plan's ledger, naming this runtime's commit and exactly the kit's caps for the stage. Refused without one, or
    after a `STOP seed-select` row."""
    if STOP_ROW.search(text):
        raise SystemExit("the plan's ledger holds a STOP seed-select row: nothing starts")
    found = [terms for terms in APPROVAL.findall(text) if re.search(rf"\bscope={stage}\b", terms)]
    if not found:
        raise SystemExit(f"the plan's ledger holds no `APPROVE seed-select scope={stage}` row")
    terms = found[-1]
    named = re.search(r"\bruntime=([0-9a-f]{9,40})\b", terms)
    if not named or not commit.startswith(named.group(1)):
        raise SystemExit(f"the approval row names another runtime than {commit}: {terms.strip()}")
    parsed = re.search(r"\bcaps=([^\s]+)\s+ceiling=USD([0-9.]+)(?=\s|$)", terms)
    expected = {"haiku": caps(stage, tasks)[H], "luna": caps(stage, tasks)[L],
                "sonnet": caps(stage, tasks)[S], "judge-haiku": 0, "judge-sonnet": 0}
    pairs = re.findall(r"([a-z-]+):(\d+)", parsed[1]) if parsed else []
    valid = parsed and ",".join(f"{key}:{value}" for key, value in pairs) == parsed[1]
    if not valid or len(pairs) != len(expected) or {k: int(v) for k, v in pairs} != expected \
            or float(parsed[2]) != CEILING_USD[stage]:
        raise SystemExit(f"the approval row's caps differ from the kit's `{caps_text(stage, tasks)}`")
    return terms.strip()


def stage_entries(entries, stage):
    return [row for row in entries if str(row.get("cell", "")).startswith(f"{stage}/")]


def reserve(ledger, stage, name, calls, tasks):
    """Record a start reserving `calls`, or refuse it: closed, a cell that has started, past a model's call cap for
    the stage, or past the stage's priced ceiling with every unit in flight at its worst case."""
    with stage_a.LOCK:
        entries = rows(ledger)
        if why := closed(entries):
            raise Refused(why)
        mine = stage_entries(entries, stage)
        starts = events(mine, "start")
        if name in starts:
            raise Refused(f"{name} has started before; no cell runs twice")
        limit = caps(stage, tasks)
        for model, n in calls.items():
            used = sum(row["calls"].get(model, 0) for row in starts.values())
            if used + n > limit[model]:
                raise Refused(f"{name}: {model} would pass its cap of {limit[model]} calls ({used} reserved)")
        usd = sum(n * PER_CALL_USD[model] for model, n in calls.items())
        if (committed := committed_usd(mine)) + usd > CEILING_USD[stage] + 1e-9:
            raise Refused(f"{name}: USD {committed:.4f} committed and USD {usd:g} more would pass the "
                          f"{stage} ceiling of USD {CEILING_USD[stage]:g}")
        return record(ledger, "start", cell=name, stage=stage, calls=dict(calls), usd_reserved=usd)


# --- meters -------------------------------------------------------------------------------------------------------

def codex_weekly(home):
    """The highest weekly `used_percent` any rate-limit snapshot of a unit's own Codex rollouts shows, or None."""
    found = [window["used_percent"] for path in units.rollouts(home) for snapshot in units.snapshots(path)
             for window in (snapshot.get("primary"), snapshot.get("secondary"))
             if isinstance(window, dict) and (window.get("window_minutes") or 0) >= 7 * 24 * 60
             and type(window.get("used_percent")) in (int, float)]
    return max(found, default=None)


def codex_used(entries):
    """Maximum weekly reading in this period, across stages and work roots."""
    resets = [row for row in entries if row["event"] == "meter_reset" and row["provider"] == "codex"]
    since = resets[-1]["time"] if resets else 0
    found = [meter_used(entries, "codex")]
    for row in entries:
        if row["event"] == "prepared" and row["time"] >= since:
            unit = Path(row["records"]) / "record.json"
            if unit.is_file():
                found.append(codex_weekly(load(unit)["sandbox"]["home"]))
    return max((value for value in found if value is not None), default=None)


def meter_used(entries, provider):
    resets = [i for i, row in enumerate(entries) if row["event"] == "meter_reset" and row["provider"] == provider]
    current = entries[resets[-1]:] if resets else entries
    found = [row[f"{provider}_weekly_used"] for row in current if row.get(f"{provider}_weekly_used") is not None]
    return max(found, default=None)


def record_claude_window(records):
    return max((value for path in Path(records).glob("calls/*/stdout.txt")
                for line in path.read_text(errors="replace").splitlines()
                for value in claude_seven_day(units.json_object(line))), default=0.0)


def claude_seven_day(event):
    """Weekly utilization only, from a structured Claude rate-limit event."""
    if event.get("type") != "rate_limit_event":
        return []
    info = event.get("rate_limit_info") or {}
    windows = (info.get("unifiedWindows") or {}).get("seven_day") or {}
    values = [windows.get("utilization")]
    if info.get("rateLimitType") == "seven_day":
        values.append(info.get("utilization"))
    return [value for value in values if type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 1]


def claude_used(entries):
    resets = [row for row in entries if row["event"] == "meter_reset" and row["provider"] == "claude"]
    since = resets[-1]["time"] if resets else 0
    readings = [record_claude_window(row["records"]) for row in entries
                if row["event"] == "prepared" and row["time"] >= since]
    return max([meter_used(entries, "claude") or 0, *readings])


def meter_reset(ledger, readings):
    """--after-limit JSON readings from the CLI/own receipt, after the plan's weekly reset clock.

    Fractions for Claude, percentages for Codex; the calendar prevents clearing a reserve
    inside the same period. No launch or unit's home is inspected for credentials here.
    """
    entries = rows(ledger)
    if events(entries, "start").keys() - events(entries, "settle").keys():
        raise SystemExit("a weekly reset cannot be recorded while a unit is in flight")
    if not isinstance(readings, dict) or not readings:
        raise SystemExit("--after-limit weekly reset needs a nonempty JSON object")
    resets = [_reset_meter(entries, provider, value) for provider, value in readings.items()]
    for reset in resets:
        record(ledger, "meter_reset", **reset)


def _reset_meter(entries, provider, value):
    anchors_at = {"claude": datetime(2026, 12, 16, 17, tzinfo=timezone.utc).timestamp(),
                  "codex": datetime(2026, 12, 17, 18, 34, tzinfo=timezone.utc).timestamp()}
    ceiling = {"codex": CODEX_STOP, "claude": CLAUDE_STOP}.get(provider)
    if ceiling is None or type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value < ceiling:
        raise SystemExit("--after-limit JSON needs codex:percent or claude:fraction below the reserve")
    now = time.time()
    period = anchors_at[provider] + math.floor((now - anchors_at[provider]) / 604800) * 604800
    measured = [row["time"] for row in entries if row.get(f"{provider}_weekly_used") is not None]
    if not measured or max(measured) >= period:
        raise SystemExit(f"{provider}: cannot reset the high-water mark within the same weekly period")
    return {"provider": provider, "period": period, f"{provider}_weekly_used": value}


def opened(ctx, after_limit):
    """Validate a weekly reset before answering a real pause; held-only reserve rows need no usage pause."""
    if after_limit and after_limit.lstrip().startswith("{"):
        stage_a.recover(ctx.ledger)
        meter_reset(ctx.ledger, json.loads(after_limit))
        reading = after_limit if (closed(rows(ctx.ledger)) or "").startswith("paused") else None
        stage_a.opened(ctx, reading)
    else:
        stage_a.opened(ctx, after_limit)


# --- one cell -----------------------------------------------------------------------------------------------------

def clis_of(program):
    return sorted({CLI[model] for model in CALLS[program]})


def claude_model(program):
    return next((model for model in CALLS[program] if CLI[model] == "claude"), None)


def cap_of(program):
    return sum(CALLS[program].values())


def worst_usd(program):
    return sum(n * PER_CALL_USD[model] for model, n in CALLS[program].items())


def launch_env(program, home=None, withheld=None):
    """study 2's unit environment for the CLIs a program names: its Claude model, or an empty list (Claude denied)
    without Claude Code; Luna as the Codex list with Codex, else none; `COMPARE_MAX_CALLS` at the program's cap."""
    env = study.launch_env(claude_model(program) or L, cap_of(program), home, withheld)
    env.pop("COMPARE_CODEX_MODELS", None)
    return env | ({"COMPARE_CODEX_MODELS": L} if "codex" in clis_of(program) else {})


def expected_binding(program):
    clis, model = clis_of(program), claude_model(program)
    # prepare.run_arm writes an override only for a non-default Claude model.
    command_models = [model] if model and model != sandbox.SONNET else []
    return {"providers": clis, "claude_model": model, "command_claude": command_models,
            "command_codex": [], "env_claude": model or "", "env_codex": L if "codex" in clis else None,
            "env_calls": str(cap_of(program))}


def providers_files(work):
    """{CLIs: providers file binding those CLIs only} under the work root (`pilot.providers_files`' rule)."""
    bindings, out = load(PROGRAMS / "providers.json"), {}
    for clis in {tuple(clis_of(program)) for program in CALLS}:
        path = Path(work) / "providers" / f"{'-'.join(clis)}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        dump(path, {name: profile for name, profile in bindings.items() if profile.split("_")[0] in clis})
        out[clis] = path
    return out


def prepare_cell(ctx, task, program):
    """The run's clone, sandbox, shims and command (`prepare.run_arm`) for the CLIs the program names, the four
    boundaries and the wide nodes installed, the unit's Claude settings denying FT-1's late tools, the runtime's
    --max-cost-usd at the unit's worst case at each model's highest tier, and its launch environment; refused when
    what the unit is bound to differs from the run table."""
    clis = clis_of(program)
    spec = prepare.ArmSpec(PROGRAMS / f"{program}.orc", f"{program}::run", PROGRAMS, ctx.providers[tuple(clis)],
                           ("task", "repo"), command_boundaries=PROGRAMS / "commands.json")
    records = prepare.run_arm(package(task), program, ctx.units, ctx.runtime, spec=spec,
                              environment=launch_env(program), skills="codex" not in clis, deny_web=True)
    unit = load(records / "record.json")
    try:
        units.disable_resume(records / "resume.sh")
        if "claude" in clis:
            stage_a.deny_tools(unit["sandbox"]["home"])
        install_boundaries(Path(unit["candidates"][0]), ctx.wide[task])
        units.cap_command(records / "command.sh", sum(n * PER_CALL_USD[model] * stage_a.tier_ratio(ctx.table, model)
                                                      for model, n in CALLS[program].items()))
        env = launch_env(program, records / "host-home", withheld=stage_task_withheld(task, records))
        if (bound := pilot.binding(records, unit, env)) != expected_binding(program):
            raise SystemExit(f"{records}: bound to {bound}, not {expected_binding(program)}")
    except BaseException:
        units.forget_credentials(unit["sandbox"]["home"])
        units.remove_tree(unit["tree"], ctx.work)
        raise
    return records, env


def held(ctx, program):
    """Why a cell is left unstarted by a meter, or None: Claude at `CLAUDE_STOP`, Codex at `CODEX_STOP`."""
    clis = clis_of(program)
    entries = rows(ctx.ledger)
    if "claude" in clis and (used := claude_used(entries)) >= CLAUDE_STOP:
        return f"Claude seven-day utilization {used} >= {CLAUDE_STOP}"
    if "codex" in clis and (used := codex_used(rows(ctx.ledger))) is not None and used >= CODEX_STOP:
        return f"Codex weekly window {used}% >= {CODEX_STOP}%"
    return None


def run_cell(ctx, stage, cell):
    """The meters, each named CLI's login, reserve, prepare, launch under the wall-clock guard, settle."""
    task, program, _ = cell
    name, clis = cell_name(stage, cell), clis_of(program)
    if why := held(ctx, program):
        record(ctx.ledger, "pause", cell=name, limit={"rule": "weekly reserve", "why": why})
        return record(ctx.ledger, "held", cell=name, why=why)
    limit_sec = study.unit_sec(cap_of(program), study.CALL_SEC)
    for cli in clis:
        units.require_login(limit_sec, provider=cli)
    if "codex" in clis:
        stage_a.require_chatgpt_login()
    reserve(ctx.ledger, stage, name, CALLS[program], ctx.tasks)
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
                      usd=worst_usd(program), why=f"settlement: {type(error).__name__}: {error}")
    dump(records / "seed-select.json", facts)
    return record(ctx.ledger, "settle", cell=name, records=str(records), **summary(facts, program))


SUMMARY_KEYS = ("status", "passed", "calls", "calls_by_cli", "tokens", "wall_sec", "outcome", "why", "policy",
                "sessions", "scan_hits", "scan_codex_model_hits", "over_reserved", "visible_node_passed",
                "hidden_failing", "usd_missing", "codex_weekly_used", "claude_weekly_used", "wide_check_passed")


def summary(facts, program):
    usd = worst_usd(program) if facts["status"] == "cut" else facts["usd"]
    return {key: facts.get(key) for key in SUMMARY_KEYS} | {"usd": usd, "usd_metered": facts["usd"]}


def over_cap(program, made):
    most = Counter()
    for model, n in CALLS[program].items():
        most[CLI[model]] += n
    return sum(made.values()) > cap_of(program) or any(n > most.get(cli, 0) for cli, n in made.items())


def settle(ctx, name, task, program, records, status):
    unit = load(records / "record.json")
    home = unit["sandbox"]["home"]
    units.forget_credentials(home)
    made = pilot.made_by_cli(records)
    facts = {"calls": sum(made.values()), "calls_by_cli": made, "exit": status}
    if over_cap(program, made):
        record(ctx.ledger, "stop", reason=f"{name}: calls {made}, more than its table's {CALLS[program]}")
    facts |= pilot.collected(records, status, fix_commit(task))
    if "claude" in clis_of(program):
        facts["claude_weekly_used"] = record_claude_window(records)
    if "codex" in clis_of(program):
        facts["scan_codex_model_hits"] = pilot.codex_scan_hits(records)
        facts["codex_weekly_used"] = codex_weekly(home)
    facts |= stage_a.limits(ctx, name, records, home, facts)
    facts |= audited(ctx, name, records, unit, made, program)
    facts |= scored(ctx, task, facts, screen_wide=name.startswith("s4/") and program == "direct_haiku")
    facts |= priced(ctx, name, records, program, facts)
    if why := units.remove_tree(unit["tree"], ctx.work):
        facts["tree_left"] = why
    status_of = "cut" if facts.get("cut") else "incident" if facts.get("incident") else "observed"
    return facts | {"status": status_of, "why": facts.get("incident") or (facts.get("cut") or {}).get("rule"),
                    "passed": facts.get("passed") if status_of == "observed" else None}


def fix_commit(task):
    return row_of(task)["commit"]


def audited(ctx, name, records, unit, made, program):
    """The session audit of each CLI the program names against its own model, and the tool allowlist. Another
    model's answer and an isolation breach stop the line; any audit failure is an incident."""
    home, tree, clis = unit["sandbox"]["home"], unit["tree"], clis_of(program)
    found = {}
    if "claude" in clis:
        found["claude"] = units.audit_sessions(home, tree, made.get("claude", 0), claude_model(program))
    if "codex" in clis and "claude" in clis:
        found["codex"] = pilot.codex_audit_beside_claude(home, tree, records, made.get("codex", 0))
    elif "codex" in clis:
        found["codex"] = units.audit_rollouts(home, tree, records, made.get("codex", 0), L, EFFORT)
    elif paths := units.rollouts(home):
        found["codex"] = (f"Codex sessions in a unit that names no Codex: {paths}", None, paths)
    reason = next((r for r, _, _ in found.values() if r), None)
    policy = next((p for _, p, _ in found.values() if p), None)
    if policy:
        record(ctx.ledger, "stop", reason=f"forbidden model in {name}: {policy}")
    if breach := units.isolation_breach(records):
        record(ctx.ledger, "stop", reason=f"isolation breach in {name}: {breach}")
    reason = reason or breach
    return {"sessions": {cli: len(paths) for cli, (_, _, paths) in found.items()}, "policy": policy} | (
        {"incident": f"session audit: {reason}"} if reason else {})


def scored(ctx, task, facts, screen_wide=False):
    """The hidden set on the run's final patch (a run without one fails it); a check past its backstop is void."""
    if facts.get("incident") or facts.get("cut"):
        return {}
    if "final_patch" not in facts:
        return {"passed": False}
    pkg = package(task)
    hidden = host.hidden_check(pkg, Path(facts["final_patch"]), ctx.runtime)
    if hidden.get("timed_out"):
        return {"incident": f"hidden check: {hidden['timed_out']}"}
    wide = wide_check(task, Path(facts["final_patch"]), ctx.runtime, ctx.wide[task]) if screen_wide else None
    if wide is not None and wide["passed"] is None:
        return {"incident": f"wide check: {wide['failing']}"}
    return {"passed": hidden["passed"] is True, "hidden_failing": len(hidden["failing"]),
            "visible_node_passed": hidden_nodes(task)[0] not in hidden["failing"],
            "reference_patch": units.is_reference_patch(Path(facts["final_patch"]), pkg)} | (
                {"wide_check_passed": wide["passed"]} if wide is not None else {})


def priced(ctx, name, records, program, facts):
    """Each call priced from its own stream by the frozen table (a Codex call as Luna); a completed run with a call
    lacking usage is an incident and stops the line (FT-1's rule)."""
    found = units.priced(records, ctx.table, max(PER_CALL_USD[m] for m in CALLS[program]), L)
    out = {"usd": found["usd"], "usd_missing": found["missing"], "tokens": stage_a.tokens(records, L),
           "over_reserved": found["usd"] > worst_usd(program)}
    if found["missing"] and not facts.get("cut") and facts.get("outcome") == "completed":
        record(ctx.ledger, "stop", reason=f"{name}: calls {found['missing']} without complete metering")
        out["incident"] = facts.get("incident") or f"unmetered: calls {found['missing']} without complete usage"
    return out


# --- a stage ------------------------------------------------------------------------------------------------------

def plan_path(runtime):
    main = main_checkout(runtime)
    return main / PLAN if (main / PLAN).is_file() and APPROVAL.search((main / PLAN).read_text()) \
        else main / BRANCH_WORKTREE / PLAN


def price_table(runtime):
    table = stage_a.load_price_table(Path(runtime) / "orchestrator" / "providers" / "price_table.json")
    if missing := sorted({H, L, S} - set(table["models"])):
        raise SystemExit(f"no price row for {missing}: nothing starts")
    return table


def require_qualified(runtime, tasks):
    """FT-1's scoring path on the runtime, and each task's passing oracle record at its current package hash."""
    if load(FT1_ORACLE)["scoring_path"] != anchors.scoring_path_hash(Path(runtime)):
        raise SystemExit("the runtime's scoring path differs from FT-1's oracle record, on which L3's was measured")
    for task in tasks:
        oracle_entry(task)


def context(runtime, work, plan, mode, stage, wide_record):
    if mode == "live":
        raise SystemExit("live seed selection blocked: prepare.run_arm copies subscription credentials into the "
                         "guest; a host-only credential transport is required before live starts")
    require_rehearsal()
    runtime, work = Path(runtime).resolve(), Path(work).resolve()
    if not KIT.is_relative_to(runtime):
        raise SystemExit(f"run the runtime's own kit ({runtime / 'experiments/seed_select'}), not {KIT}")
    stage_a.require_clean_environment()
    stage_a.require_sandbox()
    commit, tasks = runtime_commit(runtime), stage_tasks(stage)
    row = approval((plan_path(runtime) if mode == "live" else Path(plan)).read_text(), stage, commit, tasks)
    require_qualified(runtime, tasks)
    ledger = Path.home() / ".local" / "state" / STATE / "ledger.jsonl"
    planned = {task for task, _, _ in cells(stage, tasks, rows(ledger))}
    return SimpleNamespace(runtime=runtime, work=work, units=work / "units", commit=commit, scope=stage, row=row,
                           mode=mode, table=price_table(runtime), tasks=tasks, state=ledger.parent, ledger=ledger,
                           family_identity=load(FAMILY)["identity"] if stage not in WIRING_STAGES else None,
                           wide_identity=hashlib.sha256(Path(wide_record).read_bytes()).hexdigest(),
                           wide={task: checked_nodes(task, wide_record, runtime) for task in planned})


def require_rehearsal():
    home = Path.home().resolve()
    if home == Path(pwd.getpwuid(os.getuid()).pw_dir).resolve():
        raise SystemExit("rehearsal requires a synthetic HOME, never the account's real home")
    for name, default in (("CODEX_HOME", ".codex"), ("CLAUDE_CONFIG_DIR", ".claude")):
        if not Path(os.environ.get(name, home / default)).resolve().is_relative_to(home):
            raise SystemExit(f"rehearsal {name} must stay inside the synthetic HOME")
    declared = os.environ.get("COMPARE_SANDBOX")
    if not declared or not Path(declared).is_file():
        raise SystemExit("rehearsal requires a declared COMPARE_SANDBOX configuration")
    sandbox = load(declared)
    for cli in ("claude", "codex"):
        found = shutil.which(cli)
        if not found or not sandbox.get(cli) or Path(found).resolve() != Path(sandbox[cli]).resolve():
            raise SystemExit(f"rehearsal {cli} must resolve to its declared stand-in")
    stage_a.cli_versions("rehearsal")


def run_cells(ctx, stage, todo_cells):
    """Start the cells `WIDTH` at a time in order; after the first refusal nothing more starts. The refusals."""
    refusals = []

    def one(cell):
        if refusals:
            return
        try:
            run_cell(ctx, stage, cell)
        except Refused as error:
            refusals.append(str(error))
        except SystemExit as error:  # a login refused before the reservation: nothing was reserved
            refusals.append(f"{cell_name(stage, cell)}: {error}")
    with ThreadPoolExecutor(WIDTH) as pool:
        list(pool.map(one, todo_cells))
    return refusals


def todo(ctx, stage, wanted):
    started = events(rows(ctx.ledger), "start")
    return [cell for cell in wanted if cell_name(stage, cell) not in started]


def wiring_gate(ctx, stage):
    """Every planned smoke cell must be an observed, completely metered settlement."""
    settled = observed_settlements(stage_entries(rows(ctx.ledger), stage))
    required = [cell_name(stage, cell) for cell in cells(stage, [SMOKE])]
    if any(name not in settled for name in required):
        return False
    if any(settled[name]["status"] == "scan pending" for name in required):
        return False
    if faults := [name for name in required if smoke_fault(settled[name])]:
        record(ctx.ledger, "stop", reason=f"the {stage} wiring check failed: {faults}")
        return False
    return True


def smoke_fault(row):
    return row.get("status") != "observed" or stage_a.wiring_fault(row)


def require_prior(ledger, stage, tasks):
    """Ordered stage dependencies; optional S2L never blocks S3."""
    dependencies = {"s1": (), "s2": ("s1",), "s2l": ("s1", "s2"),
                    "s3": ("s1",), "s4": ("s1", "s2", "s3")}
    entries = rows(ledger)
    settled = observed_settlements(entries)
    for previous in dependencies[stage]:
        prior_tasks = [SMOKE] if previous in WIRING_STAGES else tasks
        expected = cells(previous, prior_tasks, entries)
        if any((row := settled.get(cell_name(previous, cell))) is None
               or (smoke_fault(row) if previous in WIRING_STAGES else row["status"] not in
                   ("observed", "incident", "cut", "interrupted", "excluded")) for cell in expected):
            raise SystemExit(f"{stage} requires the complete {previous} stage with a passing smoke gate")


def run_stage(ctx, stage, only):
    def wanted():
        return [c for c in cells(stage, ctx.tasks, rows(ctx.ledger)) if not only or cell_name(stage, c) in only]
    refusals = run_cells(ctx, stage, todo(ctx, stage, wanted()))
    if not refusals and stage == "s4" and (late := todo(ctx, stage, wanted())):  # the band rule's Sonnet runs
        refusals = run_cells(ctx, stage, late)
    if stage in WIRING_STAGES:
        wiring_gate(ctx, stage)
    return refusals


def run(runtime, work, plan, mode, stage, wide_record, after_limit=None, only=()):
    """A stage under its approval; the read-out. Exit 0 when nothing is left to start, 4 while paused, 5 after a
    stop or a refusal."""
    ctx = context(runtime, work, plan, mode, stage, wide_record)
    with stage_a.exclusive(ctx.state):
        opened(ctx, after_limit)
        require_prior(ctx.ledger, stage, ctx.tasks)
        pin_run(ctx, stage)
        if stage == "s2l" and not ((used := codex_used(rows(ctx.ledger))) is not None and used <= S2L_CODEX_AT_MOST):
            raise SystemExit(f"S2L starts only with the Codex weekly window at {S2L_CODEX_AT_MOST}% or less: {used}")
        ctx.providers = providers_files(ctx.work)
        refusals = run_stage(ctx, stage, only)
        write_readout(ctx.work, ctx.ledger, stage, ctx.tasks)
    for line in refusals:
        print(f"refused: {line}", file=sys.stderr)
    why = closed(rows(ctx.ledger)) or ""
    settled = observed_settlements(rows(ctx.ledger))
    incomplete = any(cell_name(stage, cell) not in settled or settled[cell_name(stage, cell)]["status"] == "scan pending"
                     for cell in cells(stage, ctx.tasks, rows(ctx.ledger)))
    return 4 if why.startswith("paused") else 5 if refusals or why or incomplete else 0


def pin_run(ctx, stage):
    """Refuse a changed runtime, family, or stage's wide record across resumed invocations."""
    pinned = [row for row in rows(ctx.ledger) if row["event"] == "seed_identity"]
    if any(row.get("mode", "rehearsal") != ctx.mode for row in pinned):
        raise SystemExit("cannot mix live and rehearsal evidence in one ledger: stage mode differs")
    family_id, wide_id = getattr(ctx, "family_identity", None), getattr(ctx, "wide_identity", None)
    if any((family_id and row.get("family") and row["family"] != family_id)
           or (row["stage"] == stage and (row["runtime"] != ctx.commit or row.get("wide") != wide_id)) for row in pinned):
        raise SystemExit("runtime, frozen family, or wide oracle identity changed since the stage started")
    if not any(row["stage"] == stage for row in pinned):
        record(ctx.ledger, "seed_identity", stage=stage, mode=ctx.mode, runtime=ctx.commit, family=family_id,
               wide=wide_id)


# --- the read-out -------------------------------------------------------------------------------------------------

CELL_KEYS = ("status", "passed", "calls_by_cli", "tokens", "usd", "wall_sec", "visible_node_passed",
             "wide_check_passed", "codex_weekly_used", "why")


def band_wide_check(screen_rows, settled):
    """Count wide-check failures among measured direct Haiku finals of tasks retained by the screen."""
    tasks = [task for task, row in screen_rows.items() if row["band"].startswith("in band")]
    cells = [settled.get(f"s4/{task}/direct_haiku/{k}", {}) for task in tasks for k in (0, 1)]
    outcomes = [row["wide_check_passed"] for row in cells
                if row.get("status") == "observed" and isinstance(row.get("wide_check_passed"), bool)]
    failed = outcomes.count(False)
    return {"tasks": len(tasks), "scheduled": len(cells), "checked": len(outcomes), "failed": failed,
            "failure_rate": failed / len(outcomes) if outcomes else None}


def readout(ledger, stage, tasks):
    entries = rows(ledger)
    pin = next((row for row in entries if row["event"] == "seed_identity" and row["stage"] == stage), {})
    mine = stage_entries(entries, stage)
    settled, started = observed_settlements(mine), events(mine, "start")
    found = []
    for cell in cells(stage, tasks, entries):
        name = cell_name(stage, cell)
        row = settled.get(name) or {"status": "in flight" if name in started else "not run"}
        found.append({"cell": name, **{key: row.get(key) for key in CELL_KEYS}})
    programs = {}
    for program in dict.fromkeys(program for _, program, _ in cells(stage, tasks, entries)):
        own = [c for c in found if c["cell"].split("/")[2] == program and c["status"] == "observed"]
        programs[program] = {"passed": sum(c["passed"] is True for c in own), "observed": len(own),
                             "usd_per_unit": round(sum(c["usd"] for c in own) / len(own), 4) if own else None}
    out = {"stage": stage, "mode": pin.get("mode", "unrecorded"), "runtime": pin.get("runtime"),
           "family_identity": pin.get("family"), "wide_identity": pin.get("wide"), "cells": found, "programs": programs,
           "usd_committed": round(committed_usd(mine), 4),
           "codex_weekly_used": codex_used(entries), "closed": closed(entries),
           "held": [row["cell"] for row in mine if row["event"] == "held"],
           "note": "Hidden-set passes and measure-free figures; no program is ranked here. Void cells are listed "
                   "and left out of every count."}
    if stage in ("s2", "s4"):
        out["screen"] = screen(entries, tasks)
    if stage == "s4":
        out["band_wide_check"] = band_wide_check(out["screen"], settled)
    return out


def markdown(found):
    def fmt(value):
        return "-" if value is None else f"{value:.4f}" if isinstance(value, float) else str(value)
    source = {"rehearsal": "Rehearsal with synthetic observations, usage and prices.",
              "live": "Live provider observations.", "unrecorded": "Execution mode was not recorded."}
    lines = [f"# Seed selection, stage {found['stage']}", "", source[found["mode"]], "", found["note"], "",
             "| program | passed | observed | USD a unit |", "| --- | --- | --- | --- |"]
    lines += [f"| {p} | {r['passed']} | {r['observed']} | {fmt(r['usd_per_unit'])} |"
              for p, r in found["programs"].items()]
    lines += ["", "| cell | status | passed | calls | USD | wall s | visible node | Codex weekly % | note |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {c['cell']} | {c['status']} | {fmt(c['passed'])} | {fmt(c['calls_by_cli'])} | {fmt(c['usd'])} | "
              f"{fmt(c['wall_sec'])} | {fmt(c['visible_node_passed'])} | {fmt(c['codex_weekly_used'])} | "
              f"{c['why'] or ''} |" for c in found["cells"] if c["status"] != "not run"]
    if "screen" in found:
        lines += ["", "| task | Luna, Haiku, Haiku | Sonnet | band |", "| --- | --- | --- | --- |"]
        lines += [f"| {t} | {r['runs']} | {fmt(r['sonnet'])} | {r['band']} |" for t, r in found["screen"].items()]
    if wide := found.get("band_wide_check"):
        rate = f"{wide['failure_rate']:.1%}" if wide["checked"] else "unmeasured"
        lines += ["", f"Direct Haiku wide-check failures on in-band tasks: {wide['failed']}/{wide['checked']} "
                  f"({rate}). Checks observed on {wide['checked']} of {wide['scheduled']} scheduled runs."]
    lines += ["", f"Committed: USD {found['usd_committed']:.4f}. Codex weekly: {fmt(found['codex_weekly_used'])}%. "
                  f"Held: {found['held'] or 'none'}. Closed: {found['closed'] or 'no'}.", ""]
    return "\n".join(lines)


def write_readout(work, ledger, stage, tasks):
    found = readout(ledger, stage, tasks)
    out = Path(work) / "results"
    out.mkdir(parents=True, exist_ok=True)
    dump(out / f"readout-{stage}.json", found)
    (out / f"readout-{stage}.md").write_text(markdown(found))
    print(markdown(found))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("family")
    sub.add_parser("freeze")
    sub.add_parser("freeze-second")
    sub.add_parser("wide").add_argument("--tasks", nargs="+", required=True)
    oracle = sub.add_parser("wide-oracle")
    oracle.add_argument("--runtime", type=Path, required=True)
    oracle.add_argument("--out", type=Path, required=True)
    oracle.add_argument("--tasks", nargs="*")
    replay = sub.add_parser("replay")
    replay.add_argument("--runtime", type=Path, required=True)
    replay.add_argument("--out", type=Path, required=True)
    replay.add_argument("--patches", nargs="+", required=True, help="TASK=PATCH")
    hidden = sub.add_parser("_wide")
    for name in ("task", "patch", "runtime", "nodes"):
        hidden.add_argument(name)
    go = sub.add_parser("run")
    go.add_argument("--stage", choices=STAGES, required=True)
    go.add_argument("--runtime", type=Path, required=True)
    go.add_argument("--work", type=Path, required=True)
    go.add_argument("--mode", choices=("live", "rehearsal"), required=True)
    go.add_argument("--wide-record", type=Path, required=True, help="the wide oracle's record for the stage's tasks")
    go.add_argument("--plan", type=Path, help="a rehearsal's plan copy; a live run reads the main checkout's plan")
    go.add_argument("--after-limit", help="the owner's meter reading after a usage limit's reset")
    go.add_argument("--cells", nargs="*", default=(), help="a rehearsal's cells, <stage>/<task>/<program>/<trial>")
    show = sub.add_parser("readout")
    show.add_argument("--stage", choices=STAGES, required=True)
    show.add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "family":
        tasks = family()
        print(json.dumps({"tasks": tasks, "split": split(tasks), "calibration": calibration(tasks)}, indent=1))
    elif args.command == "freeze":
        freeze()
    elif args.command == "freeze-second":
        freeze_second()
    elif args.command == "wide":
        print(json.dumps({t: dict(zip(("nodes", "left_out"), wide_nodes(t))) for t in args.tasks}, indent=1))
    elif args.command == "wide-oracle":
        wide_oracle(args.runtime.resolve(), args.tasks or family(), args.out)
    elif args.command == "replay":
        found = {}
        for pair in args.patches:
            task, patch = pair.split("=", 1)
            nodes = wide_nodes(task, args.runtime)[0]
            found[pair] = {"wide": wide_check(task, patch, args.runtime, nodes)["passed"],
                           "narrow": wide_check(task, patch, args.runtime, [])["passed"],
                           "hidden": host.hidden_check(package(task), Path(patch), args.runtime)["passed"]}
        dump(args.out, found)
    elif args.command == "_wide":
        print(json.dumps(_wide_check(args.task, Path(args.patch), args.runtime, json.loads(args.nodes))))
    elif args.command == "readout":
        write_readout(args.work, Path.home() / ".local" / "state" / STATE / "ledger.jsonl", args.stage,
                      stage_tasks(args.stage))
    else:
        if args.mode == "live" and (args.cells or args.plan):
            raise SystemExit("--cells and --plan are a rehearsal's; a live run takes neither")
        return run(args.runtime, args.work, args.plan, args.mode, args.stage, args.wide_record, args.after_limit,
                   tuple(args.cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
