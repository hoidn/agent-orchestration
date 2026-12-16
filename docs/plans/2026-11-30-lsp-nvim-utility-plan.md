# Language Server: Utility In Neovim

Status: executed 2026-11-30 (all three rounds built and on `main`; see the
ledger). Implementation plan, written 2026-11-30 for the owner's goal "improve
the LSP and its utility in nvim (via syntax go to definition, hover text
etc)". No provider call. The rules of what each request answers stay in the
[language-server design](../design/workflow_lisp_language_server.md); this
plan holds the measurement, the slices, the decisions taken and the ledger.

## What was measured

A probe started a real server the way the owner's `init.lua` starts it and
asked `textDocument/definition` and `textDocument/hover` at the first
character of every atom in eight files: the five `workflows/examples/*.orc`,
`experiments/long_horizon_seed/designed.orc`,
`experiments/agent_chess/chess.orc` and
`experiments/adversarial_daq/adversarial.orc`.

Four of the eight never compile in the editor, so every request on them
answers nothing:

| File | Diagnostic in the editor | Cause |
| --- | --- | --- |
| `improve_experiment_proposal.orc` | `launch_experiment` is missing command boundary metadata | the editor lines pass no `command_boundaries_path`; the file is in `inputs/improve_experiment_proposal/commands.json` |
| `designed.orc` | `dev-check` is missing command boundary metadata | the same; `commands.json` is beside the source, where the CLI finds it by default (`orchestrator/cli/defaults.py`) |
| `chess.orc` | module `agent_chess/chess` must live at `…/agent_chess/agent_chess/chess.orc` | the source root is taken to be the directory that holds `providers.json`; the CLI is given `--source-root experiments` |
| `adversarial.orc` | unsupported target DSL `2.39` | correct: the source is old |

On the four that compile (569 atoms):

| Atom | Count | Definition answers | Hover answers |
| --- | --- | --- | --- |
| keyword (`:task`, `:steps`, `:model`) | 157 | 0% | 0% |
| form head or the first atom of a list (`defprompt`, `let*`, a field name `steps` in its declaration, a call) | 177 | 11% | 38% |
| capitalised atom (`Plan`, `List[String]`, `String`) | 98 | 33% | 33% |
| other name (`run`, `draft-design`, `task`) | 70 | 44% | 50% |
| dotted (`plan.steps`, `providers.claude`) | 31 | 58% | 100% |

The names that answer nothing, by kind: every name in an `export` list; a
`defprompt`, type or module name at its own definition; a field (after a dot,
as a `record` keyword, where declared); a prompt fill keyword and a call's
argument keyword; a variant or enum member; built-in types, built-in form
heads and their keywords (the compiler holds no text about these).

The owner's `init.lua` maps `gr` and `<leader>r` to find-references; the
server has no such handler, so both do nothing in an `.orc` buffer.

## Approach

Three slices, one sentence each:

- **A, the editor lines move into the repository.** `editors/nvim` gains the
  filetype, a file-type plugin and one Lua module that starts the server with
  the options the CLI would use for that file, so the owner's `init.lua`
  needs the `runtimepath` line and nothing that restates discovery rules.
- **B, find-references.** `textDocument/references` is the navigation index
  read backwards: the links that share the definition under the cursor.
- **C, names that answered nothing.** New rows in the same index for export
  names, own names, fields, fill and argument keywords, and variant and enum
  members, each joined by exact span like the existing lenient rows.

What this makes harder:

- The repository now owns editor behaviour: a change to the CLI's default
  manifest names (`orchestrator/cli/defaults.py`) has a second place to
  change, in Lua. The Neovim test of slice A is the guard.
- One server per distinct option set: opening files from several directories
  starts several servers, each with its own compile. The owner's lines
  already did this for the examples.
- References come from the compiles of the open files: a use in a file that
  is not open, or open without a current compile, is not listed. A
  workspace-wide answer would need a compile of every entry. The server keeps
  one built index per open document.
- Sub-token answers (`plan.steps` with the cursor on `steps`) make the
  answer depend on the column inside one identifier; the setup page's rule
  "a dotted `plan.steps` goes to `plan`" changes to "the root goes to the
  binder, a field to its declaration".
- More lenient rows: a compiler change that drops a span loses an answer
  silently. Literal targets in the tests are the guard, as before.

## Slice A: `editors/nvim`

Files: `editors/nvim/ftdetect/orc.lua` (the filetype),
`editors/nvim/ftplugin/orc.lua` (`commentstring`, start the server),
`editors/nvim/lua/workflow_lisp.lua` (discovery and `vim.lsp.start`).
`editors/nvim/syntax/orc.vim` is unchanged.

Discovery, for the file of a buffer:

1. **Source root.** The first `(defmodule a/b/c)` in the buffer: when the
   file's path ends in `a/b/c.orc`, the source root is the path with that
   suffix removed; otherwise, and without a `defmodule`, the file's
   directory.
