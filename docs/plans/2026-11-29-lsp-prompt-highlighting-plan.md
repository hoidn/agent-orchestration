# Language Server: Highlighting Of Prompt Definitions And References

Status: implementation plan, written 2026-11-29 for the owner's request
"feature request: lsp syntax highlighting for prompt definitions and
references". No provider call.

## What exists

- The server is `orchestrator/lsp/` (pygls, `python -m orchestrator.lsp`).
  It serves diagnostics, go-to-definition, document symbols and completion,
  all from one current successful compile of saved text
  (`snapshot_if_current`, then `navigation.build_navigation_index`). A dirty
  or failed document gets null. It has no semantic tokens, and the
  repository has no TextMate or tree-sitter grammar and no editor extension
  (the accepted, unselected L6c grammar design is the only one). The
  [setup guide](../workflow_lisp_language_server_setup.md) names no editor;
  `tests/test_workflow_lisp_lsp_neovim_e2e.py` drives Neovim.
- Go-to-definition already covers a prompt application written inside a
  `provider-result` of an unspecialized owner (L5, `prompt-application`). It
  returns null for an application passed to a `Prompt[T]` parameter, and so
  for every role call: those applications live only in the specializations,
  which L5 skips. There is no find-references.
- Prompts on `main`: `defprompt NAME (:fills (slot :kind) …) -> T "…"`
  (`PromptDef`, span of the whole form) and extern prompt names
  (`prompts.x`, bound by the prompt-extern file, no source definition).
  References: an application `(name :slot v …)` with a local, `:only`,
  alias-qualified or canonical head, as the `:prompt` of `provider-result`
  (phased or not), as a `request-input` question, or as the argument of a
  `Prompt[T]` parameter (a role made with `bind-proc` over `std/ask`, or any
  wrapper). The compiler keeps each one as a `PromptApplicationExpr` with
  the span of the authored form: in the owner's typed body when written in
  place, in the specialization's `provider-result` when passed as an
  argument. A `Prompt[T]` parameter is a `PromptTypeRef` in the procedure's
  signature; its uses are free `NameExpr`s of the generic body.

## Reading of the request

Semantic tokens served by the server (`textDocument/semanticTokens/full`),
so any LSP client colours prompt names with its theme and no grammar or
extension. "Definitions and references" means: the name of each `defprompt`,
every prompt application head, an extern prompt name in `:prompt`, and each
`Prompt[T]` parameter at its declaration and its uses.

## Design

`build_navigation_index` gains one more view, `prompt_tokens_by_path`: rows
`(span, kind, definition)` with kind `prompt` or `prompt-parameter`. Every
row joins a compiler fact to the compiler's original syntax by exact span,
as L5 does, and the server parses and resolves nothing:

- definition: each prompt catalog entry whose declaration span is an
  original `(defprompt NAME …)` list gives the `NAME` identifier;
- reference: each `PromptApplicationExpr` reached from a `provider-result`
  `:prompt`, a `request-input` question or a value position, in every typed
  procedure and workflow including specializations, whose span is an
  original list, gives that list's head; a `NameExpr` in `:prompt` bound to a
  `PromptExtern` gives its identifier;
- parameter: in each unspecialized authored `defproc`, a parameter whose
  signature type is `PromptTypeRef` gives its name in the parameter list
  and every free use of it (`expression_traversal.map_expr`, which respects
  shadowing).

A fact that does not join is skipped, not raised: tokens are presentation
and must not fail the navigation index. Rows are deduplicated (one
application can sit in several specializations).

The server advertises the legend `tokenTypes = [macro, parameter]`,
`tokenModifiers = [declaration, definition]`, `full: true`, and encodes the
rows of the requested path with the existing UTF-16 `source_span_to_lsp_range`.
A prompt is `macro`: it is a compile-time template and its application
evaluates nothing (design §4.1), `macro` is a standard type every theme
colours, and no other construct is tokenized yet, so nothing collides. A
custom `prompt` type would need per-editor configuration. Definitions carry
both modifiers. Slots and fill keywords get no token. No current snapshot
(dirty, pending, failed, a syntax error) returns `{"data": []}`, never an
error and never tokens of an earlier text. `range` and `delta` are not
served: they would be a second handler for no gain at this size.

## Tasks, files, tests, estimate

1. Tests first, failing: `tests/test_workflow_lisp_lsp_semantic_tokens.py`
   with a two-module fixture `tests/fixtures/workflow_lisp/modules/valid/lsp_prompt_tokens/`
   (every reference kind above); the index rows per file; a real stdio
   server: legend in `initialize`, decoded tokens of both files, a file with
   a syntax error and a dirty buffer answering empty data.
2. Code: `orchestrator/lsp/navigation.py` (about 90 lines),
   `orchestrator/lsp/server.py` (about 45 lines).
3. Documents: the setup guide (what is coloured, Neovim groups), the design's
   navigation table and non-goals, the capability matrix row, this ledger.
   `specs/` does not specify the server's protocol surface.

Estimate: half a day.

## What this makes harder later

Any other construct that gets tokens must fit the `macro`/`parameter`
choice: a real `defmacro` head as `macro` would look like a prompt. Tokens
for unsaved text would need the server to compile an overlay (P4), which it
does not. Find-references for prompts would want the same specialization
walk inside `definition_links`, not a second index.

## Owner questions (default taken)

1. Go-to-definition and find-references for prompts passed to a `Prompt[T]`
   parameter (roles)? Default: not built here; L5 and L6b own them.
2. Tokens while a buffer is unsaved? Default: no; highlighting follows the
   save, like diagnostics.
3. Slot names and fill keywords as `property` tokens, and the name in an
   `(import … :only (…))` list? Default: no.
4. A custom `prompt` token type instead of `macro`? Default: no.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Plan written after tracing the server and the prompt nodes on `main` at `837bb7fc`. Production footprint under 200 lines in two existing modules; implementation follows. |
| 2026-11-29 | Built at `43e3d53b`: 178 non-blank production lines (`navigation.py`, `server.py`). Failing first: the new module failed to collect (no `prompt_tokens_for_document`), then with the index built the stdio test failed on the missing `semanticTokensProvider`. Fresh: the new module 3 passed; all `tests/test_workflow_lisp_lsp_*.py` 575 passed (Neovim end-to-end included). A one-off headless Neovim 0.12 run on the fixture showed `@lsp.type.macro` and `@lsp.typemod.macro.definition` on prompt names. Documents: setup guide section, design navigation table and non-goals, capability matrix row. |
