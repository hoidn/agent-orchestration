"""Run CI checks and publish bounded, structured evidence instead of raw test output."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import yaml

from scripts.ci.distributions import CORE, FLAVORS, FULL, PI, artifacts
from scripts.ci.public_pytest import (
    BACKEND, HOST_REASON, IDENTITY, PROMPT_RESUME_CHILD,
    PROMPT_RESUME_CLI, PROMPT_RESUME_CLI_TEST, REAL_LAUNCHES,
)
from tests.agent_session_shims import closed_path
from tests.sampling import choose_seed, record_outcome


# Sixteen workers starve the CLI stand-ins on hosted runners.
BROAD_WORKERS = "4" if os.environ.get("GITHUB_ACTIONS") == "true" else "16"

DETERMINISTIC = (
    "tests/test_packaging_contract.py",
    "tests/test_cli_defaults_and_help.py",
    "tests/test_cli_recovery_messages.py",
    "tests/test_cli_safety.py",
    "tests/test_release_frontends.py",
    "tests/test_release_recovery.py",
    "tests/test_release_ci.py",
    "tests/test_provider_call_policy.py",
    "tests/test_provider_isolation_policy.py",
    "tests/test_provider_session_transport.py",
    "tests/test_provider_agy_stand_in.py",
    "tests/test_provider_omp_launch_contract.py",
    "tests/test_provider_pi_transport.py",
)
COMPILER_REVIEW_WORKFLOW = Path(".github/workflows/compiler-review.yml")
EXPECTED_DELTA = "scripts/ci/expected_compiler_delta.json"
SKIP_REASONS = {
    HOST_REASON: HOST_REASON,
    "e2e tests disabled": "Live or infrastructure E2E opt-in disabled",
    "orchestrate_e2e": "Live or infrastructure E2E opt-in disabled",
    "orc_test_allow_real_providers": "Live providers blocked",
    "sealed i0 environment": "Sealed stand-in provider environment unavailable",
    "archives": "Historical archive unavailable",
    "recordings": "Historical recordings unavailable",
    "campaign": "Historical campaign opt-in disabled",
    "tmux": "tmux unavailable",
    "ttyd": "ttyd unavailable",
    "node unavailable": "Node.js unavailable",
    "bubblewrap": "Bubblewrap host prerequisite unavailable",
    "cgroup": "cgroup delegation unavailable",
    "privileges": "Host privilege prerequisite unavailable",
    "ipv6": "IPv6 loopback unavailable",
    "requires linux": "Linux host capability unavailable",
    "recording host": "Recorded run reservation held by recording host",
    "openssh": "OpenSSH client unavailable",
}


def git(*arguments: str) -> str:
    return subprocess.check_output(("git", *arguments), text=True).strip()


def announce(message: str) -> None:
    print(message, flush=True)
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf-8") as summary:
            summary.write(message + "\n\n")


def environment() -> dict[str, str]:
    env = dict(os.environ, PYTHONHASHSEED="0")
    for name in ("ORC_TEST_ALLOW_REAL_PROVIDERS", "ORCHESTRATE_E2E", "PYTEST_ADDOPTS"):
        env.pop(name, None)
    return env


def run(command: list[str], log: Path, *, cwd: Path | None = None,
        env: dict[str, str] | None = None) -> int:
    with log.open("wb") as raw:
        return subprocess.run(command, env=env or environment(), cwd=cwd, stdout=raw,
                              stderr=subprocess.STDOUT, check=False).returncode


def changed_paths(base: str, head: str = "HEAD") -> list[str]:
    if base and set(base) != {"0"}:
        base = git("rev-parse", "--verify", f"{base}^{{commit}}")
        args = (base, head)
    else:
        return git("ls-tree", "-r", "--name-only", "-z", head).rstrip("\0").split("\0")
    # Keep both sides of renames so removing an owner still triggers its checks.
    return git("diff", "--no-renames", "--name-only", "-z", *args, "--").rstrip("\0").split("\0")


def documentation(paths: list[str], scratch: Path) -> int:
    docs = [p for p in paths if p.endswith(".md") and Path(p).is_file()]
    if not docs:
        return 0
    status = run([sys.executable, "scripts/check_doc_links.py", *docs], scratch / "docs.log")
    announce(f"Documentation links across {len(docs)} changed files returned exit {status}.")
    return status


OWNER_CHECKS = {
    "cli": ("cli_defaults_and_help", "cli_run_output"),
    "contracts": ("workflow_lisp_closed_program_compile_cli",),
    "lsp": ("workflow_lisp_lsp_stdio",),
    "providers": ("provider_call_policy", "provider_session_transport"),
    "py": ("workflow_python_cli",),
    "workflow": ("workflow_evaluated_invalidate_smoke",),
    "workflow_lisp": ("workflow_lisp_closed_program_compile_cli",),
}
OWNER_PREFIXES = {
    "py": "workflow_python", "providers": "provider", "workflow": "workflow_evaluated",
    "exec": "execution", "security": "safety", "lsp": "workflow_lisp_lsp",
}


def module_checks(source: Path, tests: list[Path]) -> set[str]:
    owner = source.parts[1]
    family = OWNER_PREFIXES.get(owner, owner)
    stem = source.stem.removeprefix("_")
    prefixes = (f"test_{stem}", f"test_{family}_{stem}")
    matches = {str(test) for test in tests if test.stem in prefixes or test.stem.startswith(
        tuple(f"{prefix}_" for prefix in prefixes)
    )}
    fallback = {f"test_{name}" for name in OWNER_CHECKS.get(owner, ())}
    return matches or {str(test) for test in tests if test.stem in fallback}


def focused_modules(paths: list[str], tests: list[Path]) -> list[str]:
    """Select changed tests and source owners without rerunning the whole package's suite."""
    selected = {str(path) for path in tests if str(path) in paths}
    for name in paths:
        path = Path(name)
        if name.startswith("orchestrator/") and len(path.parts) > 2:
            selected.update(module_checks(path, tests))
        elif name.startswith("orchestrator/") and path.suffix == ".py":
            selected.update(str(test) for test in tests if test.stem == f"test_{path.stem}")
    return sorted(selected)