2. **Manifests**, each of `providers.json`, `prompts.json`, `commands.json`
   (the names of `orchestrator/cli/defaults.py`): the file of that name
   beside the source; else `inputs/<stem>/<name>` beside the source (this
   repository's examples). A file that does not exist is not named.
3. **Workspace root.** The nearest directory at or above the source root
   that holds `.git`; else the source root.
4. **Extra source roots.** `vim.g.workflow_lisp_source_roots`, a list of
   absolute paths, each added when it is inside the workspace root. Default
   empty.
5. **Command.** `vim.g.workflow_lisp_cmd`, default
   `{ "python", "-m", "orchestrator.lsp" }`; `PYTHONPATH` is set to the
   checkout that holds the plugin, found from the module's own path.
6. **One client per option set.** Two buffers whose workspace root and
   options are equal share a server; the client's name carries what
   distinguishes them.

No key mapping and no colour is set by the plugin.

Tests (headless Neovim, `--clean`, only `editors/nvim` on the path, a copy of
fixtures in a temporary directory): a source with `commands.json` beside it
compiles without diagnostics; a source whose module is `pkg/name` under
`…/pkg/name.orc` compiles and `gd` on a call lands on its `defproc`; two
buffers of one directory share one client. Check by hand (recorded in the
ledger): the seven current files of the probe open without diagnostics under
the plugin.

Afterwards the coordinator replaces the block in the owner's
`~/.config/nvim/init.lua` (a copy of the old file is kept beside it).

## Slice B: find-references

`textDocument/references` in `orchestrator/lsp/navigation.py` and
`server.py`; the capability is announced. The subject is the definition of
the link under the cursor, or the definition whose own name is under the
cursor (a `defproc`, `defworkflow`, `defprompt` or type name, a binder). The
answer is every link in the index with that definition, in file and source
order, and the definition's name first when the request asks for the
declaration. Without a current compile the answer is `null`, like
definition. Nothing is matched by name.

Tests: a real stdio server over `lsp_definition_coverage/` and
`lsp_prompt_tokens/`, literal locations: from a use, from the definition's
own name, across two files, a shadowed name listing only its own uses, an
unsaved buffer answering `null`.

## Slice C: names that answered nothing

Each row adds definition and hover; rows are lenient (a fact that does not
join by span is skipped). Order is by count in the probe.

| Row | Cursor on | Definition | Hover |
| --- | --- | --- | --- |
| C1 | a name in `(export …)` | the exported definition | as an `:only` name |
| C2 | the name in its own `defprompt`, `defrecord`, `defunion`, `defenum`, `defpath`, `defmodule` | unchanged (`null`) | as a reference to it shows |
| C3 | a field: a segment after a dot in `plan.steps`; a keyword of `(record Plan :steps …)` | the field in its `defrecord` | `Plan.steps: List[String]` |
| C4 | a prompt fill keyword `(plan-steps :task task)`; a call's argument keyword | the slot in the `defprompt`; the parameter | the slot's kind and type; the parameter's type when its uses in the callee are typed (`std/ask`'s parameters are used only as `provider-result` operands, which have no type row: their binding line only) |
| C5 | a variant or enum member: in a `match` pattern, in `(variant U MEMBER …)`, as an enum value | the member in its `defunion` or `defenum` | the union or enum and the member's fields |

In `plan.steps` the cursor on `plan` keeps its answer (the binder); only a
segment after a dot changes. Segment columns are computed from the
identifier's own text and span; the record a segment belongs to comes from
the typechecker's rows, never from a name lookup in the server. Where the
compiler drops a span the row needs (a field's or a member's declaration), the
compiler change is limited to keeping that span, as `ImportDirective` keeps
two (it must leave build output and program identity unchanged).

A row whose fact the compiler does not hold is reported, not approximated.

Tests: `tests/test_workflow_lisp_lsp_definition_coverage.py` and
`tests/test_workflow_lisp_lsp_hover.py` gain literal cases per row over the
existing fixtures (extended where a row has no instance). Semantic tokens are
unchanged unless a row gives one for free (an `export` name takes the token
of what it names).

## Second round: built-in forms and the outline

Selected 2026-11-30 from what the first round left: on the seven files of the
probe, the atoms that still answer nothing are almost all built-in language
(form heads 35% of 432 without hover, keywords 74% of 332, the built-in types
among the capitalised atoms), and a check in the owner's editor showed that
the outline (`textDocument/documentSymbol`) lists no `defprompt`.

- **D1, prompts in the outline.** A directly authored `defprompt` is a
  document symbol like the other definitions, with its form's range and its
  name's selection range, kind `String`.
- **H4, hover for the built-in language.** The form registry
  (`orchestrator/workflow_lisp/form_registry.py`) gains, for every public
  registered head, tooling-only text: one line of syntax, one sentence of what
  the form does, and one line for each keyword it takes. Hover shows it on a
  form's head, and the keyword's line on a keyword whose nearest enclosing
  list has a registered head with an entry for it (a slot kind `:text` inside
  `defprompt`'s `:fills` included). A built-in type name written as a type
  (`String`, `List[T]`, `Prompt[T]`) shows one line from a small table beside
  the registry text. Where hover already answers on a head (the type of the
  whole form), the new text is added below it, not in its place.

Rules for H4: the text is authored from the
[frontend specification](../design/workflow_lisp_frontend_specification.md)
and the form's own parser, never from memory of another Lisp; a keyword is
listed only if the form's parser accepts it; a test fails when a public
registered head has no text or the table names a head or a type that does
not exist, so the text cannot fall behind the registry silently. Heads are
joined by the original syntax of the current compile, like every other row;
nothing is answered inside a macro's arguments or a `defmacro`. Hover in an
unsaved buffer is unchanged (the reason line).

What this makes harder: the registry now carries prose that must change when
a form's keywords change; the test checks presence, and the keyword check
goes only as far as each parser exposes its accepted keywords. Hover on a
keyword now depends on which list encloses it, so a keyword of a user's
procedure call and a keyword of a built-in form are told apart by the
enclosing head, by structure and not by spelling.

## Third round: completion

Selected 2026-11-30 after a check in the owner's editor: in a saved file,
completion offers procedures, workflows and form heads, and no local name,
type, prompt, field or keyword; in an unsaved buffer, which is when a person
types, form heads only, because an edit drops the accepted compile and the L2
rule forbids a stale callable. The owner's ruling (ledger, 2026-11-30) lets
completion, and completion only, answer from the last good compile.

- **C1, names from the last good compile.** The server keeps, per open
  document, its last successful compile until the document closes. Where the
  L2 selector gives recovery completion (unsaved, compiling, failing),
  completion answers that compile's rows with `isIncomplete=true`; with no
  successful compile yet, the form heads only, as before. The state machine
  stays fail-closed; definition, hover, references, document symbols and
  semantic tokens are unchanged; configuration-stale, closed and unassociated
  documents stay empty.
- **C2, more names.** A document's rows add the prompts visible in it (own and
  imported, with their slots and result), the types visible in it (records,
  unions, enums, paths; own and imported, with their kind) and the local names
  bound in it (parameters and binders, with their type where the index has
  one). Locals are per document, not per scope. Names come from the index's
  facts, not from text.
