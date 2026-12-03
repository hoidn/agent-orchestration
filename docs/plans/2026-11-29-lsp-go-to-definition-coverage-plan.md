# Language Server: Go-To-Definition Coverage

Status: implementation plan, written 2026-11-29 for the owner's report "lsp
go to definition doesnt work" (Neovim, `gd` = `vim.lsp.buf.definition`).
Built, reviewed and merged on 2026-11-29; macro call heads added 2026-12-03 ([ledger](#ledger)); the
[setup page](../workflow_lisp_language_server_setup.md#what-go-to-definition-covers)
says what is covered. "What exists" below describes the server before this plan. No
provider call.

## What exists

Go-to-definition reads one table, `NavigationIndex.definition_links`, built
from the current successful compile of saved text (L5 in the
[language-server design](../design/workflow_lisp_language_server.md#navigation-index)).
It has four row kinds: a direct procedure or workflow call head, `(proc-ref
name)`, and the head of a prompt application written in place in a
`provider-result` of an unspecialized owner. Everything else answers `null`,
measured on `workflows/examples/ask_roles.orc` through the owner's Neovim
block and reproduced at index level on `main` (`1e17aa68`):

| Kind | Why `null` |
| --- | --- |
| prompt passed to a role or wrapper, `request-input` question, `Prompt[T]` parameter use | out of L5's scope: those applications live only in specializations or outside `provider-result`, which L5 skips; the prompt token view (same index) already resolves every one of them |
| type name (signature, `->`, `List[T]`, fields, `:returns`) | out of scope (design non-goal "type navigation"); the compiler keeps each written type as `(type_name, span)` and resolves it with the module's type environment |
| local name (`let*` binding, parameter, map or `match` binder) | out of scope; the typed tree keeps binder names but not binder spans, and keeps each use as a `NameExpr` with its span |
| `:only` name, module path in `import` | out of scope; the compiler keeps `ImportDirective(module_name, only, span)` and each module's export surface |
| field (`plan.steps`), provider extern, standard operator (`list/take`), macro head | out of scope; a dotted access is one reader token, a provider extern is bound by `providers.json` (no source), operators have no source definition, macro heads lack canonical identity (L5) |
| any name, buffer unsaved | the snapshot is not current, so every navigation request is `null` by design |

Prompts written in place (`plan_review_execute.orc`, `:prompt (draft-plan
…)`) and across modules (alias-qualified, canonical, `:only`) already answer.
The three shapes that used to blank the index (`let-proc` local, macro-made
application, application passed through a macro) are excluded, not raised.

## What an author expects, and the design per kind

Every new row is a `DefinitionLink`: an exact authored token joined by span
to an original syntax identifier, checked against the compiler fact's own
name, with a target taken from a compiler fact. No text is parsed or
resolved by the server. New rows are lenient: a fact that does not join is
skipped, a token with two different targets gets none, and a token L5
already links keeps L5's row.

1. **Prompts** (built): every prompt token the token view produces that is a
   reference goes to its `defprompt` form. The target comes from the
   `PromptApplicationExpr.prompt` the token was read from; at a call of a
   prompt specialization, from the specialization's bound prompts, the head
   resolved by the module's `PromptCatalog` and required to be one of them.
   An extern prompt name (`prompts.review`) has no source definition; the
   sensible target is the bound prompt file, which the server would have to
   locate outside the compile's text. Not built (question 2).
2. **Type names** (built): each compiler-kept `(type_name, span)` of a
   procedure, workflow or prompt (parameters, `->` results, slot types),
   of a record or union field, and of a typed expression (`:returns`,
   `record`, `variant`), resolved by the module's own compiler type
   environment (`linked_module_type_environment`). The token goes to the
   record, union, enum or path definition, across modules, when the resolved
   type holds exactly one such definition (`List[Change]` → `Change`;
   `Map[A B]` with two → `null`, since `List[Change]` is one reader token
   and the compiler keeps no offsets inside it). Variant names in `match`
   patterns: not built (no compiler fact links an arm to its variant's span).
3. **Local names** (built): a parameter of an authored procedure or
   workflow (including `Prompt[T]`), and a binder of an original `let*`,
   `list/map` or `list/map-effect` (lowered to a `let*` with the form's
   span) or `match` arm. The binder is joined by the form's span to the
   original list and its name (a `loop/recur` binder the same way); each
   use is a `NameExpr` that
   `expression_traversal.map_expr` reports free in that binder's scope, so
   shadowing is the compiler's own. A dotted `plan.steps` goes to `plan`.
4. **Imports** (built): a module path in `(import M …)` goes to the top of
   `M`'s file; a name in `:only (…)` to the exported procedure, workflow,
   prompt or type definition, through the compiler's export surface. The
   header's syntax is not retained, so the import parser keeps the two spans
   it already holds (`ImportDirective.module_name_span`, `only_spans`;
   tooling-only fields, out of equality, `repr` and build JSON).
5. **Extras**: fields, provider externs, macro heads, standard operators:
   not built (questions 3, 4). A role's head at a call site keeps going to
   the procedure it wraps (`ask`): the call is a specialization of `ask`
   and no compiler fact links it to the `let*` binding (question 1).

**Unsaved buffers.** Answering from the last good compile when the cursor's
line is unchanged would need a line diff to map the cursor back and each
target forward. It cannot be proven never wrong: an edit on another line can
add a shadowing binder, rename a definition or change an import, and the old
compile would still answer with the old binding. Not built; the setup page
says so in its first paragraph about navigation.

## Order, footprint, tests

Order by value over cost: prompts (reuses the token view, ~30 lines), types
(~70), locals (~70), imports (~35), all in `orchestrator/lsp/navigation.py`;
the one compiler change is the two import spans. Tests first, failing first:
`tests/test_workflow_lisp_lsp_definition_coverage.py` drives a real stdio
server over the prompt-token fixture and a new two-module fixture
`lsp_definition_coverage/` (types, locals with shadowing, imports), with
literal `(file, line, column)` targets, and asserts that names next to the
`let-proc` local and the two macro shapes still answer. The Neovim
end-to-end test gains `gd` on a prompt passed to a role in a copy of
`ask_roles.orc`. Regression: all `tests/test_workflow_lisp_lsp_*.py`
(577 on `main`), semantic tokens unchanged.

## What this makes harder

The table is no longer only exact, fail-closed L5 rows: new rows are
skipped when they do not join, so a compiler change that drops a span
silently loses navigation rather than failing a test elsewhere; the literal
targets in the new tests are the guard. Find-references (L6b) would be the
reverse of a larger table. Sub-token navigation in `List[A B]` or
`plan.steps` would need the reader or the type parser to keep offsets.

## Owner questions (default taken)

1. A role's head at a call site: to the `let*` binding (`definition`) and
   the wrapped procedure (`declaration`)? Default: unchanged (the wrapped
   procedure); separating them needs the compiler to keep the binding's span
   on the call.
2. An extern prompt name: to the bound prompt file? Default: not built.
3. A field (`plan.steps`) to its `defrecord` field, a provider extern to
   its `providers.json` entry? Default: not built.
4. Navigation in an unsaved buffer from the last good compile? Default: no
   (not provably right).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Plan written after measuring `ask_roles.orc`, `plan_review_execute.orc` and the prompt-token fixture at index level on `main` at `1e17aa68`. |
| 2026-11-29 | Built at `9550f6ec`: priorities 1 to 4, 325 added lines in `navigation.py` (imports, docstrings and blanks included), 11 in `syntax.py` (the two import spans). Failing first: the new module, 39 of 44 cases failed (the 5 passing were unchanged L5 rows and expected nulls); the Neovim case, run with `main`'s `navigation.py`, left the cursor at 31:27. Three earlier assertions changed meaning and were updated, not dropped: a fill value and an adjacent argument now go to their parameter, and three null cases of the L5 fallback test (a procedure argument, an imported type, a workflow call argument) now answer. Function complexity of the new code at most 11. Invariants (`scripts/invariants/inv.sh`, `main` against `9550f6ec`): corpus digests identical; `compile.json` differs only by the two new fixture files. Through the owner's Neovim block (scratch `-u` copy, `repo` at the worktree), `ask_roles.orc`: 23 of 76 identifier positions answer, against 6 on `main`; the rest are definitions themselves, built-in types, form heads, `providers.claude` and `list/take`. |
| 2026-11-29 | Independent review: ready after one fix, all findings accepted; applied after merging `main` (`19651736`). **Wrong jump:** a loop-state name in `:on-exhausted` went to an outer name of the same spelling (binder form and `:state` form). `expression_traversal.map_expr` did not bind the loop name in `:on-exhausted`; it now does (§13), `c7f1df03`: `inv.sh` digests byte-identical to `main`, `compile.json` differing only by this branch's fixture files; prompt-value, generic-reference, staged-authoring and defect-record modules 1,844 passed. At compile level the probe found a different defect with the same shape: a loop state reusing the name of an argument `bind-proc` bound reads the bound value in its body and `:on-exhausted` (`run` gives 9, wanted 2); cause in `wcc/elaborate.py:_elaborate_loop_recur_to_body`, not `map_expr` (the value stays 9 with the fix). Recorded as known row `bound-argument-loop-state` with its control (`8023fdac`, the defect backlog plan's ledger); not fixed here. Navigation: a loop binder's scope includes `:on-exhausted`, the `:state` form's binder is its `(fn (name) …)`, and a `let-proc` local's own parameters answer; a capture does not (setup page). Pins failing first: with `main`'s `map_expr` the two `:on-exhausted` cases went to the parameters (32:22, 36:24); with the fix and before the navigation change, the `fn` and `let-proc` cases answered `null`. Tests: the head-bounded test now asserts the fill value's binding span; the three cases removed from the L5 fallback test return as literal answers. **Known cost, not changed:** the index is rebuilt per request; the reviewer measured 69 ms per request on this branch against 13 ms on `main` for the same file; caching the index per compile snapshot is left for later. |
| 2026-12-03 | Owner request "go to definition on builtins/lib functions like provider-result (lsp, nvim)"; owner's ruling the same day, after two designs that sent built-ins to the form registry's source and then to a generated reference file were dropped unbuilt: a definition is a place in `.orc` source, so a built-in form, operator, keyword or type keeps its hover and answers `null`. Built at `6839b894` (72 added and 16 removed lines in `navigation.py`): a macro call's head (the module's own, an imported one, a library form called as a macro, bare or alias-qualified) is a `macro-call` link to its `defmacro`, joined through the expansion frames, none inside a `defmacro` or another macro call's arguments; `:only` and `export` macro names go to the same form; find-references on a macro comes from the same links; hover on a macro head, its own name or an `:only`/`export` name shows the `defmacro` header, and a library form called as a macro keeps its registry text. Each kind the standard library exports (procedure, record, union, enum, path, macro; no workflow or prompt is exported) reaches its library file from an importing file (`3fe79b28`, `test_workflow_lisp_lsp_macro_definition.py`); before this change only the macro kind did not. Failing first, on `main`'s `navigation.py`: 13 of the new module's 29 cases and 6 cases in the changed existing modules. Expectations changed with the new answers: two hover cases at a macro head, the L5 rows check, the e2e macro head. Independent review the same day: the code ready, the documents fixed (stale "macro heads answer `null`" statements in the design and the matrix's L5 row; standard-library macros `with-phase` and `phase-scope` named apart from a library form of the registry); and `review-revise-loop` in `:only`, `export` and at its own `defmacro` name, which hovered nothing, now shows the registry text its head shows (`53fee04e`, 3 cases failing first). |
