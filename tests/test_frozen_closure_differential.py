"""Generated differential for the manifest key `frozen` (design `docs/design/attested_runs.md`, F2): every generated
program whose manifest lacks the key builds as it did before the key existed, and adding the key to a row with a
closure changes that row of the closed program and nothing else.

Cases cross three sources (a command used once, used in a loop, and a manifest row no source uses beside it), the
flat manifest and the `workflow-command-boundaries.v1` envelope, four closures (a file, a directory, an absolute
path, none), and `must_not_repeat` off and on; two more cases build an imported module whose configuration has a
command row of its own. `tests/fixtures/frozen_closure_differential_main.json` holds each keyless case's outcome
(`["builds", program digest, SHA-256 of the closed program bytes with the scratch directory spelled ROOT]` or
`["refused", codes...]`), written by this module's `__main__` from an export of the base, never by hand:

    git archive BASE | tar -x -C EXPORT
    cd EXPORT && PYTHONPATH=EXPORT python -B TREE/tests/test_frozen_closure_differential.py --record \\
        TREE/tests/fixtures/frozen_closure_differential_main.json SCRATCH
"""

from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path

from orchestrator.contracts.closed_program.targets import CURRENT_TARGET_DSL_VERSION

SOURCES = {
    "once": "(defworkflow run () -> Int (command-result c :argv (\"python\" \"c.py\") :returns Int))",
    "loop": ("(defworkflow run () -> Int (loop/recur ((n 0)) :max 3 :on-exhausted n"
             " (let* ((v (command-result c :argv (\"python\" \"c.py\") :returns Int)))"
             " (if (> v n) (done v) (continue (+ n 1))))))"),
}
CLOSURES = {"file": ["c.py"], "directory": ["lib"], "absolute": ["/usr/bin/env"], "none": []}
SHAPES = ("flat", "envelope")
FIXTURE = Path(__file__).parent / "fixtures" / "frozen_closure_differential_main.json"


def _source(body: str) -> str:
    return f'(workflow-lisp (:language "0.1") (:target-dsl "{CURRENT_TARGET_DSL_VERSION}")\n  (defmodule m) (export run)\n  {body})\n'


def _manifest(shape: str, closure: list[str], repeat: bool, unused: bool, frozen: bool) -> dict:
    row = {"stable_command": ["python", "c.py"], **({"must_not_repeat": True} if repeat else {}),
           **({"frozen": True} if frozen else {})}
    other = {"stable_command": ["python", "u.py"], "closure": ["u.py"]}
    if shape == "flat":
        rows = {"c": {**row, "closure": closure}}
        return {**rows, **({"u": other} if unused else {})}
    shared, local = closure[:1], closure[1:]
    return {"$schema": "workflow-command-boundaries.v1", "shared_closure": shared,
            "commands": {"c": {**row, "closure": local}, **({"u": other} if unused else {})}}


CASES = {f"{source}-{shape}-{closure}-{'repeat' if repeat else 'rerun'}-{'unused' if unused else 'alone'}":
         (source, shape, closure, repeat, unused)
         for source, shape, closure, repeat, unused in itertools.product(SOURCES, SHAPES, CLOSURES, (False, True),
                                                                         (False, True))}


def _outcome(program, root: Path) -> list:
    text = program.artifact().replace(str(root), "ROOT")
    return ["builds", program.digest, hashlib.sha256(text.encode()).hexdigest()]


def _build(root: Path, body: str, manifest: dict):
    from orchestrator.workflow_lisp.build import FrontendBuildRequest
    from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle

    root.mkdir(parents=True)
    (root / "lib").mkdir()
    for name in ("c.py", "u.py", "lib/x.py"):
        (root / name).write_text("print(1)\n", encoding="utf-8")
    (root / "m.orc").write_text(_source(body), encoding="utf-8")
    (root / "commands.json").write_text(json.dumps(manifest), encoding="utf-8")
    return build_closed_program_bundle(FrontendBuildRequest(source_path=root / "m.orc", source_roots=(root,),
        entry_workflow="m::run", command_boundaries_path=root / "commands.json", workspace_root=root)).program


