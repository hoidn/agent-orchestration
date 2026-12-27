from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from scripts.ci.distributions import (
    CORE, FULL, PI, REQUIRED_CORE_ASSETS, REQUIRED_PI_ASSETS, artifacts, build,
    check_core_imports, package_files, source_files, wheel_files,
)
from tests.agent_session_shims import closed_path


REPO_ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 120


@pytest.fixture(scope="module")
def distributions(
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    source_root = tmp_path_factory.mktemp("orchestrator-release-source")
    output = tmp_path_factory.mktemp("orchestrator-distributions")
    # Use the whole release tree including current edits, like the CI Git export.
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached"], cwd=REPO_ROOT,
    )
    for name in filter(None, os.fsdecode(names).split("\0")):
        source = REPO_ROOT / name
        if source.is_file() or source.is_symlink():
            destination = source_root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination, follow_symlinks=False)
    build(source_root, output, isolation=False)
    return output


@pytest.fixture(scope="module")
def built_orchestrator_wheel(distributions: Path) -> Path:
    return artifacts(distributions, FULL)[0]


def _installed_environment(root: Path, *wheels: Path, lsp: bool = False) -> tuple[Path, Path]:
    assert not root.resolve().is_relative_to(REPO_ROOT)
    clean = os.environ.get("GITHUB_ACTIONS") == "true"
    options = [] if clean else ["--system-site-packages"]
    subprocess.run(
        [sys.executable, "-m", "venv", *options, str(root)],
        check=True, capture_output=True, timeout=TIMEOUT,
    )
    python = root / "bin/python"
    env = _environment(root)
    packages = list(map(str, wheels))
    flags = ["--ignore-installed", "--no-index", "--no-deps"]
    if clean:
        env.pop("PIP_NO_INDEX")
        flags = []
        if lsp:
            packages[0] += "[lsp]"
    _run(
        [str(python), "-I", "-m", "pip", "install", *flags, *packages], root, env,
    )
    if clean:
        _run([str(python), "-I", "-m", "pip", "check"], root, env)
    return root, python


@pytest.fixture(scope="module")
def installed_orchestrator_python(
    tmp_path_factory: pytest.TempPathFactory,
    built_orchestrator_wheel: Path,
) -> tuple[Path, Path]:
    environment_root = tmp_path_factory.mktemp("orchestrator-installed")
    return _installed_environment(environment_root, built_orchestrator_wheel, lsp=True)


@pytest.fixture(scope="module")
def installed_core(tmp_path_factory: pytest.TempPathFactory, distributions: Path) -> Path:
    root = tmp_path_factory.mktemp("orchestrator-core-installed")
    return _installed_environment(root, artifacts(distributions, CORE)[0])[0]


@pytest.fixture(scope="module")
def installed_pi(tmp_path_factory: pytest.TempPathFactory, distributions: Path) -> Path:
    root = tmp_path_factory.mktemp("orchestrator-pi-installed")
    return _installed_environment(root, artifacts(distributions, CORE)[0], artifacts(distributions, PI)[0])[0]


def _environment(root: Path, *bins: Path) -> dict[str, str]:
    return {
        **os.environ,
        "PIP_NO_INDEX": "1",
        "PYTHONPATH": "",
        "PYTHONNOUSERSITE": "1",
        "PYTHONHASHSEED": "0",
        "PATH": closed_path(root / "bin", *bins),
    }


def _run(command, cwd: Path, env: dict[str, str], *, code: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT)
    assert result.returncode == code, f"{command!r}\n{result.stdout}{result.stderr}"
    return result


