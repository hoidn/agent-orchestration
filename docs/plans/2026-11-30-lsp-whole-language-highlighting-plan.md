# Language Server: Highlighting Of The Whole Language

Status: implementation plan, written 2026-11-30 for the owner's request to
colour all of Workflow Lisp in the editor, not only prompts ("i want it").
S1, S2 and S3 built 2026-11-30 (see the ledger); of S3, the text passed to
a macro call is not built. No provider call. The rules are in the
[language-server design, Highlighting](../design/workflow_lisp_language_server.md#highlighting);
this plan holds what exists, the table of constructs, the slices, the tasks,
the measurements and the owner's editor lines. Until a slice is built, use
the [setup guide](../workflow_lisp_language_server_setup.md#highlighting) as it is.

Approach: a Vim syntax file generated from the compiler's form registry
colours what a token's spelling and position decide, at once and in any
state of the file; the server's semantic tokens add what only a compile
knows, the names. What that makes harder is listed [below](#what-this-makes-harder).

## What exists

- The server sends semantic tokens for prompts only (`macro` and `parameter`
  with the custom `prompt` modifier;
  [plan](2026-11-29-lsp-prompt-highlighting-plan.md)). Every other colour on
  the owner's screen comes from Vim's Common Lisp syntax file, which the
  owner's `init.lua` borrows (`vim.bo.syntax = 'lisp'`). Measured in a clean
  headless Neovim 0.12 with the seoul256 scheme: that file colours a fixed
  list of Common Lisp function names as `Statement`, matched without regard
  to case (`let*`, `if`, `and`, `not`, `=`, `list`, `max`, `import`,
  `export`, and so `String`, `Float`, `Symbol`, `T`, `List[String]`, and a
  slot named `step`), a fixed list of Common Lisp keywords as `Type`
  (`:default`; `:who` and `:model` are not on it), strings, numbers and
  comments. It
  colours no `defworkflow`, no `provider-result`, no role call. The colour
  the owner asked about is that list: it says nothing about Workflow Lisp.
- The owner's `~/.config/nvim/syntax/orc.vim` is written by hand and not
  read (the `lisp` line overrides it). Of the 33 heads it lists, 13 are not
  in the registry (`let`, `when`, `quote`, `splice`, `pure-projection`,
  `phase-scope`, `repeat-until`, `loop-recur`, and five the compiler retired:
  `resource-transition`, `materialize-view`, `resume-or-start`,
  `finalize-selected-item`, `backlog-drain`), and 64 of the registry's 84
  heads are not in it.
- The form registry (`orchestrator/workflow_lisp/form_registry.py`) holds 84
  heads with a kind: 14 definition forms, 58 special forms (41 of them
  tagged `pure_expression_core`: the operators), 8 effect forms, 1 library
  macro, 3 compiler-private heads. It also names the 11 retired heads.
- The reader refuses a line break inside a string, reads `;` to the end of
  the line as a comment, and has four escapes. A prompt template's
  placeholder is `{name}` with `{{` as the literal brace
  (`prompts._scan_placeholder_names`); the compiler keeps the names and the
  span of the whole string, not a span per placeholder.
- The navigation index already joins, by exact span, the facts the names
  need: document symbols with name spans for eight definition kinds; links
  for procedure and workflow call heads, `proc-ref`, types, parameters and
  local binders with their uses, and imports; the prompt tokens. Each typed
  procedure holds its inferred effect set, a specialization its own (the
  role call `(planner …)` names a specialization with
  `uses-provider`). Each node a macro expansion made holds a frame with the
  call's span.
- Hover is being built on `main`'s working tree (not merged when this was
  written): it keeps the index for the snapshot it was built from, adds the
  type rows, and finds extern names. This plan's second slice is built after
  it lands and reuses those three things.
- An accepted and never selected design, L6c, describes a hand-written
  TextMate grammar. No syntax file, grammar or editor extension is in the
  repository.

## What a reader tells apart

"Shown as" is the Vim group for the lexical layer and the LSP token type for
the semantic layer; S1 to S3 are the slices below. Several rows share a
colour on purpose: a built-in operator and a procedure call, a capitalised
guess and a compiled type, an effect form and a call with effects.

| Construct | Example | Shown as | Modifiers | Layer | Slice |
| --- | --- | --- | --- | --- | --- |
| comment | `; …` | `Comment` | | lexical | S1 |
| string; escape; placeholder in a string | `"Task: {task}\n"` | `String`; `SpecialChar`; `Special` | | lexical | S1 |
| number; boolean | `1800`, `true` | `Number`; `Boolean` | | lexical | S1 |
| keyword operand | `:who`, `:fills`, `:text` | `PreProc` (was `Identifier`; review ruling) | | lexical | S1 |
| parenthesis | | `Delimiter` | | lexical | S1 |
| definition form | `defworkflow`, `defrecord`, `import` | `Define` | | lexical | S1 |
| special form, control flow | `let*`, `if`, `match`, `bind-proc` | `Statement` | | lexical | S1 |
| built-in operator | `list/take`, `=`, `string/concat` | `Function` | | lexical | S1 |
| effect form | `provider-result`, `command-result`, `request-input`, `agent`, `run-ref`, `list/map-effect` | `Exception` (group `orcEffect`) | | lexical | S1 |
| library macro in the registry | `review-revise-loop` | `Macro` | | lexical | S1 |
| a capitalised atom; an atom in capitals (guesses) | `Verdict`, `List[String]`; `APPROVE` | `Type`; `Constant` | | lexical | S1 |
| procedure or workflow name where defined | `run` in `(defworkflow run …)` | `function` | `declaration`, `definition` | semantic | S2 |
| type name where defined | `Plan` in `(defrecord Plan …)` | `type` | `declaration`, `definition` | semantic | S2 |
| module name where defined; module path in `import` | `ask_roles`; `std/ask` | `namespace` | `declaration`, `definition`; none | semantic | S2 |
| procedure or workflow call, `proc-ref` name | `ask` in `(proc-ref ask)` | `function` | | semantic | S2 |
| call of a procedure with effects (a role call) | `planner` in `(planner (plan-steps …))` | `function`, drawn as `orcEffect` | `effect` | semantic | S2 |
| role where bound | `planner` in `(planner (bind-proc …))` | `function` | `declaration`, `definition` | semantic | S2 |
| written type | `String`, `List[Change]`, `-> Verdict` | `type` | | semantic | S2 |
| parameter where bound; its uses | `task` | `parameter` | `declaration`, `definition`; none | semantic | S2 |
| local binder (`let*`, map, loop, `match`); its uses | `plan`; `plan.steps` | `variable` | `declaration`, `definition`; none | semantic | S2 |
| extern | `providers.claude` | `variable`, drawn as `Constant` | `readonly` | semantic | S2 |
| `:only` name | `ask` in `(import std/ask :only (ask))` | as what it names | | semantic | S2 |
| prompt name; `Prompt[T]` parameter | `plan-steps` | `macro`; `parameter` | `prompt` (and `declaration`, `definition`) | semantic | built |
| variant, enum member | `APPROVE`, `codex` | `enumMember` | `declaration`, `definition` where declared | semantic | S3 |
| record field, prompt slot, where declared | `steps` in `(steps List[String])` | `property` | `declaration`, `definition` | semantic | S3 |
| macro call head; `defmacro` name | `with-phase` | `macro` | none; `declaration`, `definition` | semantic | S3 |
| `export` name | `run` in `(export run)` | as what it names | | semantic | S3 |
| text passed to a macro call | the body of `(with-phase ctx name …)` | lexical colours only, until measured | | semantic | S3 |

Left uncoloured on purpose:

- `->`, and any name the compiler has no fact for.
- The field part of a dotted name: `plan.steps` is one reader token and has
  its root's colour. Splitting it would be the server slicing text.
- Which kind of keyword a keyword is (a form's option, a fill, an argument,
  a slot kind): one colour. Hover's unselected slice H3 owns that question.
- Binders against uses by colour: the binder carries `declaration`, and no
  theme styles it unasked. In Lisp the binding position already says it;
  what a reader cannot see from position is whether a name is a parameter, a
  local, an extern or a procedure, and that is what gets the colours.
- Built-in types against declared types: one `type`.
- Retired heads (the diagnostic says it) and compiler-private heads.
- The body of a `defmacro` beyond the lexical layer: a template has no
  meaning until it is expanded.
- Placeholders are coloured in every string, not only in templates, and are
  not checked: the compiler already refuses an undeclared one.

## Layering

Decision: the lexical layer is a Vim syntax file in this repository,
generated from the form registry; the semantic layer is the server's
tokens, for names only; the server sends no token for anything the lexical
layer owns.

| Candidate | A file that does not parse, or unsaved text | Drift | Setup |
| --- | --- | --- | --- |
| generated Vim syntax file (chosen) | every line coloured as in a good file, at once: all rules are line-local, and a string cannot span lines | none for forms: generated, and a test compares the bytes; literals are tested against the reader | one line in `init.lua`; Vim and Neovim only |
| tree-sitter grammar | best: it recovers and still sees structure | a second parser written by hand; only the form lists could be generated | a compiled parser and query files installed in the editor; a C toolchain or a binary in the repository |
| server tokens from the reader, no compile | nothing without more work: the reader stops at the first error, so it needs a second, tolerant tokenizer in the server; for unsaved text the answer would replace the marks the editor keeps, so it either drops the name colours on each edit or adds nothing; and it arrives after a round trip | none | none; any LSP client |

The third loses on the first column, which is the one the lexical layer
exists for, and its tolerant tokenizer is the parallel parser the server's
contract forbids. The second costs the most setup for a gain the reader's
line-local lexical grammar makes small.

What a broken file looks like under the decision, checked in the prototype
(below): comments, strings, numbers, keywords, form heads by kind and
capitalised names are coloured exactly as in a good file, the line after an
unclosed quote included. If the file compiled since it was opened, the names
keep the colours of that compile, moved with the text; text typed since has
lexical colours only (a new `(provider-result …)` line is coloured as an
effect at once; a new role call is plain until the next successful save). A
file that never compiled shows the lexical layer and its diagnostic.

The semantic layer never corrects a form head or a literal, so nothing the
lexical layer coloured changes when a compile lands; colours are only added,
on names. The two guesses can be overruled: a capitalised local gets
`variable`, a variant in capitals `enumMember` (S3).

## The lexical layer: delivery and generation

- The file is `editors/nvim/syntax/orc.vim`, for the filetype `orc` (the
  owner's filetype; the setup guide's example changes from `workflow-lisp`,
  because a syntax file is found by the filetype's name and the semantic
  highlight groups end in it).
- `orchestrator/lsp/vim_syntax.py` renders it: `head_group(name)` gives a
  registered head its group from its `FormKind` and the
  `pure_expression_core` tag (or none for a private head), and
  `render_vim_syntax()` writes the rules with each group's heads, longest
  first. `python -m orchestrator.lsp.vim_syntax` prints the file. The module
  imports the registry and nothing of the server.
- No drift: a test asserts that the committed file equals the rendering. A
  head added to the registry and not regenerated fails the suite.
- A head matches only directly after `(` and before a delimiter, so `:max`,
  a string and an argument named `max` are untouched. The one false colour:
  a binder that has a head's name and opens its binding pair
  (`((list (f)))`), until the compile gives it its token.
- The repository directory is put first on `runtimepath`. Vim sources every
  `syntax/orc.vim` it finds in order and each begins by returning if a
  syntax is already set, so the owner's old file is passed over without
  being deleted (checked with a copy of it later on the path).
- It is not package data: the owner's editor reads the checkout.

Prototype (scratch directory, nothing committed): the generated file is 38
lines and 2.9 kB. In headless Neovim with seoul256, `ask_roles.orc` and a
file of edge cases (negative, decimal and exponent numbers, nested and
spaced generic types, `{{literal}}` braces, an invalid escape, `;` inside a
string, a quote inside a comment, a parameter named `list`, an unclosed
quote, retired and private heads) were coloured as the table says on the
first try.

## The semantic layer: facts, placement, cost

The view is one more field of the navigation index
(`semantic_tokens_by_path`), built from views the index already has, in this
order; the first source to name an identifier decides:

1. the prompt tokens, unchanged;
2. document symbols: the name span of each definition;
3. the call and `proc-ref` links, with `effect` when the callee the call
   node names has a non-empty inferred effect set (a procedure's
   `transitive_effect_summary`, a workflow's `effect_summary`); a `let*`
   name whose value node is `bind-proc` or `proc-ref`, and its uses;
4. the written types (`_written_types` joined by `_type_identifier`,
   without the one-definition filter the links apply, so `String` and
   `List[String]` are included);
5. parameters and binders with their uses (`_binders`, `_uses`);
6. the extern names hover finds;
7. the import links, typed by what they point at.

Placement rules are in the design. In short: a token goes only on an
original identifier whose exact span a fact carries and whose text is the
fact's name; facts come from authored owners and from nodes with an empty
expansion stack. A specialization's body and a macro's expansion therefore
give nothing, and cannot put a colour on the generic body or the template.

Prototype of S2 over the present index (scratch; the real server with the
handler replaced; load average 10 to 30):

- `workflows/examples/ask_roles.orc`: 47 tokens in the file, no identifier
  with two answers; the three role calls are `function` with `effect`, the
  three role binders `function` with `declaration`, `providers.claude`
  `variable` with `readonly`. View 11 ms beside an index build of 19 ms.
- `tests/fixtures/workflow_lisp/current_examples/kiss_backlog_item.orc` (210
  lines, three modules, two macros called twice each): 168 tokens; inside
  the two `with-phase` calls (36 lines) only the four macro heads, which
  the expansion frames give (S3); no identifier with two answers once
  prompts go first (six extern prompt names are both a prompt and an
  extern). View 50
  ms beside an index build of 123 ms. The view walks each owner once per
  binder, as the local-name links do; sharing one walk is the first thing to
  try if the cost matters.
- In Neovim: before the compile the lexical colours; after it
  `@lsp.typemod.function.effect.orc` on `planner`, `coder` and `reviewer` at
  their calls, linked to `orcEffect` by the syntax file, beside the owner's
  bold prompts; after an unsaved edit that unbalanced the parentheses the
  marks stayed and a new `provider-result` line was `orcEffect`.

Per request: with hover's cache the index and the view are built once per
snapshot; a request then translates one range per token. Without a current
snapshot the request is refused (`ContentModified`) before any work.

## Slices and tasks

Tests first and failing first. Hours are for one implementer, review fixes
included.

**S1: the lexical layer** (no server or compiler file; 5 h). After it a
file looks right in every state, and names are plain.

1. Tests (1.5 h). New `tests/test_workflow_lisp_vim_syntax.py` and the
   fixture `tests/fixtures/workflow_lisp/editor/lexical_vectors.orc`:
   - the committed file equals `render_vim_syntax()`;
   - every registered head has exactly one group or is private, with
     literal rows: `defworkflow` `orcDefine`, `let*` `orcSpecial`,
     `list/take` `orcBuiltin`, `provider-result` `orcEffect`,
     `review-revise-loop` `orcMacro`, `__with-phase__` none;
   - one headless Neovim run (`--clean -u NONE`, the directory first on
     `runtimepath`, as the editor tests start it) writes `(line, text,
     group)` for every atom of the fixture, read with `synID`; the test
     compares literal rows, among them the line after an unclosed quote, a
     parameter named `list`, `:max`, `{{x}}`, `;` in a string;
   - for each literal in the fixture the group agrees with the atom the
     reader returns (and `exponent_float_literal` for `1e5`);
   - with an older `syntax/orc.vim` later on `runtimepath`, the groups are
     the repository's;
   - `workflows/examples/ask_roles.orc`, lines 27 to 34, literal rows.
   `pytest --collect-only` on the module.
2. Generator and file (1.5 h): `orchestrator/lsp/vim_syntax.py`, about 110
   lines; `editors/nvim/syntax/orc.vim`, generated.
3. Documents (1.5 h): the setup guide's Neovim part (filetype `orc`, the
   `runtimepath` line, what is coloured without a compile, the groups and how
   to override one); the design's status line; a capability matrix row; this
   ledger. Check: the new module, all `tests/test_workflow_lisp_lsp_*.py`,
   then `pytest -q -n 16 --dist=worksteal --sample 10`.
4. Review fixes (0.5 h).

**S2: names** (server only; after hover is merged; 9.5 h).

5. Tests (3 h). `tests/test_workflow_lisp_lsp_semantic_tokens.py`:
   - the index rows of `ask_roles.orc`, literal: the 47 rows of the
     [table below](#expected-rows-for-ask_rolesorc);
   - the `lsp_prompt_tokens` fixture: the rows with `prompt` are the
     existing literal rows, unchanged; `lib.orc` (a generic body) has its
     parameters and types as written and no row that only one caller makes
     true;
   - the `lsp_definition_coverage` fixture: each binder kind, a shadowed
     name, the import names, literal;
   - `kiss_backlog_item.orc`: no row inside a macro call's span;
   - order: an extern prompt name stays `macro` with `prompt`; a role call
     head is `function` with `effect`, not `variable`;
   - a real stdio server: the legend in `initialize`, literal; decoded wire
     rows with the new type and modifier numbers, a non-ASCII line among
     them; `ContentModified` for a dirty buffer and a broken file (as now);
     the index built once for a token request followed by a hover request.
   `tests/test_workflow_lisp_lsp_neovim_e2e.py`: on a copy of
   `ask_roles.orc`, `vim.inspect_pos` lists
   `@lsp.typemod.function.effect.orc` at `planner` in line 31 and that group
   resolves to `orcEffect`; `let*` has no semantic token and the syntax
   group `orcSpecial`; after an unsaved edit that unbalances the
   parentheses the marks of line 31 remain and a new `(provider-result` has
   `orcEffect`. `pytest --collect-only` on both.
6. View (4 h): `orchestrator/lsp/navigation.py`, about 150 lines: the row,
   the index field, the seven sources and their order.
7. Server and defaults (1 h): `orchestrator/lsp/server.py`, about 30 lines
   (the legend; one encoder that takes type and modifiers from the row, the
   prompt rows through it); two default links in `vim_syntax.py` and the
   regenerated file.
8. Documents and checks (1.5 h): as task 3; the setup guide's token table.

**S3** (not selected; four independent parts, about 10 h in all):

- members and fields (3 h, server only): `enumMember` at a declared variant
  or enum member, a `match` arm and a `variant` constructor; `property` at a
  declared record field and prompt slot.
- macros (2 h, server only): call heads from the expansion frames;
  `defmacro` names from the macro catalog.
- `export` names (1.5 h): one compiler change, tooling-only name spans on
  `ExportDirective` as `ImportDirective` has; gate `scripts/invariants/inv.sh`.
- text passed to a macro call (4 h): first count, on the `kiss` fixture, the
  identifiers a relaxed rule would colour and those it must refuse because
  one argument was expanded into two meanings; build only if the count
  justifies it.

### Expected rows for `ask_roles.orc`

From the prototype; `line:column` is 1-based, `d` is `declaration` with
`definition`.

| Position | Text | Type | Modifiers |
| --- | --- | --- | --- |
| 4:14 | `ask_roles` | `namespace` | d |
| 5:11 | `std/ask` | `namespace` | |
| 5:26, 28:42, 29:40, 30:43 | `ask` | `function` | |
| 16:14, 17:14, 18:14 | `Plan`, `Change`, `Verdict` | `type` | d |
| 16:26, 17:30, 18:32, 18:48 | `List[String]`, `String`, `Bool`, `List[String]` | `type` | |
| 20:14, 22:14, 24:14 | `plan-steps`, `do-step`, `judge` | `macro` | d, `prompt` |
| 20:50, 22:60, 24:55, 24:85, 24:103 | `Plan`, `Change`, `List[String]`, `List[Change]`, `Verdict` | `type` | |
| 27:16 | `run` | `function` | d |
| 27:22 | `task` | `parameter` | d |
| 27:27, 27:39 | `String`, `Verdict` | `type` | |
| 28:13, 29:13, 30:13 | `planner`, `coder`, `reviewer` | `function` | d |
| 28:52, 29:50, 30:53 | `providers.claude` | `variable` | `readonly` |
| 31:13, 32:13, 32:40 | `plan`, `changes`, `step` | `variable` | d |
| 31:19, 33:24, 34:8 | `planner`, `coder`, `reviewer` | `function` | `effect` |
| 31:28, 33:31, 34:18 | `plan-steps`, `do-step`, `judge` | `macro` | `prompt` |
| 31:45, 33:45, 34:30 | `task` | `parameter` | |
| 32:56, 33:56, 34:42, 34:62 | `plan.steps`, `step`, `plan.steps`, `changes` | `variable` | |

## The owner's Neovim lines

After S1 is on `main`, in `~/.config/nvim/init.lua`, in the block that
begins "-- Workflow Lisp (.orc) language server":

1. Add one line after `local repo = '/home/ollie/Documents/agent-orchestration'`:

   ```lua
   vim.opt.runtimepath:prepend(repo .. '/editors/nvim')   -- syntax/orc.vim, generated from the compiler's form registry
   ```

2. Delete this line:

   ```lua
         vim.bo.syntax = 'lisp'          -- approximation; no dedicated grammar yet
   ```

Nothing else. The two `nvim_set_hl` lines for prompts stay as they are, and
S2 needs no further line. `~/.config/nvim/syntax/orc.vim` is no longer read
and can be deleted (`rm ~/.config/nvim/syntax/orc.vim`); `ftdetect/orc.vim`
stays. Do not remove the `lisp` line before S1 is merged: the old file would
take over.

After S3 (optional): with the line
`vim.api.nvim_set_hl(0, '@lsp.type.macro.orc', {})` macro calls such as
`with-phase` get no colour of their own. To colour them like
`review-revise-loop` and keep prompts bold in the normal text colour, replace
the two prompt lines (`@lsp.typemod.macro.prompt.orc` and
`@lsp.type.macro.orc`) with:

```lua
vim.api.nvim_set_hl(0, '@lsp.type.macro.orc', { link = 'orcMacro' })
vim.api.nvim_set_hl(0, '@lsp.typemod.macro.prompt.orc', { bold = true, fg = vim.api.nvim_get_hl(0, { name = 'Normal' }).fg })
```

Optional, each one line placed after the two `nvim_set_hl` lines:

```lua
vim.api.nvim_set_hl(0, 'orcEffect', { link = 'Special' })                      -- a calmer colour for effects
vim.api.nvim_set_hl(0, 'orcKeyword', { link = 'Constant' })                    -- another colour for :keywords
vim.api.nvim_set_hl(0, '@lsp.mod.declaration.orc', { underline = true })       -- mark every binding and defined name (S2)
```

In seoul256 the defaults give: definition forms orange (`Define`), special
forms bold green (`Statement`), effect forms and role calls the scheme's
strongest pink (`Exception`), operators and procedure names pale
(`Function`), types gold, keywords olive (`PreProc`), externs teal
(`Constant`), parentheses the normal text colour, strings, numbers and
comments as now.

## What this makes harder

- Two places decide a colour. A construct moved from one layer to the other
  must keep its default group, or colours change when a compile lands.
- The syntax file reads the registry's kinds and one feature tag. A registry
  that changes its classification must change the generator in the same
  commit; the byte test forces it, and it also fails on every new head until
  the file is regenerated.
- The filetype name `orc` is in a file name and in every highlight group. A
  user who copied the setup guide's `workflow-lisp` lines must rename them.
- The lexical layer is for Vim and Neovim. Another editor gets the names
  from the server and nothing lexical until L6c or a server-side lexical
  response is built.
- The legend is append-only: literal numbers are in tests and in clients
  that cached it for a session.
- `effect` means "has any inferred effect". Narrowing it later (provider,
  command and input only) changes colours without a file changing.
- The view depends on hover's extern rows and index cache, and on the link
  views: a change there moves tokens. The literal rows are the guard.
- Text passed to a macro call stays lexical. Colouring it means giving up
  the simple argument that a token cannot land on wrong text (empty stack,
  authored owner) for a rule about agreeing facts.
- More marks are kept on an edited buffer, so staleness shows more: a call
  renamed to a pure procedure stays effect-coloured until the next
  successful save.
- A semantic token overrides a lexical colour only where its group sets a
  colour. Neovim's `@variable` sets none for a 256-colour terminal, so there
  a binder named like a form head keeps the head's colour.

## Owner questions (default taken)

1. The effect colour: `Exception` (in seoul256 the strongest colour) for
   effect forms and effectful calls, or the calmer `Special`? Default:
   `Exception`; one line changes it.
2. Is `list/map-effect` an effect form for colouring, with
   `with-live-providers` and `with-live-provider-peers`? Default: yes. The
   registry's kind `core_effect` decides and no list is kept by hand.
3. Does any inferred effect mark a call, or only provider, command and input
   effects? Default: any.
4. Capitalised atoms as types and capitals as constants in the lexical
   layer, though they are guesses? Default: yes; without them a broken file
   shows no types.
5. The filetype `orc`, with the setup guide's example changed to it?
   Default: yes.
6. A style for binders by default? Default: no; `declaration` is sent, and
   the optional line above underlines them.
7. S3 after S2? Default: members and fields, and macro heads, when S2 has
   been used for a while; `export` names and macro text only when asked for.
8. A TextMate grammar (L6c) from the same generator, for VS Code? Default:
   no.

## Observed, not resolved here

- The prompt plan chose `macro` for prompts, and the owner's configuration
  clears `@lsp.type.macro.orc` so that prompts are bold and not coloured.
  When S3 gives macro call heads the type `macro`, that cleared group hides
  them. Decided with S3 (ledger): no default link for the bare type, because
  Neovim applies a `highlight default link` over a group cleared with `{}`
  and would turn the owner's prompts the macro colour; the owner's lines
  below say how to narrow the configuration.
- Hover's index cache holds one snapshot. With two entries open, requests
  that alternate between them rebuild the index each time.
- The registry's `provider` entry in `RETIRED_FORMS` is a common word; a
  rule colouring retired heads would mark every parameter named `provider`.
  This plan colours no retired head.
- A capability matrix row is added by S1's document task, not now: the
  neighbouring hover row was being edited on `main`'s working tree when this
  was written.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan and design section written after tracing the form registry, the reader, the navigation index and the hover work in flight on `main` at `9ab6fbeb`, and after scratch prototypes run in headless Neovim 0.12 with seoul256: the generated syntax file; the real server with a whole-language token handler; the two together on `ask_roles.orc` before a compile, after it and after an unsaved breaking edit. Provider spend: none. Decisions recorded: generated Vim syntax file for the lexical layer, semantic tokens for names only, placement rules, the order of sources, S1 then S2, S3 not selected. Nothing under `~/.config/nvim` was changed. |
| 2026-11-30 | S1 built (`169e1ace`): `orchestrator/lsp/vim_syntax.py` (112 lines) renders `editors/nvim/syntax/orc.vim` (42 lines with S2's two links; the rules are the prototype's). Tests first: `tests/test_workflow_lisp_vim_syntax.py` (14 tests) failed on the missing module; the literal rows, written by hand from the design's table for the new fixture `tests/fixtures/workflow_lisp/editor/lexical_vectors.orc` and `ask_roles.orc` lines 27 to 34, passed on the first run of the generator; removing the `orcEffect` rule from the committed file fails four of them. Each literal agrees with the reader's atom (strings: where the reader ends them; an unterminated one at the end of its line). No server or compiler file. |
| 2026-11-30 | Hover fix carried with this work (`05f59cde`): `_fence` cut only between lines, so one template line of 1,000 characters was shown whole; a first line longer than 800 characters is now cut there and ends in `…`. Failing first: a 1,000-character template line added to the `lsp_hover` fixture (a second prompt and workflow, after the existing forms, so the other literal cases keep their lines). |
| 2026-11-30 | S2 built (`f4c9e47e`): `SemanticToken`, the index field `semantic_tokens_by_path` and `semantic_tokens_for_document` in `navigation.py` (about 230 lines with docstrings, against about 150 planned); the legend appended (`function`, `type`, `variable`, `namespace`; `effect`, `readonly`) and one encoder in `server.py`; the two default links in the generator. No compiler change. Tests first: the new index, wire and Neovim cases failed on the missing function and, in Neovim, on the missing tokens. Choices the plan left open, taken here: (1) source 3 is read as call heads and `proc-ref` names first, then roles with their uses, so a role call is `function` with `effect` and a role's other use plain `function`; (2) module names, `import` paths and `:only` names are placed from the directive spans the syntax layer keeps, because the original-syntax map holds no directive; (3) an `:only` name takes the token type of what it names and no modifier, so a prompt there is `macro` without `prompt` and the prompt rows equal the prompt view's; (4) field types are read only from a record or union whose original form is its own `defrecord`/`defunion`, and no token is placed inside a `defmacro` form (a top-level macro may emit definitions); (5) `enumMember` and `property` are not added to the legend until S3 uses them. Facts differing from the hand-written expectation, kept as the compiler gives them: the call of `relay` in the generic `relay-on` has no `effect` (the generic `relay`'s inferred set is empty: its effect comes from each caller's provider), a `loop-state` field type and a `let-proc` local's call head have no fact. Measured at load average 40: index of `ask_roles.orc` 26 ms, 35 ms with the view (65 tokens over its modules); `kiss_backlog_item.orc` 129 and 165 ms (298 tokens), none inside its two `with-phase` calls. `scripts/invariants/inv.sh` on `main` and on the tip: `digests.json` identical; `compile.json` differs only by the new vectors fixture (it does not compile, on purpose) and the `lsp_hover` fixture's build key (its program digest unchanged). Headless Neovim 0.12 with seoul256 and the owner's block changed as [the owner's Neovim lines](#the-owners-neovim-lines) say (`repo` pointed at the worktree; an old `syntax/orc.vim` later on the path), on `ask_roles.orc` and a one-file project: the syntax is `orc` and the repository's, names are coloured after the compile, kept through an unsaved breaking edit. Provider spend: none. Nothing under `~/.config/nvim` changed. |
| 2026-11-30 | Review fixes, after the independent review ("ready after fixes") and the coordinator's rulings. (1) `a2df97ad`: `coordinates.source_span_to_lsp_range` built the line tables of the whole text for every span, so a cached token request on `experiments/long_horizon_seed/designed.orc` (178 tokens) took 353 to 429 ms and blocked hover and go-to-definition; the tables are now built once per text (an 8-entry cache keyed by the text), and the same request takes 5 to 10 ms (load average 50). Go-to-definition and hover paid the same per-link cost and share the fix. Pinned by counting the builds per request (failing first: 168 for a token request, 26 for hover and for definition; now at most 4). (2) `ff54d015`: the head rules were alternations tried at every position; they are now `contained` keywords reached from the `(` rule's `nextgroup`, with a syntax `iskeyword` of atom characters. A full redraw of 400 lines of `qa_placement_arms.orc`: 274 to 457 ms before, 14 to 18 ms after, the `lisp` file 16 to 25 ms at the same load; `syntime` total 1.68 s before (`orcBuiltin` 1.33 s), 0.057 s after, no head group in the report. Pinned by a test that no head group is tried as a pattern; look-alikes (`my-let*`, `list/map-effect-x`) and a head before `)` added to the vectors. Rulings 5 and 6 in the same commit: `orcKeyword` links to `PreProc` (olive `#bdbb72` in seoul256; placeholder `Special` peach `#ffbd98`, effect `Exception` `#e12672`, extern `Constant` `#6fbcbd`: four families) and `orcParen` has no link. (3, 4) `ddcef9e3`, `35444dbf`: a `let-proc` local's call names `%let-proc-call.NAME`, no typed procedure; it is joined to the local's generated procedure by the call's exact span (`consumer_proc_ref_spans`) and takes its effects (`(g message)` in the prompt fixture: `function` with `effect`); a call that joins to no typed procedure gets no token. A call of a generic procedure has `effect` when some specialization of it in the program has effects (`relay` in `relay-on`), and stays plain when the program specializes it nowhere (pinned on a one-file program). (7) The `namespace` default stays `@module`; the setup page offers `@lsp.type.namespace.orc` linked to `Repeat` (blue `#719cdf`) to tell module paths from strings in seoul256. (8) A binder spelled like a bold head keeps the bold under its token: Neovim combines attributes; a group with `nocombine` and an explicit colour clears it (checked on the drawn cell), recorded with that recipe in the setup page's known limits. Provider spend: none. |
| 2026-11-30 | S3 built, without the text passed to a macro call (`195b2491`, `7b6c2d26`, merged with `main` `16b5e67c6`). Tests first: the new rows failed on the missing tokens. `navigation.py`: `enumMember` at a declared variant or enum member (the declaration spans hover reads), at a `member-name` link placed on the identifier that ends where the link ends (a `match` pattern, a `variant` form, the whole `Pace.FAST`, which the lexical layer leaves plain); `property` at a declared record field, variant field and prompt slot; `macro` with `declaration`, `definition` at each `defmacro` name from each module's macro catalog (the one identifier inside a `defmacro` form that is placed), and `macro` at each macro call head from the expansion frames' call spans, except a registered form the syntax file colours (`review-revise-loop`); the legend appends `enumMember`, `property`. `export` names already had tokens on `main`. Ruling taken on the observed macro question: no default link for the bare `macro` type, because Neovim applies `highlight default link` over a group cleared with `{}` (checked headless: the owner's cleared group became a link to `orcMacro`, which would have turned his prompts olive); the syntax file is unchanged from S2, a Neovim test pins that a cleared group stays cleared, and the owner's narrowing lines are above. The known limit (a local spelled like a form keeps the head's bold) is not touched: macro tokens do not bear on it. Rows: `ask_roles.orc`, the coverage, prompt and kiss fixtures (the two `with-phase` heads are the only tokens inside its macro calls), literal wire rows for the new types, and a Neovim case on a one-file module with an enum, a union with `match`, a record and a `defmacro`. Headless Neovim through `editors/nvim` (filetype, syntax and server from the plugin): `SLOW` in `defenum` `orcConstant` with `@lsp.type.enumMember.orc` and `declaration`, `definition`; `DONE` in a pattern `enumMember`; `steps` in `defrecord` `@lsp.type.property.orc` with both modifiers; the head of `(twice done.note)` `@lsp.type.macro.orc`. Timing, in-process server with a cached index, median of 30 token requests and of hover at 400 positions (every 7th column), `main` `16b5e67c6` then the tip back to back, load average 140 to 176: `experiments/long_horizon_seed/designed.orc` token request 26.9 ms to 4.4 ms (179 to 212 tokens), hover 133.5 to 1.35 ms; `kiss_backlog_item.orc` 24.8 to 2.9 ms (165 to 187 tokens), hover 143.9 to 2.40 ms. Before any change, on the branch base `525b3993` at load 110: tokens 10.5 and 2.5 ms, hover 56 and 71 ms. The token-request difference is not a gain (independent review, 2026-11-30): no change on the branch explains a faster token request, and the figures move as much with machine load as between the two commits. The hover gain is the cursor found by offset (`0ccb72c0`): each request had translated every candidate link's span to an LSP range and resolved its path; pinned by a test that a hover and a definition translate no candidate span. Provider spend: none. Nothing under `~/.config/nvim` changed. |
