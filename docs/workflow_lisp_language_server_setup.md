# Workflow Lisp Language Server Setup

Status: implemented optional editor tooling

The Workflow Lisp language server gives an editor compiler diagnostics,
go-to-definition, find-references, hover, an outline, completion and
highlighting for `.orc` files. It is a read-only stdio server: it does not
execute workflows, create run state, or write build artifacts into the
workspace.

**Answers come from the last save.** The server compiles the file on disk
when it is opened and after each save, never the unsaved buffer. Every request
but completion answers only from a current successful compile of the saved
text: after an edit, while the compile runs and in a file that does not
compile, go-to-definition, find-references and the outline answer nothing,
hover says why in one line, and the names keep the colours the editor has.
Completion alone keeps answering, from the file's last good compile
([Completion](#completion)). The rules are in [Editing Model](#editing-model).

Every source must target 2.41. An older header is refused with a diagnostic.
Review [prompt delivery before migrating](lisp_workflow_drafting_guide.md#migrating-from-an-older-target).
A prompt without an arrow and one with `-> String` can both have type
`Prompt[String]`. Check the declaration and use `run --dry-run` to verify
the selected provider route.
The server's diagnostics are not yet proved equal to the CLI's (qualification
F2 of the [tooling contract](design/workflow_lisp_language_server.md),
**OPEN_NOT_WAIVED**; [Current Limits](#current-limits)), so let `compile` or
`run --dry-run` decide.

| To | Read |
| --- | --- |
| set the server up in Neovim | [Neovim](#neovim) |
| set it up in another editor | [Install And Launch](#install-and-launch), [Workspace And Initialization](#workspace-and-initialization) |
| know when a request answers and when it answers nothing | [Editing Model](#editing-model) |
| know what each request covers | [go-to-definition](#what-go-to-definition-covers), [find-references](#find-references), [hover](#hover), [outline](#outline), [completion](#completion), [highlighting](#highlighting) |
| restart the server | [Freshness And Restart Rules](#freshness-and-restart-rules); in Neovim, [Checking and restarting](#checking-and-restarting) |
| know what is not provided | [Current Limits](#current-limits) |

## Install And Launch

Install the optional dependency set from this checkout:

```bash
python -m pip install -e '.[lsp]'
```

The default install remains free of the LSP transport dependency (`pygls`).
The editor starts the server, as the command:

```bash
python -m orchestrator.lsp
```

Without the extra the command exits 1 and prints one line on standard error,
naming the module it missed and the two ways to install it (the first is the
install above):

```text
orchestrator.lsp: the language server needs the `[lsp]` extra (missing `lsprotocol`); install it with `pip install -e ".[lsp]"` from a checkout, or `python -m pip install 'pygls>=2.1.1,<3'`
```

- **Neovim.** The checkout holds a plugin, `editors/nvim`, that starts the
  server with the options found for each file; nothing else is configured by
  hand. Go to [Neovim](#neovim).
- **Vim.** The plugin's generated syntax file, `editors/nvim/syntax/orc.vim`,
  colours a file without the server ([Highlighting](#highlighting)).
- **Another editor.** Adapt the command and the initialization fields of
  [Workspace And Initialization](#workspace-and-initialization) to its
  generic-LSP configuration shape. The repository holds no extension for it
  ([VS Code and other editors](#vs-code-and-other-editors)).

## Neovim

The checkout's `editors/nvim` is a Neovim plugin. It gives `*.orc` files the
filetype `orc`, loads the syntax file, sets `commentstring` to `; %s`, and
starts the server for each `orc` buffer with the options the CLI would use for
that file. It sets no key mapping and no colour.

Prerequisites:

- Neovim 0.10 or later (checked on 0.12).
- A Python that imports `pygls`: `python -m pip install -e '.[lsp]'` from the
  checkout, or `python -m pip install 'pygls>=2.1.1,<3'` into the interpreter
  named below. The `orchestrator` package need not be installed in it: the
  plugin sets `PYTHONPATH` to the checkout that holds the plugin, so the
  package comes from that checkout whatever is installed.
- Workflow files anywhere on disk; they need not be in this repository. A
  project's manifests are found by the names and places listed under
  [How the options are found](#how-the-options-are-found).

In `init.lua`:

```lua
vim.opt.runtimepath:prepend("/path/to/agent-orchestration/editors/nvim")
-- Optional: the interpreter (default { "python", "-m", "orchestrator.lsp" }).
vim.g.workflow_lisp_cmd = { "/path/to/python", "-m", "orchestrator.lsp" }
-- Optional: absolute source roots added after the file's own (default none).
vim.g.workflow_lisp_source_roots = { "/path/to/project/lib" }
```

- `runtimepath:prepend`: the line must run while `init.lua` loads, before
  Neovim reads the filetype rules (`ftdetect/orc.lua`). It also puts
  `syntax/orc.vim` first, so with `syntax on` (Neovim's default) it is loaded
  for each `orc` buffer; an older `syntax/orc.vim` later on the path (such as
  one in `~/.config/nvim/syntax/`) is passed over. Do not also set
  `vim.bo.syntax` (for example to `lisp`): that replaces it. The server starts
  from `ftplugin/orc.lua`, so `filetype plugin on` (Neovim's default) is
  needed.
- `vim.g.workflow_lisp_cmd`: the server command. Its `python` is the one that
  must import `pygls`.
- `vim.g.workflow_lisp_source_roots`: needed only when a file imports a module
  that its own source root does not hold (rule 4 below).

When `cmp_nvim_lsp` is installed, the client announces its completion
capabilities; otherwise Neovim's defaults. Colours are described in
[Colours in Neovim](#colours-in-neovim).

### How the options are found

For the file of a buffer, the plugin finds the options in this order:

1. **Source root.** The first `(defmodule a/b/c)` in the buffer: when the
   file's path ends in `a/b/c.orc`, the source root is the path with that
   suffix removed (`experiments/agent_chess/chess.orc`, module
   `agent_chess/chess`, has the source root `experiments`); otherwise, and
   without a `defmodule`, the file's directory.
2. **Manifests.** For each of `providers.json`, `prompts.json` and
   `commands.json` (the CLI's default names): the file of that name beside the
   source, else `inputs/<stem>/<name>` beside it (for
   `workflows/examples/improve_experiment_proposal.orc`, the `commands.json`
   in `inputs/improve_experiment_proposal/`). They become `provider_externs_path`,
   `prompt_externs_path` and `command_boundaries_path`; a file that does not
   exist is not named.
3. **Workspace root.** The nearest directory at or above the source root that
   holds `.git`; else the source root.
4. **Extra source roots.** Each path of `vim.g.workflow_lisp_source_roots`
   that is inside the workspace root, after the file's own source root; a
   path outside it is left out.
5. **Command.** `vim.g.workflow_lisp_cmd`, with `PYTHONPATH` set to the
   plugin's checkout.
6. **One client per option set.** Buffers with equal workspace root and
   options share one server; a buffer whose options differ starts another.
   The client's name lists the source roots and manifests relative to the
   workspace root, for example
   `workflow-lisp (experiments, experiments/agent_chess/providers.json, …)`.

The plugin sends no `entry_workflows` and no `imported_workflow_bundles_path`
([Workspace And Initialization](#workspace-and-initialization)) and has no
setting for them.

### Keys

The plugin maps nothing. In a buffer with the server attached Neovim's own
defaults apply:

| Key | Request | What it answers |
| --- | --- | --- |
| `K` | hover | [Hover](#hover) |
| `CTRL-]` | go-to-definition, through `tagfunc` | [What go-to-definition covers](#what-go-to-definition-covers) |
| `grr` (Neovim 0.11 and later) | find-references | [Find references](#find-references) |
| `gO` (Neovim 0.11 and later) | outline | [Outline](#outline) |
| `CTRL-X CTRL-O` in insert mode | completion, through `omnifunc`; a completion plugin asks as you type | [Completion](#completion) |

For the usual `gd` and `gr`, add to `init.lua`:

```lua
vim.api.nvim_create_autocmd("LspAttach", {
  callback = function(args)
    vim.keymap.set("n", "gd", vim.lsp.buf.definition, { buffer = args.buf })
    vim.keymap.set("n", "gr", vim.lsp.buf.references, { buffer = args.buf })
  end,
})
```

Save before using any of them but completion: a key that does nothing in an
unsaved buffer is the rule of [Editing Model](#editing-model), not a failure.

### Checking and restarting

`:checkhealth vim.lsp` lists the client attached to the buffer; its name shows
the source roots and manifests the plugin found. A few seconds after a saved
file that compiles is opened (one compile), its names take their colours and
`K` answers. When no client is listed, the command did not start: check that
the `python` of `vim.g.workflow_lisp_cmd` imports `pygls`.

Options are fixed for a server's life. To restart the server of the current
buffer with the options found now, stop its client and read the file again:

```vim
:lua vim.lsp.stop_client(vim.lsp.get_clients({ bufnr = 0 }))
:edit
```

Restart after adding, moving or editing a manifest, after changing
`vim.g.workflow_lisp_source_roots` or `vim.g.workflow_lisp_cmd`, after
updating the checkout (a running server keeps the code it loaded), and when
the server reports that its configuration changed
([Freshness And Restart Rules](#freshness-and-restart-rules)).

### Diagnostics that point at the setup

| Diagnostic | Cause | Do |
| --- | --- | --- |
| ``unknown name `providers.claude` `` (`name_unknown`), or `` `command-result` `dev-check` is missing command boundary metadata. Add it to commands.json beside the source, or name the manifest with --command-boundaries-file `` | no manifest was found for a file that uses providers, prompts or commands (a manifest under another name, or one the workflow's README passes by flag); the server still starts | put the manifest under its default name beside the source or in `inputs/<stem>/`, then restart |
| `unable to resolve imported module` | the file's source root does not hold the imported module | add the module's root to `vim.g.workflow_lisp_source_roots` (inside the workspace root), then restart |
| `entry_workflow_required` | the file exports more than one workflow and the plugin names none | none in the plugin: such a file answers nothing but this diagnostic. A client configured by hand can send `entry_workflows` |

## Workspace And Initialization

This section is the server's contract with any client. The
[Neovim plugin](#neovim) sends these values itself; read on to configure
another editor, or to know what the plugin's values mean.

Each server process owns exactly one canonical workspace root. The client's
`rootUri` and `workspaceFolders`, after canonicalization and deduplication,
must identify exactly one local directory. Opening an entry outside that root
is rejected. The compiler-owned builtin standard-library root is the only
additional source location the server admits automatically; it is not a
second workspace root and is not client-configurable.

The optional `initializationOptions` object accepts only these fields:

| Field | Value | Purpose |
| --- | --- | --- |
| `source_roots` | ordered list of paths contained by the workspace | The same explicit caller roots that an equivalent CLI compile would receive. The workspace root is not added implicitly. |
| `entry_workflows` | source-path to non-empty exported-workflow-name object | Immutable exact per-source selection. An unlisted source request carries no requested workflow. |
| `provider_externs_path` | path or `null` | Production provider-extern bundle. |
| `prompt_externs_path` | path or `null` | Production prompt-extern bundle. |
| `command_boundaries_path` | path or `null` | Production command-boundary bundle. |
| `imported_workflow_bundles_path` | path or `null` | Production imported-workflow manifest, including its recursive source and configuration closure. |

Relative paths resolve from the canonical workspace root. A client
configuration is conceptually:

```json
{
  "command": ["python", "-m", "orchestrator.lsp"],
  "workspaceRoot": "/absolute/path/to/workspace",
  "initializationOptions": {
    "source_roots": ["workflows"],
    "entry_workflows": {
      "workflows/apps/review.orc": "review"
    }
  }
}
```

`command` and `workspaceRoot` are illustrative client-side keys; the protocol
values sent to the server are the launch command, one local-file root URI, and
the `initializationOptions` object. Do not add lint, lowering, validation, or
completion-type options. V1 fixes validation to the production shared-callable
policy and lint/lowering to the unchanged production defaults; unsupported
options fail initialization.

### Per-source entry selection

`entry_workflows` is immutable for the server lifetime. Keys that escape the
workspace, malformed keys or values, and canonical duplicate paths fail
initialization. Each request uses only the value selected by its exact
canonical source path. An unlisted source request carries no requested
workflow; the production compiler still applies its unchanged
zero/one/many-export selection rules. The server never infers a request from
the active editor. Rename/move or selection changes require a server restart
with updated initialization options. The former process-wide `entry_workflow`
scalar is unsupported.

## Editing Model

The server performs one serialized, full Stage-3 compile on a clean open and
after a clean save. "Clean" means the editor text is exactly equal to the
strictly decoded bytes currently on disk. An unsaved `didChange` marks the
document dirty and does not compile an in-memory overlay. Save the file to disk
before expecting refreshed diagnostics or navigation.

Old squiggles disappear on an unsaved edit and remain absent while the entry
is pending, invalidated, unavailable, server-failed, configuration-stale,
closed, or unassociated. The server retains their exact contribution
ownership internally so a current clean success or language error can publish
its complete replacement atomically without erasing an equivalent current
contribution from another entry.

Clients that advertise LSP `window.workDoneProgress=true` receive one
indeterminate progress lifecycle for each logical serialized compile-pump busy
interval. Coalesced entries and superseding saves share the interval. The item
is non-cancellable as compiler work, has no percentage, and never delays or
controls compilation; a client cancellation request ends only its
presentation. Clients that omit or disable `workDoneProgress` receive no
progress traffic.

The implemented v1 surface is:

- compiler diagnostics on clean open/save, usually one blocking diagnostic
  because the production reader and typechecker remain fail-fast;
- reverse invalidation of clean importers when a saved, open dependency
  changed on disk, even when the client sends no watched-file notification;
- intentional invalid-params initialization responses for structured compiler
  failures, carrying ordered diagnostic code/path rows without synthesizing a
  document diagnostic;
- visible ordered compiler notes and structured macro/helper expansion labels
  without changing diagnostic identity or aggregation;
- go-to-definition for the names listed in
  [What go-to-definition covers](#what-go-to-definition-covers), across
  modules;
- find-references (`textDocument/references`) for the same names, described
  in [Find references](#find-references);
- an outline (`textDocument/documentSymbol`) of the definitions written
  directly in the file, prompts included, described in [Outline](#outline);
- semantic tokens (`textDocument/semanticTokens/full`) for names and prompts,
  described in [Highlighting](#highlighting);
- hover (`textDocument/hover`), described in [Hover](#hover); and
- completion, described in [Completion](#completion).

### What go-to-definition covers

**Save first.** Go-to-definition (Neovim `CTRL-]`, or `gd` when mapped to
`vim.lsp.buf.definition`; [Keys](#keys)) answers only from the current
successful compile of the saved file: in an unsaved buffer, in a file that does not compile, or
while the compile runs, every request answers `null` and the editor does
nothing. Answering from the last good compile is not done, because an edit on
another line can change what a name means (a new binding that shadows it, a
renamed definition) and the old answer would then be wrong.

| Cursor on | Goes to |
| --- | --- |
| a procedure or workflow call head (also a role's head, e.g. `planner`) | the `defproc` or `defworkflow` called (for a role, the procedure it wraps, e.g. `std/ask`'s `ask`) |
| `(proc-ref name)`'s name | the `defproc` |
| a prompt application's head: in `:prompt`, a `request-input` question, passed to a role or a `Prompt[T]` parameter; local, `:only`, alias-qualified or canonical spelling | the `defprompt` form |
| a type name written as a type: parameters, `->` results, prompt slot types, record and union fields, `loop-state` seed fields (`Doc` in `(outline Doc first)`), `record` and `variant` forms, `List[T]` and other type arguments | the `defrecord`, `defunion`, `defenum` or `defpath` form, when the type holds exactly one such definition (`List[Change]` goes to `Change`; `Map[A B]` with two answers `null`) |
| a local name: a parameter (a `Prompt[T]` one included, and a `let-proc` local's own parameters), a `let*`, `list/map`, `list/map-effect`, `match` or named `parallel` branch binder, a `loop/recur` binder (`((s 0))` or the `:state` form's `(fn (state) …)`; its uses in `:on-exhausted` included), at each use (a named branch result is in scope only in the pure join, not in a branch body or workspace) | the binding name, the innermost binding in scope; in `plan.steps` only the root `plan` goes to `plan` (a part after the dot: the field row, or nothing). Not covered: a name a `let-proc` local captures from the enclosing scope (the compiler passes it as a hidden parameter with no binding span), which answers `null` |
| the module path in `(import M …)` | the top of `M`'s file |
| a name in `:only (…)` or in `(export …)` | the exported procedure, workflow, prompt, type or macro |
| a macro call's head: a macro of the file, an imported one, a standard-library macro (`with-phase`, `phase-scope`), or a library form called as a macro (`review-revise-loop`, a form of the form registry written as a standard-library `defmacro`), bare or alias-qualified (`sp.review-revise-loop`) | the `defmacro` form (the standard library's are in `orchestrator/workflow_lisp/stdlib_modules/std/phase.orc`). Not a head inside a `defmacro` or inside another macro call's arguments |
| a field: a part after a dot (`steps` in `plan.steps`, each part of `a.b.c`, `reasons` in `gap.reasons` of a `match` binder, `round` in `state.round` of a `loop/recur` `:state` binder), a keyword of `(record Plan :steps …)`, `(variant Verdict NOT_MET :reasons …)` or `(loop-state :like state :round …)` | the field in its `defrecord`, in its variant in the `defunion` (`(reasons List[String])`), or in the `loop-state` seed (`(round Int 0)`), when the compiler typed what comes before it (the root, the constructor) as an authored record, a variant of an authored union, or the record of a `loop-state` seed. `:like` answers `null` |
| a prompt fill keyword (`:task` in `(plan-steps :task task)`), in place or in a prompt passed to a role or wrapper | the slot `(task :text)` in the `defprompt` |
| a keyword of `(bind-proc (proc-ref p) :who …)` or of a workflow `(call w :task …)` | the parameter's binding name in `p`'s `defproc` or `w`'s `defworkflow` |
| a variant name in a `match` pattern or in `(variant U MEMBER …)`; the member after the dot of `Enum.MEMBER`, the enum local or imported | the member in its `defunion` or `defenum` |
| a provider extern (`providers.claude`) or prompt extern (`prompts.review`), any part of it, also where it is passed to a `Provider` or `Prompt[T]` parameter; the step name of `(command-result dev-check …)`, or with `:adapter` the adapter's name (the command the compiler binds) | its key (`"providers.claude"`, `"dev-check"`) in the provider, prompt or command manifest the server was started with (`provider_externs_path`, `prompt_externs_path`, `command_boundaries_path`), not the prompt file the key names. The manifest is read at each request, but an edited manifest first latches the restart-required state ([Freshness And Restart Rules](#freshness-and-restart-rules)); with no such manifest, or no such key in its top-level object (a key nested in another entry's value does not count), the answer is `null` |

Everything else answers `null`: a standard operator (`list/take`), a form head, a built-in
form's keyword (`:max`, `:prompt`, `:model` of `provider-result`, `:like`), a slot's
kind (`:text`) and a built-in type (`String`). A built-in has no `.orc` definition: the
compiler implements it, and its hover is its documentation ([Hover](#hover)). Also
`null`: the enum name of `Enum.MEMBER`, a name inside a macro's
arguments or a macro's expansion, a name at its own binding or definition, the
command name in a `(uses-command …)` effect declaration (the compiler keeps no
span for it), and anything the compiler generated. A part after a dot answers `null` too when the
compiler typed the part before it as no record or variant with authored
fields; its root still goes to the binder. A `record` or `variant` the
compiler keeps no type for (written as another constructor's field value, as
`:text` in `(variant U DONE :note (record Note :text …))`, or as
`:on-exhausted`, as `(variant Outcome BLOCKED :reason "…")`) is typed from
the name written, by the module's own type resolution: its variant name and
keywords go where they go in any other `record` or `variant`, and a name the
module does not resolve answers `null`.

The procedure, workflow, `proc-ref` and in-place prompt rows are exact: a
failed or conflicting original-syntax/compiler-catalog join fails the whole
navigation index. The other rows are lenient: a compiler fact that does not
join by span to the authored identifier is skipped, and a token that would get
two different targets gets none. No row reads source text or resolves names
in the server; the extern row reads only its manifest, to find where the key
is written.

### Find references

Find-references (Neovim `grr`, or `gr` when mapped to
`vim.lsp.buf.references`; [Keys](#keys)) answers from the same current compile as
go-to-definition and is an empty list without one (never `null`, which some
Neovim builds fail on). The cursor is on a name the table
above links, or on a definition's own name: a `defproc`, `defworkflow`,
`defprompt`, `defrecord`, `defunion`, `defenum`, `defpath` or `defmodule`
name, a `defmacro` name, a field (a variant's or a `loop-state` seed's included), slot, variant
or enum value where it is declared, a binder, or an extern or command name.
A macro's uses are its call heads (and `:only` and `export` names). A built-in
(a form head, an operator, a keyword, a type) has no definition and answers an
empty list.
The answer is every name the table links to that same definition, in file and
source order, with the definition's own name first when the request includes
the declaration (Neovim's does); a use under a dotted name is its root's
range (`plan` of `plan.steps`). An extern or command name lists every token
naming that extern or command, its manifest key first as the declaration when
the manifest has it. Names are matched by the definition the
compiler gave them, never by spelling: a shadowed local lists only its own
uses, and a name the table does not link (inside a macro's arguments, a
`let-proc` capture) is not listed. The uses come from the compiles of the
files open on the same server: a use in a file that is not open, that is open
without a current compile (unsaved, compiling, failing), or that another
server holds (with the [Neovim plugin](#neovim), a file whose options
differ, such as one in another directory with its own manifests) is not
listed.

### Hover

In Neovim, `K` on a name (the default mapping to `vim.lsp.buf.hover` once
the server is attached; no configuration needed) opens a float with what the
current compile of the saved file knows about it. The answer is Markdown:
first, when the compiler typed the name or the form it heads, a block of
`name: Type` lines; then a line `**kind** name · file:line` (files relative
to the standard-library root or the workspace); then what is there, authored
text as a `lisp` block (common indentation removed) and compiler text as a
`text` block. A block holds at most 12 lines and 800 characters; what is cut
becomes a last line `… (+N lines)`, and a first line longer than 800
characters is itself cut there and ends in `…`.

| Cursor on | Hover shows |
| --- | --- |
| a prompt reference (a prompt application's head, a prompt passed to a role or wrapper, a `request-input` question) | the `defprompt` header as written, the decoded template text, file and line |
| a procedure or workflow call head, `(proc-ref name)`'s name, the name in its own `defproc` or `defworkflow`, an `:only` or `export` procedure | the parameters, result and effects completion shows. At a role (`planner`) or wrapper call: the procedure it was made from, then a line `this call -> Plan …` with this call's result and inferred effects |
| a type name where go-to-definition answers, an `:only` or `export` type, the name in its own `defrecord`, `defunion`, `defenum` or `defpath` | the `defrecord`, `defunion`, `defenum` or `defpath` form |
| the name in its own `defprompt`, an `:only` or `export` prompt | what a prompt reference shows |
| a use of a parameter or local name | its type (`task: String`) and the line that binds it |
| the root of a dotted access (`plan` in `plan.steps`) | `plan.steps: List[String]` and `plan: Plan`, and the line that binds `plan` |
| a part after a dot that go-to-definition does not link | the access's types only |
| a field where go-to-definition answers, or where it is declared | `Plan.steps: List[String]` (the type as the `defrecord` writes it; a variant's field `Verdict.NOT_MET.reasons: List[String]`, a `loop-state` field `round: Int` as the seed writes it) and the field's line |
| a fill keyword, or a slot where it is declared | the slot's name, kind and type as written (`steps :value List[String]`) and its line |
| a `bind-proc` or `call` keyword | the parameter's type (`task: String`, when its uses in the callee have one type) and the line that binds it |
| a variant or enum member where go-to-definition answers, or where it is declared | `**member** Outcome.DONE` and the member's line with its fields |
| a binding name | its type, when all its uses have the same one, and its line; a `let*` name with no use shows its value's type (`change: Change`) |
| the head of a form (`list/map-effect`, `list/take`, a call) | the type of the whole form, `(list/take …): List[String]`; for a built-in form, then its text below |
| the head of a built-in form (`defprompt`, `let*`, `provider-result`), the file's root `workflow-lisp` and the `defmodule`, `import` and `export` heads | `**form** name`, its syntax line as a `lisp` block, one sentence of what it does, and one line per keyword it takes |
| a built-in form's keyword (`:model` of `provider-result`, `:fills`), a slot's kind (`:text` in `:fills`), a header keyword (`:language`, `:target-dsl`), `import`'s `:as` and `:only` | `**keyword** :model · provider-result` and that keyword's line |
| a built-in symbol written as a keyword's value: `relpath` after `:kind` in `defpath` (an author's name after a keyword, such as a schema after `:include` or a type after `:returns`, shows no keyword text) | that keyword's text, as at the keyword |
| a built-in type written as a type (`String`, `List[String]`, `Prompt[T]`) | one line per built-in type it names (`List[T]` and `String`) |
| a prelude path type (`Path.state-root`, `Path.artifact-root`) | `**type** Path.state-root — a prelude path type: a relative path under state, :must-exist false` (go-to-definition and find-references answer nothing: the prelude has no file) |
| a `:forall` type parameter anywhere in its generic `defproc` or `defunion`: in the `:forall` list, as a parameter, field or result type, in a `:where` clause, inside a written type (`ProcRef[(S) -> Decision[F B]]`, below that type's built-in lines) | `**type parameter** S · improve — :where (S is-record)`, one line per parameter the token names, with its `:where` clauses as written |
| a provider extern (`providers.claude`) or prompt extern | its type and what the extern file binds it to |
| the step name of `(command-result dev-check …)`, or the name after its `:adapter` | `**command** dev-check` and what the command manifest binds it to (`stable_command: python dev_check.py`) |
| the module path in `(import M …)`, the name in its own `defmodule` | `module M` and its file |
| a macro call's head, the name in its own `defmacro`, an `:only` or `export` macro: a macro of the file, an imported one or a standard-library macro (`with-phase`) | `**macro** shout · file:line` and the `defmacro` form as written, under the block limits above: `(defmacro shout (text) (string/concat text "!"))`, so a short macro shows what it expands to. Nothing about the call itself (the compiler keeps no type for a macro call), and no comment written above the `defmacro` |
| the same places for a library form called as a macro (`review-revise-loop`, `sp.review-revise-loop`) | the form registry's text, as at a built-in form's head |

The text of built-in forms and types is kept in the form registry
(`orchestrator/workflow_lisp/form_registry.py`, `FORM_TEXT` and
`BUILTIN_TYPE_TEXT`), written from the frontend specification and each form's
parser. A list is a built-in form only where the compiler elaborated that
form at the list's span, so a list whose first atom is a name the author
chose is none even when the name is spelled like a form: a `loop-state` field
`(list Int 1)` (it shows as that field), a `command-result :inputs` item `(max x)`, a parameter
`(agent String)`, a slot `(run-ref :text)`. A keyword belongs to the nearest
enclosing list headed by a built-in form; inside a list headed by a name the
author chose (a slot `(task :text)`, a parameter, `(result T …)`), to the form
around it. The keywords in the value of `run-ref :inputs` and of `:setup …
:env` name the child's inputs and variables and show nothing. A keyword or
name that already answers keeps its answer: a fill keyword spelled like a
form's keyword (`:model` filling a slot `model`) shows its slot.

It answers nothing (`null`, which Neovim reports as "No information
available") on a literal or anything inside a macro's
arguments or expansion or a `defmacro` (a macro's head and its own name
answer, as in the table above), on the forms inside a `defun` body (the compiler
inlines it at each call, so no form keeps the body's span), and on a field or
input keyword (of `record`, `record-update`, `variant`, a `(loop-state :like
…)` update or `call`) that the table above does not give a field or
parameter: such a keyword never shows keyword text.
A type is not shown where the
compiler typed the text twice with two results, where two procedures typing
the same text disagree, or where the type has a compiler-generated name; a
`loop/recur` state record is shown as its fields (`state: {round: Int, notes:
String}`), and `done`, `continue` and a loop body form show what they hand the
loop (`(done …): loop result String`, `(continue …): next state {round: Int,
notes: String}`, `(if …): loop result String, or next state {…}`, the
second part only when the form holds a `continue` of that loop). A
generic body shows its type parameters
(`T`), a call site the caller's types. Known gaps: a field access written as a
`record` field value (`:text note.text`) has no type of its own (its part
after the dot shows the field, its root the root's type), and a
call lowered inside `list/map` has no type; neither shows a wrong one.

Without a current compile, hover answers one line that says why, with no
range and no older fact: "No hover: unsaved changes. Save to compile and
refresh it.", "No hover yet: the saved text is compiling.", "No hover: the
saved text does not compile; see the diagnostics.", "No hover: the compile
failed inside the server; see its log.", or "No hover: the server
configuration changed; restart the language server." An editor that hovers
on mouse rest shows these lines often.

### Outline

The outline (`textDocument/documentSymbol`; Neovim `gO`, or a symbol picker)
lists the definitions written directly in the file, in source order:
`defmodule`, `defproc`, `defworkflow`, `defenum`, `defpath`, `defrecord`,
`defunion`, `defschema` and `defprompt`. Each has its whole form as its range
and its name as its selection range. Their kinds are Module, Function (a
procedure and a workflow), Enum (an enum and a union), Class (a path), Struct
(a record), Interface (a schema) and String (a prompt). Not listed: a
definition that a macro produces, a `defmacro`, a `defun`, a `let-proc` local,
and fields, slots and members. It answers from the current compile of the
saved file, like go-to-definition.

Document symbols are likewise closed: null for dirty, compile-pending,
dependency-invalidated, language-failed, server-failed, configuration-stale,
superseded, closed, or unassociated documents. Generated, expanded,
specialized, or span-ambiguous definitions do not become best-effort symbols.

### Completion

Completion (`textDocument/completion`; `.`, `:` and `(` trigger it) offers the
names of the document's compile, deterministically ordered:

- procedures and workflows, local and imported under every spelling the
  imports allow, with the compiler-rendered parameters, result and effects
  (declared restrictions told apart from inferred effects; unresolved generic
  hooks marked incomplete);
- registered form heads, without private and compatibility heads;
- prompts, local and imported, with their slots and result
  (`prompt (task :text) -> Plan`);
- record, union, enum and path types, local and imported, with their kind;
- the names the file's parameters and binders bind, once each, with the
  `name: Type` lines the compile gives them. They are offered per file, not
  per scope: a binder of another definition in the file is offered too.

Before those come the rows that fit at the cursor. For these the server reads
the editor's text before the cursor (the only place it reads source text),
tracking open lists and skipping strings and comments:

- after `name.` or `name.par`: the fields of the record type a parameter
  `name` declares, used or not, or that the compile recorded for a name `name`
  written in the file (of each, when they differ), or, after an enum's name,
  its values. A binder whose type is only inferred (a `let*`, map, loop or
  `match` binder) offers fields only once the last good compile uses it;
- inside an open list: the keywords its head takes, less those written in it
  already, bare (`:task "t"`) or heading a closed list (`(:fills …)`,
  `(:language …)`): a prompt application's slots (`:task`), the inputs of the
  workflow in `(call w …)`, the parameters of the procedure in
  `(bind-proc (proc-ref p) …)`, a built-in form's keywords. A procedure or role
  call takes positional arguments, so it gets none.

Nothing fits inside a string or a comment. A string, a comment and an atom
end at their line's end, so an unclosed string or `[` costs the rows of its
own line only. A guess that does not fit offers a name that the next save's
diagnostics refuse, nothing worse: a binder spelled like a prompt
(`(let* ((judge `) is offered that prompt's slots, and an imported prompt's
slots are offered under each of its spellings.

**From the last good compile.** While the document has unsaved edits, is
compiling or fails to compile, completion answers from its last successful
compile, with `isIncomplete=true`: a stale name offered there is harmless,
because a wrong one gets a diagnostic at the next save (the rule and its
authority are in the
[design](design/workflow_lisp_language_server.md#completion-from-the-last-good-compile)).
The server keeps that compile per open document until the
document closes. A document with no successful compile since it was opened
gets the registered form heads only. Configuration-stale, unavailable, closed,
unassociated, malformed and index-failed entries get nothing; an index that
failed to build for one compile is not built again for it. Only
completion answers this way: definition, hover, find-references, document
symbols and semantic tokens stay closed outside a current compile.

### Highlighting

An `.orc` file is coloured by two layers
([design](design/workflow_lisp_language_server.md#highlighting)):

- a Vim syntax file in this repository, `editors/nvim/syntax/orc.vim`,
  colours what a token's spelling and its place after `(` decide: at once, in
  any state of the file, without the server;
- the server's semantic tokens colour names, from the last successful compile
  of the saved file.

The server sends no token for what the syntax file colours, so a form head, a
literal or a keyword has one colour whether the file compiles or not; a
compile only adds colours, on names.

#### What the syntax file colours

The file is generated from the compiler's form registry
(`python -m orchestrator.lsp.vim_syntax > editors/nvim/syntax/orc.vim`); a
test fails when a registered form is missing from it. A form head is a
keyword looked up only directly after `(`: `:max`, a string, an argument named
`max` and a look-alike such as `my-let*` or `list/map-effect-x` are not heads.
Colours are those of seoul256 (dark), the theme it was checked with:

| Group | Colours | Default link | seoul256 |
| --- | --- | --- | --- |
| `orcDefine` | definition forms: `workflow-lisp`, `defmodule`, `import`, `export`, `defproc`, `defworkflow`, `defprompt`, `defrecord`, `defunion`, `defenum`, `defpath`, `defschema`, `defmacro`, `defun` | `Define` | orange `#e19972` |
| `orcSpecial` | special forms: `let*`, `if`, `cond`, `match`, `bind-proc`, `proc-ref`, `let-proc`, `loop/recur`, `done`, `continue`, `record`, `variant`, `parallel`, `watch`, `with-lead`, `with-observer`, `expose`, … | `Statement` | bold green `#98bc99` |
| `orcBuiltin` | built-in operators: `list/take`, `list/map`, `=`, `and`, `string/concat`, … | `Function` | pale yellow `#dfdebd` |
| `orcEffect` | effect forms: `provider-result`, `command-result`, `request-input`, `agent`, `run-ref`, `list/map-effect`, `with-live-providers`, `with-live-provider-peers` | `Exception` | strong pink `#e12672`, the effect colour, used for nothing else |
| `orcMacro` | the library macro `review-revise-loop` | `Macro` | |
| `orcKeyword` | a keyword: `:who`, `:fills`, `:text` | `PreProc` | olive `#bdbb72` |
| `orcString`, `orcEscape`, `orcPlaceholder` | a string, to the end of the line when its quote is not closed; `\\`, `\"`, `\n`, `\t`; `{name}` in any string (`{{` is a literal brace) | `String`, `SpecialChar`, `Special` | blue-grey `#98bcbd`; peach `#ffbd98` for an escape and a placeholder |
| `orcNumber`, `orcBoolean`, `orcComment` | as the reader reads them (`-2`, `.5`, `1e5`; `true`) | `Number`, `Boolean`, `Comment` | `#ffde99`; `#999abd`; green-grey `#719872` |
| `orcParen` | `(` and `)` | none: the normal text colour | `#d9d9d9` |
| `orcType`, `orcConstant` | guesses by spelling: an atom that starts with a capital (`Verdict`, `List[String]`); an atom of two or more capitals (`APPROVE`) | `Type`, `Constant` | gold `#dfbc72`; teal `#6fbcbd` |

Not coloured: `->`, names (until the server's tokens arrive), retired and
compiler-private heads. One false colour: a binder spelled like a form head
that opens its binding pair (`(defproc f ((list Int)) …)`) gets the head's
colour.

#### What the server colours

The legend is `tokenTypes = [macro, parameter, function, type, variable, namespace, enumMember, property]`,
`tokenModifiers = [declaration, definition, prompt, effect, readonly]`; it only
grows, so the prompt tokens keep their numbers. `prompt` and `effect` are
custom modifiers, which clients that do not know them ignore.

| Name | Token |
| --- | --- |
| the name in `defproc`, `defworkflow`; in `defrecord`, `defunion`, `defenum`, `defpath`, `defschema`; in `defmodule` | `function`; `type`; `namespace`; each with `declaration`, `definition` |
| a procedure or workflow call head; the name in `(proc-ref name)` | `function`; a call head with `effect` when the procedure it calls has inferred effects (at a role call, the role's specialization: `planner` in `(planner (plan-steps …))`) |
| a role: a `let*` name bound to `bind-proc` or `proc-ref` | `function` with `declaration`, `definition`; a use that is not a call, `function` |
| a written type: a parameter's, `->`, a field's (a `loop-state` seed field's included), a prompt slot's, in `record` and `variant`, type arguments (`String`, `List[Change]`) | `type` |
| a parameter; a `let*`, `list/map`, `list/map-effect`, `loop/recur`, `match` or named `parallel` branch binder | `parameter`; `variable`; with `declaration`, `definition` where bound, without at each use |
| a provider extern (`providers.claude`) | `variable` with `readonly` |
| the module path in `(import M …)`; a name in `:only (…)` or in `(export …)` | `namespace`; the token type of what it names, without modifiers |
| a variant or enum member where declared, in a `match` pattern (`DONE` in `((DONE done) …)`), in `(variant U DONE …)`; a whole `Pace.FAST` | `enumMember`; with `declaration`, `definition` where declared |
| a record field, a variant's field, a `loop-state` seed's field or a prompt slot where declared (`steps` in `(defrecord Plan (steps List[String]))`, `task` in `(:fills (task :text))`) | `property` with `declaration`, `definition` |
| a `defmacro` name; the head of a macro call (`with-phase`, `twice` in `(twice x)`) | `macro` with `declaration`, `definition`; `macro` |
| prompts | as in [Prompt highlighting](#prompt-highlighting) |

A dotted `plan.steps` is one token and has its root's colour; a field is
coloured only where it is declared, not after a dot nor as a `record` keyword.
Every token joins a compiler fact to an original identifier by exact span;
nothing is matched by name, and when one fact source gives an identifier two
answers it gets none. A macro call's head comes from the compiler's record of
that expansion; a library macro that is a registered form
(`review-revise-loop`) keeps the syntax file's `orcMacro` and gets no token.
No token: anything else inside a `defmacro` or a macro call's arguments,
a specialization's body (a generic body is coloured as written; a call in it
has `effect` when some specialization of the called procedure in the program
has effects, and is plain when the program specializes it nowhere), a
`let-proc` local's name (its call is a call head, with the local's effects,
joined to the local by the call's exact span; a call that joins to no typed
procedure gets no token), a macro named in `:only (…)`, and keywords. Binders
and uses get one colour: `declaration` marks the binder for a theme that
styles it.

Tokens come from the current successful compile, like definition. Without one
(unsaved edits, a compile still running, a syntax error, a file never
compiled) the server answers the request with the `ContentModified` error, so
the editor keeps the colours it has, moved with the text, and the server never
sends tokens of an older text. After each compile that makes a document
current, the server sends `workspace/semanticTokens/refresh` to a client that
advertises `workspace.semanticTokens.refreshSupport`, and the editor asks
again: colours appear when the first compile after opening finishes and are
renewed after each save. The server announces `positionEncoding: "utf-16"`
whatever the client offers; every range it sends is in UTF-16 units.

#### Prompt highlighting

Prompt names and `Prompt[T]` parameters carry the custom modifier `prompt`:

| Source | Token |
| --- | --- |
| the name in `(defprompt NAME …)` | `macro` with `declaration`, `definition`, `prompt` |
| a prompt application head, local, `:only`, alias-qualified (`lib.shared`) or canonical, written in `:prompt` (phased or not), as a `request-input` question, inside a `let-proc` local, or as the argument of a `Prompt[T]` parameter at each call (a role from `std/ask`, any wrapper) | `macro` with `prompt` |
| an extern prompt name in `:prompt` (`prompts.review`) | `macro` with `prompt` |
| a `Prompt[T]` parameter in a `defproc` parameter list | `parameter` with `declaration`, `definition`, `prompt` |
| that parameter's uses in the procedure's body | `parameter` with `prompt` |

Every token joins a node the compiler kept to its original syntax by exact
span; nothing is matched by name. Slot names, fill keywords and an
application that a macro produces or receives as an argument get no token; a
prompt named in an `(import … :only (…))` list is a `macro` without `prompt`.

#### Colours in Neovim

With the [Neovim plugin](#neovim) set up, both layers are on: the plugin's
path holds the syntax file, and Neovim (0.9 and later) asks the server for
tokens by itself and supports the refresh. Prompts take the theme's colour for
`@lsp.type.macro` (in the default theme, linked to `Constant`); to give them
their own, add to `init.lua`:

```lua
vim.api.nvim_set_hl(0, "@lsp.typemod.macro.prompt.orc", { link = "Special" })
```

What to see, checked in headless Neovim 0.12 with seoul256 on
`workflows/examples/ask_roles.orc`:

- On opening, before any compile: the syntax file's colours (definition forms
  orange, `let*` and `bind-proc` bold green, `list/map-effect` pink, `:who`
  olive, strings, numbers, `Verdict` gold, parentheses plain); names plain.
- A few seconds later (one compile): names too. `planner` at its call
  `(planner (plan-steps …))` is pink like `provider-result`
  (`@lsp.typemod.function.effect.orc`, which the syntax file links to
  `orcEffect`); `planner` where bound, `run` and `ask` pale yellow
  (`Function`); `Plan`, `String`, `List[String]` gold (`Type`);
  `providers.claude` teal (`@lsp.typemod.variable.readonly.orc`, linked to
  `Constant`); `ask_roles` and `std/ask` light blue (`@module`, linked to
  `Structure`, `#97dddf`, close to the strings' `#98bcbd`; see the optional
  relink below); parameters and locals Neovim's `@variable` (`#e0e2ea`,
  almost the normal text colour; in a 256-colour terminal without
  `termguicolors` no colour at all).
- An unsaved edit, even one that unbalances the parentheses: the names keep
  their colours, moved with the text; typed text has the syntax file's colours
  at once (a new `(provider-result …` is pink), and a new name is plain until
  the next successful save.
- A saved file that does not compile: every line keeps the syntax file's
  colours (the line after an unclosed quote included: a string ends at its
  line), the names keep the colours of the last good compile, and the
  diagnostic says what is wrong. A file that never compiled shows the syntax
  file's colours only.

To change a colour, link or set a group after the configuration above, for
example:

```lua
vim.api.nvim_set_hl(0, "orcEffect", { link = "Special" })                 -- effect forms and effectful calls
vim.api.nvim_set_hl(0, "orcKeyword", { link = "Constant" })               -- :keywords
vim.api.nvim_set_hl(0, "orcParen", { link = "Delimiter" })                -- parentheses, plain by default
vim.api.nvim_set_hl(0, "@lsp.type.namespace.orc", { link = "Repeat" })    -- module paths: blue #719cdf in seoul256, not string-like
vim.api.nvim_set_hl(0, "@lsp.type.parameter.orc", { link = "Identifier" }) -- parameters
vim.api.nvim_set_hl(0, "@lsp.mod.declaration.orc", { underline = true })  -- every binding and defined name
```

The `namespace` default stays Neovim's `@module` (a theme picks its colour);
in seoul256 that is next to the strings' colour, and the `Repeat` line above
tells them apart. Module paths appear only in `defmodule` and `import` lines.

Members, fields and macros take Neovim's defaults: `enumMember` links to
`@constant` (`Constant`, the colour the syntax file already gives a name in
capitals: `DONE` keeps it, and `Pace.FAST`, plain before a compile, gets it),
`property` to `@property` (`Identifier`), and `macro` to the theme's macro
colour. Prompts are `macro` too, so a macro call looks like a prompt unless
the prompt group names its own colour. The syntax file links no `macro`
group: Neovim applies a default link even over a group a configuration
cleared with `{}`, so one would change a prompt style already set. To draw
macro calls and `defmacro` names like the library macro `review-revise-loop`
while prompts stay bold in the normal text colour, after the colour scheme:

```lua
vim.api.nvim_set_hl(0, "@lsp.type.macro.orc", { link = "orcMacro" })      -- macro calls, defmacro names
vim.api.nvim_set_hl(0, "@lsp.typemod.macro.prompt.orc",                   -- prompts, drawn over it
  { bold = true, fg = vim.api.nvim_get_hl(0, { name = "Normal" }).fg })
vim.api.nvim_set_hl(0, "@lsp.type.property.orc", { link = "Type" })       -- fields and slots where declared
vim.api.nvim_set_hl(0, "@lsp.type.enumMember.orc", { link = "Number" })   -- variants and enum members
```

A configuration that clears `@lsp.type.macro.orc` (`{}`) so that prompts take
no colour from it leaves macro calls without a colour of their own.

Known limit: Neovim draws a name's token over the syntax colour and keeps any
attribute the token's group does not set. A parameter or local spelled like a
form head and opening its binding pair (`(defproc pick ((match Int)) …)`)
therefore keeps the head's bold. A group with `nocombine` replaces instead,
but it must then name its colour (a link cannot carry `nocombine`); this
clears the bold and draws parameters and locals in the normal text colour,
placed after the colour scheme:

```lua
local normal = vim.api.nvim_get_hl(0, { name = "Normal" })
for _, group in ipairs({ "@lsp.type.parameter.orc", "@lsp.type.variable.orc" }) do
  vim.api.nvim_set_hl(0, group, { fg = normal.fg, ctermfg = normal.ctermfg, nocombine = true })
end
```

In a 256-colour terminal, `@variable` sets no colour, so without such a line a
binder spelled like a built-in operator (`list`) also keeps the operator's
colour.

A syntax group is named in the table above; a name's group is
`@lsp.type.TYPE.orc`, `@lsp.mod.MODIFIER.orc` or `@lsp.typemod.TYPE.MODIFIER.orc`
(the most specific one that sets a colour wins). `:Inspect` on a token lists
both: under "Syntax" the file's group, under "Semantic Tokens" the server's.
"No items found" under "Semantic Tokens" means no compile has succeeded yet:
check `:checkhealth vim.lsp` and the file's diagnostics
([Checking and restarting](#checking-and-restarting)).

#### VS Code and other editors

The repository holds no VS Code extension; the server works with any
extension that starts a generic stdio language server, and the syntax file is
for Vim and Neovim only, so VS Code shows the server's names on uncoloured
text. With semantic highlighting on
(`"editor.semanticHighlighting.enabled": true`), the theme's colours for the
token types apply, and settings rules select a type, a type with a modifier,
or any type with a modifier (this has not been checked in VS Code here):

```json
"editor.semanticTokenColorCustomizations": {
  "rules": {
    "macro": "#c586c0",
    "macro.definition": { "foreground": "#c586c0", "bold": true },
    "*.prompt": { "italic": true },
    "function.effect": "#e12672"
  }
}
```

## Freshness And Restart Rules

Every accepted result is bound to exact raw-byte SHA-256 revisions for the
complete compiler-read `.orc` closure, including builtin standard-library
files. Source changes invalidate affected open entries and schedule serialized
recompilation. File watchers improve responsiveness, but every navigation
request rechecks the bound source and configuration state even when no watcher
notification arrived. A save performs one disk probe and selects either the
changed-revision observer or the unchanged local-save transition, never both.
The pure-projection export helper likewise keys untraced reuse by canonical
path and exact content; traced compiler reads continue to bypass that cache.

Initialization configuration is immutable for the server lifetime. Changes to
configured extern or imported-workflow inputs, their recursively imported
source/configuration closure, the compiler-owned builtin-root identity, or the
workspace-root set latch a restart-required state. Reverting the bytes does not
unlatch it; restart the language server (in Neovim:
[Checking and restarting](#checking-and-restarting)). While the state is
latched every request answers nothing, hover says "the server configuration
changed; restart the language server", and the server shows one
restart-required message.

## Current Limits

The features on this page apply to target 2.41. Their tests run a real
server on 2.41 fixtures and on
`workflows/examples/ask_roles.orc`. What stays open is the F2 qualification
of the [tooling contract](design/workflow_lisp_language_server.md), CLI and
LSP diagnostic parity for these sources, recorded **OPEN_NOT_WAIVED**: the
same source graph, roots and hashes do not establish terminal diagnostic
parity, and the F2 acceptance contract and its checks are unchanged.

What the server does not do:

- **Analyse unsaved text.** Only completion answers in an unsaved buffer,
  from the last good compile and the text before the cursor
  ([Completion](#completion)); every other request waits for a save.
- **Report every error at once.** A compile usually stops at its first
  blocking diagnostic; there is no multi-diagnostic recovery.
- **Reuse work between compiles.** Each open and save compiles the file's
  whole import closure; there is no compile cache or incrementality.
- **Search the workspace.** Find-references lists the uses that the compiles
  of the open files hold ([Find references](#find-references)); there are no
  workspace symbols.
- **Rename, format, offer code actions or signature help.**
- **Colour the text passed to a macro call** as names: only the call's head
  is coloured ([What the server colours](#what-the-server-colours)).
- **Serve more than one workspace root, or a compile policy other than the
  production default** ([Workspace And Initialization](#workspace-and-initialization)).

These are absent, not partial. The server holds no editor-specific code: the
Neovim files in `editors/nvim` are the repository's only editor integration,
and with them a file that exports more than one workflow answers nothing but
`entry_workflow_required`
([Diagnostics that point at the setup](#diagnostics-that-point-at-the-setup)).
Diagnostic publication and compile progress follow the
[current-only diagnostic and compile-progress contract](design/workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md).
Analysis of unsaved text, multi-diagnostic recovery and incrementality need
the frontend prerequisites P1–P5 of the tooling contract, which are designed
separately and not scheduled.

For the owning contract and rationale, see
[Workflow Lisp Language Server](design/workflow_lisp_language_server.md) and
its
[Compiler Artifact Compatibility](design/workflow_lisp_language_server.md#compiler-artifact-compatibility)
section.