def observe(case_id: str, root: Path, *, frozen: bool = False):
    """(outcome, program or None) of the case built in `root`, which it creates."""
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError

    source, shape, closure, repeat, unused = CASES[case_id]
    try:
        program = _build(root, SOURCES[source], _manifest(shape, CLOSURES[closure], repeat, unused, frozen))
    except LispFrontendCompileError as exc:
        return ["refused", *(diagnostic.code for diagnostic in exc.diagnostics)], None
    return _outcome(program, root), program


def observe_import(root: Path, *, frozen: bool = False, consumer_frozen: bool = False):
    """The producer `p::get` has its own command row `shared`; the consumer `m::run` calls it under another binding of
    the same name. (outcome, program) of the consumer's closed program."""
    from orchestrator.contracts.closed_program.program import ClosedProgram
    from orchestrator.workflow_lisp.closed.build import build_closed_program
    from orchestrator.workflow_lisp.closed.frontend import _select_and_finalize_typed_program, compile_typed_program
    from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
    from orchestrator.workflow_lisp.workflows import ExternalToolBinding

    producer_root, consumer_root = root / "producer", root / "consumer"
    producer_root.mkdir(parents=True)
    consumer_root.mkdir()
    producer = producer_root / "p.orc"
    producer.write_text(f'(workflow-lisp (:language "0.1") (:target-dsl "{CURRENT_TARGET_DSL_VERSION}")\n  (defmodule p) (export get)\n'
                        '  (defworkflow get () -> Int (command-result shared :argv ("python" "p.py") :returns Int)))\n')
    consumer = consumer_root / "m.orc"
    consumer.write_text(f'(workflow-lisp (:language "0.1") (:target-dsl "{CURRENT_TARGET_DSL_VERSION}")\n  (defmodule m) (export run)\n'
                        '  (defworkflow run () -> Int (call dep)))\n')
    binding = {"name": "shared", "stable_command": ("python", "p.py"), "closure": ("p.py",),
               **({"frozen": True} if frozen else {})}
    built = compile_stage3_entrypoint(producer, entry_workflow="p::get", source_roots=(producer_root,),
        validate_shared=True, workspace_root=producer_root,
        command_boundaries={"shared": ExternalToolBinding(**binding)})
    typed = compile_typed_program(consumer, entry_workflow="m::run", source_roots=(consumer_root,),
        command_boundaries={"shared": ExternalToolBinding(name="shared", stable_command=("python", "m.py"),
                                                          closure=("m.py",), **({"frozen": True} if consumer_frozen else {}))},
        imported_programs={"dep": _select_and_finalize_typed_program(built.entry_result, entry_path=producer,
                                                                    entry_workflow="p::get")},
        workspace_root=consumer_root)
    program = ClosedProgram.from_artifact(build_closed_program(typed).artifact())
    return _outcome(program, root), program


def _without_frozen(program, root: Path) -> dict:
    tree = json.loads(program.artifact().replace(str(root), "ROOT"))
    for scope in (tree["configuration"], *tree["configuration"]["imports"].values()):
        for row in scope["commands"].values():
            row.pop("frozen", None)
    return tree


def _imports_without_keys(tree: dict) -> dict:
    """Import configurations are keyed by the digest of their row, which the key changes: compare them by value."""
    return {**tree, "configuration": {**tree["configuration"],
                                      "imports": sorted(tree["configuration"]["imports"].values(), key=json.dumps)}}


def _defs_by_key(tree: dict) -> dict:
    """Definitions name their configuration by its digest: drop that reference, which the key moves."""
    definitions = {name: {key: value for key, value in definition.items() if key != "configuration"}
                   for name, definition in tree["definitions"].items()}
    return {**_imports_without_keys(tree), "definitions": definitions}


