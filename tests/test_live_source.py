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
from tests.agent_session_shims import closed_path, install_agent_shims, shim_requests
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
  (:target-dsl "2.41")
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
    app.write_text("""(workflow-lisp (:language "0.1") (:target-dsl "2.41") (defmodule app)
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
    memo = run / "memo.jsonl"
    for flag in ("--accept-changes", "--accept-changes=plan-00000000-00000000-00000000-00000000"):
        before = memo.read_bytes()
        refused = _cli(tmp_path, "resume", run.name, flag)
        assert refused.returncode == 2
        assert "[resume_editable_acceptance]" in refused.stderr
        assert memo.read_bytes() == before


def test_manifest_drift_refusal_offers_exercisable_restore_and_fresh_run(tmp_path):
    from tests.test_cli_recovery_messages import commands
    from tests.test_cli_run_output import shell

    files = _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    manifest = files["imports"]
    original = manifest.read_bytes()
    before = (run / "memo.jsonl").read_bytes()
    manifest.write_bytes(original + b" ")

    refusal = _cli(tmp_path, "resume", run.name)

    assert refusal.returncode == 2 and "[memo_inconsistent]" in refusal.stderr, refusal.stderr
    assert (run / "memo.jsonl").read_bytes() == before
    advice = commands(refusal.stderr)
    resume = next(line for line in advice if " resume " in line)
    fresh = next(line for line in advice if " run src/consumer/entry.orc " in line)
    rerun = shell(tmp_path, fresh)
    assert rerun.returncode == 0, rerun.stderr
    manifest.write_bytes(original)
    continued = shell(tmp_path, resume)
    assert continued.returncode == 0, continued.stderr
    assert (run / "memo.jsonl").read_bytes() == before


@pytest.mark.parametrize("damage", ["missing", "malformed", "invalid_utf8", "unreadable"])
def test_incomplete_manifest_refusal_offers_exercisable_restoration(tmp_path, damage):
    from tests.test_cli_recovery_messages import commands
    from tests.test_cli_run_output import shell

    files = _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    manifest = files["imports"]
    original = manifest.read_bytes()
    before = (run / "memo.jsonl").read_bytes()
    if damage == "missing":
        manifest.unlink()
        error_code = "workflow_lisp_manifest_missing"
    else:
        if damage == "malformed":
            manifest.write_bytes(b"{")
            error_code = "workflow_lisp_manifest_invalid_json"
        elif damage == "invalid_utf8":
            manifest.write_bytes(b"\xff")
            error_code = "resume_preflight_failed"
        else:
            manifest.unlink()
            manifest.mkdir()
            error_code = "resume_preflight_failed"

    refusal = _cli(tmp_path, "resume", run.name)

    assert refusal.returncode == 2 and f"[{error_code}]" in refusal.stderr, refusal.stderr
    assert (run / "memo.jsonl").read_bytes() == before
    actions = commands(refusal.stderr)
    resume = next(line for line in actions if " resume " in line)
    fresh = next(line for line in actions if " run src/consumer/entry.orc " in line)
    if damage == "unreadable":
        manifest.rmdir()
    manifest.write_bytes(original)
    assert shell(tmp_path, fresh).returncode == 0
    assert shell(tmp_path, resume).returncode == 0
    assert (run / "memo.jsonl").read_bytes() == before


def test_valid_manifest_drift_that_breaks_compilation_offers_restoration(tmp_path):
    from tests.test_cli_recovery_messages import commands
    from tests.test_cli_run_output import cli, shell
    from tests.test_workflow_evaluated_script_fix_retry import write_four_steps

    write_four_steps(tmp_path)
    launched = cli(tmp_path, "run", "main.orc", "--command-boundaries-file", "commands.json", "--input", "n=1",
                   "--editable")
    assert launched.returncode == 0, launched.stderr
    (run,) = (tmp_path / ".orchestrate/runs").iterdir()
    manifest = tmp_path / "commands.json"
    original = manifest.read_bytes()
    before = (run / "memo.jsonl").read_bytes()
    manifest.write_text("{}", encoding="utf-8")

    refusal = cli(tmp_path, "resume", run.name)

    assert refusal.returncode == 2 and "[command_adapter_missing_contract]" in refusal.stderr, refusal.stderr
    assert (run / "memo.jsonl").read_bytes() == before
    actions = commands(refusal.stderr)
    resume = next(line for line in actions if " resume " in line)
    fresh = next(line for line in actions if " run main.orc " in line)
    manifest.write_bytes(original)
    assert shell(tmp_path, fresh).returncode == 0
    assert shell(tmp_path, resume).returncode == 0
    assert (run / "memo.jsonl").read_bytes() == before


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
    assert bundle.program_digest == authority.program.digest
    with closing(WorkspaceFiles(run)) as files:
        assert publish_source(files, bundle) == authority.header["source_revision"]
        artifact.write_bytes(b"{}")
        with pytest.raises(RunAuthorityError):
            publish_source(files, bundle)
        assert artifact.read_bytes() == b"{}"


@pytest.mark.parametrize("binding", ["missing", "null", "mismatch"])
def test_header_source_program_binding(tmp_path, binding):
    from orchestrator.workflow.evaluated.authority import RunAuthorityError, load_run_authority, load_run_authority_from_bytes
    from orchestrator.workflow.evaluated.live_source import source_artifact_name
    from orchestrator.workflow.run_ref.contracts import canonical_json_bytes

    _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    authority = load_run_authority(run)
    source = json.loads(authority.source_bundle.artifact())
    if binding == "missing":
        source.pop("program_digest")
    else:
        source["program_digest"] = None if binding == "null" else "sha256:" + "0" * 64
    payload = canonical_json_bytes(source)
    revision = "sha256:" + hashlib.sha256(payload).hexdigest()
    (run / source_artifact_name(revision)).write_bytes(payload)
    (run / "run.json").write_bytes(canonical_json_bytes(dict(authority.header, source_revision=revision)))
    captured = {"header_bytes": (run / "run.json").read_bytes(), "program_bytes": (run / "closed_program.json").read_bytes(),
                "read_artifact": lambda name: (run / name).read_bytes()}
    if binding == "missing":
        loaded = load_run_authority_from_bytes(run, **captured)
        assert loaded.source_bundle.program_digest is None
        assert loaded.program.digest == authority.program.digest
    else:
        with pytest.raises(RunAuthorityError):
            load_run_authority_from_bytes(run, **captured)


def test_dry_run_has_no_published_source(tmp_path):
    _sources(tmp_path)
    dry = _cli(tmp_path, "run", "src/consumer/entry.orc", "--source-root", "src",
               "--imported-workflow-bundles-file", "imports.json", "--editable", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert not list(tmp_path.rglob("source.*.json"))


@pytest.fixture
def imported_expressions(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.live_sessions import project

    files = _sources(tmp_path)
    files["providers"].write_text('{"providers.review": "codex"}')
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex-home",
                        claude_home=tmp_path / "claude-home", plan={"codex": [{"exec_text": "ok"}] * 3})
    module = files["module"]
    raw = ('(workflow-lisp (:language "0.1") (:target-dsl "2.41")\r\n'
           '  (defmodule consumer/local) (export step ask other)\r; café 🌱\r\n'
           '  (defmacro mixed (name) (let* ((name 3)) (+ name name)))\r'
           '  (defun pick ((n Int)) -> String (if (= n 1) "α" "α"))\r\n'
           '  (defproc step ((n Int)) -> Int\r'
           '    (if (= (pick n) (pick n)) (+ n\r\n 1) (+ n\r\n 1)))\r'
           '  (defproc spare ((n Int)) -> Int (+ n(+ n 1)))\r'
           '  (defproc unused () -> Int (mixed x))\r'
           '  (defproc ask () -> String (providers.review "α"))\r'
           '  (defproc other () -> String (providers.review "δ")))\r\n').encode()
    module.write_bytes(raw)
    source = files["source"]
    source.write_text(source.read_text().replace(":only (step)", ":only (step ask other)").replace(
        "(step (call selected-run))", "(let* ((a (ask)) (b (ask)) (c (other))) (step (call selected-run)))"))
    run = _launch(tmp_path, "--editable", "--provider-externs-file", "providers.json", "--no-chat")
    authority = load_run_authority(run)
    request = FrontendBuildRequest(source_path=source, workspace_root=tmp_path,
                                   source_roots=(files["source_root"],), provider_externs_path=files["providers"],
                                   imported_workflow_bundles_path=files["imports"])
    module.unlink()
    view = project(run)
    return run, request, authority.source_bundle, module, raw, view


def test_imported_literal(imported_expressions):
    from orchestrator.workflow.evaluated import live_source
    from orchestrator.workflow.evaluated.live_sessions import resolve

    run, request, bundle, module, raw, view = imported_expressions
    strings = [n for n in view.nodes if n.selected_bytes == '"α"'.encode()]
    first, second, template = sorted(strings, key=lambda n: n.start)
    assert first.end <= second.start
    assert raw[first.start:first.end] == raw[second.start:second.end]
    assert first.key != second.key
    assert len(second.checked_uses) == 2
    assert all(use.site is None for use in second.checked_uses)
    assert second.origin.file == str(module)
    assert (second.origin.line, second.origin.column) == (5, 51)
    assert second.origin.form == second.edit_origin.form_path
    assert second.edit_origin.owner == "function:consumer/local::pick"
    assert second.edit_origin.revision == bundle.revision
    compounds = [n for n in view.nodes if n.selected_bytes == b"(+ n\r\n 1)"]
    left, right = sorted(compounds, key=lambda n: n.start)
    assert left.end <= right.start
    assert raw[left.start:left.end] == raw[right.start:right.end]
    assert len(template.checked_uses) == 1
    attempts = [n for n in view.nodes if n.kind == "attempt" and n.effect_class == "provider"]
    assert len(attempts) == 3
    assert template.sites == tuple(n.identity for n in attempts[:2])
    assert template.uses == tuple(n.key for n in attempts[:2])
    (other,) = [n for n in view.nodes if n.selected_bytes == '"δ"'.encode()]
    assert template.checked_uses[0].site == other.checked_uses[0].site
    assert other.uses == (attempts[2].key,)

    for node, expression in [(second, '"β"'.encode()), (right, b"(+ n\r 2)"), (template, '"γ"'.encode())]:
        assert resolve(run, node.key, "edit") == node
        assert raw[node.start:node.end] == node.selected_bytes
        candidate = live_source.splice(bundle, node, b" ; comment\r\n " + expression + b"\r\n")
        assert candidate.sources[module] == raw[:node.start] + expression + raw[node.end:]
        assert candidate.revision != bundle.revision
        assert candidate.sources[bundle.entry] == bundle.sources[bundle.entry]
        assert bundle.sources[module] == raw
        assert live_source.rebuild(request, candidate).program.digest != view.revision
    assert not module.exists()
    launches = shim_requests(request.workspace_root)
    assert len(launches) == 3
    assert all(row["tool"] == "codex" and row["has_bundle"] is False for row in launches)


def test_splice_refuses_boundary_changes_and_unbound_names(imported_expressions):
    from orchestrator.workflow.evaluated import live_source
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError

    _, request, bundle, _, _, view = imported_expressions
    (node,) = [n for n in view.nodes if n.selected_bytes == b"(+ n 1)"]
    for bad in (b"2", b"", b"; only a comment", b"1 2", b"(+ n", b"\xff", b"\x00"):
        with pytest.raises(ValueError):
            live_source.splice(bundle, node, bad)
    changed = live_source.splice(bundle, node, b"(+ n missing)")
    with pytest.raises(LispFrontendCompileError):
        live_source.rebuild(request, changed)


def test_splice_refuses_stale_or_substituted_selection(imported_expressions):
    from dataclasses import replace
    from orchestrator.workflow.evaluated import live_source

    _, _, bundle, module, raw, view = imported_expressions
    (node,) = [n for n in view.nodes if n.selected_bytes == b"(+ n 1)"]
    row = node.edit_origin
    stale = replace(bundle, sources={**bundle.sources, module: raw + b"\n"})
    with pytest.raises(ValueError):
        live_source.splice(stale, node, b"(+ n 2)")
    for wrong in (replace(row, file_digest="sha256:" + "0" * 64),
                  replace(row, file=str(bundle.entry)), replace(row, file=str(bundle.stdlib_root / "std/context.orc")),
                  replace(row, form_path=(0,)), replace(row, start=0), replace(row, end=row.end + 1)):
        with pytest.raises(ValueError):
            live_source.splice(bundle, replace(node, edit_origin=wrong), b"(+ n 2)")
    with pytest.raises(ValueError):
        live_source.splice(bundle, replace(node, _source_bytes=b"wrong"), b"(+ n 2)")
    for forged in (replace(node, key="sel-invalid"), replace(node, revision_offset=1),
                   replace(node, edit_origin=replace(row, owner="function:other::owner")),
                   replace(node, actions=frozenset({"inspect"}))):
        with pytest.raises(ValueError):
            live_source.splice(bundle, forged, b"(+ n 2)")


def test_ambiguous_origins_and_bad_companion_only_allow_inspection(imported_expressions):
    from orchestrator.workflow.evaluated.live_sessions import project, resolve, SelectionError
    from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256

    run, _, _, _, _, view = imported_expressions
    assert not any(n.selected_bytes in (b"x", b"(name 3)", b"(+ name name)") for n in view.nodes)
    (call,) = [n for n in view.nodes if n.selected_bytes == b"(mixed x)"]
    assert resolve(run, call.key, "edit") == call
    (artifact,) = run.glob("edits.*.json")
    payload = json.loads(artifact.read_bytes())
    payload.pop("digest")
    other = json.loads(json.dumps(payload["rows"][0]))
    other["origin"]["owner"] = "function:another::owner"
    payload["rows"].append(other)
    ambiguous = canonical_json_bytes({**payload, "digest": canonical_sha256(payload)})
    for bad in (b"{", b"{}", ambiguous, None):
        if bad is None:
            artifact.unlink()
        else:
            artifact.write_bytes(bad)
        projected = project(run)
        assert any(n.kind == "attempt" for n in projected.nodes)
        assert not any("edit" in n.actions for n in projected.nodes)
        with pytest.raises(SelectionError):
            resolve(run, call.key, "edit")
        assert artifact.exists() == (bad is not None)


def test_public_navigation_retains_focus_when_private_index_disappears(imported_expressions):
    from orchestrator.cli.commands.join import Navigator
    from orchestrator.workflow.evaluated.live_sessions import resolve, SelectionError

    run, request, _, _, _, view = imported_expressions
    (template,) = [n for n in view.nodes if n.edit_origin and n.edit_origin.kind == "prompt-template"
                   and len(n.sites) == 2]
    assert resolve(run, template.key, "edit") == template
    reader, writer = os.pipe()
    try:
        navigator = Navigator(run, request.workspace_root, None, reader)
        navigator.refresh(force=True)
        assert template.key not in navigator.numbers
        assert not any(n.edit_origin for n in navigator.view.nodes)
        focus = next(n.key for n in navigator.view.nodes if n.kind == "source" and len(n.sites) == 2)
        navigator.focus = focus
        navigator.refresh(force=True)
        (artifact,) = run.glob("edits.*.json")
        artifact.unlink()
        navigator.refresh(force=True)
        assert navigator.displayed_focus == focus
        with pytest.raises(SelectionError):
            resolve(run, template.key, "edit")
    finally:
        os.close(reader)
        os.close(writer)


def test_projection_shares_pinned_files_and_reads_each_tree_once(imported_expressions, monkeypatch):
    from orchestrator.workflow.evaluated.live_sessions import _inspection, project
    from orchestrator.workflow_lisp import source_sites

    run, _, bundle, module, raw, _ = imported_expressions
    calls = []
    parse = source_sites.read_sexpr_bytes

    def tracked(data, *, source_path):
        calls.append(Path(source_path))
        return parse(data, source_path=source_path)

    monkeypatch.setattr(source_sites, "read_sexpr_bytes", tracked)
    with _inspection(run, None, controls=True) as (_, history):
        assert not any(n.edit_origin for n in history.nodes)
    assert not calls
    view = project(run)
    assert sorted(calls) == sorted(bundle.editable)
    rows = [n for n in view.nodes if n.edit_origin and n.edit_origin.file == str(module)]
    assert len(rows) > 1
    assert all(n._source_bytes is rows[0]._source_bytes for n in rows)
    assert rows[0]._source_bytes == raw
    assert all(n.selected_bytes == raw[n.start:n.end] for n in rows)
