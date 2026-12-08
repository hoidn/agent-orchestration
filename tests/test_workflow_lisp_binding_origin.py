"""`BindingIdentity.origin`: where a binder is written, recorded and not compared.

Source: `docs/plans/2026-12-08-binding-identity-module-and-expansion-design.md`, Task 1. `origin` holds the binder
node's source file and, per macro expansion, the expanding module and the expansion id (`binder_origin`). Equality,
hash and semantic walks ignore it, so no program changes; the backlog module pins digests of programs whose binders
differ only in `origin` (`binder-origin-*` in `MAIN_DIGESTS`).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import prepare_closed_program_bundle
from orchestrator.workflow_lisp.closed.command_templates import CommandScopeContext
from orchestrator.workflow_lisp.expressions import IfExpr, LiteralExpr, NameExpr
from orchestrator.workflow_lisp.procedure_typecheck import _semantic_identity
from orchestrator.workflow_lisp.spans import SourcePosition, SourceSpan
from orchestrator.workflow_lisp.typecheck_proofs import BindingIdentity, PossibleVariants
from orchestrator.workflow_lisp.wcc.elaborate import _arm_binding_identity
from orchestrator.workflow_lisp.wcc.model import WccNameAtom, WccNodeMetadata
from tests.test_workflow_lisp_defect_backlog import ADD, AP, ROWS, U, _install, module

# `mac2`'s macro `wl2` calls `mac`'s `wl`, which binds the arm `a`; `m::p` and `lib::p` both use `wl2`, so each
# module's pass numbers its expansion of `wl` `m0002` and the arm binders are spelled `%macro__wl__m0002__a`.
WL = ("(defmacro wl (v h w) (match (variant U A :n v) ((A a) (let-proc ((g ((x Int)) -> Int (+ x a.n))) "
      "(+ a.n (h (proc-ref g) w)))) ((B zz) 0)))")
NESTED_MACRO = {
    "m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (W.wl2 k L.p 40))",
                    head="(import lib :as L) (import mac2 :as W) (import mac :as M) (export run)"),
    "lib.orc": module("() -> Int 1", U, "(defproc snd ((g2 ProcRef[Int -> Int]) (v Int)) -> Int v)",
                      "(defproc p ((f ProcRef[Int -> Int]) (k Int)) -> Int (W.wl2 k snd (f 10)))", name="lib",
                      head="(import mac2 :as W) (import mac :as M) (export U p run)"),
    "mac.orc": module("() -> Int 1", U, WL, name="mac", head="(export U wl run)"),
    "mac2.orc": module("() -> Int 1", "(defmacro wl2 (v h w) (mac/wl v h w))", name="mac2",
                       head="(import mac :as M) (export wl2 run)"),
}

# A local whose parameter has no type, completed at its one consumer call (`_prepare_local_hook_call`), made by a
# macro of `lib` from the caller's parameter name and body.
UNTYPED_LOCAL = {
    "m.orc": module("() -> Int (outer 2)", AP, ADD, "(defproc outer ((k Int)) -> Int (L.mkh x (let* ((r (bind-proc "
                    "(proc-ref add) :n x))) (r 1)) apply1 5))", head="(import lib :as L) (export run)"),
    "lib.orc": module("() -> Int 1", "(defmacro mkh (p body h v) (let-proc ((g (p) body)) (h (proc-ref g) v)))",
                      name="lib", head="(export mkh run)"),
}
# Each binder kind written by a macro of `lib`, its value `v` from the caller: (binding form, `BindingIdentity.kind`,
# the file of the node its origin is taken from). A `let*` binder takes the right-hand side, the caller's text.
KINDS = {
    "let": ("(let* ((a v)) (+ a 0))", "let", "m.orc"),
    "arm": ("(match (variant U A :n v) ((A a) (+ a.n 0)) ((B w) 0))", "arm", "lib.orc"),
    "loop": ("(loop/recur ((a v)) :max 2 (done (+ a 0)))", "loop", "lib.orc"),
    "fn": ("(loop/recur :max 2 :state v (fn (a) (done (+ a 0))))", "loop", "lib.orc"),
    "map": ("(list/length (list/map ((a (list v))) (+ a 0)))", "list-map", "lib.orc"),
    "map-effect": ("(list/length (list/map-effect ((a (list v))) :max 1 (+ a 0)))", "map-effect", "lib.orc"),
}


def _identities(value, seen: set[int]):
    """Every `BindingIdentity` reachable from `value` through dataclass fields and containers."""
    if id(value) in seen or isinstance(value, (str, int, float, bool, type(None))):
        return
    seen.add(id(value))
    if isinstance(value, BindingIdentity):
        yield value
    elif dataclasses.is_dataclass(value):
        for item in dataclasses.fields(value):
            yield from _identities(getattr(value, item.name), seen)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _identities(key, seen)
            yield from _identities(item, seen)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            yield from _identities(item, seen)


def _binders(root: Path, files: dict[str, str], name: str, kinds: set[str]) -> list[tuple[BindingIdentity, tuple]]:
    """(identity, origin with paths relative to `root`) of each binder `name` of `kinds` in the typed program."""
    entry = _install(root, files)
    typed = prepare_closed_program_bundle(FrontendBuildRequest(
        source_path=entry, source_roots=(root,), entry_workflow="m::run",
        command_boundaries_path=root / "commands.json", workspace_root=root)).typed_program
    seen: set[int] = set()
    found = [identity for definition in (*typed.procedures.values(), *typed.workflows.values())
             for identity in _identities(definition, seen) if identity.name == name and identity.kind in kinds]
    relative = lambda path: Path(path).relative_to(root).as_posix()  # noqa: E731
    return [(identity, (relative(identity.origin[0]), tuple((relative(module_path), expansion)
                                                            for module_path, expansion in identity.origin[1])))
            for identity in found]


def test_arm_binders_of_same_named_procedures_in_two_files_are_equal_and_differ_in_origin(tmp_path):
    binders = _binders(tmp_path, ROWS["binder-origin-same-named-files"].source, "a", {"arm"})
    assert ({identity for identity, _ in binders}, {origin for _, origin in binders}) == (
        {BindingIdentity(path=("workflow-lisp", "defproc", "p"), kind="arm", name="a")},
        {("m.orc", ()), ("x/m.orc", ())})


@pytest.mark.parametrize("files", [ROWS["binder-origin-local-from-other-module-macro"].source, UNTYPED_LOCAL],
                         ids=["typed", "untyped"])
def test_a_local_parameter_and_its_root_twin_share_one_origin(tmp_path, files):
    # The local's parameter name and body come from the caller; its binding form from `lib`'s macro template.
    binders = [(identity, origin) for identity, origin in _binders(tmp_path, files, "x", {"param", "root"})
               if identity.path == ("workflow-lisp", "defproc", "outer")]  # not `add`'s own parameter `x`
    assert ({identity.kind for identity, _ in binders}, {origin for _, origin in binders}) == (
        {"param", "root"}, {("m.orc", (("m.orc", "m0001"),))})


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_each_binder_kind_takes_its_origin_from_its_node(tmp_path, kind):
    form, identity_kind, written_in = KINDS[kind]
    files = {"m.orc": module("() -> Int (p 7)", U, "(defproc p ((k Int)) -> Int (L.mk k))",
                             head="(import lib :as L) (export run)"),
             "lib.orc": module("() -> Int 1", U, f"(defmacro mk (v) {form})", name="lib", head="(export U mk run)")}
    binders = _binders(tmp_path, files, "%macro__mk__m0001__a", {identity_kind})
    assert {origin for _, origin in binders} == {(written_in, (("m.orc", "m0001"),))}


def test_nested_macro_binders_of_two_modules_differ_in_their_expanding_module(tmp_path):
    binders = _binders(tmp_path, NESTED_MACRO, "%macro__wl__m0002__a", {"arm"})
    assert ({identity for identity, _ in binders}, {origin for _, origin in binders}) == (
        {BindingIdentity(path=("workflow-lisp", "defproc", "p"), kind="arm", name="%macro__wl__m0002__a")},
        {("mac.orc", (("m.orc", "m0002"),)), ("mac.orc", (("lib.orc", "m0002"),))})


def test_source_site_manifest_prints_identities_without_origin():
    # `origin` holds absolute paths; the manifest prints `owner` (`asdict` ignores field metadata) and no `origin`.
    from tests.test_workflow_lisp_source_sites import fixture

    manifest = fixture("shadowing", "shadowing::run")[1]
    assert {tuple(sorted(row["identity"])) for site in manifest["sites"].values() for row in site["bindings"]
            if isinstance(row["identity"], dict)} == {("kind", "name", "ordinal", "owner", "path")}


def test_semantic_identity_of_a_proof_context_ignores_origin():
    # A proof context is walked by `_semantic_identity`; without `semantic_identity_omit` on `origin`, two `if` forms
    # whose facts are keyed by binders of two directories would get two identities.
    span = SourceSpan(SourcePosition("m.orc", 1, 1, 0), SourcePosition("m.orc", 1, 2, 1))
    literal = lambda value: LiteralExpr(literal_kind="int", value=value, span=span, form_path=("p",))  # noqa: E731
    forms = [IfExpr(condition_expr=NameExpr(name="c", span=span, form_path=("p",)), then_expr=literal(1),
                    else_expr=literal(2), span=span, form_path=("p",),
                    true_proof_context={BindingIdentity(path=("p",), kind="arm", name="a", origin=(path, ())):
                                        PossibleVariants("U", frozenset({"A"}))})
             for path in ("/one/m.orc", "/two/m.orc")]
    assert len({_semantic_identity(form) for form in forms}) == 1


# Two arm binders of same-named procedures in two modules: equal identities that differ only in `origin` (Task 2's
# lookups compare it by hand until Task 3 compares it everywhere).
M_ARM, LIB_ARM = (BindingIdentity(path=("workflow-lisp", "defproc", "p"), kind="arm", name="a", origin=(path, ()))
                  for path in ("/d/m.orc", "/d/lib.orc"))


def _read(identity):
    metadata = WccNodeMetadata(node_id="n", type_ref=None, scope_id="s", source_span=None, form_path=(),
                               binding_identity=identity)
    return WccNameAtom(metadata=metadata, name="a", is_capture_read=True)


def test_a_scope_row_is_a_capture_binder_only_of_its_own_origin():
    row = ("key", LIB_ARM, "U.A", "value", "operand")
    context = CommandScopeContext(control=None, values={}, operands={}, demands={}, owner="wcc", scope_rows=(row,))
    assert (context._capture_row(M_ARM, "U.A"), context._capture_row(LIB_ARM, "U.A")) == (None, row)


def test_an_arm_gets_its_identity_back_only_for_a_read_of_its_own_origin():
    arm = SimpleNamespace(binding_identity=None, scope_identity=LIB_ARM)
    assert (_arm_binding_identity(arm, (_read(M_ARM),)), _arm_binding_identity(arm, (_read(LIB_ARM),))) == (
        None, LIB_ARM)
