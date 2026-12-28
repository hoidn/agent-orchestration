"""Authored edit selections through the real frontend and retained closed build."""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import stat

import pytest

from orchestrator.workflow.evaluated import live_source
from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.workspace_files import WorkspaceFiles
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from orchestrator.workflow_lisp import source_sites
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from tests.test_live_source import _launch, _sources
from tests.test_workflow_lisp_source_sites import (
    EXAMPLES, FIXTURES, compile_source, example, inlined_procedure, shared_procedure,
)


def _index(result, root, name):
    return source_sites.build_edit_origin_index(result, root=root, files=[Path(name)])


def _rows(index, token):
    return [row for row in index.rows if index.slice(row) == token]


def _one(index, token):
    (row,) = _rows(index, token)
    assert index.editable(row)
    return row


def _compile(root, raw):
    path = root / "app.orc"
    path.write_bytes(raw)
    shutil.copy(FIXTURES / "providers.json", root)
    built = compile_source(path, "app::run", root=root, externs=root)
    return built, _index(built, root, path.name)


def test_edit_origins():
    built, manifest = shared_procedure()
    before = built.program.artifact()
    pre_index = {owner: [(node.metadata.node_id, node.metadata.binding_identity)
                         for node in source_sites.wcc_value_nodes(body)]
                 for owner, body in source_sites.owner_wcc_bodies(built).items()}
    index = _index(built, FIXTURES, "shared_procedure.orc")
    for token, owner in [(b'"fixed topic"', "right"), (b'""', "run")]:
        (use,) = index.uses(_one(index, token))
        assert (use.owner, use.site) == (f"workflow:shared_procedure::{owner}", None)
    assert not any(site["kind"] == "literal" for site in manifest["sites"].values())
    call = _one(index, b'(consult "fixed topic")')
    assert not _rows(index, b"consult")
    assert index.uses(call)[0].site is None
    template = _one(index, b'"Write one sentence about {topic}."')
    assert [(u.owner, u.site) for u in index.uses(template)] == list(built.program.sites)
    unused = next(row for row in index.rows if row.owner.endswith("::unused") and row.kind == "provider-call")
    assert not index.uses(unused)
    assert index.program_digest == built.program.digest
    assert before == built.program.artifact()
    assert pre_index == {owner: [(node.metadata.node_id, node.metadata.binding_identity)
                                for node in source_sites.wcc_value_nodes(body)]
                         for owner, body in source_sites.owner_wcc_bodies(built).items()}
    assert manifest == source_sites.build_manifest(built, root=FIXTURES, files=[Path("shared_procedure.orc")])


def test_inlined_literals_and_compounds_resolve_to_their_definitions():
    built, _ = inlined_procedure()
    index = _index(built, FIXTURES, "inlined_procedure.orc")
    for token, owner in [(b"0", "label"), (b"1", "bump"), (b"(+ value 1)", "bump"),
                         (b"(record Draft :topic topic :rounds 0)", "label"),
                         (b"(label topic)", "run"), (b"(bump draft.rounds)", "run")]:
        row = _one(index, token)
        assert row.owner.endswith("::" + owner)
        (use,) = index.uses(row)
        assert use.owner == "workflow:inlined_procedure::run" and use.site is None


def test_one_source_owns_every_specialized_perform():
    built, _ = example("improve_experiment_proposal", "improve_experiment_proposal::run-experiment")
    index = _index(built, EXAMPLES, "improve_experiment_proposal.orc")
    expected = {(owner, site) for owner, site, (_, line, _) in source_sites.closed_perform_rows(built.program)
                if line == 40}
    (row,) = [r for r in index.rows if index.slice(r).startswith(b"(command-result launch_experiment")]
    assert row.owner == "procedure:improve_experiment_proposal::execute"
    assert {(use.owner, use.site) for use in index.uses(row)} == expected
    assert len(index.uses(row)) == len(expected) == 3
    assert not _rows(index, b"prompts.proposal.review")
    assert not _rows(index, b"launch_experiment")
    assert not _rows(index, b"review-proposal")
    for name in ("review-proposal", "revise-proposal"):
        provider = b"providers.proposal." + name.split("-")[0].encode()
        (local,) = [r for r in index.rows if r.kind == "provider-call" and provider in index.slice(r)]
        (use,) = index.uses(local)
        assert (use.owner, use.site) in built.program.sites
        assert name in use.owner and local.owner == "workflow:improve_experiment_proposal::run-experiment"
    assert len(index.uses(_one(index, b'(list (record Parameter :name "seed" :value 0))'))) == 1
    assert len(index.uses(_one(index, b'"--outcome"'))) == 3