def test_release_archives_partition_matching_package_files(distributions: Path) -> None:
    assert len(list(distributions.iterdir())) == 6
    payloads = {}
    for flavor in (FULL, CORE, PI):
        wheel, sdist = artifacts(distributions, flavor)
        payloads[flavor] = package_files(wheel_files(wheel))
        assert payloads[flavor] == package_files(source_files(sdist))
    full, core, pi = (payloads[flavor] for flavor in (FULL, CORE, PI))
    assert REQUIRED_CORE_ASSETS <= core.keys()
    assert REQUIRED_PI_ASSETS <= pi.keys()
    extension = "orchestrator/providers/pi/pi_steer_extension.mjs"
    assert full[extension] == pi[extension] and extension not in core
    assert set(core).isdisjoint(pi)
    assert all(full[path] == content for path, content in (core | pi).items())
    assert "orchestrator/providers/omp_templates.py" in full.keys() - core.keys() - pi.keys()
    assert "orchestrator/omp_assets/confs/neutral/config.yml" in full.keys() - core.keys() - pi.keys()
    assert "orchestrator/workflow_lisp/stdlib_modules/w3/std/improve.orc" not in full


@pytest.mark.parametrize("statement", ["import experiments.compare", "from .. import demo"])
def test_core_import_guard_checks_absolute_and_relative_imports(statement: str) -> None:
    with pytest.raises(ValueError, match="Core import"):
        check_core_imports({"orchestrator/cli/example.py": statement.encode()})


def _workspace_snapshot(
    root: Path,
) -> dict[str, tuple[str, int, int, int, bytes | None]]:
    snapshot: dict[str, tuple[str, int, int, int, bytes | None]] = {}
    for path in (root, *root.rglob("*")):
        relative = "." if path == root else path.relative_to(root).as_posix()
        metadata = path.stat()
        kind = "directory" if path.is_dir() else "file"
        content = None if kind == "directory" else path.read_bytes()
        snapshot[relative] = (
            kind,
            metadata.st_ino,
            metadata.st_size,
            metadata.st_mtime_ns,
            content,
        )
    return snapshot


def _probe(root: Path, workspace: Path, script: str, *, env=None) -> str:
    return _run([str(root / "bin/python"), "-I", "-c", script], workspace, env or _environment(root)).stdout


def test_core_installed_tutorial_keeps_adapters_absent(installed_core: Path, tmp_path: Path) -> None:
    from tests.test_first_hour_e2e import run_tutorial

    env = _environment(installed_core)
    for cli in ("agy", "claude", "codex", "gemini", "omp", "pi"):
        assert shutil.which(cli, path=env["PATH"]) is None
    _, run_id = run_tutorial(env, tmp_path)
    origin = _probe(installed_core, tmp_path, f"""
import importlib.util
import sys
import orchestrator
from orchestrator.cli.main import entry
for name in ("pi", "bundled", "native_store_pi", "session_transport_pi", "inference_gateway", "omp_launch"):
    assert importlib.util.find_spec(f"orchestrator.providers.{{name}}") is None
sys.argv = ["orchestrator", "report", "--run-id", {run_id!r}, "--format", "json"]
try:
    entry()
except SystemExit as exc:
    assert exc.code == 0
from orchestrator.providers import *
from orchestrator.providers.session_transport import *
assert ProviderRegistry and SessionTransportAccumulator
assert "CodexExecJsonlAccumulator" not in globals()
assert "OmpJsonStdoutAccumulator" not in globals()
assert not any(name.startswith(("orchestrator.providers.pi.", "orchestrator.providers.bundled."))
               for name in sys.modules)
print(orchestrator.__file__)
""").splitlines()[-1]
    assert Path(origin).resolve().is_relative_to(installed_core)


def _run_args(workspace: Path, source: str, *, pi_plan: tuple = ()) -> tuple[list[str], dict[str, str]]:
    from tests.test_provider_pi_sessions import STANDIN

    (workspace / "main.orc").write_text(source)
    (workspace / "providers.json").write_text(json.dumps({"providers.review": "pi"}))
    bin_dir = workspace / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "pi"
    shim.write_text(f"#!{sys.executable}\n{STANDIN}")
    shim.chmod(0o700)
    paths = {"PI_CODING_AGENT_DIR": str(workspace / "agent-home"),
             "PI_CODING_AGENT_SESSION_DIR": str(workspace / "sessions"),
             "PI_LOG": str(workspace / "requests.jsonl"), "PI_PLAN": json.dumps(pi_plan)}
    return ["main.orc", "--provider-externs-file", "providers.json"], paths