def skip_reason(message: str) -> str:
    message = message.lower()
    return next((reason for token, reason in SKIP_REASONS.items() if token.lower() in message),
                "Other prerequisite or expected failure (inspect in a local rerun)")


def _tracked_test_identity(classname: str, function_name: str) -> str | None:
    """Only display names that also appear in the repository, never pytest parameters."""
    module = re.match(r"tests(?:\.[A-Za-z0-9_]+)*\.test_[A-Za-z0-9_]+(?=\.|$)", classname)
    if not module or not re.fullmatch(r"test_[A-Za-z0-9_]+", function_name):
        return None
    source = module.group().replace(".", "/") + ".py"
    try:
        contents = subprocess.check_output(
            ("git", "show", f"HEAD:{source}"), text=True, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return None
    if not re.search(rf"(?m)^\s*(?:async\s+)?def\s+{re.escape(function_name)}\s*\(", contents):
        return None
    return f"{source} ({function_name})"


def test_report(path: Path) -> tuple[Counter, Counter, set[str], set[str]]:
    statuses: Counter = Counter()
    reasons: Counter = Counter()
    passed: set[str] = set()
    failed: set[str] = set()
    if not path.is_file():
        return statuses, reasons, passed, failed
    failures = set()
    for case in ElementTree.parse(path).iter("testcase"):
        result = next((result for result in case if result.tag in ("skipped", "failure", "error")), None)
        status = "passed" if result is None else result.tag
        statuses[status] += 1
        if status == "passed":
            passed.add(f"{case.get('classname')}::{case.get('name')}")
        if status == "skipped":
            reasons[skip_reason(result.get("message", ""))] += 1
        if status in ("failure", "error"):
            failures.add((case.get("classname", ""), case.get("name", "").partition("[")[0]))
    for classname, name in failures:
        if identity := _tracked_test_identity(classname, name):
            failed.add(identity)
    return statuses, reasons, passed, failed


def tests(label: str, selectors: list[str], scratch: Path, *, public: bool = True,
          evidence: set[str] | None = None) -> int:
    result = scratch / f"{label}.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--junitxml={result}"]
    if public:
        command.extend(("-p", "scripts.ci.public_pytest"))
    status = run([*command, *selectors], scratch / f"{label}.log")
    counts, reasons, passed, failed = test_report(result)
    totals = ", ".join(f"{key}={n}" for key, n in sorted(counts.items()))
    announce(f"{label}: exit {status}. {totals or 'No test outcomes recorded'}.")
    for identity in sorted(failed):
        announce(f"- Failed test: {identity}")
    for reason, count in sorted(reasons.items()):
        announce(f"- {count} skipped: {reason}")
    if evidence is not None and (not evidence <= passed or counts["skipped"]):
        announce(f"Required positive evidence: {len(evidence & passed)}/{len(evidence)} checks passed.")
        return status or 1
    return status