def test_imported_calls_and_unused_prompts_are_bound_to_their_module(tmp_path):
    module = tmp_path / "lib.orc"
    module.write_text("""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule lib) (export add)
      (defprompt spare (:fills) -> String "hidden")
      (defproc bump ((x Int)) -> Int (+ x 1))
      (defproc add ((x Int)) -> Int (bump x)))""")
    built, _ = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (import lib :only (add)) (export run)
      (defworkflow run () -> Int (add 3)))""")
    index = _index(built, tmp_path, "lib.orc")
    call = _one(index, b"(bump x)")
    assert call.owner == "procedure:lib::add" and call.callee == "lib::bump"
    assert len(index.uses(call)) == 1
    prompt = _one(index, b'"hidden"')
    assert prompt.owner == "prompt:lib::spare" and not index.uses(prompt)


def test_duplicate_literals_at_the_same_normalized_position(tmp_path):
    raw = ('(workflow-lisp (:language "0.1") (:target-dsl "2.41")\r\n'
           ' (defmodule app) (export run)\r; café 🌱\r\n'
           ' (defun bump ((n Int)) -> Int (+ (+ n 1) 1))\r'
           ' (defworkflow run () -> Int (+ (bump 1) (bump 1))))').encode()
    built, index = _compile(tmp_path, raw)
    literals = _rows(index, b"1")
    assert len(literals) == 4
    assert len({row.form_path for row in literals}) == 4
    body = raw.index(b"(defun")
    expected = [i for i, byte in enumerate(raw[body:], start=body) if byte == ord("1")]
    assert [row.start for row in literals] == expected
    assert all(raw[row.start:row.end] == b"1" for row in literals)
    assert [len(index.uses(row)) for row in literals] == [2, 2, 1, 1]
    for row in literals[:2]:
        assert len({use.path for use in index.uses(row)}) == 2
    assert len(_rows(index, b"(bump 1)")) == 2
    assert index.program_digest == built.program.digest


def test_edit_origin_exclusions(tmp_path):
    raw = b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (export run)
      (defmacro twice (n) (+ n (+ n 7)))
      (defworkflow run () -> Int (let* ((bound 7)) (+ bound (twice 7)))))"""
    _, index = _compile(tmp_path, raw)
    for token in [b'"2.41"', b"app", b"run", b"Int", b"(n)", b"twice", b"(bound 7)", b"(export run)"]:
        assert not _rows(index, token)
    assert len(_rows(index, b"bound")) == 1
    assert len(index.uses(_one(index, b"(twice 7)"))) == 1
    assert len(index.uses(_one(index, b"(let* ((bound 7)) (+ bound (twice 7)))"))) == 1
    values = _rows(index, b"7")
    assert [row.start for row in values] == [raw.index(b"7", raw.index(b"bound")), raw.rindex(b"7")]
    assert [len(index.uses(row)) for row in values] == [1, 2]
    assert not _rows(index, b"(+ n 7)")
    assert not _rows(index, b"(+ n (+ n 7))")


def test_macro_argument_used_as_a_binder_has_no_edit_target(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (export run)
      (defmacro mixed (name) (let* ((name 3)) (+ name name)))
      (defworkflow run () -> Int (mixed x)))""")
    assert not _rows(index, b"x")
    assert len(index.uses(_one(index, b"(mixed x)"))) == 1


def test_nested_macro_and_helper_roots_are_counted_once_per_copy(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (export run)
      (defmacro twice (n) (+ n n))
      (defmacro wrap (n) (twice n))
      (defun bump ((n Int)) -> Int (+ n (wrap 1)))
      (defun outer ((n Int)) -> Int (+ (bump n) (bump n)))
      (defworkflow run () -> Int (outer 1)))""")
    assert len(index.uses(_one(index, b"(outer 1)"))) == 1
    assert [len(index.uses(row)) for row in _rows(index, b"(bump n)")] == [1, 1]
    assert len(index.uses(_one(index, b"(wrap 1)"))) == 2
    assert [len(index.uses(row)) for row in _rows(index, b"1")] == [4, 1]
    assert not _rows(index, b"(twice n)")


def test_macro_root_is_counted_even_when_a_name_or_inline_template(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (export run)
      (defmacro same (n) n)
      (defworkflow run ((x String)) -> String
        (let* ((a (same x))) (providers.writer (same "a")))))""")
    assert [use.site for use in index.uses(_one(index, b"(same x)"))] == [None]
    assert [use.site for use in index.uses(_one(index, b'(same "a")'))] == ["#1"]
    assert [use.site for use in index.uses(_one(index, b'"a"'))] == ["#1"]


def test_inline_template_is_a_distinct_authored_token(tmp_path):
    raw = ('(workflow-lisp (:language "0.1") (:target-dsl "2.41")\r'
           ' (defmodule app) (export run)\r\n; 😀\r'
           ' (defworkflow run () -> String (providers.writer "café\\n🌱"))'
           ')').encode()
    built, index = _compile(tmp_path, raw)
    token = '"café\\n🌱"'.encode()
    row = _one(index, token)
    assert raw[row.start:row.end] == token
    assert [(u.owner, u.site) for u in index.uses(row)] == list(built.program.sites)


def test_macro_around_helper_anchors_only_the_replacement(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule app) (export run) (defmacro same (n) n)
        (defun bump ((n Int)) -> Int (+ n 1))
        (defworkflow run () -> Int (same (bump 2))))""")
    for token in (b"(same (bump 2))", b"(bump 2)", b"1", b"2"):
        assert len(index.uses(_one(index, token))) == 1