- **C3, what fits at the cursor.** For completion only, the server reads the
  buffer's text before the cursor with one forward scan that tracks open lists
  and skips strings and comments. After `name.` it offers the fields of the
  record type recorded for each binder `name` (of each type, when binders of
  that name differ) or, after an enum's name, its values; inside an open list
  it offers the keywords of its head: a prompt's slots, a procedure's,
  workflow's, role's or `bind-proc`/`call` target's parameters, a built-in
  form's keywords from the registry, less those already written. These rows
  come first, then the C2 rows. `.`, `:` and `(` trigger completion.

What this makes harder: completion is the one request that answers from a
compile that may no longer match the text and the one place the server reads
source text, so a name can be offered that the next save refuses (a
diagnostic then says so). Locals are offered outside their scope until scope
ranges come from the compiler's traversal.

## Fourth round: fields the compiler typed, and externs

Selected 2026-12-01 under the owner's goal "improve lsp and go to definition /
reference coverage in nvim", from a probe of definition, references and hover
at every token (and at each part after a dot) of the 53 real `.orc` files
(`workflows/`, `std`, `experiments/`, the owner's `ptycho-2026`), with the
Neovim plugin's options. 36 compile; 17 do not (legacy targets 2.14 and 2.15,
and two library files whose plugin options find no provider manifest) and are
out of scope. Over the 6,700 positions of the 36, the largest groups that
answer neither definition nor references and have a source to go to:

- **F1, `loop-state` fields** (about 150 positions): `s.round` after a
  `(loop-state (round Int 1) …)` seed, `:round` in `(continue (loop-state
  :like s :round …))`, and the declaration `(round Int 1)` itself. The state
  binder's type is a generated record whose definition span is the seed form;
  each authored seed field keeps its own span.
- **F2, union variant fields** (about 60): the declaration `(reasons
  List[String])` inside a `defunion` variant, `:reasons` in `(variant Verdict
  NOT_MET :reasons …)`, and `gap.reasons` after `((NOT_MET gap) …)`, whose
  binder the typechecker types as the variant case with its fields.
- **F3, externs** (about 70): `providers.claude` to its key in the provider
  manifest, a prompt extern to its key in the prompt manifest, and the command of
  `(command-result dev-check …)` to its key in the command manifest; and
  references from any of them to every use. Not selected while F1 and F2 are
  built, because it adds an index field in the same module.

F1 and F2 resolve the part after a dot and the constructor keyword through
the compiler's types, as the record rows do; no compiler change. What this
makes harder: field resolution now has three type shapes (authored record,
loop-state carrier, variant case), and a new record-like type needs a branch
there too.

Still answering nothing after this round, by design or for want of a
compiler fact: built-in form heads, keywords and types (hover only, no
source), `Path.state-root` and other built-in path roots, the `relpath` kind
(hover only), `:forall` type parameters, and names inside `defmacro`
templates.

## Fifth round: hover text where none shows

Selected 2026-12-01 when the owner widened the goal to "improve lsp and go to
definition / reference / hover text coverage in nvim". The probe of the
fourth round, rerun on its result, lists what still shows no hover over the
36 compiling files (about 650 positions besides literals):

- **H1, the file header and directives** (about 190): `workflow-lisp`,
  `:language`, `:target-dsl`, `defmodule`, `import`, `:as`, `:only`,
  `export`. Their text is in `FORM_TEXT` already; the reader drops the root
  head, the header keywords and the directive lists before the original
  syntax the hover walk reads. Needs tooling-only spans on the syntax module
  (as `ExportDirective.name_spans` and the import spans are), with compile
  output byte-identical before and after.
- **H2, a symbol written as a built-in keyword's value** (25): `relpath` in
  `(defpath P :kind relpath …)` shows the text of the keyword it is the
  value of, where nothing else answers.
- **H3, type names in a `loop-state` seed** (about 35): `Doc` in `(outline Doc
  first)`, `Int`, `List[String]`: go-to-definition for authored types and
  hover, as type names written elsewhere already have.
- **H4, constructors written as `:on-exhausted`** (about 60): `(variant
  Outcome BLOCKED :reason …)` and `(record Outcome :converged …)` there have
  no typechecker row; the type is resolved by the module's own type
  environment from the name written, giving the variant name, the keywords
  and hover their usual targets. A generic application (`Improvement[S F
  B]`) is resolved only where the environment resolves it.

What this makes harder: H1 adds tooling-only fields to the syntax module,
which every new header element must also fill to get hover; H4 is the one
place a link comes from a type environment lookup rather than a row, so it
must keep to the names the environment itself resolves.