def sample(scratch: Path, output: Path, *, seed: int | None = None) -> int:
    if seed is None:
        seed = choose_seed(Path.cwd(), 10)[0]
    output.mkdir(parents=True, exist_ok=True)
    command = ["-n", BROAD_WORKERS, "--dist=worksteal", "--sample", "10", "--sample-seed", str(seed)]
    announce(f"Sample seed: {seed}. Replay with `--sample 10 --sample-seed {seed}`.")
    (output / "sample.json").write_text(json.dumps({"commit": git("rev-parse", "HEAD"),
                                                    "percent": 10, "seed": seed}) + "\n")
    status = tests("Sample", command, scratch)
    if status:
        tests("Sample replay", command, scratch)
        record_outcome(Path.cwd(), 10, seed, passed=False)
    return status


def export_revision(revision: str, directory: Path) -> Path:
    tree = directory / "tree"
    tree.mkdir()
    archive = directory / "revision.tar"
    subprocess.run(["git", "archive", "-o", str(archive), revision], check=True)
    subprocess.run(["tar", "-xf", str(archive), "-C", str(tree)], check=True)
    archive.unlink()
    return tree


def package(scratch: Path, output: Path, *, install: bool = False) -> int:
    env = dict(environment(), SOURCE_DATE_EPOCH=git("show", "-s", "--format=%ct", "HEAD"))
    distribution = scratch / "dist"
    source = export_revision("HEAD", scratch)
    status = run([sys.executable, "-m", "scripts.ci.distributions", str(source), str(distribution)],
                 scratch / "build.log", env=env)
    announce(f"Full, core and Pi distribution build and archive validation returned exit {status}.")
    if status:
        return status
    pairs = {flavor: artifacts(distribution, flavor) for flavor in FLAVORS}
    output.mkdir(parents=True, exist_ok=True)
    with (output / "SHA256SUMS").open("w", encoding="utf-8") as hashes:
        for artifact in sorted(artifact for pair in pairs.values() for artifact in pair):
            with artifact.open("rb") as content:
                entry = f"{hashlib.file_digest(content, 'sha256').hexdigest()}  {artifact.name}"
            print(entry, file=hashes)
            announce(entry)
    status = run(["sha256sum", "--check", str((output / "SHA256SUMS").resolve())],
                 scratch / "hashes.log", cwd=distribution)
    if install and not status:
        for flavor, pair in pairs.items():
            for artifact, core in zip(pair, pairs[CORE], strict=True):
                status |= clean_install(flavor, artifact, scratch, core=core if flavor == PI else None)
    return bool(status)