if __name__ != "__main__":
    import pytest

    from tests.source_edits import replace_exact
    from tests.workflow_lisp_closed_program_helpers import for_240_pin

    MAIN = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_the_recorded_outcomes_cover_every_case() -> None:
        assert sorted(MAIN) == sorted([*CASES, "import"])

    def _assert_historical_artifact(program, root: Path, case_id: str) -> None:
        old = for_240_pin(program)
        assert old.artifact() == replace_exact(program.artifact(), '"target":"2.41"', '"target":"2.40"')
        assert _outcome(old, root) == MAIN[case_id]

    @pytest.mark.parametrize("case_id", sorted(CASES))
    def test_a_manifest_without_the_key_builds_as_before(tmp_path: Path, case_id: str) -> None:
        root = tmp_path / "case"
        _, program = observe(case_id, root)
        _assert_historical_artifact(program, root, case_id)

    def test_an_import_without_the_key_builds_as_before(tmp_path: Path) -> None:
        root = tmp_path / "case"
        _, program = observe_import(root)
        _assert_historical_artifact(program, root, "import")

    @pytest.mark.parametrize("case_id", sorted(CASES))
    def test_the_key_changes_its_row_and_nothing_else(tmp_path: Path, case_id: str) -> None:
        plain, plain_program = observe(case_id, tmp_path / "plain")
        keyed, keyed_program = observe(case_id, tmp_path / "keyed", frozen=True)

        if CASES[case_id][2] == "none":
            assert keyed == ["refused", "command_boundary_manifest_invalid"]
        else:
            assert (keyed_program.tree["configuration"]["commands"]["c"]["frozen"], keyed[1] != plain[1],
                    _without_frozen(keyed_program, tmp_path / "keyed")) == (
                True, True, _without_frozen(plain_program, tmp_path / "plain"))

    def test_the_key_in_an_imported_configuration_changes_that_row_and_nothing_else(tmp_path: Path) -> None:
        plain, plain_program = observe_import(tmp_path / "plain")
        keyed, keyed_program = observe_import(tmp_path / "keyed", frozen=True)

        rows = [row for scope in keyed_program.tree["configuration"]["imports"].values()
                for row in scope["commands"].values() if row.get("frozen")]
        assert (len(rows), keyed[1] != plain[1], _defs_by_key(_without_frozen(keyed_program, tmp_path / "keyed"))) == (
            1, True, _defs_by_key(_without_frozen(plain_program, tmp_path / "plain")))

    def test_the_baseline_names_an_imported_binding_by_its_configuration(tmp_path: Path) -> None:
        from orchestrator.workflow.evaluated.authority import frozen_closure_baseline

        _keyed, program = observe_import(tmp_path / "keyed", frozen=True)
        (tmp_path / "p.py").write_text("print(1)\n")
        (scope,) = program.tree["configuration"]["imports"]

        assert [(row["scope"], row["boundary"], list(row["files"]))
                for row in frozen_closure_baseline(program, tmp_path)] == [
            (scope, "shared", ['["workspace","p.py",null]'])]


    def test_an_imported_frozen_binding_is_compared_with_its_own_scope_row(tmp_path: Path) -> None:
        """Root and import both freeze a binding named `shared`, with different closures: the imported command, run,
        is compared with the import's row. Fails if the baseline lookup ignores the scope."""
        from orchestrator.workflow.evaluated.authority import publish_run_authority
        from orchestrator.workflow.evaluated.runtime import execute_pure_run

        _outcome_, program = observe_import(tmp_path / "build", frozen=True, consumer_frozen=True)
        workspace = tmp_path / "ws"
        workspace.mkdir()
        (workspace / "p.py").write_text("import os\nopen(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH'], 'w').write('7')\n")
        (workspace / "m.py").write_text("raise SystemExit(9)\n")
        recipe = {"source_roots": [], "entry_workflow": None, "provider_externs_path": None,
                  "prompt_externs_path": None, "imported_workflow_bundles_path": None, "command_boundaries_path": None,
                  "input_file": None, "input_overrides": {}}
        run_root = workspace / ".orchestrate" / "runs" / "r"
        with publish_run_authority(run_root, program, run_id="r", workflow_file="m.orc",
                                   workflow_checksum="sha256:" + "0" * 64, bound_inputs={}, resume_request=recipe,
                                   result_root=".orchestrate/runs/r", workspace=workspace) as authority:
            outcome = execute_pure_run(authority, {}, run_id="r", workspace=workspace)

        assert ([row["scope"] is None for row in authority.header["frozen_closures"]], outcome) == ([True, False], (0, 7))


if __name__ == "__main__":
    import shutil
    import sys

    _flag, out, scratch = sys.argv[1:]
    shutil.rmtree(scratch, ignore_errors=True)
    recorded = {case_id: observe(case_id, Path(scratch) / str(index))[0] for index, case_id in enumerate(CASES)}
    recorded["import"] = observe_import(Path(scratch) / "import")[0]
    Path(out).write_text(json.dumps(recorded, indent=1, sort_keys=True) + "\n", encoding="utf-8")
