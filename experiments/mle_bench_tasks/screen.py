"""The wrapper around the reviewed launcher (family plan docs/plans/2026-11-15-mle-bench-family-plan.md, M4, M5,
Task 5).

Usage (from the repository root, or a detached checkout of the frozen commit for a live launch):
  python -I experiments/mle_bench_tasks/screen.py <tranche> plan | launch [--dry-run] | status [--export FILE]
                                                  | ruling ... | resume ... | allowance ...
      the launcher's own command (experiments/long_horizon_tasks/ladder.py), run on the tranche
  python -I experiments/mle_bench_tasks/screen.py <tranche> manifest write [--freeze] | check
      the tranche's manifest, manifests/<tranche>.json, by the reviewed manifest.py; --freeze is refused (exit 2,
      nothing written) while the tranche's ladder.json is not ready to freeze

The wrapper loads ladder.py by its path as a private module and sets M4's names in it: KIT (the tranche's directory),
PLAN (the tranche's own ledger file), EFFORTS (`medium` for the screen), PACKAGES (`packages`), Ctx (a subclass whose
live state root is ~/.local/state/mle-bench/<tranche>) and manifest (a second private load of the reviewed
manifest.py with KIT, MANIFEST, NOT_COVERED and EXTERNAL set, made by make_criterion.manifest_module). It gives the
launcher LH=~/mle-cache. It replaces or wraps no function of either module.

Its own refusals (exit 3, `screen.py: refused: <reason>`), each before the launcher is entered: a tranche outside
the kit's list or not generated, or with fewer than two qualified competitions (M9-R1; in a rehearsal, the
stand-in's list while the field is pending); LH naming another cache than ~/mle-cache, or ~/mle-cache, its logs/ or
its packages/ resolving into the ladder's ~/lh-cache. At launch: an image reference of tasks.json not pinned by
digest, or a competition without a passing withholding result for its agent image, its slug and this checkout's
withhold_check.py; ~/mle-cache/recordings missing or a symbolic link (the launcher's round read scans it; Task 7's
setup creates it, mode 700). At launch and resume: an uncommitted change under experiments/mle_bench_tasks. At
launch: free disk on a file system under host.disk_plan.launch_room_gb; for a GPU tranche, a process holding memory
on the card (or nvidia-smi failing). For a live launch or resume: a passthrough answering on the ladder's, the live
probe's or another tranche's socket; the ladder's launcher lock or this line's lock
(~/.local/state/mle-bench/launcher.lock) held. Both locks are then held until the launcher returns. A rehearsal's
launch or resume (LH_REHEARSAL) takes the ladder's lock alone, so it never runs beside a ladder launcher. While a GPU
tranche's launcher runs, the processes on the card are recorded once a minute into <state>/screen/gpu.jsonl, which
screen_readout.py reads.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path

KIT = Path(__file__).resolve().parent
LADDER_KIT = KIT.parent / "long_horizon_tasks"
TRANCHES = KIT / "tranches"
COMMANDS = ("plan", "launch", "status", "ruling", "resume", "allowance")
CACHE_PARTS = ("", "logs", "packages")  # ~/mle-cache and the parts the launcher writes or reads: never the ladder's
SCREEN_EFFORTS = ("medium",)
GPU_QUERY = ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"]
GPU_EVERY_S = 60


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(path):
    return json.loads(Path(path).read_text())


make_criterion = _load("mle_screen_make_criterion", KIT / "make_criterion.py")
wrap = _load("mle_screen_wrap", KIT / "wrap.py")
FIELDS = make_criterion.FIELDS


class Refused(Exception):
    """The wrapper refuses: the launcher was not entered. The message names the reason and never a secret."""


# ---- the replaced names (M4) ---------------------------------------------------------------------------------


def tranche_manifest(tranche):
    """The reviewed manifest.py, privately loaded with M4's four names set for the tranche."""
    return make_criterion.manifest_module(tranche)