## Sixth round: hover text that says what this form does here

Selected 2026-12-15 after the owner's report "some forms, like continue, dont
have any useful hover text" and the goal "improve the hover text coverage and
utility". A probe recording each hover's text over the same 33 files showed
that `done`, `continue` and `loop-state` (95 places) showed only the generic
form text, the `let*`, `if` and `match` that end a loop body had no type
line (60), and the loop's state binder answered nothing (20): the
loop-control type and the generated state record were dropped on purpose.

- **L1, loop types**: a `loop-state` record is shown as its fields; `done`,
  `continue` and a loop body form show what they hand the loop (`loop result
  R`, `next state {…}`, both only when a `continue` of that loop is in the
  form).
- **L2, type parameters**: a `:forall` parameter of a `defproc` or
  `defunion` shows its owner and `:where` clauses wherever the definition
  names it, alone or inside a written type.
- **L3, prelude path types**: `Path.state-root` and `Path.artifact-root`
  show their prelude definition; a link to a prelude span (a file that does
  not exist) is no longer made.
- **L4, `let*` names with no use**: the type line of the bound value
  (`change: Change`), where the uses give no type; a completion of that
  local shows the same type instead of `local`.

What this makes harder: L1 reads the compiler's `%loop-state.` record prefix,
so a rename there drops the field rendering back to no type line; L2 reads
`:forall` and `:where` from the original syntax, so a new generic definition
form must be added to its head list.

## Not selected

- Answers in an unsaved buffer (definition, hover, completion of callables
  from the last good compile). The coverage plan's owner question 4 stands:
  default no. This is the largest remaining limit on use while typing, and
  signature help depends on it.
- `textDocument/documentHighlight`, rename, workspace symbols.
- Find-references in files that are not open: the uses come from the
  compiles of the open files only.

## Verification