def _assert_adapter_refusal(result: subprocess.CompletedProcess[str], version: str) -> None:
    assert "provider_adapter_missing" in result.stderr
    assert f"orchestrator-pi=={version}" in result.stderr


def test_core_refuses_pi_in_an_untaken_branch(installed_core: Path, tmp_path: Path) -> None:
    from tests.test_provider_pi_sessions import CALL, HEAD

    provider = CALL.replace("OPTIONS", "")
    source = HEAD + f"""(defworkflow run ((task String) (use_provider Bool)) -> Result
      (if use_provider {provider} (record Result :ok true))))"""
    sources, _ = _run_args(tmp_path, source)
    env = _environment(installed_core)
    result = _run(
        ["orchestrator", "run", *sources, "--input", "task=stand-in", "--input", "use_provider=false"],
        tmp_path, env, code=2,
    )
    assert "[provider_adapter_missing]" in result.stderr
    assert "providers.review" in result.stderr
    assert not (tmp_path / ".orchestrate/runs").exists()


def test_core_refuses_unavailable_pi_before_any_effect(
    installed_core: Path, installed_pi: Path, installed_orchestrator_python: tuple[Path, Path], tmp_path: Path,
) -> None:
    from tests.test_provider_pi_sessions import HEAD, CALL
    from tests.test_release_recovery import _snapshot

    source = HEAD + """(defworkflow run ((task String)) -> Result
      (let* ((first (command-result marker :argv ("python" "marker.py") :returns Int)))
    """ + CALL.replace("OPTIONS", "") + ")))"
    source_args, pi_env = _run_args(tmp_path, source, pi_plan=({"result": {"ok": "bad"}},))
    (tmp_path / "marker.py").write_text(
        'import os\nfrom pathlib import Path\nPath("sentinel").touch()\n'
        'Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("1")\n'
    )
    (tmp_path / "commands.json").write_text(json.dumps(
        {"marker": {"stable_command": ["python", "marker.py"], "closure": ["marker.py"]}},
    ))
    source_args += ["--command-boundaries-file", "commands.json"]
    core_env = _environment(installed_core)
    version = _probe(installed_core, tmp_path, "import orchestrator; print(orchestrator.__version__)").strip()
    before_compile = _run(["orchestrator", "compile", *source_args, "--diagnostics-json"], tmp_path, core_env)
    assert json.loads(before_compile.stdout)["program_digest"]
    run = ["orchestrator", "run", *source_args, "--input", "task=stand-in"]
    for options in (["--dry-run"], []):
        _assert_adapter_refusal(_run([*run, *options], tmp_path, core_env, code=2), version)
        assert not (tmp_path / "sentinel").exists()
        assert not (tmp_path / "requests.jsonl").exists()
        assert {path.name for path in (tmp_path / ".orchestrate").iterdir()} <= {"build"}

    full, _ = installed_orchestrator_python
    full_env = {**_environment(full, tmp_path / "bin"), **pi_env}
    _run(run, tmp_path, full_env, code=1)
    assert (tmp_path / "sentinel").is_file()
    run_root, = (tmp_path / ".orchestrate/runs").iterdir()
    backup = tmp_path / "saved-run"
    run_root.rename(backup)
    shutil.copytree(backup, run_root)
    before = _snapshot(tmp_path, ignore_workspace_locks=True)
    result = _run(["orchestrator", "resume", run_root.name], tmp_path, core_env, code=2)
    _assert_adapter_refusal(result, version)
    assert _snapshot(tmp_path, ignore_workspace_locks=True) == before
    component_env = {**_environment(installed_pi, tmp_path / "bin"), **pi_env,
                     "PI_LOG": str(tmp_path / "component-requests.jsonl")}
    _run(run, tmp_path, component_env, code=1)
    terminal_codes = [
        row["code"] for memo in (tmp_path / ".orchestrate/runs").glob("*/memo.jsonl")
        for row in map(json.loads, memo.read_text().splitlines()) if row["record"] == "terminal"
    ]
    assert terminal_codes == ["provider_result_invalid", "provider_result_invalid"]