def launcher(tranche):
    """The reviewed ladder.py, privately loaded with M4's six names set for the tranche."""
    lad = _load(f"mle_screen_ladder_{tranche}", LADDER_KIT / "ladder.py")

    class Ctx(lad.Ctx):
        """The launcher's context with this tranche's live state root; a rehearsal's is LH_REHEARSAL/state."""

        def __init__(self, env):
            super().__init__(env)
            if self.live:
                self.root = self.home / ".local" / "state" / "mle-bench" / tranche

    lad.KIT, lad.PLAN = TRANCHES / tranche, FIELDS["ledger"].format(tranche=tranche)
    if FIELDS["tranches"][tranche]["stage"] != "placement":
        lad.EFFORTS = SCREEN_EFFORTS
    lad.PACKAGES, lad.Ctx, lad.manifest = "packages", Ctx, tranche_manifest(tranche)
    return lad


# ---- the wrapper's refusals ----------------------------------------------------------------------------------


def _qualified(criterion, env):
    """The criterion's qualified competitions: the field, or while it is pending a rehearsal's stand-in, or the
    whole list."""
    tasks, path = criterion["tasks"], Path(env.get("LH_REHEARSAL") or "/nonexistent") / "stand_ins.json"
    stand_in = _read(path).get("tasks.qualified") if path.is_file() else None
    return next(q for q in (tasks["qualified"], stand_in, [t["name"] for t in tasks["list"]]) if q is not None)


def tranche_refusal(tranche, env):
    if tranche not in FIELDS["tranches"]:
        return f"{tranche} is not a tranche of the kit ({', '.join(FIELDS['tranches'])})"
    if not (TRANCHES / tranche / "ladder.json").is_file():
        return f"{tranche} has no tranche directory under {TRANCHES}"
    qualified = _qualified(_read(TRANCHES / tranche / "ladder.json"), env)
    if len(qualified) < make_criterion.LEAST_COMPETITIONS:
        return (f"{tranche} has {len(qualified)} qualified competitions: a tranche needs at least "
                f"{make_criterion.LEAST_COMPETITIONS}, or its smoke and its pilot are one slot (M9-R1)")
    return None


def _home(env):
    return Path(env.get("HOME") or os.path.expanduser("~"))


def cache_refusal(env):
    """LH naming another cache than this line's, or this line's, its logs/ or its packages/ resolving into the
    ladder's (M4, ruling M-b)."""
    cache, theirs = _home(env) / "mle-cache", (_home(env) / "lh-cache").resolve()
    if env.get("LH") and Path(env["LH"]) != cache:
        return f"this line's cache is {cache}, and LH names {env['LH']}"
    for path in (cache / part for part in CACHE_PARTS):
        resolved = path.resolve()
        if theirs == resolved or theirs in resolved.parents:
            return f"{path} resolves into the ladder's cache {theirs}"
    return None


def recordings_refusal(env):
    """The recordings directory the launcher's round read scans (ladder.file_set): missing, it makes every round read
    incomplete; a link could read the ladder's (Task 7's setup creates it, mode 700)."""
    path = _home(env) / "mle-cache" / "recordings"
    if path.is_symlink() or not path.is_dir():
        return f"{path} is not a directory of this line's own (Task 7's setup creates it, mode 700)"
    return None


def image_refusal(tranche):
    """An image reference not pinned by digest or named localhost/... (wrap.removed_by_teardown), or no passing
    withholding result for the agent image, by this checkout's withhold_check.py, for the competition's slug (ruling
    B2)."""
    check = "sha256:" + hashlib.sha256((KIT / "withhold_check.py").read_bytes()).hexdigest()
    for task in _read(TRANCHES / tranche / "tasks.json")["tasks"]:
        name, result = task["name"], task["withholding"]
        for key in ("environment_image", "verifier_image"):
            if not (isinstance(task[key], str) and wrap.PINNED.fullmatch(task[key])):
                return f"{name}: the {key} {task[key]!r} is not pinned by digest"
            if wrap.removed_by_teardown(task[key]):
                return f"{name}: the {key} {task[key]!r} is named localhost/..., removed by Harbor's teardown"
        if not result:
            return f"{name}: no withholding result"
        if result.get("image") != task["environment_image"]:
            return f"{name}: the withholding result names another image ({result.get('image')})"
        if result.get("verdict") != "pass":
            return f"{name}: the withholding result did not pass"
        if result.get("competition") != task["slug"]:
            return f"{name}: the withholding result is for another competition ({result.get('competition')})"
        if result.get("check_sha256") != check:
            return f"{name}: the withholding result is by another version of withhold_check.py"
    return None


