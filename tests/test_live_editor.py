"""Private editor and navigator previews with real pinned runs and closed-PATH stand-ins."""

import os
from pathlib import Path
import shlex
import sys
import termios

import pytest

from orchestrator.cli.commands import join
from orchestrator.workflow.evaluated import live_source
from orchestrator.workflow.evaluated.live_sessions import _inspection, project
from tests.agent_session_shims import closed_path, shim_requests
from tests.test_live_cli import ARGS, DIRECT, WORK, launch, poll, run_dir, setup, worker
from tests.test_live_codex import requests
from tests.test_live_join import joined
from tests.test_live_source import imported_expressions  # noqa: F401
from tests.test_workflow_evaluated_invalidate import _tree_bytes


def _editor(root, monkeypatch):
    script = root / "local editor"
    script.write_text(f"#!{sys.executable}\n" + r"""
import os, sys, termios
from pathlib import Path
from stat import S_IMODE
assert sys.argv[1:-1] == ['quoted option', ';touch marker']
path = Path(sys.argv[-1])
assert S_IMODE(path.parent.stat().st_mode) == 0o700
assert S_IMODE(path.stat().st_mode) == 0o600
assert path.read_bytes() == Path('original').read_bytes()
Path('opened').write_text(str(path))
if sys.stdin.isatty():
    attrs = termios.tcgetattr(0)
    attrs[3] &= ~termios.ECHO
    termios.tcsetattr(0, termios.TCSANOW, attrs)
if Path('swap').exists():
    path.unlink()
    path.symlink_to(Path('saved').absolute())
else:
    temp = path.with_suffix('.save')
    temp.write_bytes(Path('saved').read_bytes())
    temp.replace(path)
sys.exit(1 if Path('failed').exists() else 0)
""")
    script.chmod(0o700)
    monkeypatch.setenv("VISUAL", f"{shlex.quote(str(script))} 'quoted option' ';touch marker'")
    monkeypatch.setenv("EDITOR", "/bin/false")
    monkeypatch.setenv("PATH", closed_path(root / "bin"))
    monkeypatch.setenv("TMPDIR", str(root / "private"))
    (root / "private").mkdir()


def test_editor_save(tmp_path, monkeypatch):
    from orchestrator.cli.commands.live_edit import edit_expression

    monkeypatch.chdir(tmp_path)
    _editor(tmp_path, monkeypatch)
    original = '"α"'.encode()
    saved = '"β"\r\n'.encode()
    Path("original").write_bytes(original)
    Path("saved").write_bytes(saved)
    assert edit_expression(original) == saved
    temporary = Path("opened").read_text()
    assert not Path(temporary).parent.exists()
    assert not Path("marker").exists()
    monkeypatch.setenv("EDITOR", os.environ["VISUAL"])
    monkeypatch.delenv("VISUAL")
    Path("swap").touch()
    with pytest.raises(ValueError):
        edit_expression(original)
    assert not Path(Path("opened").read_text()).parent.exists()


@pytest.mark.parametrize("saved,failed", [(b"\xff", False), (b"x" * 65537, False),
                                           (b'"' * 34000, False), (b'"ok"', True)])
def test_editor_refuses_unsafe_output(tmp_path, monkeypatch, saved, failed):
    from orchestrator.cli.commands.live_edit import edit_expression

    monkeypatch.chdir(tmp_path)
    _editor(tmp_path, monkeypatch)
    Path("original").write_bytes(b"1")
    Path("saved").write_bytes(saved)
    if failed:
        Path("failed").touch()
    with pytest.raises(ValueError):
        edit_expression(b"1")
    assert not Path(Path("opened").read_text()).parent.exists()


def test_preview_rebuilds_pinned_graph_without_dispatch(imported_expressions):  # noqa: F811
    run, request, bundle, module, raw, view = imported_expressions
    workspace = request.workspace_root
    before = _tree_bytes(run)
    calls = shim_requests(workspace)
    assert len(calls) == 3
    node = next(n for n in view.nodes if n.selected_bytes == '"α"'.encode() and n.sites)
    with _inspection(run, workspace, edits=True) as (capture, _):
        preview = live_source.preview(capture, workspace, node, '"β"\n'.encode())
        assert preview.bundle.sources[module] == raw[:node.start] + '"β"'.encode() + raw[node.end:]
        assert preview.program.digest != view.revision
        assert preview.index.revision == preview.bundle.revision
        assert preview.index.program_digest == preview.program.digest
        assert preview.index.slice(preview.row) == '"β"'.encode()
        assert not preview.source_only
        with pytest.raises(ValueError):
            live_source.preview(capture, workspace, node, b"unbound")
        with pytest.raises(ValueError):
            live_source.preview(capture, workspace, node, b"(providers.review \"more\")")
        (workspace / "providers.json").write_text("{}")
        with pytest.raises(ValueError):
            live_source.preview(capture, workspace, node, b'"other"')
    assert _tree_bytes(run) == before
    assert not module.exists()
    assert shim_requests(workspace) == calls
    assert bundle.sources[module] == raw


