"""Editable builds and recovery through the public run and resume commands."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
import shutil
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from orchestrator.workflow_lisp.build import FrontendBuildRequest
from tests.agent_session_shims import closed_path
from tests.test_workflow_lisp_closed_program_compile_cli import _write_transitive_import_workspace


def _cli(root: Path, *args: str, package: Path = Path(__file__).parents[1]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "orchestrator", *args], cwd=root, capture_output=True, text=True,
        env={**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(package)},
        timeout=60, check=False,
    )


def _launch(root: Path, *flags: str) -> Path:
    runs = root / ".orchestrate/runs"
    before = set(runs.glob("*"))
    result = _cli(root, "run", "src/consumer/entry.orc", "--source-root", "src",
                  "--imported-workflow-bundles-file", "imports.json", *flags)
    assert result.returncode == 0, result.stderr
    (run,) = set(runs.glob("*")) - before
    return run


def _sources(root: Path) -> dict[str, Path]:
    files = _write_transitive_import_workspace(root)
    module = files["module"] = root / "src/consumer/local.orc"
    module.write_bytes(b"""(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule consumer/local)
  (import std/context :only (RunCtx))
  (export step)
  (defproc step ((n Int)) -> Int (+ n 1)))
""".replace(b"\n", b"\r\n") + "; café\r\n".encode())
    entry = files["source"]
    entry.write_text(entry.read_text().replace("(export run)", "(import consumer/local :only (step))\n  (export run)")
                     .replace("(call selected-run)", "(step (call selected-run))"))
    return files


@pytest.mark.parametrize("vendored", [False, True])
def test_relocated_package_keeps_the_original_stdlib_and_private_forms(tmp_path, vendored):
    from orchestrator.workflow.evaluated.authority import load_run_authority

    package = tmp_path / "package"
    shutil.copytree(Path(__file__).parents[1] / "orchestrator", package / "orchestrator",
                    ignore=shutil.ignore_patterns("__pycache__"))
    workspace = tmp_path / "workspace"
    files = _sources(workspace)
    library = package / "orchestrator/workflow_lisp/stdlib_modules"
    if vendored:
        library.rename(workspace / "vendor")
        library.symlink_to(workspace / "vendor", target_is_directory=True)
    local = files["module"]
    local.write_text(local.read_text().replace("(import std/context :only (RunCtx))", ""))
    producer = files["producer"]
    producer.write_text(producer.read_text().replace(
        "(import producer/helper", "(import std/context :only (PhaseCtx))\n  (import std/phase :only (with-phase))\n  (import producer/helper"
    ).replace("(defworkflow alternate-run () -> Int (increment 8))",
              "(defworkflow alternate-run ((ctx PhaseCtx)) -> Int (with-phase ctx implementation (increment 8)))"))
    app = workspace / "src/app.orc"
    app.write_text("""(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule app)
        (import std/context :only (RunCtx)) (export run) (defworkflow run () -> Int 3))""")
    launched = _cli(workspace, "run", "src/app.orc", "--source-root", "src", "--editable", package=package)
    assert launched.returncode == 0, launched.stderr
    (standalone,) = (workspace / ".orchestrate/runs").iterdir()
    standalone_bundle = load_run_authority(standalone).source_bundle
    assert standalone_bundle.editable == {app}
    launched = _cli(workspace, "run", "src/consumer/entry.orc", "--source-root", "src",
                    "--imported-workflow-bundles-file", "imports.json", "--editable", package=package)
    assert launched.returncode == 0, launched.stderr
    (run,) = set((workspace / ".orchestrate/runs").iterdir()) - {standalone}
    bundle = load_run_authority(run).source_bundle
    standard = library.resolve()
    assert bundle.stdlib_root == standalone_bundle.stdlib_root == standard
    assert {standard / "std/context.orc", standard / "std/phase.orc"} <= bundle.sources.keys()
    assert not any(path.is_relative_to(standard) for path in bundle.editable)
    package = package.rename(tmp_path / "moved-package")
    if vendored:
        standard.rename(workspace / "moved-vendor")
    for root in (standalone, run):
        resumed = _cli(workspace, "resume", root.name, package=package)
        assert resumed.returncode == 0, resumed.stderr


@pytest.mark.parametrize("replace_root", [False, True])
def test_forged_stdlib_editability_is_refused(tmp_path, replace_root):
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.live_source import RunAuthorityError, verified_source

    _sources(tmp_path)
    bundle = load_run_authority(_launch(tmp_path, "--editable")).source_bundle
    forged = json.loads(bundle.artifact())
    (standard,) = (name for name in forged["files"] if name.endswith("/std/context.orc"))
    forged["files"][standard]["editable"] = True
    if replace_root:
        forged["stdlib_root"] = forged["roots"][0][0]
        for name, row in forged["files"].items():
            row["editable"] = name == standard
    raw = json.dumps(forged, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    with pytest.raises(RunAuthorityError):
        verified_source(lambda name: raw, "sha256:" + hashlib.sha256(raw).hexdigest())


def test_pinned_import(tmp_path, monkeypatch):
    files = _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    ordinary = _launch(tmp_path)
    header = json.loads((run / "run.json").read_bytes())
    ordinary_header = json.loads((ordinary / "run.json").read_bytes())
    assert "source_revision" not in ordinary_header
    assert ordinary_header["program_digest"] == header["program_digest"]
    assert not list(ordinary.glob("source.*.json"))
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.live_source import rebuild

    bundle = load_run_authority(run).source_bundle
    assert bundle is not None
    artifact = run / f"source.{header['source_revision'].removeprefix('sha256:')}.json"
    assert stat.S_IMODE(artifact.stat().st_mode) == 0o600
    assert header["source_revision"] == "sha256:" + hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert bundle.sources[files["module"]] == files["module"].read_bytes()
    assert bundle.editable == {files["source"], files["module"]}
    assert {files["producer"], files["helper"], files["unused_producer"]} <= bundle.sources.keys()
    assert any(path.as_posix().endswith("/std/context.orc") for path in bundle.sources)
    assert files["imports"] not in bundle.sources
    request = FrontendBuildRequest(source_path=files["source"], workspace_root=tmp_path,
                                   source_roots=(files["source_root"],), imported_workflow_bundles_path=files["imports"])
    paths = [files[key] for key in ("source", "module", "producer", "helper")]
    for path in paths:
        path.rename(path.with_suffix(".gone"))
    for shadow in (False, True):
        if shadow:
            for path in paths:
                decoy = tmp_path / "decoy" / path.relative_to(tmp_path)
                decoy.parent.mkdir(parents=True, exist_ok=True)
                decoy.write_text("invalid")
                path.symlink_to(decoy)
        with monkeypatch.context() as patch:
            for method in ("resolve", "stat", "read_bytes"):
                original = getattr(Path, method)

                def checked(path, *args, _original=original, **kwargs):
                    assert path not in paths, f"unexpected checkout access at {path}"
                    return _original(path, *args, **kwargs)

                patch.setattr(Path, method, checked)
            assert rebuild(request, bundle).program.digest == header["program_digest"]
        resumed = _cli(tmp_path, "resume", run.name)
        assert resumed.returncode == 0, resumed.stderr
        assert _cli(tmp_path, "resume", ordinary.name).returncode == 2
    bare_accept = _cli(tmp_path, "resume", run.name, "--accept-changes")
    token_accept = _cli(tmp_path, "resume", run.name, "--accept-changes=plan-00000000-00000000-00000000-00000000")
    assert bare_accept.returncode == token_accept.returncode == 2
    assert all("[resume_editable_acceptance]" in result.stderr for result in (bare_accept, token_accept))


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_missing_or_corrupt_bundle_refuses_resume(tmp_path, damage):
    _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    (artifact,) = run.glob("source.*.json")
    before = (run / "memo.jsonl").read_bytes()
    if damage == "missing":
        artifact.unlink()
    else:
        artifact.write_bytes(artifact.read_bytes() + b" ")
    assert _cli(tmp_path, "resume", run.name).returncode == 2
    assert (run / "memo.jsonl").read_bytes() == before


def test_configuration_and_inputs_still_read_from_workspace(tmp_path):
    files = _sources(tmp_path)
    inputs = tmp_path / "inputs.json"
    inputs.write_text("{}")
    run = _launch(tmp_path, "--editable", "--input-file", inputs.name)
    imports = files["imports"]
    raw = imports.read_bytes()
    imports.write_bytes(raw + b"\n")
    assert _cli(tmp_path, "resume", run.name).returncode == 2
    imports.write_bytes(raw)
    inputs.unlink()
    assert _cli(tmp_path, "resume", run.name).returncode == 2


def test_missing_edge_refuses_even_with_a_matching_pinned_file(tmp_path):
    from dataclasses import replace
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.live_source import rebuild

    files = _sources(tmp_path)
    bundle = load_run_authority(_launch(tmp_path, "--editable")).source_bundle
    request = FrontendBuildRequest(source_path=files["source"], workspace_root=tmp_path,
                                   source_roots=(files["source_root"],), imported_workflow_bundles_path=files["imports"])
    for key in ("module", "producer"):
        edges = tuple(edge for edge in bundle.edges if edge[2] != files[key])
        with pytest.raises(OSError):
            rebuild(request, replace(bundle, edges=edges))
    with pytest.raises(ValueError):
        rebuild(replace(request, source_roots=(tmp_path, files["source_root"])), bundle)


def test_asset_base_stays_at_the_launched_source_directory(tmp_path):
    from tests.test_workflow_evaluated_prompt_edit_continue import _fixture, _orchestrator, _run_id

    _fixture(tmp_path)
    result = _orchestrator(tmp_path, "run", "main.orc", "--editable", "--provider-externs-file", "providers.json",
                           "--prompt-externs-file", "prompts.json", "--input", "message=hi")
    assert result.returncode == 0, result.stderr
    run_id = _run_id(tmp_path)
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    entry = tmp_path / "main.orc"
    entry.rename(decoy / "main.orc")
    entry.symlink_to(decoy / "main.orc")
    for asset in tmp_path.glob("*.md"):
        (decoy / asset.name).write_bytes(b"decoy")
    resumed = _orchestrator(tmp_path, "resume", run_id)
    assert resumed.returncode == 0, resumed.stderr
    (tmp_path / "one.md").write_bytes(b"changed")
    assert _orchestrator(tmp_path, "resume", run_id).returncode == 2
    assert len((tmp_path / "calls.log").read_text().splitlines()) == 3


def test_unpinnable_producer_fails_before_publication(tmp_path):
    files = _sources(tmp_path)
    helper = files["helper"]
    other = helper.with_name("other.orc")
    helper.rename(other)
    helper.symlink_to(other)
    result = _cli(tmp_path, "run", "src/consumer/entry.orc", "--source-root", "src",
                  "--imported-workflow-bundles-file", "imports.json", "--editable")
    assert result.returncode == 2
    assert not list(tmp_path.rglob("run.json"))


def test_captured_authority_and_publication_require_exact_source_bytes(tmp_path):
    from orchestrator.workflow.evaluated.authority import load_run_authority_from_bytes
    from orchestrator.workflow.evaluated.live_source import publish_source, RunAuthorityError
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    (artifact,) = run.glob("source.*.json")
    captured = {"header_bytes": (run / "run.json").read_bytes(), "program_bytes": (run / "closed_program.json").read_bytes()}
    with pytest.raises(RunAuthorityError):
        load_run_authority_from_bytes(run, **captured)
    authority = load_run_authority_from_bytes(run, **captured, read_artifact=lambda name: (run / name).read_bytes())
    bundle = authority.source_bundle
    with closing(WorkspaceFiles(run)) as files:
        assert publish_source(files, bundle) == authority.header["source_revision"]
        artifact.write_bytes(b"{}")
        with pytest.raises(RunAuthorityError):
            publish_source(files, bundle)
        assert artifact.read_bytes() == b"{}"


def test_dry_run_has_no_published_source(tmp_path):
    _sources(tmp_path)
    dry = _cli(tmp_path, "run", "src/consumer/entry.orc", "--source-root", "src",
               "--imported-workflow-bundles-file", "imports.json", "--editable", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert not list(tmp_path.rglob("source.*.json"))
