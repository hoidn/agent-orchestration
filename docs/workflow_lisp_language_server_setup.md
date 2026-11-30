# Workflow Lisp Language Server Setup

Status: implemented optional editor tooling

The Workflow Lisp language server provides compiler-owned diagnostics and
closed navigation for saved `.orc` files. It is a read-only stdio server: it
does not execute workflows, create run state, or write build artifacts into the
workspace.

Every source dependency must target 2.40; older headers are refused
and cannot retain callable snapshots. Evaluated semantic/navigation parity
remains **OPEN_NOT_WAIVED** under the [tooling contract](design/workflow_lisp_language_server.md).
Source selection and header validation do not establish successful navigation.

## Install And Launch

Install the optional dependency set from this checkout:

```bash
python -m pip install -e '.[lsp]'
```

Then configure an LSP client to launch:

```bash
python -m orchestrator.lsp
```

The default install remains free of the LSP transport dependency. There is no
bundled editor extension or syntax-highlighting grammar; adapt the command and
initialization fields below to the generic-LSP configuration shape used by
your editor.

## Workspace And Initialization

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
- document symbols for directly authored `defmodule`, `defproc`,
  `defworkflow`, `defenum`, `defpath`, `defrecord`, `defunion`, `defschema`,
  `defresource`, and `deftransition` definitions, with full-form ranges and
  exact name-token selection ranges;