def _pi_templates(root: Path, workspace: Path, env: dict[str, str]) -> dict:
    template_output = _probe(root, workspace, r"""
import importlib.util
import json
from pathlib import Path
from orchestrator.providers import *
from orchestrator.workflow.evaluated.agent_sessions import pinned_config_digest

full = importlib.util.find_spec("orchestrator.providers.bundled") is not None
assert ("CodexExecJsonlAccumulator" in globals()) == full
assert ("OmpJsonStdoutAccumulator" in globals()) == full
registry = ProviderRegistry()
command = list(registry.interactive_call("pi"))
extension = Path(command[command.index("-e") + 1]).resolve()
assert extension.is_relative_to(__import__("sys").prefix) and extension.is_file()
command[command.index("-e") + 1] = extension.name
templates = {}
for name in ("pi", "pi_plain", "pi_metered"):
    template = registry.get(name)
    templates[name] = [template.command, template.session_support.fresh_command,
                       template.session_support.resume_command,
                       pinned_config_digest(template, {"model": "test-model"}, Path.cwd())]
templates["interactive"] = command
templates["open_input"] = registry.plain_call("pi", open_input=True).command
print(json.dumps(templates, sort_keys=True))
""", env=env)
    return json.loads(template_output)


def _pi_run(root: Path, workspace: Path, *, closed: bool) -> dict:
    from tests.test_provider_pi_sessions import AGENTS, CALL

    # An ordinary call can use RPC. The two persistent agent turns use JSON in either mode.
    ordinary = CALL.replace("OPTIONS", "")
    source = AGENTS.replace("((worker (agent", f"((ordinary {ordinary}) (worker (agent")
    sources, pi_env = _run_args(workspace, source)
    env = {**_environment(root, workspace / "bin"), **pi_env}
    compile_result = _run(["orchestrator", "compile", *sources, "--diagnostics-json"], workspace, env)
    run = ["orchestrator", "run", *sources, "--input", "task=stand-in"]
    result = _run([*run, *(["--no-chat"] if closed else [])], workspace, env)
    assert json.loads(result.stdout.splitlines()[-1]) == {"ok": True}
    log = workspace / "requests.jsonl"
    plain, first, second = [json.loads(line) for line in log.read_text().splitlines()]
    mode = plain["argv"].index("--mode")
    assert plain["argv"][mode + 1] == ("json" if closed else "rpc")
    assert first["sid"] == second["sid"]
    assert "--session" not in first["argv"]
    assert second["argv"][-2:] == ["--session", first["path"]]
    run_root, = (workspace / ".orchestrate/runs").iterdir()
    before = _workspace_snapshot(run_root)
    _run(["orchestrator", "resume", run_root.name], workspace, env)
    assert _workspace_snapshot(run_root) == before and len(log.read_text().splitlines()) == 3
    usage = [row["tokens"] for path in run_root.rglob("usage.json") for row in json.loads(path.read_text())["rows"]]
    assert sum(row["input"] for row in usage) == 9
    assert sum(row["output"] for row in usage) == 3
    journal = [json.loads(line) for line in (run_root / "memo.jsonl").read_text().splitlines()]
    committed = [row["proof"] for row in journal if row["record"] == "committed" and "proof" in row]
    assert len(committed) == 2 and committed[0]["position"] != committed[1]["position"]
    return {
        "compile": json.loads(compile_result.stdout), "templates": _pi_templates(root, workspace, env),
        "commands": [plain["argv"], first["argv"], [*second["argv"][:-1], "<native file>"]],
        "usage": sorted((row["input"], row["output"]) for row in usage),
        "configuration": [row["config_digest"] for row in committed],
    }