def clean_install(flavor: str, artifact: Path, scratch: Path, *, core: Path | None = None) -> int:
    kind = "wheel" if artifact.suffix == ".whl" else "sdist"
    label = f"{flavor}-{kind}"
    venv = scratch / f"install-{label}"
    python = venv / "bin/python"
    env = dict(environment(), PYTHONPATH="", PYTHONNOUSERSITE="1", PATH=closed_path(venv / "bin"))
    workspace = scratch / f"smoke-{label}"
    workspace.mkdir()
    source = workspace / "smoke.orc"
    source.write_text('(workflow-lisp (:language "0.1") (:target-dsl "2.40")\n'
                      '  (defmodule smoke) (export run) (defworkflow run () -> Int 17))\n')
    packages = [str(core), str(artifact)] if core is not None else [str(artifact)]
    probe = f"""
from importlib.util import find_spec
from pathlib import Path
import sys
import orchestrator
assert Path(orchestrator.__file__).resolve().is_relative_to(sys.prefix)
assert (find_spec("orchestrator.providers.pi") is not None) == {flavor != CORE}
assert (find_spec("orchestrator.providers.bundled") is not None) == {flavor == FULL}
"""
    commands = (
        [sys.executable, "-m", "venv", str(venv)],
        [str(python), "-m", "pip", "install", *packages],
        [str(python), "-m", "pip", "check"],
        [str(python), "-I", "-c", probe],
        [str(venv / "bin/orchestrator"), "compile", source.name, "--entry-workflow", "smoke::run"],
    )
    for i, command in enumerate(commands):
        status = run(command, scratch / f"{label}-{i}.log", cwd=workspace, env=env)
        if status:
            announce(f"Clean {label} verification failed at step {i + 1}, exit {status}.")
            return status
    announce(f"Clean {label} install, dependency check, import check and CLI compile passed.")
    return 0


def qualify(revision: str, scratch: Path, output: Path) -> int:
    if platform.system() != "Linux" or os.geteuid() == 0:
        announce("Backend qualification requires an ordinary user on disposable Linux.")
        return 1
    if git("rev-parse", "HEAD") != revision or git("status", "--porcelain", "--untracked-files=normal"):
        announce("Use a clean checkout of the full reviewed commit SHA.")
        return 1
    evidence_path = output / "qualification.json"
    if evidence_path.exists():
        announce("Use a new output directory for each qualification attempt.")
        return 1
    digest = os.environ.get("ORCHESTRATOR_I0_ENVIRONMENT_DIGEST", "")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest) or not all(
        os.environ.get(name) for name in ("ORCHESTRATOR_I0_ENVIRONMENT_SOURCE", "ORCHESTRATOR_I0_ENVIRONMENT_RUN_ROOT")
    ):
        announce("Backend qualification requires an explicitly sealed stand-in environment.")
        return 1
    real_cases = {f"tests.test_provider_isolation_backend::{name}" for name in REAL_LAUNCHES}
    resume_cases = {
        f"tests.test_executor_retirement_cutoff::{PROMPT_RESUME_CLI_TEST}[fork]",
        f"tests.test_executor_retirement_cutoff::{PROMPT_RESUME_CLI_TEST}[in-place]",
        "tests.test_prompt_resume_child::test_fork_keeps_source_and_creates_one_direct_primary",
    }
    selectors = [BACKEND, IDENTITY, PROMPT_RESUME_CHILD, f"{PROMPT_RESUME_CLI}::{PROMPT_RESUME_CLI_TEST}"]
    status = tests("Backend qualification", selectors, scratch, public=False,
                   evidence=real_cases | resume_cases)
    if not status:
        output.mkdir(parents=True, exist_ok=True)
        payload = {"commit": revision, "backend": "bubblewrap.v1", "provider": "stand-in",
                   "environment_digest": digest, "real_passes": sorted(REAL_LAUNCHES),
                   "prompt_resume_passes": sorted(resume_cases)}
        with evidence_path.open("x", encoding="utf-8") as report:
            json.dump(payload, report)
            report.write("\n")
    return status


def compiler_snapshot(revision: str, directory: Path) -> None:
    directory.mkdir()
    kit = Path.cwd()
    tree = export_revision(revision, directory)
    env = dict(environment(), PYTHONPATH=str(tree))
    generated = [sys.executable, str(kit / "tests/test_frozen_closure_differential.py"),
                 "--record", str(directory / "generated.json"), str(directory / "cases")]
    invariant = ["bash", "scripts/invariants/inv.sh", revision, str(directory)]
    if run(generated, directory / "generated.log", cwd=tree, env=env):
        raise SystemExit("The generated compiler differential could not record a revision.")
    if run(invariant, directory / "invariant.log", env=dict(environment(), JOBS="4", RUNREF="")):
        raise SystemExit("The compiler identity invariants could not record a revision.")


