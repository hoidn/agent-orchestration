# Language Server: Hover

Status: implementation plan, written 2026-11-29 for the owner's request
"feature request: implement hover" (Neovim, `K` = `vim.lsp.buf.hover`).
H1 and H2 are built (ledger); H3 is served: its fill and argument keywords
were built as C4 of the [utility plan](2026-11-30-lsp-nvim-utility-plan.md),
and built-in forms and their keywords as that plan's H4 (ledger, 2026-11-30).
No provider call. The rules are in the
[language-server design, Hover](../design/workflow_lisp_language_server.md#hover);
this plan holds what exists, the slices, the tasks and the measurements.

## What exists

- The server (`orchestrator/lsp/`, `python -m orchestrator.lsp`) has no
  `textDocument/hover` handler and advertises no hover capability. The
  installed Neovim (0.12-dev) answers `K` with the message "No information
  available", for a `null` result and for an error alike
  (`runtime/lua/vim/lsp/buf.lua`).
- Every navigation request reads one index
  (`navigation.build_navigation_index`) built from the current successful
  compile of saved text. It holds, for `workflows/examples/ask_roles.orc`:
  23 definition links (prompt references, type names, local names, imports,
  call heads, `proc-ref`); the completion rows, whose `detail` is the
  compiler-rendered signature and effects of each visible procedure and
  workflow; the document symbols with their name spans; the prompt tokens.
  The index is rebuilt on every request: 23 ms for that file on this machine,
  69 ms measured by the reviewer of the coverage work.
- The compile result holds more than the index reads: each `defprompt` as a
  `PromptDef` (slots with kind and type, result type, decoded template text,
  the spans of the declaration and of the template); each specialization as
  a typed procedure with a concrete result type and its own effects (the role
  call `(planner …)` names `%prompt-call…ask…`, result `Plan`, effects
  `uses-provider(providers.claude)`); the extern bindings (`providers.claude`
  to its template, a prompt extern to its file).
- The compiler keeps no type for a sub-expression. Every sub-expression's
  typecheck returns through one function (`recurse` in
  `typecheck_dispatch._typecheck`), and `typecheck_expression` already
  returns one tooling-only fact on the typed body (`binding_environment`:
  out of equality, build JSON and semantic identity).
- The form registry records each built-in form's kind, owner and an admission
  note, and nothing about its operands: the compiler has no text that says
  what `list/take` or `:max` means.
- An accepted and never selected design, L6a, describes a narrower hover
  (plain text, signatures only). The design section replaces it.

## What hover shows, by kind

"Today" says where the fact is: **index** (the navigation index has it),
**result** (the compile result has it and the index does not read it yet),
**dropped** (the compiler has it in hand during typecheck and drops it),
**none** (new compiler work or a new table).

| Under the cursor | Hover shows | Source of the fact | Today | Slice |
| --- | --- | --- | --- | --- |
| prompt reference (passed to a role or wrapper, in `provider-result`, a `request-input` question) | header as written, first lines of the decoded text, file and line | the link's target declaration; its `PromptDef` (declaration and template spans, `template.text`) | index + result | H1 |
| procedure or workflow call head, `(proc-ref f)` | parameters, result, effects | completion `detail` of the definition the link targets | index | H1 |
| role or wrapper call head (`planner`) | the wrapped procedure as above, then this call's result type and effects | the specialization the link names (`TypedProcedureDef`: signature result, `procedure_effect_inspection`) | index + result | H1 |
| name in its own `defproc` / `defworkflow` | parameters, result, inferred effects | document symbol joined to its completion row | index | H1 |
| type name (signature, field, `->`, `:returns`) | the definition form as written | type-name link, accepted text | index | H1 |
| use of a parameter or local name | the line that binds it | local-name link, accepted text | index | H1 |
| the same, with its type | `name: Type` | type rows | dropped | H2 |
| `:only` name, module path | as the exported definition; `module M`, its file | import links | index | H1 |
| dotted access `plan.steps` | `plan.steps: List[String]`, `plan: Plan` | type rows (the access node and its root name) | dropped | H2 |
| head of a form or call (`list/map-effect`, `list/take`, `record`) | the type of the whole form | type rows | dropped | H2 |
| binding name (`let*`, parameter, map, loop, `match`) | its type when all its uses have one | local-name links reversed, type rows | dropped | H2 |
| provider extern, prompt extern name | the provider template; the prompt file | `ExternEnvironment` binding of the name, found by its type row | result + dropped | H2 |
| fill keyword `:task`, argument keyword `:who` | the slot's kind and type; the parameter's type | `PromptDef.slots`, the callee's signature; needs the reader's keyword tokens joined | result | H3 |
| record field to its declaration; variant name in a pattern | | no fact links an access step or an arm to a declaration's span | none | not built |
| built-in form head or operand keyword (`:max`, `:on-exhausted`): what it means | | no documentation table; the specification's prose is the only text | none | not built |
| macro head; a name inside `List[A B]`; a literal | | no canonical identity (L5); one reader token | none | not built |
| a diagnostic's position | | the editor shows diagnostics; a failing file has no snapshot and gets the reason line | index | H1 (reason line only) |

## Expression types: decision and measurement

Decision: a table of type rows recorded during typecheck, returned on each
typed body, always on (design, "Expression types"). It is the smaller option
measured, not the larger: one recording point against one change per binding
form.

A prototype in a scratch export of `main` at `ef236704` (no repository file
changed) added 18 lines and changed 1, in
`typecheck_context.py`, `compiler_session.py` and `typecheck_dispatch.py`:

- `ask_roles.orc`: 111 rows in 5 typed bodies; all 22 original lists and
  identifiers of the workflow body that have a row answer correctly, among
  them `(planner (plan-steps …))` → `Plan`, `plan.steps` → `List[String]`,
  `(list/map-effect …)` → `List[Change]`, `providers.claude` → `Provider`.
- `tests/fixtures/workflow_lisp/current_examples/kiss_backlog_item.orc` (210
  lines, 3 modules): 414 rows, about 30 kB; 72 spans of the entry file
  answer; across the compile 38 spans needed the outermost-row rule and none
  was ambiguous.
- Without the rules of the design the prototype was wrong twice: keyed by
  span alone, `(list/map-effect …)` had eight types; and
  `implementation.report_path`, written as a `record` field value, showed
  the record type of `implementation`: the only rows at that token are its
  root `NameExpr`, because the access itself does not return through
  `recurse` there. Hence a row carries its node and a name answers only as
  itself. Known gap: such an access shows `implementation: …` and not its
  own type until that typing path records too (task 6 looks; one more
  recording call if it is one place).
- Compile time: no difference found. Nine compiles a run, three runs each
  way, load average 28 to 43: minima 0.24 to 0.30 s without the rows, 0.26 to
  0.32 s with them. The added work is one tuple append per typed
  sub-expression.
- Identity: the command-line output of three example compiles was
  byte-identical with and without the rows (for `ask_roles.orc` a successful
  build, program digest included). `inv.sh` was not run on the prototype; it
  is task 6's gate.

## Tasks

Tests first and failing first. Estimates are working hours for one
implementer, review fixes included.

**H1: hover wherever the index already knows the answer** (server only; 7 h)

1. Tests (2 h). New `tests/test_workflow_lisp_lsp_hover.py`, a real stdio
   server over the existing fixtures `lsp_prompt_tokens/` and
   `lsp_definition_coverage/`: the capability in `initialize`; one case per
   H1 row of the table, each asserting the range and that the text holds a
   fact read from the compile result (the declaration's header slice, the
   first line of `template.text`, the completion `detail`, the binding line),
   not a copied string; a role call head holds the specialization's result
   type and no `%` name; a string literal answers `null`; an unsaved buffer
   and a file that does not compile answer the reason line; a definition
   longer than 12 lines is cut with the `… (+N lines)` line; a template
   holding a run of backticks is fenced with a longer run.
   `tests/test_workflow_lisp_lsp_neovim_e2e.py` gains `K` on a prompt passed
   to a role, read from the float. `pytest --collect-only` on both.
2. Index view and renderer (3 h): `orchestrator/lsp/navigation.py`, about 90
   lines: the answer for a definition link by what its target is, the
   answer at a `defproc`/`defworkflow` name, the fence helper, the limits.
   The signature and effects come from the functions completion already
   calls.
3. Server (1 h): `orchestrator/lsp/server.py`, about 35 lines (handler,
   capability, reason line); `orchestrator/lsp/state.py`, about 15 lines
   (the reason, from the entry's buffer and compile status). The index is
   kept for the snapshot it was built from (one entry, by identity), so a
   hover after a go-to-definition does not rebuild it; a test counts builds.
4. Documents (1 h): the setup page (what hover shows, the reason line), the
   design's status lines, the capability matrix
   [row](../capability_status_matrix.md#lsp-hover) (designed today), this
   ledger.
   Check: all `tests/test_workflow_lisp_lsp_*.py`, then
   `pytest -q -n 16 --dist=worksteal --sample 10`.

**H2: types** (one compiler change; 9 h)

5. Tests (2.5 h). A compile-level test: the rows of a typed body, and that
   two typed bodies differing only in rows are equal and serialize the same.
   Hover cases with literal `(line, column) → type`: a name, a dotted access
   and its root, a form head, each binder kind, an extern name; a generic
   body shows `T` while its call site shows the caller's type; a position
   inside a macro expansion and a node typed twice with two results show no
   type.
6. Compiler (2 h): the three files of the prototype, about 20 lines,
   recording the node. Gate: `scripts/invariants/inv.sh` for the base and
   the tip, `digests.json` byte-identical and `compile.json` differing only
   by new fixture files; one `python -m orchestrator compile` of
   `ask_roles.orc`; the compile time of that file with and without the
   change, ten runs each.
7. Index (3 h): `navigation.py`, about 80 lines: the rows of authored
   owners joined to original syntax under the four rules, the type lines of
   H1's answers, binder types, extern names.
8. Documents and checks (1.5 h): as task 4; the whole suite before the merge
   to `main`, since the compiler changed.

**H3** (fill and argument keywords; about 4 h): built as C4 of the
[utility plan](2026-11-30-lsp-nvim-utility-plan.md); the meaning of built-in
forms and their keywords, which this plan left unbuilt, came with that plan's
H4 from `FORM_TEXT` in the form registry (ledger).

## What this makes harder

- The index now carries presentation (Markdown) beside spans. A client that
  needs plain text, or a second layout, means a second renderer.
- The type rows tie tooling to one recording point. A typing path that does
  not return through `recurse` gives no row, silently; the literal cases of
  task 5 are the guard, and a rewrite of `_typecheck` must keep the point.
- Every compile carries the rows (about 70 bytes per typed sub-expression).
  A compile cache or incremental compile (P5) must keep them or drop hover
  for cached modules.
- The reason line makes hover answer in a state where every other
  navigation request answers `null`; an editor that hovers on mouse rest
  shows it often.
- Keeping the index per snapshot holds it in memory for each open entry.
- The answers follow go-to-definition's rows: a compiler change that drops a
  span loses the hover with the link.

## Owner questions (default taken)

1. With no current compile, a one-line hover saying why (unsaved changes,
   compiling, does not compile)? Default: yes. The alternative, `null`,
   makes Neovim print "No information available".
2. Type rows on every compile, or only when the server compiles? Default:
   every compile: one code path, checked by `inv.sh`; cost as measured.
3. At a role call head, the wrapped procedure and this call's result and
   effects, or the role's own `bind-proc` line? Default: the former; the
   second needs the compiler to keep the binding's span on the call (the
   coverage plan's question 1).
4. A documentation table in the compiler so hover can say what a built-in
   form or `:max` means? Default: no; H2 shows the form's result type.
5. H3 (what a fill or argument keyword names)? Default: not built until
   asked for.
6. Prompt text and definitions cut at 12 lines and 800 characters? Default:
   yes.

## Observed, not resolved here

The completion detail of the generic `std/ask::ask` reads "inferred effects:
(); effect status: complete", while each specialization of it reads
`uses-provider(providers.claude)`. Hover would repeat the generic's line at
`(proc-ref ask)`. Whether "complete" is right for a procedure whose provider
is a parameter is a question for the effect presentation, not for hover.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Plan and design section written after tracing the index, the prompt and specialization facts and the typecheck recursion on `main` at `ef236704`, and after the scratch prototype above. Provider spend: none. Decisions recorded: H1 then H2; type rows always on; the reason line; L6a replaced. |
| 2026-11-30 | H1 and H2 built on `b0cd5412` (`main` `bfd948fe` merged as `772b4def`): H1 `48dbe10a`, H2 `60bbd30f`, documents `16e72122` and this row. Tests first: the hover module failed 47 of 47 before H1 (no handler), and 14 of its H2 cases failed before the compiler change (the four "answers nothing" cases pin nothing). **As built:** the index keeps `hover_targets` (definition span to prompt, callable, module or type; an extern name by its token), `call_results` (a specialization's result and effects line) and `expression_types` (identifier span to `name: Type` lines); the server keeps the index of the last snapshot by identity (`_navigation_cache`, one entry), so `test_l5_definition_rows_share_the_complete_current_snapshot_preflight[navigation_index_failed]` clears it before patching the builder; a callable shows the completion detail of its own module (types unqualified there). Three rules added to the design's four, each found as a wrong answer in a probe: a name node at a list's span labels nothing (inside `list/map`, `(describe note)` was typed by a generated argument name as `Note`); a type whose rendering names a generated record (`%loop-state…`) is not shown; `done`/`continue` have no type. H1 cases that H2 extends now carry their type block (a role call `(reviewer …): …`; a `let-proc` capture `n: Int`, which has no binding line). **Known gap kept:** `recurse` is not the only typing path (record and variant field values, two more direct calls in `typecheck_dispatch`, `provider-result` operands), so `:text note.text` shows `note: …` only; recording there is a second point, not one call, so not done. **Gate:** `inv.sh` on `b0cd5412` and `60bbd30f`, and on `bfd948fe` and `772b4def`: `digests.json` `33367cb8…2041` all four; `compile.json` `876905db…2f33` (672 files, 86 built) on the bases, `fe87031f…da24` (673, 87) on the tips, differing only by the new fixture `lsp_hover/entry.orc` (exit 0). `ask_roles.orc` compiles (`program_digest` `sha256:7141bb3c…c640`). Compile time of `experiments/long_horizon_seed/designed.orc` in process, five alternating rounds of ten (first compile dropped), load average 11 to 13: base median 0.154 s (round medians 0.151 to 0.156), tip 0.161 s (0.156 to 0.163), about 7 ms or 4 to 5 % more, above the round spread. **Size:** `orchestrator/` H1 +264 −3 (plan about 140), H2 +191 −16 (plan about 100), about 1.9 times. **Checks:** all `tests/test_workflow_lisp_lsp_*.py` with the prompt-value, generic-reference, staged-authoring, defect-backlog and session-state modules 2,563 passed; whole suite on `16e72122` 25,903 passed, 1,021 skipped, 2 xfailed, 5 failed: the four nanoBragg reference-harness tests and `test_provider_interactive_terminal_recovery.py::test_creating_timeout_reaps_child_before_lease_release`, which passes alone on the tip and on an export of `b0cd5412`. Headless Neovim with the owner's block pointed at the worktree: `K` on `ask_roles.orc` answers at a prompt, a type, a local, a role head, a field access and `providers.claude`. After `main` `9ab6fbeb` (two-turn delivery) merged as `a4f74482`: `inv.sh` on both, `digests.json` unchanged, `compile.json` `a7c9b369…600c` and `9951ab96…7ec7`, differing only by the new fixture; the modules above with `test_provider_two_turn.py` 2,612 passed; sampled run (seed 693422) 2,582 passed, 104 skipped. Provider spend: none. |
| 2026-11-30 | H3 selected by the coordinator and found served: its fill and argument keywords are the utility plan's C4, and the meaning of built-in forms and their keywords, which this plan left unbuilt (owner question 4), is that plan's H4 (`d88f4cfd8`, `5bc6ef362`), from `FORM_TEXT` and `BUILTIN_TYPE_TEXT` in the form registry. A parallel H3 build that read the specification's Form Index (`03aea888`) was reverted (`27c6f66b`) before the merge of `main`, so the forms have one description and hover one path. Kept: a Neovim `K` on `:max` of `list/map-effect` in `ask_roles.orc`, asserting the float holds that keyword's `FORM_TEXT` line (`7db7329c`). Unbuilt of H3: nothing; a macro head the author defines still answers nothing. Timing, in-process server with a cached index, median of 30 token requests and of hover at 400 positions (every 7th column), `main` `16b5e67c6` then the tip back to back, load average 140 to 176: `experiments/long_horizon_seed/designed.orc` token request 26.9 ms to 4.4 ms (179 to 212 tokens), hover 133.5 to 1.35 ms; `kiss_backlog_item.orc` 24.8 to 2.9 ms (165 to 187 tokens), hover 143.9 to 2.40 ms. Before any change, on the branch base `525b3993` at load 110: tokens 10.5 and 2.5 ms, hover 56 and 71 ms. The token-request difference is not a gain (independent review, 2026-11-30): no change on the branch explains a faster token request, and the figures move as much with machine load as between the two commits. The hover gain is the cursor found by offset (`0ccb72c0`): each request had translated every candidate link's span to an LSP range and resolved its path; pinned by a test that a hover and a definition translate no candidate span. Provider spend: none. |
| 2026-12-03 | Owner, shown that a macro's hover was only its header `(defmacro with-phase (ctx phase-name body)`: "improve the hovertext". Built at `22a48972`: a macro of the file, an imported one or a standard-library macro shows its `defmacro` form as written, at a call head, an `:only` or `export` name and its own name, through the authored-form path with the block limits (12 lines, 800 characters); a registered library form (`review-revise-loop`) keeps its registry text. A line about the call (`this call -> T`) was not built: the typechecker keeps no row at a macro call's span nor on any node of an expansion, in the three fixtures probed (own, imported and standard-library macros, and `review-revise-loop`). A comment above a `defmacro` is not shown. Failing first: the 8 new hover cases (header only); the two `ask-it` cases of `test_workflow_lisp_lsp_hover.py` now expect the whole form. Provider spend: none. |