def test_timing_alias_is_not_an_authored_reference(tmp_path):
    from tests.test_workflow_lisp_live import PROVIDERS
    from tests.test_workflow_lisp_timing import DECLARATIONS, GUARD

    path = tmp_path / "app.orc"
    path.write_text(f"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule app) (import std/timing :only (when-ready VisitOutcome)) (export run)
      {DECLARATIONS}
      (defworkflow run ((guide Guide)) -> Bool (let* ((reviewer (agent provider))) {GUARD})))""")
    (tmp_path / "providers.json").write_text(json.dumps(PROVIDERS))
    built = compile_source(path, "app::run", root=tmp_path, externs=tmp_path)
    index = _index(built, tmp_path, path.name)
    (use,) = index.uses(_one(index, b"guide"))
    assert json.loads(use.binding)["kind"] == "root"


def test_enum_member_is_one_pure_expression(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule app) (export run) (defenum Choice yes no)
        (defworkflow run () -> Choice (let* ((value Choice.yes)) value)))""")
    (use,) = index.uses(_one(index, b"Choice.yes"))
    assert use.site is None and not _rows(index, b"yes")


@pytest.mark.parametrize("body, expected", [
    ("x", ["root"]),
    ("(+ x (let* ((x 2)) (+ x x)))", ["root", "let", "let"]),
])
def test_name_uses_retain_the_checked_lexical_binding(tmp_path, body, expected):
    built, index = _compile(tmp_path, f"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule app) (export run) (defworkflow run ((x Int)) -> Int {body}))""".encode())
    bindings = [json.loads(index.uses(row)[0].binding) for row in _rows(index, b"x")]
    assert [binding["kind"] for binding in bindings] == expected
    assert bindings[0] == source_sites._identity(built.typed_program.entry.typed_body.binding_environment["x"])
    if len(bindings) > 1:
        assert bindings[0] != bindings[1] == bindings[2]


def test_decimal_exponents_are_authored_float_tokens(tmp_path):
    _, index = _compile(tmp_path, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule app) (export run) (defworkflow run () -> Float 1e2))""")
    assert len(index.uses(_one(index, b"1e2"))) == 1


def test_generated_python_sources_are_excluded(tmp_path):
    root = tmp_path / ".orchestrate/python"
    root.mkdir(parents=True)
    _, index = _compile(root, b"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule app) (export run) (defworkflow run () -> Int 7))""")
    assert not index.rows


def test_companion_is_private_and_verified_against_pinned_rebuild(tmp_path):
    files = _sources(tmp_path)
    run = _launch(tmp_path, "--editable")
    authority = load_run_authority(run)
    bundle = authority.source_bundle
    reader = WorkspaceFiles(run)
    index = live_source.read_edit_index(reader, bundle, authority.program)
    assert index is not None
    assert all(Path(row.file) in bundle.editable and row.revision == bundle.revision for row in index.rows)
    assert {Path(row.file) for row in index.rows} == bundle.editable
    row = _one(index, b"1")
    assert Path(row.file) == files["module"]
    assert _one(index, b"(step (call selected-run))").owner.endswith("::run")
    assert _one(index, b"(call selected-run)").owner.endswith("::run")
    artifact = run / live_source.edit_index_name(bundle.revision, authority.program.digest)
    assert stat.S_IMODE(artifact.stat().st_mode) == 0o600
    request = FrontendBuildRequest(source_path=files["source"], workspace_root=tmp_path,
                                   source_roots=(files["source_root"],), imported_workflow_bundles_path=files["imports"])
    files["module"].unlink()
    fresh = live_source.rebuild(request, bundle)
    assert live_source.verify_edit_index(reader, bundle, fresh, row) == index
    original = artifact.read_bytes()
    artifact.unlink()
    assert live_source.read_edit_index(reader, bundle, authority.program) is None
    assert live_source.verify_edit_index(reader, bundle, fresh, row) == index
    assert artifact.read_bytes() == original
    payload = json.loads(original)
    with pytest.raises(live_source.RunAuthorityError):
        live_source.verify_edit_index(reader, bundle, fresh, replace(row, owner="workflow:forged"))
    payload["rows"].pop()
    artifact.write_bytes(canonical_json_bytes(payload))
    with pytest.raises(live_source.RunAuthorityError):
        live_source.read_edit_index(reader, bundle, authority.program)
    payload.pop("digest")
    artifact.write_bytes(canonical_json_bytes({**payload, "digest": canonical_sha256(payload)}))
    with pytest.raises(live_source.RunAuthorityError):
        live_source.verify_edit_index(reader, bundle, fresh, row)
    assert load_run_authority(run).program.digest == authority.program.digest