- semantic tokens (`textDocument/semanticTokens/full`) for prompts, described
  in [Prompt highlighting](#prompt-highlighting);
- hover (`textDocument/hover`), described in [Hover](#hover); and
- deterministic, namespace-preserving completion for compiler-visible
  local/imported procedure and workflow names plus registered form heads.
  Procedure/workflow rows remain distinct even at the same label and show
  compiler-rendered parameter/return details; procedure details also show
  declared effects: they distinguish
  optional authored restrictions from inferred effects and mark unresolved
  generic hooks incomplete. Form completion omits private/compatibility heads
  under the versioned source-admission rules.

### What go-to-definition covers

**Save first.** Go-to-definition (Neovim `gd` mapped to
`vim.lsp.buf.definition`) answers only from the current successful compile of
the saved file: in an unsaved buffer, in a file that does not compile, or
while the compile runs, every request answers `null` and the editor does
nothing. Answering from the last good compile is not done, because an edit on
another line can change what a name means (a new binding that shadows it, a
renamed definition) and the old answer would then be wrong.

| Cursor on | Goes to |
| --- | --- |
| a procedure or workflow call head (also a role's head, e.g. `planner`) | the `defproc` or `defworkflow` called (for a role, the procedure it wraps, e.g. `std/ask`'s `ask`) |
| `(proc-ref name)`'s name | the `defproc` |
| a prompt application's head: in `:prompt`, a `request-input` question, passed to a role or a `Prompt[T]` parameter; local, `:only`, alias-qualified or canonical spelling | the `defprompt` form |
| a type name written as a type: parameters, `->` results, prompt slot types, record and union fields, `record` and `variant` forms, `List[T]` and other type arguments | the `defrecord`, `defunion`, `defenum` or `defpath` form, when the type holds exactly one such definition (`List[Change]` goes to `Change`; `Map[A B]` with two answers `null`) |
| a local name: a parameter (a `Prompt[T]` one included, and a `let-proc` local's own parameters), a `let*`, `list/map`, `list/map-effect` or `match` binder, a `loop/recur` binder (`((s 0))` or the `:state` form's `(fn (state) …)`; its uses in `:on-exhausted` included), at each use | the binding name, the innermost binding in scope; a dotted `plan.steps` goes to `plan`. Not covered: a name a `let-proc` local captures from the enclosing scope (the compiler passes it as a hidden parameter with no binding span), which answers `null` |
| the module path in `(import M …)` | the top of `M`'s file |
| a name in `:only (…)` | the exported procedure, workflow, prompt or type |

Everything else answers `null`: a field after a dot, a provider or prompt
extern (`providers.claude`, `prompts.review`: bound in the extern files, no
source), a standard operator (`list/take`), a form head, a macro head, a
`match` pattern's variant name, a name inside a macro's arguments or a macro's
expansion, a name at its own binding or definition, and anything the compiler
generated.

The procedure, workflow, `proc-ref` and in-place prompt rows are exact: a
failed or conflicting original-syntax/compiler-catalog join fails the whole
navigation index. The other rows are lenient: a compiler fact that does not
join by span to the authored identifier is skipped, and a token that would get
two different targets gets none. No row reads source text or resolves names
in the server.

### Hover

In Neovim, `K` on a name (the default mapping to `vim.lsp.buf.hover` once
the server is attached; no configuration needed) opens a float with what the
current compile of the saved file knows about it. The answer is Markdown:
first, when the compiler typed the name or the form it heads, a block of
`name: Type` lines; then a line `**kind** name · file:line` (files relative
to the standard-library root or the workspace); then what is there, authored
text as a `lisp` block (common indentation removed) and compiler text as a
`text` block. A block holds at most 12 lines and 800 characters; what is cut
becomes a last line `… (+N lines)`.

| Cursor on | Hover shows |
| --- | --- |
| a prompt reference (a prompt application's head, a prompt passed to a role or wrapper, a `request-input` question) | the `defprompt` header as written, the decoded template text, file and line |
| a procedure or workflow call head, `(proc-ref name)`'s name, the name in its own `defproc` or `defworkflow`, an `:only` procedure | the parameters, result and effects completion shows. At a role (`planner`) or wrapper call: the procedure it was made from, then a line `this call -> Plan …` with this call's result and inferred effects |
| a type name where go-to-definition answers, an `:only` type | the `defrecord`, `defunion`, `defenum` or `defpath` form |
| a use of a parameter or local name | its type (`task: String`) and the line that binds it |
| a dotted access `plan.steps` | `plan.steps: List[String]` and `plan: Plan`, and the line that binds `plan` |
| a binding name | its type, when all its uses have the same one, and its line |
| the head of a form (`list/map-effect`, `list/take`, a call) | the type of the whole form, `(list/take …): List[String]` |
| a provider extern (`providers.claude`) or prompt extern | its type and what the extern file binds it to |
| the module path in `(import M …)` | `module M` and its file |

It answers nothing (`null`, which Neovim reports as "No information
available") on a literal, a fill or argument keyword, a field's declaration,
a variant name in a pattern, a macro head or anything inside a macro's
arguments or expansion, and the meaning of a built-in form or of its keywords
(`:max`): the compiler keeps no such fact. A type is not shown where the
compiler typed the text twice with two results, where two procedures typing
the same text disagree, or where the type has a compiler-generated name (a
`loop/recur` `:state` record); a generic body shows its type parameters
(`T`), a call site the caller's types. Known gaps: a field access written as a
`record` field value (`:text note.text`) shows only its root's type, and a
call lowered inside `list/map` has no type; neither shows a wrong one.

Without a current compile, hover answers one line that says why, with no
range and no older fact: "No hover: unsaved changes. Save to compile and
refresh it.", "No hover yet: the saved text is compiling.", "No hover: the
saved text does not compile; see the diagnostics.", "No hover: the compile
failed inside the server; see its log.", or "No hover: the server
configuration changed; restart the language server." An editor that hovers
on mouse rest shows these lines often.

Document symbols are likewise closed: null for dirty, compile-pending,
dependency-invalidated, language-failed, server-failed, configuration-stale,
superseded, closed, or unassociated documents. Completion uses
visibility and registry membership only; it does not impose or infer a nominal
type taxonomy. Generated, expanded, specialized, or span-ambiguous definitions
do not become best-effort symbols.

Implemented L2 completion has a three-way surface. A current successful
snapshot keeps the full callable and form list with `isIncomplete=false`.
Valid dirty, current-pending,
language-failed, or server-failed open entries receive only the
**process-frozen form registry** with `isIncomplete=true` and **no stale
callable** rows. Configuration-stale, unavailable, closed, unassociated,
malformed, and index-failed entries remain empty. Definition and document
symbols stay closed outside current success.

### Prompt highlighting

The server colours prompts through standard semantic tokens, so a client that
supports them needs no extension or grammar. The legend is
`tokenTypes = [macro, parameter]`,
`tokenModifiers = [declaration, definition, prompt]`; `prompt` is a custom
modifier on every token below, which clients that do not know it ignore:

| Source | Token |
| --- | --- |
| the name in `(defprompt NAME …)` | `macro` with `declaration`, `definition`, `prompt` |
| a prompt application head, local, `:only`, alias-qualified (`lib.shared`) or canonical, written in `:prompt` (phased or not), as a `request-input` question, inside a `let-proc` local, or as the argument of a `Prompt[T]` parameter at each call (a role from `std/ask`, any wrapper) | `macro` with `prompt` |
| an extern prompt name in `:prompt` (`prompts.review`) | `macro` with `prompt` |
| a `Prompt[T]` parameter in a `defproc` parameter list | `parameter` with `declaration`, `definition`, `prompt` |
| that parameter's uses in the procedure's body | `parameter` with `prompt` |

Every token joins a node the compiler kept to its original syntax by exact
span; nothing is matched by name. Slot names, fill keywords, names in an
`(import … :only (…))` list, and an application that a macro produces or
receives as an argument get no token.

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

#### Neovim

Neovim (0.9 and later) asks for tokens by itself and supports the refresh.
This `init.lua` is complete for a project with a `providers.json` and `.orc`
files whose prompts are written inline with `defprompt`:

```lua
vim.filetype.add({ extension = { orc = "workflow-lisp" } })
local REPO = "/path/to/agent-orchestration"
vim.api.nvim_create_autocmd("FileType", { pattern = "workflow-lisp", callback = function(args)
  local root = vim.fs.root(args.buf, "providers.json")
  vim.lsp.start({ name = "workflow-lisp", cmd = { "python", "-m", "orchestrator.lsp" },
    cmd_env = { PYTHONPATH = REPO }, root_dir = root,
    init_options = { source_roots = { root }, provider_externs_path = "providers.json" } })
end })
vim.api.nvim_set_hl(0, "@lsp.typemod.macro.prompt.workflow-lisp", { link = "Special" })
```

- `vim.filetype.add`: Neovim (0.12 checked) gives `.orc` files no filetype.
  The filetype names the autocommand's pattern and is the suffix of every
  highlight group below.
- `vim.fs.root(args.buf, "providers.json")`: the nearest directory above the
  file that holds `providers.json` becomes the one workspace root and the
  source root. With none above the file, `root` is `nil`, the server refuses
  to initialize (`lsp_workspace_root_count_invalid: initialization requires
  exactly one distinct canonical workspace root`), Neovim shows that error,
  and the file gets no diagnostics and no colours.
- `cmd_env = { PYTHONPATH = REPO }`: needed only when the `orchestrator`
  package is not installed from this checkout; set `REPO` to the checkout.
- `python` must import `pygls`: `python -m pip install -e '.[lsp]'` from the
  checkout installs both the package and `pygls` (then `PYTHONPATH` is not
  needed); with only `PYTHONPATH`, install `python -m pip install
  'pygls>=2.1.1,<3'` into that interpreter.
- `provider_externs_path`: the project's provider bundle, as `--provider-externs-file`
  gives it to the CLI. A project that also has a `prompts.json` (extern prompt
  names such as `prompts.review`) adds `prompt_externs_path = "prompts.json"`
  to `init_options`. Name only a file that exists: a named file that is
  missing refuses initialization (`workflow_lisp_manifest_missing` with its
  path), as the CLI refuses it, and Neovim shows that error.
- `nvim_set_hl` (optional): gives prompts their own colour. Without it the
  theme's colour for `@lsp.type.macro` applies (in the default theme, linked
  to `Constant`).

What to see: a few seconds after the file opens (one compile), prompt names
are coloured, and they stay through unsaved edits and are renewed after each
save. To check, put the cursor on a prompt name and run `:Inspect`; under
"Semantic Tokens" it lists `@lsp.type.macro.workflow-lisp` and
`@lsp.typemod.macro.prompt.workflow-lisp`, plus
`@lsp.typemod.macro.declaration.workflow-lisp` and
`@lsp.typemod.macro.definition.workflow-lisp` on a `defprompt` name; a
`Prompt[T]` parameter shows `@lsp.type.parameter.workflow-lisp`. "No items
found" means no compile has succeeded yet: check `:LspInfo` (or
`:checkhealth vim.lsp`) and the file's diagnostics.

No VS Code client extension is documented here; the server works with any
extension that starts a generic stdio language server. With semantic
highlighting on (`"editor.semanticHighlighting.enabled": true`), the theme's
`macro` colour applies, and settings rules select a type, a type with a
modifier, or any type with a modifier (this has not been checked in VS Code
here):

```json
"editor.semanticTokenColorCustomizations": {
  "rules": {
    "macro": "#c586c0",
    "macro.definition": { "foreground": "#c586c0", "bold": true },
    "*.prompt": { "italic": true }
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
unlatch it; restart the language server.

## Current Limits

Evaluated-entry availability is narrower than the legacy LSP surface. For
the demonstrated W3 sources, CLI and LSP select the same source graph and
builtin helper, but the LSP still terminates with
`evaluated_execution_unavailable` after graph
compilation. Selection/root/hash/read-trace parity does not establish a
successful evaluated snapshot, semantic navigation or terminal diagnostic
parity. Evaluated F2 remains **OPEN_NOT_WAIVED**; the existing F2 acceptance
contract and legacy checks remain unchanged. L2 may supply its existing frozen
static-form recovery response, never stale callables.

The implemented v1/L0/L1/L2/L3/L4/L5 surface intentionally has no unsaved-buffer
analysis. It has no multi-diagnostic recovery,
compile cache or incrementality, rename, formatting, code
actions, semantic tokens beyond prompts, multi-root workspace support, or non-default compile
policy. These are not partial server features. L3 ships immutable exact
per-source entry selection over the MR-4 reentrant compiler substrate. L4
ships the
[current-only diagnostic and compile-progress contract](design/workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md)
without adding dirty-buffer analysis, a second contribution store, progress
percentages, public compiler cancellation, or editor-specific production
code. The frontend
prerequisites P1–P5 and any other successor work remain separately designed
and scheduled.

For the owning contract and rationale, see
[Workflow Lisp Language Server](design/workflow_lisp_language_server.md) and
its
[Compiler Artifact Compatibility](design/workflow_lisp_language_server.md#compiler-artifact-compatibility)
section.