def clean_refusal(lad):
    """Uncommitted changes under this kit, by the launcher's own git test (ruling M-a)."""
    dirty = lad._git("status", "--porcelain", "--", "experiments/mle_bench_tasks")
    return "experiments/mle_bench_tasks has uncommitted changes" if dirty is None or dirty else None


def disk_refusal(criterion):
    """Free disk under the launch condition on either file system (M9, ruling M-c)."""
    for path, need in criterion["host"]["disk_plan"]["launch_room_gb"].items():
        free = shutil.disk_usage(path).free / 1e9
        if free < need:
            return f"free disk on {path} is {free:.1f} GB, under the launch condition of {need} GB"
    return None


def gpu_processes(lad, ctx):
    """[(pid, name, MiB)] of the processes holding memory on the GPU, by nvidia-smi on the launcher's closed PATH."""
    try:
        done = subprocess.run(GPU_QUERY, capture_output=True, text=True, env=lad.base_env(ctx), timeout=60,
                              check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refused(f"the GPU's processes cannot be read: {type(exc).__name__}") from None
    if done.returncode != 0:
        raise Refused(f"the GPU's processes cannot be read: nvidia-smi exited {done.returncode}")
    return [tuple(part.strip() for part in line.split(",")) for line in done.stdout.splitlines() if line.strip()]


def is_gpu(criterion):
    return make_criterion.FAMILY["classes"][criterion["stage"]["class"]]["gpu"]


def gpu_refusal(lad, ctx, criterion):
    """For a GPU tranche, a process holding memory on the card (M5)."""
    if not is_gpu(criterion):
        return None
    held = gpu_processes(lad, ctx)
    if held:
        return "a process holds memory on the GPU: " + "; ".join(f"{p[0]} {p[1]} ({p[2]} MiB)" for p in held)
    return None


def passthrough_refusal(home, tranche):
    """A passthrough answering on the ladder's, the live probe's or another tranche's socket (M5)."""
    state = home / ".local" / "state"
    line = state / "mle-bench"
    roots = [state / "lh-ladder", state / "lh-probe"]
    roots += sorted(p for p in line.iterdir() if p.is_dir() and p.name != tranche) if line.is_dir() else []
    for sock in (root / "relay" / "passthrough.sock" for root in roots):
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(10)
            if sock.exists() and probe.connect_ex(str(sock)) == 0:
                return f"a passthrough answers on {sock}: this line runs alone"
    return None


@contextmanager
def exclusive(lad, home, line=True):
    """The ladder's launcher lock and, with `line`, this line's lock, by the reviewed lock class, held together
    (M5)."""
    roots = [home / ".local" / "state" / "lh-ladder"] + [home / ".local" / "state" / "mle-bench"] * line
    for root in roots:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with ExitStack() as held:
            for root in roots:
                held.enter_context(lad.OneLauncher(root))
            yield
    except lad.Refused as exc:
        raise Refused(str(exc)) from None


# ---- the GPU's record while the launcher runs (M4 item 7) ----------------------------------------------------


def record_gpu(lad, ctx):
    """One row of <state>/screen/gpu.jsonl: the time and the processes on the card, or why they cannot be read."""
    try:
        row = {"at": time.time(), "processes": [{"pid": p[0], "name": p[1], "mib": p[2]}
                                                for p in gpu_processes(lad, ctx)]}
    except Refused as exc:
        row = {"at": time.time(), "processes": None, "error": str(exc)}
    (ctx.root / "screen").mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(ctx.root / "screen" / "gpu.jsonl", "a") as fh:
        fh.write(json.dumps(row) + "\n")


@contextmanager
def gpu_recorder(lad, ctx):
    """Record the card once a minute until the block ends."""
    done = threading.Event()

    def loop():
        while True:
            record_gpu(lad, ctx)
            if done.wait(GPU_EVERY_S):
                return

    worker = threading.Thread(target=loop, name="gpu-record", daemon=True)
    worker.start()
    try:
        yield
    finally:
        done.set()
        worker.join()


# ---- the manifest command ------------------------------------------------------------------------------------


def manifest_freeze(tranche):
    """`manifest write --freeze`: the manifest marked frozen, refused while the tranche's ladder.json has a gap."""
    module = tranche_manifest(tranche)
    gaps = module.freeze_gaps(_read(TRANCHES / tranche / "ladder.json"))
    if gaps:
        print("screen.py: manifest not written;", *gaps, sep="\n  ", file=sys.stderr)
        return 2
    doc = {"frozen": True, "not_covered": module.NOT_COVERED, "files": module.files()}
    module.MANIFEST.write_text(json.dumps(doc, indent=1) + "\n")
    print(module._sha(module.MANIFEST))
    return 0


def manifest_check(tranche):
    """`manifest check`: the label and whether it is frozen; exit 1 naming each changed file, or, when frozen, each
    gap of the tranche's ladder.json."""
    module = tranche_manifest(tranche)
    recorded, now = _read(module.MANIFEST), module.files()
    changed = sorted(p for p in recorded["files"].keys() | now.keys() if recorded["files"].get(p) != now.get(p))
    gaps = module.freeze_gaps(_read(TRANCHES / tranche / "ladder.json")) if recorded["frozen"] else []
    print(module._sha(module.MANIFEST), "frozen" if recorded["frozen"] else "not frozen")
    for line in [f"changed: {p}" for p in changed] + [f"frozen, but ladder.json has {g}" for g in gaps]:
        print(f"screen.py: {line}", file=sys.stderr)
    return 1 if changed or gaps else 0


def manifest_command(tranche, args):
    if args == ["write"]:
        return tranche_manifest(tranche).write(False)
    if args == ["write", "--freeze"]:
        return manifest_freeze(tranche)
    if args == ["check"]:
        return manifest_check(tranche)
    print(__doc__, file=sys.stderr)
    return 2


# ---- the command line ----------------------------------------------------------------------------------------


def _first(*checks):
    """The first refusal of `checks` (called in order), raised."""
    for check in checks:
        reason = check()
        if reason:
            raise Refused(reason)


def before_launcher(lad, tranche, command, env):
    """The wrapper's refusals of a launch or a resume, in M4's order."""
    criterion, ctx = _read(TRANCHES / tranche / "ladder.json"), lad.Ctx(env)
    if command == "launch":
        _first(lambda: image_refusal(tranche), lambda: recordings_refusal(env))
    _first(lambda: clean_refusal(lad))
    if command == "launch":
        _first(lambda: disk_refusal(criterion), lambda: gpu_refusal(lad, ctx, criterion))
    if ctx.live:
        _first(lambda: passthrough_refusal(ctx.home, tranche))


def run(tranche, command, rest, env):
    """The launcher's command on the tranche, behind the wrapper's refusals, with both locks for a live launch or
    resume and the GPU's record while a GPU tranche's launch runs."""
    _first(lambda: cache_refusal(env))
    env = {**env, "LH": str(_home(env) / "mle-cache")}
    lad = launcher(tranche)
    if command in ("launch", "resume"):
        before_launcher(lad, tranche, command, env)
    ctx = lad.Ctx(env)
    locks = exclusive(lad, ctx.home, line=ctx.live) if command in ("launch", "resume") else nullcontext()
    starts = command == "launch" and "--dry-run" not in rest
    record = gpu_recorder(lad, ctx) if starts and is_gpu(_read(TRANCHES / tranche / "ladder.json")) else nullcontext()
    with locks, record:
        return lad.main([command, *rest], env)


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = dict(os.environ if env is None else env)
    if len(argv) < 2 or argv[1] not in (*COMMANDS, "manifest"):
        print(__doc__, file=sys.stderr)
        return 2
    tranche, command, rest = argv[0], argv[1], argv[2:]
    try:
        _first(lambda: tranche_refusal(tranche, env))
        if command == "manifest":
            return manifest_command(tranche, rest)
        return run(tranche, command, rest, env)
    except Refused as refused:
        print(f"screen.py: refused: {refused}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
