"""Run one decision through the public CLI, with only scripted provider executables."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from orchestrator._common.io_atomic import durable_atomic_write
from orchestrator.providers.registry import ProviderRegistry
from tests.agent_session_shims import closed_path

KIT = Path(__file__).resolve().parent
ROOT = KIT.parents[1]
SHIM = f"""#!{sys.executable} -I
import json, os, sys
from pathlib import Path
role = {{"claude": "assessor", "codex": "reader"}}[Path(sys.argv[0]).name]
sys.stdin.read()
with Path(os.environ["VISIT_LOG"]).open("a") as log:
    print(json.dumps({{"role": role}}), file=log)
answer = json.loads(os.environ["VISIT_ANSWERS"])[role]
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(answer))
"""


def _environment(bin_dir: Path, log: Path, answers: dict) -> dict:
    path = closed_path(bin_dir)
    registry = ProviderRegistry()
    bindings = json.loads((KIT / "providers.json").read_text())
    for role, name in (("assessor", "claude"), ("reader", "codex")):
        template = registry.plain_call(bindings[f"providers.{role}"])
        if not template or template.command[0] != name:
            raise ValueError(f"unexpected provider for {role}")
        shim = bin_dir / name
        shim.write_text(SHIM)
        shim.chmod(0o700)
        if shutil.which(name, path=path) != str(shim):
            raise ValueError(f"unavailable stand-in for {role}")
    return {
        "PATH": path, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(bin_dir), "VISIT_LOG": str(log), "VISIT_ANSWERS": json.dumps(answers),
    }


def _install(work: Path) -> None:
    # The exported module, unlike the tracked example, must be named consistency_decisions.orc.
    package = work / KIT.relative_to(ROOT)
    package.mkdir(parents=True, exist_ok=True)
    for filename in ("replay.py", "state.py"):
        shutil.copyfile(KIT / filename, package / filename)
    shutil.copyfile(KIT / "decision.orc", work / "consistency_decisions.orc")
    for filename in ("providers.json", "commands.json"):
        shutil.copyfile(KIT / filename, work / filename)


def _run_dir(work: Path) -> Path | None:
    runs = list((work / ".orchestrate/runs").glob("*/"))
    if len(runs) > 1:
        raise ValueError(f"ambiguous run history in {work}")
    return runs[0] if runs else None


def _check_identity(packet, state, answers, folder, run):
    identity = folder / "inputs.sha256"
    digest = hashlib.sha256(packet.read_bytes())
    digest.update(json.dumps([str(state.resolve()), answers], sort_keys=True).encode())
    expected = digest.hexdigest().encode()
    if identity.exists() or run:
        if not identity.is_file() or identity.read_bytes() != expected:
            raise ValueError(f"replay input identity changed for {packet}")
    else:
        durable_atomic_write(identity, expected)


def _terminal(run: Path) -> dict | None:
    memo = run / "memo.jsonl"
    if not memo.exists():
        return None
    lines = memo.read_text().splitlines()
    record = json.loads(lines[-1]) if lines else {}
    return record.get("value") if record.get("record") == "terminal" else None


def _saved_result(packet, state, value):
    if not state.is_file():
        raise ValueError("retained run is missing its durable state")
    event_id = json.loads(packet.read_text())["event_id"]
    recorded = json.loads(state.read_text())["events"].get(event_id)
    if not recorded or recorded["disposition"] != value:
        raise ValueError(f"state does not match the committed outcome for {event_id}")
    return value


def visit(packet: Path, state: Path, answers: dict, *, resume=False) -> tuple[dict, str]:
    """Each packet has one workspace, including across interrupted attempts."""
    packet = packet.resolve()
    folder = packet.with_suffix("")
    folder.mkdir(exist_ok=True)
    work = folder / "workspace"
    run = _run_dir(work)
    _check_identity(packet, state, answers, folder, run)
    if run:
        if (work / "providers.json").read_bytes() != (KIT / "providers.json").read_bytes():
            raise ValueError("provider bindings changed since this run started")
        if not resume:
            raise ValueError(f"existing run {run.name} requires resume")
        committed = _terminal(run)
        if committed is not None:
            return _saved_result(packet, state, committed), run.name
        args = ["resume", run.name, "--quiet", "--no-chat"]
    else:
        _install(work)
        args = ["run", "consistency_decisions.orc", "--entry-workflow", "consistency_decisions::run",
                "--source-root", ".", "--provider-externs-file", "providers.json",
                "--command-boundaries-file", "commands.json", "--no-chat", "--quiet",
                "--input", f"packet={packet}", "--input", f"state={state.resolve()}"]
    with TemporaryDirectory(dir=packet.parent) as temp:
        env = _environment(Path(temp), folder / "calls.jsonl", answers)
        proc = subprocess.run([sys.executable, "-B", "-m", "orchestrator", *args], env=env, cwd=work,
                              text=True, capture_output=True)
    run = _run_dir(work)
    if proc.returncode or not run:
        raise RuntimeError(f"decision failed in {run or work}: {proc.stderr or proc.stdout}")
    terminal = _terminal(run)
    if terminal is None:
        raise RuntimeError(f"no committed result in {run}")
    return _saved_result(packet, state, terminal), run.name