def compiler_delta(base: Path, head: Path) -> dict[str, dict[str, list[str | None]]]:
    delta = {}
    for name in ("generated.json", "compile.json", "digests.json"):
        before = json.loads((base / name).read_text())
        after = json.loads((head / name).read_text())
        # A newly tracked example is outside the base's identity contract.
        keys = before.keys() if name != "generated.json" else before.keys() | after.keys()
        delta[name] = {key: [_hash_value(before.get(key)), _hash_value(after.get(key))]
                       for key in sorted(keys) if before.get(key) != after.get(key)}
    return delta


def _hash_value(value: object) -> str | None:
    return None if value is None else hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def compiler_paths() -> tuple[str, ...]:
    workflow = yaml.load(COMPILER_REVIEW_WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    return tuple(workflow["jobs"]["compiler-review"]["env"]["COMPILER_PATHS"].splitlines())


def compiler(base: str, scratch: Path, paths: list[str], output: Path) -> int:
    prefixes = compiler_paths()
    if not any(path.startswith(prefixes) for path in paths):
        announce("No compiler changes detected.")
        return 0
    if not base or set(base) == {"0"}:
        announce("A compiler differential needs a base revision.")
        return 1
    compiler_snapshot(base, scratch / "base")
    compiler_snapshot("HEAD", scratch / "head")
    delta = compiler_delta(scratch / "base", scratch / "head")
    for source, rows in delta.items():
        announce(f"Compiler differential {source}: {len(rows)} changed base outcomes.")
    if not any(delta.values()):
        return 0
    output.mkdir(parents=True, exist_ok=True)
    # Only hashes of changed keys and values leave the scratch directory.
    fingerprints = {source: _hash_value(rows) for source, rows in delta.items()}
    (output / "compiler-delta.json").write_text(json.dumps(fingerprints, indent=2) + "\n")
    if EXPECTED_DELTA in paths and Path(EXPECTED_DELTA).is_file():
        if json.loads(Path(EXPECTED_DELTA).read_text()) == fingerprints:
            announce("Compiler changes match the declared differential fingerprints.")
            return 0
    announce("Compiler changes differ from the declared differential fingerprints.")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("commit", "sample", "compiler", "release", "qualify"))
    parser.add_argument("--base", default="")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--retain-distributions", action="store_true")
    parser.add_argument("--reviewed-commit")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.check == "qualify" and not re.fullmatch(r"[a-f0-9]{40}", args.reviewed_commit or ""):
        parser.error("qualification requires --reviewed-commit with the reviewed full commit SHA")
    announce(f"Commit {git('rev-parse', 'HEAD')}, Python {platform.python_version()} on {platform.system()}.")
    args.output = args.output.resolve()
    with TemporaryDirectory(prefix="orc-ci-") as directory:
        scratch = Path(directory)
        if args.check == "sample":
            return sample(scratch, args.output, seed=args.seed)
        if args.check == "qualify":
            return qualify(args.reviewed_commit, scratch, args.output)
        if args.check == "release":
            package_status = package(scratch, args.output, install=True)
            frozen_status = tests("Frozen release runs", ["tests/test_release_recovery.py"], scratch)
            test_status = tests("Unsampled suite", ["-n", BROAD_WORKERS, "--dist=worksteal"], scratch)
            status = package_status or frozen_status or test_status
            if status or not args.retain_distributions:
                return status
            retained = args.output / "dist"
            shutil.copytree(scratch / "dist", retained)
            shutil.copyfile(args.output / "SHA256SUMS", retained / "SHA256SUMS")
            return run(["sha256sum", "--check", "SHA256SUMS"], scratch / "retained.log", cwd=retained)
        paths = changed_paths(args.base)
        if args.check == "compiler":
            return compiler(args.base, scratch, paths, args.output)
        docs_status = documentation(paths, scratch)
        package_status = package(scratch, args.output)
        test_status = tests("Release contract", ["-n", "4", "--dist=worksteal", *DETERMINISTIC], scratch)
        focused = sorted(set(focused_modules(paths, list(Path("tests").rglob("test_*.py")))) - set(DETERMINISTIC))
        focus_status = tests("Changed modules", ["-n", "4", "--dist=worksteal", *focused], scratch) if focused else 0
        return docs_status or package_status or test_status or focus_status


if __name__ == "__main__":
    sys.exit(main())
