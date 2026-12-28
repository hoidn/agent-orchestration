"""Task P5 of the staged-workflow authoring plan: `std/ask` and the role idiom (design §4.4, §4.7).

`std/ask` exports `ask`, a generic procedure over a `Provider`, a model, an effort, a timeout and a `Prompt[T]`.
A role is `(bind-proc (proc-ref ask) :who … :model … :effort … :timeout …)` bound by `let*` and called with a
prompt. Each program is built in process through the public build with a provider externs file naming
`providers.a` and `providers.b`; `std/ask` comes from the packaged library, with no source root of its own.
"""

from __future__ import annotations

import json
from pathlib import Path

from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from tests.test_workflow_lisp_prompt_values import specializations
from tests.workflow_lisp_closed_program_helpers import build_outcome

HEAD = '(workflow-lisp (:language "0.1") (:target-dsl "2.41")\n  (defmodule {name}) (import std/ask :only (ask)) {rest})\n'
MAIN = HEAD.format(name="m", rest='''(import lib :only (Count stage)) (export run)
  (defrecord Pair (a Int))
  (defprompt pick (:fills (q :text)) -> Pair "Pick {q}.")
  MACROS
  (defworkflow run ((model String)) -> Int
    (let* ((coding (bind-proc (proc-ref ask) :who providers.a :model model :effort "low" :timeout 60))
           (a CALL)
           (b (stage providers.b model)))
      (+ a.a b.k)))''')
LIB = HEAD.format(name="lib", rest='''(export Count stage)
  (defrecord Count (k Int))
  (defprompt tally (:fills (q :text)) -> Count "Count {q}.")
  (defproc stage ((w Provider) (model String)) -> Count
    (let* ((review (bind-proc (proc-ref ask) :who w :model model :effort "high" :timeout 30)))
      (review (tally :q "y"))))''')


def build(root: Path, call: str = '(coding (pick :q "x"))', macros: str = ""):
    (root / "m.orc").write_text(MAIN.replace("CALL", call).replace("MACROS", macros), encoding="utf-8")
    (root / "lib.orc").write_text(LIB, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.a": "codex", "providers.b": "codex"}))
    return build_closed_program_bundle(FrontendBuildRequest(
        source_path=root / "m.orc", source_roots=(root,), entry_workflow="m::run",
        provider_externs_path=root / "providers.json", workspace_root=root))


def test_ask_is_importable_and_bindable_across_modules(tmp_path):
    """Each role's calls specialize `ask` in its own module, `std/ask`, for the caller's prompt and extern."""
    assert set(specializations(build(tmp_path), module="std/ask")) == {
        "ask<m::pick@providers.a>", "ask<lib::tally@providers.b>"}


def test_macro_over_a_role_call_compiles_and_a_template_that_writes_the_call_refuses(tmp_path):
    (tmp_path / "role").mkdir()
    (tmp_path / "written").mkdir()
    over_a_role = build_outcome(lambda: build(tmp_path / "role", '(as-coder (pick :q "x"))',
                                              "(defmacro as-coder (p) (coding p))"))
    writes_the_call = build_outcome(lambda: build(tmp_path / "written", '(as-coder (pick :q "x"))',
                                                  "(defmacro as-coder (p) (provider-result providers.a :prompt p))"))

    assert (over_a_role, writes_the_call) == (("builds",), ("refused", "macro_hidden_effect"))


def test_a_single_role_preserves_both_string_modes(tmp_path):
    from orchestrator.workflow.evaluated.machine import site_nodes

    source = HEAD.format(name="m", rest='''(export run)
      (defprompt open (:fills) "Reply.")
      (defprompt exact (:fills) -> String "Reply.")
      (defworkflow run () -> String
        (let* ((asker (bind-proc (proc-ref ask) :who providers.a :model "m" :effort "low" :timeout 60))
               (first (asker (open)))
               (second (asker (exact))))
          second))''')
    (tmp_path / "m.orc").write_text(source)
    providers = tmp_path / "providers.json"
    providers.write_text(json.dumps({"providers.a": "codex"}))
    built = build_closed_program_bundle(FrontendBuildRequest(
        source_path=tmp_path / "m.orc", source_roots=(tmp_path,), workspace_root=tmp_path,
        provider_externs_path=providers,
    ))

    nodes = [node for node in site_nodes(built.program).values() if node["class"] == "provider"]
    assert [node["result_mode"] for node in nodes] == ["text", "checked"]
    assert "contract" not in nodes[0] and "contract" in nodes[1]