def test_core_plus_pi_runs_a_managed_guard_without_bundled_adapters(
    installed_core: Path, installed_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.workflow_evaluated_timing_helpers import captures, install_public_guard

    command = ["orchestrator", *install_public_guard(tmp_path, monkeypatch), "--no-chat"]
    refused = _run(command, tmp_path, _environment(installed_core), code=2)
    assert "[provider_adapter_missing]" in refused.stderr
    assert not (tmp_path / ".orchestrate/runs").exists()
    env = _environment(installed_pi, tmp_path / "bin")
    _run([*command, "--dry-run"], tmp_path, env)
    assert not (tmp_path / "pi-launches.jsonl").exists()
    _run(command, tmp_path, env)
    run, = (tmp_path / ".orchestrate/runs").iterdir()
    before = _workspace_snapshot(run)
    assert len(captures(tmp_path)) == 2
    _run(["orchestrator", "resume", run.name, "--no-chat"], tmp_path, env)
    assert _workspace_snapshot(run) == before and len(captures(tmp_path)) == 2


@pytest.mark.parametrize("closed", [False, True], ids=["rpc", "json"])
def test_core_plus_pi_matches_full_session_lifecycle(
    installed_pi: Path, installed_orchestrator_python: tuple[Path, Path], tmp_path: Path, closed: bool,
) -> None:
    full, _ = installed_orchestrator_python
    workspace = tmp_path / "work"
    workspace.mkdir()
    full_outcome = _pi_run(full, workspace, closed=closed)
    workspace.rename(tmp_path / "full")
    workspace.mkdir()
    assert _pi_run(installed_pi, workspace, closed=closed) == full_outcome
    _probe(installed_pi, workspace, """
import importlib.util
from pathlib import Path
import sys
import orchestrator
from orchestrator.providers.pi import adapter
for module in (orchestrator, adapter):
    assert Path(module.__file__).resolve().is_relative_to(sys.prefix)
for name in ("bundled", "omp_launch", "native_store_agy", "native_store_claude", "inference_gateway"):
    assert importlib.util.find_spec(f"orchestrator.providers.{name}") is None
""")


@pytest.mark.parametrize(
    ("provider", "owner", "member"),
    [
        ("pi", "pi", "pi_interactive_extension.mjs"),
        ("pi", "pi", "store.py"),
        ("pi", "pi", "transport.py"),
        ("pi", "pi", "usage.py"),
        ("pi", "pi", "interactive.py"),
        ("codex", "bundled", "codec.py"),
        ("codex", "bundled", "store.py"),
        ("codex", "bundled", "usage.py"),
        ("codex", "bundled", "interactive.py"),
    ],
)
def test_installed_run_refuses_incomplete_adapter(
    provider: str, owner: str, member: str, request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    from tests.test_provider_pi_sessions import AGENTS

    if provider == "pi":
        installed = request.getfixturevalue("installed_pi")
    else:
        installed, _ = request.getfixturevalue("installed_orchestrator_python")
    sources, pi_env = _run_args(tmp_path, AGENTS)
    (tmp_path / "providers.json").write_text(json.dumps({"providers.review": provider}))
    env = {**_environment(installed, tmp_path / "bin"), **pi_env}
    package, version = _probe(installed, tmp_path, """
import sysconfig
import orchestrator
print(sysconfig.get_path("purelib"))
print(orchestrator.__version__)
""").splitlines()
    resource = Path(package) / "orchestrator/providers" / owner / member
    assert resource.resolve().is_relative_to(installed)
    hidden = resource.with_suffix(".missing")
    resource.rename(hidden)
    run = ["orchestrator", "run", *sources, "--input", "task=stand-in"]
    try:
        for argv in ([*run, "--dry-run"], run):
            result = _run(argv, tmp_path, env, code=2)
            missing = f"orchestrator.providers.{owner}.{resource.stem}" if resource.suffix == ".py" else member
            assert "provider_adapter_incomplete" in result.stderr
            assert missing in result.stderr
            install_hint = (f"install orchestrator-pi=={version}" if provider == "pi"
                            else f"install the full orchestrator=={version} distribution in a separate environment")
            assert install_hint in result.stderr
            assert not (tmp_path / ".orchestrate/runs").exists()
            assert not (tmp_path / "requests.jsonl").exists()
    finally:
        hidden.rename(resource)


def test_installed_wheel_uses_packaged_std_improve_and_lsp_keeps_evaluated_boundary(
    tmp_path: Path,
    built_orchestrator_wheel: Path,
    installed_orchestrator_python: tuple[Path, Path],
) -> None:
    from tests.test_workflow_lisp_lsp_cli_parity import (
        _write_std_improve_parity_workspace,
    )
    from tests.test_workflow_lisp_lsp_stdio import (
        _LspProcess,
        _initialize_request,
    )

    environment_root, python = installed_orchestrator_python
    environment = {
        **os.environ,
        "PYTHONPATH": "",
        "PYTHONNOUSERSITE": "1",
        "PYTHONHASHSEED": "0",
    }
    probe = subprocess.run(
        (
            str(python),
            "-P",
            "-c",
            "import json, pathlib, orchestrator; "
            "package = pathlib.Path(orchestrator.__file__).resolve().parent; "
            "print(json.dumps({'origin': str(pathlib.Path(orchestrator.__file__).resolve()), "
            "'package': str(package)}))",
        ),
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
    imported = json.loads(probe.stdout)
    origin = Path(imported["origin"]).resolve()
    package_root = Path(imported["package"]).resolve()
    assert origin.is_relative_to(environment_root)
    assert package_root == origin.parent

    with zipfile.ZipFile(built_orchestrator_wheel) as archive:
        expected_improve = archive.read("orchestrator/workflow_lisp/stdlib_modules/std/improve.orc")
    installed_improve = package_root / "workflow_lisp/stdlib_modules/std/improve.orc"
    assert installed_improve.read_bytes() == expected_improve

    observer_root = tmp_path / "installed-resolver-observer"
    observer_root.mkdir()
    (observer_root / "sitecustomize.py").write_text(
        '''import hashlib
import json
import os
from pathlib import Path

import orchestrator
from orchestrator.workflow_lisp import compiler

_origin = Path(orchestrator.__file__).resolve()
_package_root = _origin.parent
_install_root = Path(os.environ["ORCHESTRATOR_INSTALL_ROOT"]).resolve()
if not _origin.is_relative_to(_install_root):
    raise RuntimeError(f"unexpected orchestrator origin: {_origin}")
_resolve_module_graph = compiler.resolve_module_graph

def _observe_resolve_module_graph(
    path,
    *,
    source_roots=None,
    source_read_trace=None,
    standalone_entry_namespace=None,
):
    graph = _resolve_module_graph(
        path,
        source_roots=source_roots,
        source_read_trace=source_read_trace,
        standalone_entry_namespace=standalone_entry_namespace,
    )
    if source_read_trace is None:
        return graph
    selected = graph.modules_by_name["std/improve"]
    selected_path = selected.path.resolve()
    raw = source_read_trace.raw_bytes_by_path[selected_path]
    row = {
        "origin": str(_origin),
        "package_root": str(_package_root),
        "selected_path": str(selected_path),
        "selected_root": str(selected.source_root.resolve()),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "source_read_paths": sorted(
            str(record.canonical_path.resolve())
            for record in source_read_trace.records
        ),
    }
    with Path(os.environ["ORCHESTRATOR_GRAPH_RECEIPT"]).open(
        "a", encoding="utf-8"
    ) as receipt:
        receipt.write(json.dumps(row, sort_keys=True) + "\\n")
    return graph

compiler.resolve_module_graph = _observe_resolve_module_graph
''',
        encoding="utf-8",
    )

    def observed_environment(receipt: Path) -> dict[str, str]:
        return {
            **environment,
            "PYTHONPATH": str(observer_root),
            "ORCHESTRATOR_INSTALL_ROOT": str(environment_root),
            "ORCHESTRATOR_GRAPH_RECEIPT": str(receipt),
        }

    workspace, entry_path, _caller_roots = _write_std_improve_parity_workspace(
        tmp_path / "installed-workspace",
    )
    cli_provenance = tmp_path / "installed-cli-provenance.jsonl"
    cli = subprocess.run(
        (
            str(python),
            "-P",
            "-m",
            "orchestrator",
            "compile",
            str(entry_path),
            "--entry-workflow",
            "run",
            "--diagnostics-json",
        ),
        cwd=workspace,
        env=observed_environment(cli_provenance),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli.returncode == 0, cli.stdout + cli.stderr

    expected_selected_path = installed_improve.resolve()
    expected_selected_root = (
        package_root / "workflow_lisp/stdlib_modules"
    ).resolve()
    expected_sha256 = hashlib.sha256(installed_improve.read_bytes()).hexdigest()

    def assert_selected_source(receipt_path: Path) -> None:
        rows = [
            json.loads(line)
            for line in receipt_path.read_text(encoding="utf-8").splitlines()
        ]
        assert rows
        assert all(
            Path(row["origin"]).resolve().is_relative_to(environment_root)
            for row in rows
        )
        assert all(Path(row["package_root"]).resolve() == package_root for row in rows)
        assert all(
            Path(row["selected_path"]).resolve() == expected_selected_path
            and Path(row["selected_root"]).resolve() == expected_selected_root
            and row["sha256"] == expected_sha256
            and str(expected_selected_path) in row["source_read_paths"]
            for row in rows
        )

    assert_selected_source(cli_provenance)

    entry_path.write_text(
        entry_path.read_text(encoding="utf-8").replace(
            "\n      0)))", '\n      "wrong return type")))'
        ),
        encoding="utf-8",
    )
    before_lsp = _workspace_snapshot(workspace)
    lsp_provenance = tmp_path / "installed-lsp-provenance.jsonl"
    process = _LspProcess(
        workspace,
        server_command=(str(python), "-P", "-m", "orchestrator.lsp"),
        # The observer-only PYTHONPATH replaces _LspProcess's repository path.
        extra_environment=observed_environment(lsp_provenance),
    )
    try:
        process.send(
            _initialize_request(
                1,
                root_uri=workspace.as_uri(),
                initialization_options={
                    "entry_workflows": {str(entry_path): "run"},
                },
            )
        )
        process.read_until(lambda item: item.get("id") == 1)
        process.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        process.send(
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        "uri": entry_path.as_uri(),
                        "languageId": "workflow-lisp",
                        "version": 1,
                        "text": entry_path.read_text(encoding="utf-8"),
                    }
                },
            }
        )
        published, _observed = process.read_until(
            lambda item: (
                item.get("method") == "textDocument/publishDiagnostics"
                and item["params"]["uri"] == entry_path.as_uri()
            )
        )
        codes = tuple(
            diagnostic["code"]
            for diagnostic in published["params"]["diagnostics"]
        )
        assert codes == ("return_type_mismatch",)
        process.shutdown()
    finally:
        process.close()
    assert_selected_source(lsp_provenance)
    assert _workspace_snapshot(workspace) == before_lsp


def test_core_restricted_preflight_reports_missing_adapter(installed_core: Path, tmp_path: Path) -> None:
    before = _workspace_snapshot(tmp_path)
    statuses = _probe(installed_core, tmp_path, """
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal
from orchestrator.providers.types import RestrictedProfile

for provider in ("pi", "codex"):
    try:
        ProviderExecutor.restricted_preflight(ProviderRegistry(), provider, RestrictedProfile.PI_JSON_V1)
    except ProviderSessionRefusal as exc:
        print(exc.code, str(exc))
    else:
        raise AssertionError(f"{provider} unexpectedly received a restricted profile")
""").splitlines()
    assert len(statuses) == 2
    assert statuses[0].startswith("provider_adapter_missing ")
    assert "install orchestrator-pi==" in statuses[0]
    assert statuses[1].startswith("live_profile_unsupported ")
    assert _workspace_snapshot(tmp_path) == before