def _active(root, monkeypatch):
    monkeypatch.chdir(root)
    setup(root, monkeypatch, DIRECT)
    worker(root, requests=["ask"])
    _editor(root, monkeypatch)
    (root / "original").write_bytes(b'"{brief}"')
    (root / "saved").write_bytes(b'"New: {brief}"')
    monkeypatch.setenv("TMPDIR", str(root.parent))
    return (*ARGS, "--editable")


def test_navigator_previews_only_authorized_selection(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    _active(root, monkeypatch)
    with launch(root, *ARGS, "--editable") as proc:
        run = run_dir(root)
        poll(root, run, lambda state: state["generation"] and state["requests"])
        node = next(n for n in project(run, workspace=root).nodes if n.selected_bytes == b'"{brief}"')
        before = _tree_bytes(run)
        calls = requests(root)
        with joined(root, run) as operator:
            operator.wait_for(b"> ")
            assert node.key.encode() not in operator.output
            operator.write(b"expressions\n")
            operator.wait_for(node.key.encode())
            operator.write(b"select " + node.key.encode() + b"\n")
            operator.wait_for(b"Edit expression")
            attrs = termios.tcgetattr(operator.master)
            operator.write(b"edit\n")
            operator.wait_for(b"New: {brief}")
            assert termios.tcgetattr(operator.master) == attrs
            temp = Path((root / "opened").read_text())
            assert not temp.is_relative_to(root)
            assert not temp.parent.exists()
            operator.write(b"quit\n")
            assert operator.finish() == 0
        assert proc.poll() is None
        assert requests(root) == calls
        assert _tree_bytes(run) == before
        assert b'New: {brief}' not in (root / "live.orc").read_bytes()


@pytest.mark.parametrize("loss", ["companion", "writer"])
def test_focused_expression_loses_authority(tmp_path, monkeypatch, loss):
    args = _active(tmp_path, monkeypatch)
    with launch(tmp_path, *args) as proc:
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        node = next(n for n in project(run, workspace=tmp_path).nodes if n.selected_bytes == b'"{brief}"')
        reader, writer = os.pipe()
        try:
            navigator = join.Navigator(run, tmp_path, None, reader)
            navigator.refresh(force=True)
            navigator.dispatch("expressions")
            navigator.dispatch("select " + node.key)
            assert navigator.displayed_focus == node.key
            if loss == "companion":
                next(run.glob("edits.*.json")).unlink()
            else:
                proc.kill()
                proc.wait(timeout=3)
            navigator.dispatch("edit")
            assert not (tmp_path / "opened").exists()
            assert navigator.focus is None
            assert any(n.kind == "attempt" for n in navigator.view.nodes)
            assert not any(n.edit_origin for n in navigator.view.nodes)
            navigator.refresh(force=True)
        finally:
            os.close(reader)
            os.close(writer)


@pytest.mark.parametrize("flags", [(), ("--editable", "--no-chat")])
def test_inspection_only_with_no_snapshot_or_input_rights(tmp_path, monkeypatch, flags):
    _active(tmp_path, monkeypatch)
    with launch(tmp_path, *ARGS, *flags):
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        with joined(tmp_path, run) as operator:
            operator.wait_for(b"> ")
            operator.write(b"expressions\nedit\nquit\n")
            assert operator.finish() == 0
            assert b"--accept-changes" in operator.output
            assert b"Edit expression" not in operator.output
        assert not (tmp_path / "opened").exists()


@pytest.mark.parametrize("transition", ["list", "revoked", "expressions"])
def test_queued_selection_cannot_cross_views(tmp_path, monkeypatch, transition):
    args = _active(tmp_path, monkeypatch)
    with launch(tmp_path, *args):
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        view = project(run, workspace=tmp_path)
        private = next(n.key for n in view.nodes if n.selected_bytes == b'"{brief}"')
        ordinary = next(n.key for n in view.nodes if n.kind == "attempt")
        reader, writer = os.pipe()
        try:
            navigator = join.Navigator(run, tmp_path, None, reader)
            navigator.refresh(force=True)
            old, new = ordinary, private
            if transition != "expressions":
                navigator.dispatch("expressions")
                old, new = private, ordinary
            navigator.dispatch("select " + old)
            assert navigator.displayed_focus == old
            os.write(writer, b"queued")
            if transition == "revoked":
                next(run.glob("edits.*.json")).unlink()
                navigator.refresh()
            else:
                navigator.dispatch(transition)
            os.read(reader, 6)
            with pytest.raises(join.SelectionError):
                navigator.dispatch("select " + old)
            navigator.refresh(force=True)
            assert navigator.focus is None
            navigator.dispatch("select " + new)
            assert navigator.displayed_focus == new
            assert bool(navigator.owner) == (new == private)
        finally:
            os.close(reader)
            os.close(writer)


def test_preview_preserves_reviewer_evidence_paths(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer_cli import cli, memo
    from tests.workflow_evaluated_timing_helpers import CHECK, install

    install(tmp_path, monkeypatch, [True])
    guard = CHECK.replace("((path guide))", "(guide)")
    (tmp_path / "live.orc").write_text(f"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule live) (import std/timing :only (when-ready)) (export run)
        (defpath Guide :kind relpath :under "out/public" :must-exist false)
        (defworkflow run ((guide Guide) (other Guide)) -> Bool
          (let* ((reviewer (agent pi :model "gpt-6-luna" :effort "low")))
            (when-ready {guard} false))))""")
    (tmp_path / "providers.json").write_text('{"pi":"pi"}')
    (tmp_path / "out/public/other").write_text("other")
    result = cli(tmp_path, "run", "live.orc", "--source-root", ".", "--editable", "--no-chat",
                 "--input", "guide=out/public/guide", "--input", "other=out/public/other")
    assert result.returncode == 0, result.stderr
    run, _ = memo(tmp_path)
    launches = (tmp_path / "pi-launches.jsonl").read_bytes()
    with _inspection(run, tmp_path, edits=True) as (capture, view):
        evidence = next(n for n in view.nodes if n.selected_bytes == b"guide")
        with pytest.raises(ValueError):
            live_source.preview(capture, tmp_path, evidence, b"other")
        prompt = next(n for n in view.nodes if n.selected_bytes == b'"Ready?"')
        assert not live_source.preview(capture, tmp_path, prompt, b'"Check again?"').source_only
    assert (tmp_path / "pi-launches.jsonl").read_bytes() == launches


def test_guard_authority_allows_prompt_text_inside_body(tmp_path):
    from tests.test_workflow_lisp_timing import GUARD, compile_timing

    body = GUARD.replace("(publish (build-docs))", '(author "draft")')
    before = compile_timing(tmp_path / "before", body, result="String")
    after = compile_timing(tmp_path / "after", body.replace('"draft"', '"revise"'), result="String")
    assert before.digest != after.digest
    assert live_source._execution_policy(before) == live_source._execution_policy(after)


def test_indirect_policy_change_refused(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, '(let* ((model "gpt-6-luna")) ' + DIRECT.replace('"gpt-6-luna"', 'model') + ')')
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path, *ARGS, "--editable"):
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        with _inspection(run, tmp_path, edits=True) as (capture, view):
            model = next(n for n in view.nodes if n.selected_bytes == b'"gpt-6-luna"')
            with pytest.raises(ValueError):
                live_source.preview(capture, tmp_path, model, b'"gpt-6.3-astra"')
            template = next(n for n in view.nodes if n.selected_bytes == b'"{brief}"')
            assert not live_source.preview(capture, tmp_path, template, b'"New {brief}"').source_only


def test_source_only_diff_export(tmp_path, monkeypatch, capsys):
    args = _active(tmp_path, monkeypatch)
    source = tmp_path / "live.orc"
    source.write_text(source.read_text().replace("(defmodule", "; \x1b[2J\n  (defmodule"))
    (tmp_path / "original").write_text(WORK)
    (tmp_path / "saved").write_text(WORK.replace(":prompt", "\n      :prompt"))
    with launch(tmp_path, *args):
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        node = next(n for n in project(run, workspace=tmp_path).nodes if n.selected_bytes == WORK.encode())
        before = _tree_bytes(run)
        reader, writer = os.pipe()
        try:
            navigator = join.Navigator(run, tmp_path, None, reader)
            navigator.dispatch("expressions")
            navigator.dispatch("select " + node.key)
            navigator.dispatch("edit")
            assert navigator.preview.source_only
            capsys.readouterr()
            navigator.dispatch("export")
            output = capsys.readouterr().out
            assert "--- " in output and "+++ " in output
            assert "\x1b" not in output
            assert _tree_bytes(run) == before
        finally:
            os.close(reader)
            os.close(writer)


def test_companion_removed_inside_editor(tmp_path, monkeypatch):
    args = _active(tmp_path, monkeypatch)
    with launch(tmp_path, *args):
        run = run_dir(tmp_path)
        poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        node = next(n for n in project(run, workspace=tmp_path).nodes if n.selected_bytes == b'"{brief}"')
        script = tmp_path / "local editor"
        companion = next(run.glob("edits.*.json"))
        script.write_text(script.read_text().replace("sys.exit(", f"Path({str(companion)!r}).unlink()\nsys.exit("))
        reader, writer = os.pipe()
        try:
            navigator = join.Navigator(run, tmp_path, None, reader)
            navigator.dispatch("expressions")
            navigator.dispatch("select " + node.key)
            navigator.dispatch("edit")
            assert (tmp_path / "opened").exists()
            assert navigator.preview is None
            assert navigator.focus is None
            assert any(n.kind == "attempt" for n in navigator.view.nodes)
        finally:
            os.close(reader)
            os.close(writer)