Narrow: `tests/test_workflow_lisp_lsp_*.py` and
`tests/test_workflow_lisp_vim_syntax.py`. Broad: the sampled suite after each
merge into the work branch, the whole suite before `main`. End to end: the
Neovim tests, and the probe run again on the same files with the plugin's
options; the ledger records both tables.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan written from the probe above. Slices A, B, C selected by the coordinator under the owner's goal; the "not selected" list is the default taken. Branch `lsp-nvim-utility`; A on `lsp-nvim-plugin`, B then C on `lsp-references-coverage`. |
| 2026-11-30 | Slice A built on `lsp-nvim-plugin`: `editors/nvim/ftdetect/orc.lua`, `editors/nvim/ftplugin/orc.lua` (`commentstring`, `b:undo_ftplugin` so `:edit` restarts the client), `editors/nvim/lua/workflow_lisp.lua` (rules 1 to 6; the client name lists source roots and manifests relative to the workspace root); `cmp_nvim_lsp` capabilities when installed. Tests `tests/test_workflow_lisp_nvim_plugin.py` (commands beside the source, `defmodule` source root and cross-file definition, client sharing, `inputs/<stem>/` fallback); each fails when its rule is removed. Hand check, headless Neovim 0.12, real files in place: `ask_roles`, `design_review_execute`, `design_review_execute_agents`, `improve_experiment_proposal`, `plan_review_execute`, `designed.orc`, `chess.orc` each open with 0 diagnostics. Setup page's Neovim subsection rewritten to the plugin. |
| 2026-11-30 | Slice B built: `textDocument/references` in `navigation.py` and `server.py`, capability announced. The subject is the innermost link under the cursor or a definition whose own name is under the cursor, from a new `NavigationIndex.own_names` (definition span to its name span: authored symbols, `defprompt` and module names, binders, and with C the fields, slots, variants and enum values). Go-to-definition and hover take the innermost link too, so a field segment wins over its dotted name. Tests: `tests/test_workflow_lisp_lsp_references.py`. |
| 2026-11-30 | C1 built: `export` names link to the exported definition (go-to-definition, hover, references) and take its semantic token. Compiler change: `ExportDirective.name_spans`, tooling-only like the import spans; `ask_roles.orc` and `design_review_execute.orc` compile to byte-identical stdout, `closed_program.json` and `manifest.json` before and after. |
| 2026-11-30 | C2 built: hover at the name in its own `defprompt`, `defrecord`, `defunion`, `defenum`, `defpath`, `defmodule` (through `own_names`); go-to-definition there stays `null`. |
| 2026-11-30 | C3 built for records: a part after a dot, the record from the row of the base and then `RecordTypeRef.field_types`; a `record` keyword joined by its value's span, the record from the constructor's row. Hover `Record.field: Type` as written. Not covered, because the compiler holds no record type for them: a field whose base is a `match` binder (the row types it as the whole union, the narrowing is not recorded), a `record` written as another constructor's field value (typed without a row, the H2 gap), a `loop/recur` `:state` record (generated). These answer what the root answers. |
| 2026-11-30 | C4 built: fill keywords to the slot, joined by the fill value's span, at applications and, for prompts passed to roles and wrappers, from the call's trailing fill operands paired with the specialization's bound fills; `bind-proc` keywords (by `BindProcBinding.keyword_span`) and workflow `call` keywords to the parameter's binding name. Hover: the slot's `name :kind Type`; for a parameter the binding line. No compiler change. |
| 2026-11-30 | C5 built: variant names in `match` patterns (union from the subject's row) and `variant` forms (the form's row), and the member part of `Enum.MEMBER` (row type matched to the type environment's own entry for the enum, which keys ownership by its own objects). Hover `**member** Union.MEMBER` and its line. Not built: a variant's field keyword (`:note` in `(variant U DONE :note …)`), which is in no row of the table. |
| 2026-11-30 | Probe rerun on the four files that compile (the five `workflows/examples/*.orc` minus `improve_experiment_proposal.orc`), first character of each atom, definition / hover answer rates before → after: keyword (157) 0% / 0% → 29.3% / 29.3%; head (177) 10.7% / 37.9% → 10.7% / 70.1%; Capital (98) 32.7% / 32.7% → 44.9% / 63.3%; name (70) 44.3% / 50.0% → 61.4% / 94.3%; dotted (31) 58.1% / 100% → 58.1% / 100%; literal (36) 0% / 0% → 0% / 0%. What still answers nothing: built-in form keywords and slot kinds, form heads, built-in types (`String`, `List[String]`), `relpath`. Second pass at the first character after each dot (31 positions): 58.1% / 100% before and after; before, the 18 field parts answered the root's binder, after they answer the field (definition and `**field**` hover); the other 13 are extern names (`providers.claude`), unchanged. |
| 2026-11-30 | Review of B and C: merge after fixes. Revision: (1) a module's own name belongs only to its file span, the target of `import` links (the `defmodule` symbol no longer claims it), and a test holds that no own name has two definitions over the fixtures; through the server this was not visible, since each open file is its own entry and a module's own compile holds no import of it; (2) a local name's link covers only the root part of a dotted name: a later part goes to its field or answers `null` (a `match` binder's or a `:state` record's field), its hover shows the access's type lines without the binder's line, a reference to a binder has the root's range; semantic tokens unchanged; (3) an `Enum.MEMBER` of an imported enum answers: the type environment's entry is looked up under the row type's own name (canonical when imported), which also replaces the lookup by the node's enum name for local enums; (4) a `bind-proc` or `call` keyword's hover leads with the parameter's type lines from its binding name, when its uses in the callee are typed (`std/ask`'s parameters are used only as `provider-result` operands, which have no row, so they show none); (5) fixture `lsp_gd/twins.orc`: a second record with `text`, a second union with `DONE`, an enum value `DONE`, an imported enum member, a `defpath`, each with definition, hover and whole-range references cases; (6) `export` spans zipped strictly, the original syntax and keyword map built once per index. Probe on the four example files, both passes: unchanged from the row above (their field parts all link; none of the uncovered cases occurs in them). |
| 2026-11-30 | Find-references from every open file: the definition is read from the requesting document's index as before; its links are gathered from the index of every open document whose compile is current, each through `_current_navigation`, without duplicates, in file and source order. An open document without a current compile adds nothing; the requesting document without one still answers `null`. The navigation cache holds one `(snapshot, index)` per open document and drops a document's pair when it closes or its snapshot is no longer the entry's current one. `gr` on a `defproc` or `defmodule` name in a library now lists its uses in an open caller. Tests: both files open, one open, the caller unsaved, the module name, a saved change in the caller read from its new compile. |
| 2026-11-30 | On `main` (`34ed492aa`). Independent review of B and C: "merge after fixes"; the fixes and find-references across open files are the rows above. Whole suite on the branch: 26,331 passed, 6 failed, none in the language server (four `nanoBragg` harness tests that need a checkout beside the repository and fail the same way in any worktree, the base included; two provider timing tests that pass alone; load average about 60). After merging `main`: 835 language-server and Neovim tests passed; sampled tenth 2,628 passed, 1 failed (`test_host_work_is_charged_to_the_wall_budget`, passes alone three times). Probe with the Neovim files' options on the seven current files (all seven compile; before, four of seven), definition / hover answer rates at the first character of each atom: name (168) 60% / 92%; capitalised (225) 56% / 68%; dotted (94) 64% / 100%; keyword (332) 26% / 26%; first atom of a list (432) 12% / 65%. What answers nothing is built-in types, form heads and form keywords ("Not selected"). The owner's `init.lua` block is replaced by the `runtimepath` line, `vim.g.workflow_lisp_cmd` and the two highlight lines (owner: "you decide"); the old file is kept beside it. Checked in the owner's Neovim configuration on `main`: `gd` on a field, a fill keyword, an export name and a `bind-proc` keyword, `gr` from a binder and from a field's declaration, hover on a field; `chess.orc`, `improve_experiment_proposal.orc` and `designed.orc` open without diagnostics. |
| 2026-11-30 | Second round selected by the coordinator while the owner asked for more work on the same goal: D1 (prompts in the outline) and H4 (hover for built-in forms, their keywords and built-in types, text in the form registry). Also observed in the owner's editor and not selected, because it needs the owner's ruling on unsaved buffers: completion offers procedures, workflows and form heads only (no local, type, prompt, field or keyword), and in an unsaved buffer form heads only. Branch `lsp-builtin-hover`. |
| 2026-11-30 | D1 built on `lsp-builtin-hover`: the compiler's symbol projection (`authored_symbols.py`) lists a `defprompt` written in the file, cross-checked by name and span against the module's own prompt catalog (not imported, not produced by a macro: a macro's `defprompt` has no `defprompt` head in the original syntax); the server gives it the LSP kind `String`. Nine symbol kinds (the capability matrix said ten, counting retired `defresource` and `deftransition`). Test: `tests/test_workflow_lisp_lsp_builtin_hover.py` over the new fixture `lsp_builtin_hover/`. |
| 2026-11-30 | H4 built. The text lives in `form_registry.py` as a table beside the registry, `FORM_TEXT` (head to syntax line, summary, keywords, nested keywords) and `BUILTIN_TYPE_TEXT`, not as `FormSpec` fields: `FormSpec` takes part in no identity or serialization (it is read through `get_form_spec`, `registered_form_heads` and the reserved and top-level sets), but the 38 pure-operator specs are made in one comprehension from `PURE_EXPR_OPERATOR_CATALOG`, so a field would have needed a lookup by head anyway. Hover reads the original syntax of each module's retained forms: a head of a registered form, a keyword by the nearest enclosing list headed by an identifier (that form's keywords; under a list headed by a name the author chose, the next form's nested keywords: slot kinds, `:default`, `(result T …)` guidance, `:captures`, `:observes`), a written type naming built-in types (the compiler-kept types of `_written_types`). Skipped: a `defmacro`'s template and a macro call's arguments (macro names from the module's own catalog and its import scope; `review-revise-loop` answers on its head), and any token that is a link's reference or a definition's own name. A head with a type line keeps it, the text follows. `compile ask_roles.orc`: stdout, `closed_program.json` and `manifest.json` byte-identical before and after (fresh build directory). Not reachable: the module header and directives (`workflow-lisp`, `:language`, `:target-dsl`, `defmodule`, `import`, `export`, `:as`, `:only`), for which the syntax module keeps no original lists; making them answer needs tooling-only head and keyword spans on the directives, not selected. Unverified, said only as far as checked: `PathRel` and `RunId` (the specification lists them without a meaning; the line says "a primitive scalar type of the prelude"); `phase-target` (the documents show two arguments, the code takes one symbol; the text follows the code); `review-revise-loop` (its keywords are read by position; the summary says so); `run-ref` `:setup` with commands and `:network :model-only` (taken from the drafting guide); `command-result` (does not refuse an unknown keyword; the four it reads are listed). Keyword lists compared with parser data where it exists: `agent` (`agent_forms._AGENT_KEYWORDS`), `defprompt` slot kinds (`PromptSlotKind`), `run-ref` limits and networks (`run_ref.contracts`); every other form keeps its accepted keywords in a set local to its parser function. |
| 2026-11-30 | Probe on the five `workflows/examples/*.orc` (all compile), Neovim plugin options (source root `workflows/examples`, manifests from `inputs/<stem>/`), first character of each atom, definition / hover answer rates before → after: head (235) 11.9% / 67.7% → 11.9% / 88.9%; keyword (175) 29.1% / 29.1% → 29.1% / 93.1%; Capital (127) 43.3% / 62.2% → 43.3% / 98.4%; name (91) 57.1% / 90.1% unchanged; dotted (48) 54.2% / 100% unchanged; literal (41) 0% / 0%. Still nothing: the directive heads and header keywords above (17 heads, 12 keywords), names at their own binding that answer nothing before either (the `let*` binders `planner`, `coder`, `reviewer`; a parameter `question`; `let-proc` locals and their parameter lists `review-proposal`, `revise-proposal`, `(proposal)`), the effect `(uses-command launch_experiment)` and that command name in `command-result`, the value `relpath` of `:kind`, and two parts of a type written with a space (`Decision[ReviewNotes ReviewBlocker]`), which the probe splits. |
| 2026-11-30 | Owner's ruling on completion in an unsaved buffer. Asked: "May completion answer from the last good compile while the buffer has unsaved edits? I recommend yes, for completion only. A stale name offered there is harmless, because a wrong one gets a diagnostic at the next save; go-to-definition, hover and references would stay strict." Answer: "yes". This replaces, for completion only, the L2 rule that a dirty or failing entry gets no stale callable, and the first-round default under "Not selected". Third round selected by the coordinator: C1 to C3 (section "Third round: completion"), on `lsp-builtin-hover`. |
| 2026-11-30 | C1 to C3 built on `lsp-builtin-hover`, in `navigation.py` and `server.py` only (no change to `state.py`: the three-way selector and `navigation_snapshot` are unchanged). C1: the server keeps `_last_good` (path to the snapshot that was the document's current successful compile, and its index once built), updated after every transition beside `_token_snapshots` and `_navigation_cache` and pruned to the open documents, so closing forgets it and a reopened document starts with none; where the selector gives `static-incomplete`, completion answers that compile's rows with `isIncomplete=true`, else the frozen form rows; the remembered compile is read before the request drains queued compiles. C2: prompts (catalog names without the canonical `::` spelling; detail `prompt (slots) -> Result`), records, unions, enums, paths (own definitions and the import scope's type bindings; detail the kind), locals (`_binder_kinds` names of the file, once each; detail the `name: Type` lines the file's typed names give, else `local`); item kinds Text (prompt, beside D1's `String` symbol), Struct, Enum, Class, Variable. C3: a forward scan of the editor text before the cursor written for completion (the reader refuses an unbalanced prefix and no other tokenizer handles one), with the reader's lexical rules; contexts in `NavigationIndex.completion_contexts_by_path`. Departure: a plain procedure or role call gets no keyword rows, because the compiler refuses keyword arguments there (`keyword_argument_invalid`); parameter keywords are offered in `(call WORKFLOW …)` and `(bind-proc (proc-ref PROC) …)`. L2 tests changed where the ruling changes them: an unsaved or failing document after a good compile now gets that compile's rows (`test_document_symbol_protocol_exposes_eight_kinds_and_selection_ranges`, `test_real_stdio_recovery_to_full_transition_and_cleanup_write_nothing`, `test_current_l2_recovery_to_full_is_read_only`, `test_full_and_recovery_completion_ignore_post_init_registry_mutation`); two current-completion tests read the item kind from the server's table and keep their callable-and-form assertion (`test_server_navigation_never_serves_a_non_current_snapshot`, `test_completion_preserves_exact_import_scope_spellings_and_namespaces`). Tests: `tests/test_workflow_lisp_lsp_completion.py` (fixture `lsp_completion/`) and, in headless Neovim on a copy of `ask_roles.orc`, an unsaved line `(reviewer (judge :task task :steps plan.` whose completion starts with `steps`. |
| 2026-11-30 | Independent accuracy review of D1 and H4: merge after fixes. It checked 73 of the 82 form entries and all 18 type entries by compile probe. Revision: fifteen entries of `FORM_TEXT` and `BUILTIN_TYPE_TEXT` corrected to what the compiler accepts (`Symbol` has no literal; `run-ref`'s result is a record of `value`, `workspace_delta` and `accounting`, or with `:workflow` a `COMPLETED`/`FAILED` union, and `:returns` types its `value`; `provider-result`'s agent-turn refusals, `:phased` needing `:timeout-sec`, `:context`; `command-result :argv`; `request-input`'s question and import; `list/map-effect :workspace`; `with-live-providers`; `let-proc`; `WorkflowRef`, `PathRel`, `RunId`, `Contextual`). A list is a form only where the compiler elaborated that form at its span (a typed expression node, a definition, a prompt, a `let-proc` local's span); four forms leave no node at their own span and join by rule: `fn` under its `loop/recur`, `cond` at its first clause's `if`, `let-proc` through its locals, and a `proc-ref` argument of a call that specialization erased through that call's callee name (`authored_direct_calls`; found by the probe after `main` was merged, on `improve_experiment_proposal.orc`'s two `proc-ref` heads, which the probe after the fix answers again: definition and hover rates by atom class equal H4's). So an author's name spelled like a form (a `loop-state` field, a `command-result :inputs` item, a parameter, a slot) shows no form text, and the keywords inside it reach the form around it. The values of `run-ref :inputs` and `:setup … :env` are the only keyword-headed lists of author names among the forms with keyword text (`record`, `record-update`, `variant` and `call` have none). An alias-qualified library macro (`sp.review-revise-loop`) shows its form through the import scope's macro binding. Forms inside a `defun` body answer nothing (inlined at each call). The parser keeps its type constructor heads in code, so the type-table test checks the written sample and that a name outside it parses as an application. Two compiler defects the review met reproduced and are listed in the defect backlog as D30 and D31, not fixed. |
| 2026-11-30 | Independent review of C1 to C3: merge after fixes. The ruling's boundary held (every strict request answers as before in an unsaved and a failing buffer), nothing on the completion path raised under the reviewer's inputs, the UTF-16 conversion is right. Revision: a keyword heading a closed child list counts as written (`(:language …)` inside `workflow-lisp`, `(:fills …)` in a `defprompt`) (F1); fields after `name.` also come from the declared type of each parameter, used or not (R1; a binder whose type is only inferred and which is never used still offers nothing); one index per snapshot: when completion built the current snapshot's index, the strict requests take it, and a strict request still takes an index only for the current snapshot (R2); nothing is built when the selector answers `empty` (R3); a failed build is remembered for its snapshot and not retried or logged again (R4); an atom ends at a newline whatever its bracket depth (a stray `]` no longer lowers it below zero) and a string at its line's end even after a backslash. Tests: the review's inputs through the real server, the trigger characters, a completion while a saved edit compiles (a gated build in the controlled server), a non-BMP character, a CRLF document, an escaped quote; build counts in process; literal kind expectations restored in `test_server_navigation_never_serves_a_non_current_snapshot` and the form row's shape in the stdio test. Not accepted (F2): a binder spelled like a prompt (`(let* ((judge `) is offered the prompt's slots; stated in the guide's limits, as is that imported names keep every spelling, as procedures already had. |
| 2026-11-30 | Second and third rounds on `main` (`29dc08985`), with a consistency pass over the maintained pages that restate these features (setup guide restructured around a Neovim section and a task table; design, drafting guide, index, matrix, README, monitoring guide and specs reconciled). Independent reviews: the built-in text (73 of 82 form entries and all 18 type lines checked by compile probe) and completion (the ruling's boundary held on every strict request), both "merge after fixes"; fixes are the rows above. Whole suite on the branch: 26,546 passed, 8 failed, none from this work: the four `nanoBragg` harness tests that fail in any worktree, and four `SIGHUP` cases (`test_provider_call_processes.py` three, `test_dashboard_terminal.py` one) that failed because the coordinator launched the suite under `nohup`, which makes child processes ignore that signal; the four pass when run without it. After merging `main`: 1,225 language-server and dashboard tests passed. Checked in the owner's Neovim configuration on `main`: the outline lists the three prompts of `ask_roles.orc`; hover on `defprompt`, `let*`, `:max`, `:text` and `String`; in an unsaved buffer `plan.` offers `steps` first, `(do-step ` offers `:step` and `:task`, names of the last good compile are offered, and definition and hover stay strict. Left open: the Neovim files send no `entry_workflows`, so a file exporting more than one workflow gets `entry_workflow_required` (stated in the guide as a limit); signature help; scope-aware locals in completion. |
| 2026-12-01 | Fourth round selected by the coordinator under the owner's goal "improve lsp and go to definition / reference coverage in nvim": F1 and F2 (section "Fourth round"), then F3. Probe: 53 real files, 36 compile, 6,700 positions; definition / references / hover answer rates before: head (1,960) 8.0% / 46.5% / 86.3%; keyword (1,680) 27.4% / 27.4% / 88.1%; name (740) 61.6% / 86.1% / 85.5%; capitalised (1,001) 52.9% / 63.7% / 92.5%; dotted (490) 72.7% / 72.7% / 96.9%; part after a dot (508) 36.2% / 36.2% / 85.8%. Branch `lsp-gd-coverage`. |
| 2026-12-01 | F1 and F2 built on `lsp-gd-coverage` (`58c7c4ed1`), in `navigation.py` only, no compiler change. A field after a dot, a `variant` keyword and a `loop-state :like` keyword resolve when the row type is an authored record, the record the compiler makes for a `loop-state` seed (joined to the seed by the seed form's span) or a matched variant case; variant fields and seed fields are declarations for find-references and hover; a dotted name is also read from the walk of the body, so one written as `:on-exhausted` or as a `record` field value links. Probe on five real files (1,430 positions): definition 472 to 547, references 677 to 768, hover 1,217 to 1,271; parts after a dot (104) answer definition 29 to 81 and hover 89 to 104. Independent review: merge after fixes, applied in `a8552918b`: a variant case counts only where the variant is written as `(NAME …)` in a `defunion` (a variant built from a `:where` constraint of a `:forall` union parameter linked to the constraint); tests for nested loops whose states are both bound `s` and for a generic union's variant field chained into a record; the keywords of a `record` or `variant` written as `:on-exhausted` stay not covered (no typechecker row) and are documented as such. |
| 2026-12-01 | F3 built (`cc818fe86`, `a8552918b` and this revision). A provider or prompt extern token and the name a `command-result` binds go to their key in the manifest the server was started with; a prompt extern goes to its key, not to the prompt file it names, because resolving that path is runtime semantics and hover already shows it. The index records each token's kind and name (`extern_names`); the server reads the manifest at the request and takes the key only among the keys of the top-level object, by one scan that skips strings and tracks nesting (a command named like a key inside another entry's value is not taken; a key written twice is the last, as a JSON reader keeps it). Find-references lists every token naming the extern in the open documents, the key first as the declaration. Probe on four real files (1,073 positions): `providers.*` (34) and `prompts.*` (4) answer definition and references 0 to all, `dev-check` 0 to 1; definition 357 to 450, references 519 to 624. Not covered: the name in a `(uses-command …)` effect declaration (no span is kept) and an extern written inside a macro's arguments. Second independent review: merge after fixes, applied in this revision: with `:adapter` the adapter's name is the command (the compiler binds it), not the step name; an extern passed to a `Provider` or `Prompt[T]` parameter, erased from the call and kept by a specialization for one call only, is joined at each call through the call's own list and the specialization's bindings, and one written in a procedure that takes a `Provider` is read from the specialization's rows where the original identifier at that span spells it; a command's hover shows its `stable_command` for adapters too; find-references from an extern answers nothing, as for other names, when a use cannot be placed. |
| 2026-12-01 | Fifth round built on `lsp-hover-coverage`, one commit each: H1 `c75350a7c`, H2 `c8eebf1ef`, H3 `4767a29a8`, H4 `98fc008ee`. H1: the reader keeps the spans of the root `workflow-lisp` head, the header keywords and each directive's head and `import` option keyword as the syntax module's `header_tokens` (tooling only: `compare=False`, omitted from JSON and semantic identity), and hover shows their `FORM_TEXT` there; `ask_roles.orc` and `designed.orc` compile to identical stdout, `closed_program.json` and `manifest.json` (the same build keys) before and after, the standard library's checkout path aside. H2: `relpath` after `:kind` in `defpath` shows that keyword's text. H3: a `loop-state` seed field's type is a written type like a parameter's (definition for authored types, hover and colour for all). H4: a `record` or `variant` with no typechecker row, written as `:on-exhausted` or as another constructor's field value, is typed from the name written by the module's own type environment, the owner's type parameters in scope; a name it does not resolve is skipped. Probe on the 33 files of the fourth round's probe that compile (6,700 positions), before the fourth round to after this one, definition / references / hover: all 32.0% / 47.6% / 84.3% to 39.9% / 56.7% / 89.1%; head (1,960) 8.0% / 46.5% / 86.3% to 8.0% / 50.4% / 91.8%; keyword (1,680) 27.4% / 27.4% / 88.1% to 32.9% / 32.9% / 94.9%; name (740) 61.6% / 86.1% / 85.5% to 63.8% / 88.6% / 89.6%; capitalised (1,001) 52.9% / 63.7% / 92.5% to 53.7% / 64.5% / 94.1%; dotted (490) 72.7% / 72.7% / 96.9% to 94.3% / 94.3% / 96.9%; part after a dot (508) 36.2% / 36.2% / 85.8% to 97.2% / 97.2% / 97.2%; no position that answered before answers nothing now. Independent review: merge after fixes; it confirmed the byte-identical compile and every H3 and H4 target. Fixes in this revision: H2 as first built gave keyword text to any untyped name after a built-in keyword (a schema after `:include`, a type application after `:returns`), so it is limited to keywords whose value is a built-in symbol, today only `:kind` of `defpath`, with tests at both reported places and at the dot of a dotted binder after `:on-exhausted`; with that limit the builtin-text filter by token start was no longer needed and is back to the exact span; `_type_name_links` resolves through the one shared `_resolved_type_name`. A name inside a type application with a space (`Decision[ReviewNotes ReviewBlocker]`) answers nothing again, as the design's hover table says. |
