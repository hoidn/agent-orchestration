# Python Workflow Frontend

## Metadata

- **Kind:** frontend architecture and authoring contract
- **Status:** accepted; subset implemented, with provider options, fill
  binding, the functions' manifest default and a parallel map
- **Implementation target:** Python 3.11+, generated Workflow Lisp target
  2.41 (the default and only admitted `TARGET`)
- **Authority:** this document owns Python authoring and generation only. The
  contracts below continue to own compilation, execution and recovery.
- **Proposed update:** the last section,
  [Proposed Update](#proposed-update-provider-options-parallel-map-and-staying-current),
  is a draft for the owner (2026-12-02). Three parts of it were selected and
  are built (the coverage test; the provider options with the one-file gaps
  1 and 2; the parallel map with its list readers and the operators on
  Booleans); the rest is not accepted and not built. Every other
  section states the implemented contract; a sentence there that begins
  "Proposed" points into the draft.

## Purpose And Decision

Authors write typed workflow definitions in Python, build inspectable ordinary
`.orc` source, and execute it through the existing compiler and evaluated
runtime. Python is a source generator, never a second workflow interpreter.
The public import is `orchestrator.py`; commands are `orchestrator py build`,
`orchestrator py check`, and `orchestrator py run`. `orchestrator` is the actual
installed executable in `pyproject.toml`.

Use registration followed by symbolic tracing at build time. This admits
forward references, ordinary module reuse, typed effects and explicit bounded
control without parsing or translating Python function bodies. The alternatives
are a Python AST compiler, which duplicates language semantics, and immediate
execution, which bypasses durable runtime authority. Neither is selected.

This choice makes native Python control flow over runtime values unavailable,
requires source-backed definitions for reproducible builds, and gives static
Python checkers less knowledge than the `.orc` compiler. It does not promise a
Pyright plugin or ordinary-Python execution of a decorated workflow.

## Governing Contracts And Existing Owners

Read [the documentation hub](../index.md) and
[capability matrix](../capability_status_matrix.md) before extending admission.

| Concern | Existing authority and implementation |
| --- | --- |
| One semantic compiler | [Language principles](workflow_language_design_principles.md), [frontend baseline](workflow_lisp_frontend_specification.md) |
| Types, imports and concrete specialization | `workflow_lisp/compiler.py`, `modules.py`, `type_env.py`; `compile_stage3_entrypoint` and its linked catalogs |
| Target 2.39 procedure inference | [Procedure contracts](../lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239), [effect contract](workflow_lisp_effect_ledger_simplification.md) |
| Closed compilation and configuration | `FrontendBuildRequest`, `workflow_lisp/closed/artifact.py:build_closed_program_bundle` |
| Typed prompt assembly | [Prompt fragments](../lisp_workflow_drafting_guide.md#authoring-prompt-fragments), `workflow_lisp/prompts.py` |
| Typed host questions and replies | [Durable host input](workflow_lisp_durable_host_input.md), [DSL](../../specs/dsl.md#evaluated-durable-host-input-target-240) |
| Effect identity, memo, replay | [Evaluated execution](workflow_lisp_evaluated_execution.md), [state](../../specs/state.md) |
| Run, locks and recovery | [CLI contract](../../specs/cli.md), `cli/commands/run.py:run_workflow`, `cli/commands/resume.py` |
| Diagnostic locations | `LispFrontendDiagnostic.span`, `form_path`, `notes`, and existing renderer |

The new frontend cannot widen evaluated admission. In particular it cannot
restore retired effects, make unqualified provider/parallel features qualified,
or admit imported source at another target. A Python module's `TARGET` constant
defaults to `"2.41"`, the one admitted target. Any other value reaches the
compiler in the generated header and refuses there (`target_dsl_unsupported`).

## Public Authoring Surface

### Types And Values

```python
from enum import Enum
from orchestrator.py import (
    record, variant, RelPath, Text, Doc, PathOf, Value, Out,
    Prompt, prompt, Provider, Command,
    workflow, proc, pure, match, when, loop, cont, done,
    build, check, run, import_orc, ask, HostReply, host_input,
)

class Verdict(Enum):
    ACCEPT = "accept"
    REVISE = "revise"

class ReportPath(RelPath, under="reports", must_exist=True):
    pass

@record
class Draft:
    text: str

@variant
class Completed:
    report: ReportPath

@variant
class Blocked:
    reason: str

Attempt = Completed | Blocked
```

`@record` registers ordered annotated fields and provides a constructor.
`@variant` registers a named case, including an empty case; a union of these
classes is the closed union type. Named module-level aliases such as `Attempt`
provide the emitted union name. Resolve aliases after module import, choose a
single defining owner, and reject ambiguous competing declarations rather than
depending on dictionary traversal order. Re-exporting the same owned type does
not declare a new type. Different modules may declare the same short name.

Type mapping is direct: `str`, `int`, `float`, `bool`; declared enums, records,
paths and variant unions; supported `list[T]` and `T | None`
map to their existing `.orc` types. Recursive, `Any`, arbitrary object and
unsupported Python annotations fail at the author location. There is no new
coercion or schema validator. Callable parameter and return annotations are
required. `@workflow` and `@proc` also accept `returns=T` as an explicit
return annotation alternative; conflicting alternatives are errors. `@pure`
requires the Python `-> T` annotation and has no `returns=` keyword.

Optional annotations cover inputs and produced values. Authored `None` literals
are refused because the current source language has no null constructor; the
frontend does not synthesize a helper to manufacture one.

Enum **values**, not Python member names or `str(member)`, are emitted wire
tokens. Values must be unique strings admitted as `.orc` enum identifiers;
aliases, integer values and invalid tokens are rejected. `Verdict.ACCEPT`
therefore emits `Verdict.accept`. `RelPath` uses existing path validation and
does not turn a Python filesystem path into an unvalidated string.

Cases retain the ordinary flat `.orc` union shape, for example
`{"variant": "Completed", "report": "reports/result.md"}`. A bare case such
as `Completed` is **not** a callable parameter or return type: the existing
compiler does not admit a union case name as a standalone type. Such annotations
produce `python_variant_signature_unsupported`. Use `Attempt` and match inside
the helper, or accept the case's individual fields. No hidden payload records
or implicit case-to-record conversion are introduced.

Symbolic protocol methods and private trace metadata names are reserved fields;
ordinary domain names such as `kind`, `args`, `annotation`, and `site` remain
available. Constructors accept concrete and symbolic field values. Union construction is
resolved against its expected annotated/branch type; unresolved or conflicting
union ownership is an error. Record fields are readable on symbolic values;
union-case fields are readable only on the corresponding `match` binder.
The `.orc` compiler remains responsible for nominal compatibility and proof.

### Prompts And Effects

```python
draft_prompt = Prompt(
    file="prompts/draft.md",
    fills={"task": Text},
    returns=Draft,
)

@prompt(returns=Draft)
def inline_draft(task: Text) -> str:
    return "Draft the design for {task}."

author = Provider("codex", model="chosen-model", effort="low")
checks = Command("checks", returns=bool)

@workflow
def draft(task: str) -> Draft:
    return author(draft_prompt(task=task))
```

`Prompt` requires exactly one of `file` and `text`, explicit fill declarations
and a return type. A file is UTF-8 authoring input relative to its defining
Python module; build captures its exact bytes and emits an inline `defprompt`.
It is not a runtime workspace input file. `Text` maps to `:text`; explicit
`Value[T]`, `Doc[PathType]`, `PathOf[PathType]`, and `Out[PathType]` fill
descriptors map to existing `:value`, `:doc`, `:path`, and `:path :out` kinds.
Unsupported renderer/type pairs remain compiler
errors. Prompt application yields a compile-time fragment, only consumed by a
provider call or a host question. It is never stored in
transported runtime values.

`Prompt`, `@prompt` and `Prompt.extern` require `returns=`. Explicit
`returns=str` selects a checked JSON string. A generated call to an
imported Lisp prompt preserves its declaration. An omitted arrow there
selects [ordinary text](live_workflow_results.md) even when the Python
caller expects `str`. The template function's annotation describes the template.

`@prompt` registers the function and its fill signature. At build it calls the
function to obtain one literal template string; arguments are declaration
markers, not runtime strings. The function must return a template without
interpolating its markers. This is the same `Prompt` definition path, not a
second template language. Template placeholders, escaping and completeness are
checked by the existing prompt compiler.

`Prompt.extern("prompts.review", returns=Draft)` references the supplied
prompt-externs manifest instead of declaring a body. A provider call emits the
existing extern prompt, supplied `:inputs`, and declared `:returns` form, which
the compiler checks. The manifest owns the prompt source; it does not declare
the result type. Python cannot replace that source or silently supply a default
binding. Extern applications take positional typed inputs, rather than named
fills; the existing compiler validates the extern binding and input expressions:

```python
review_prompt = Prompt.extern("prompts.review", returns=Draft)

@workflow
def review(task: str) -> Draft:
    return author(review_prompt(task))
```

`Provider(name, model=None, effort=None, timeout_sec=None, *, delivery=None,
fork_session=None, continue_session=None, materialization_attempts=None)`
references an existing
provider extern: `Provider("codex")` emits `providers.codex`, whose value must
come from the supplied provider-externs manifest. There are no default extern
bindings. It does not register an executable or expose credentials.
Calling it records `provider-result`. The call takes the same seven options as
keywords; a value given at the call replaces the declaration's, and `None` at
the call clears it. Each option is written as the `provider-result` keyword of
its name (`fork_session` as `:fork-session`); `delivery` is written as a
keyword value (`delivery="two-turn"` as `:delivery :two-turn`) and every other
option as an expression. The frontend refuses a `delivery` that is not one
plain token (`python_provider_delivery_invalid`) and an unknown keyword
(Python's `TypeError`); the compiler checks the values and their combinations
([provider call options](#provider-call-options)). The prompt owns fills and
return type; there is no second `returns` or `inputs` on the fragment-backed
call.

The compiler admits only a literal, a parameter or bound result, or a field of
one as a fill (`prompt_fill_identity_unsupported`). A fill value of that kind
is written in place: a Python `str`, `int`, `float` or `bool`, a traced
parameter, binder or match payload, or a field of one. Any other value (a
Python list, an enum member, a constructed record or path, a computed value
such as `concat(task, "!")`) is bound before the call in the region that makes
the call, under a binder named for the fill by the callee rule (`_rules`, then
`_rules_2`), and the fill reads that name, as an `.orc` author writes
`(rules (list ...))` in `let*`. The same applies to a host question's fills.
An application used by two calls is bound once for each call. An empty list
is the compiler's refusal (`list_empty_type_context_required`); the frontend
does not guess its type.

`Command(name, *, returns)` references a boundary in the supplied command
manifest; it cannot create or replace that boundary. Calling
`checks("python", "tools/checks.py", *arguments)` supplies the complete argv
and records `command-result`. The existing compiler validates that argv against
the manifest's stable command prefix; the frontend does not synthesize a prefix.
`inputs={name: value}` supplies the
existing typed document input lane when needed. Missing bindings fail through
existing compiler validation. Closure, repeat policy and executable authority
remain in the existing manifest. The existing performer validates structured
output at its provided result path; stdout is not parsed as semantic state.
Paths and numeric argv use native command transport, not Python `str`.

Provider/command calls outside a trace fail. Tracing records every effectful
call in source evaluation order, even when its Python return value is ignored.
An effect reused twice is one bound result, not two invocations.

### Durable Host Decisions At Target 2.40

Use `ask(question, *, returns, timeout_sec=None, show=())`. It emits ordinary
`request-input` and binds a symbolic `HostReply[returns]` result in source
order.
`HostReply[A]` applies the existing generic `std/host` type through the ordinary
`.orc` bridge; it does not declare another nominal union or value codec.
Since 2.40 the compiler skeleton prepares this standard type even when only the
function body uses `ask`, without a HostReply return annotation.

A question is a string, symbolic string or fully applied typed prompt. Local
`Prompt`, decorated `@prompt` and imported prompt declarations use ordinary
named fills, including `Text`, `Value` and runtime `Doc`. An explicit prompt
contract must agree with `returns`. An imported implicit prompt still needs
an explicit host answer type. `Prompt.extern` questions refuse: the
provider extern `:inputs` form is not a Lisp question. Prompt-file bytes are
captured authoring inputs; runtime document bytes remain semantic replay
inputs. `show` contains typed file paths, whose bytes are frozen presentation
evidence under the host-input contract. Omitted/None timeout has no deadline;
a supplied timeout must be an exact positive integer when reached.

`host_input` is the subject-free effect descriptor for an explicit procedure
restriction, such as `@proc(effects=(host_input,))`. Omitted effects infer;
explicit empty restrictions still refuse reachable asks.
Descriptors take declaration objects for subject-bearing effects, for example
`uses_provider(author)` and `uses_command(checks)`.

```python
from enum import Enum
from orchestrator.py import workflow, ask, match, when

TARGET = "2.41"

class Approval(Enum):
    APPROVED = "APPROVED"
    DENIED = "DENIED"

@workflow
def approval() -> str:
    reply = ask("Approve this operation?", returns=Approval, timeout_sec=3600)
    return match(
        reply,
        ANSWERED=lambda answer: when(
            answer.value == Approval.APPROVED,
            then=lambda: "approved",
            else_=lambda: "denied",
        ),
        CANCELLED=lambda _: "cancelled",
        EXPIRED=lambda _: "expired",
    )
```

Outer matching uses the ordinary HostReply union; enum answers use supported
equality and `when`. The [complete approval example](../../workflows/examples/durable_host_input/README.md)
adds a local provider diagnosis, typed verification/evidence and conditional
command actions with complete supplied manifests.

Execution suspends the evaluated run and releases its writer; no Python process
waits for the person. The external host API/CLI settles the exact request;
ordinary resume consumes the typed reply and continues. Serial Python loops
and imported asking procedures use the same dynamic activation/request identity
as emitted Lisp. One request is pending per run; transitive parallel-worker or
child-run asks refuse. The [host design](workflow_lisp_durable_host_input.md),
[state](../../specs/state.md#evaluated-durable-host-input-target-240),
[IO](../../specs/io.md#evaluated-host-input-io-target-240) and
[CLI](../../specs/cli.md#evaluated-host-input-target-240) own answer admission,
settlement, expiration, safe presentation override, invalidation and recovery.
There is no `py resume`, Python continuation store or host mutation during trace.

### Definitions And Symbolic Expressions

Decorators register metadata and the function without running its body.
After import, build resolves annotations with the defining module namespace,
discovers reachable registered definitions, and traces each definition once
using symbolic parameters. Calling a registered definition records a call;
it does not inline or recursively execute its Python function during tracing.
Cycles are diagnosed by the existing compiler. Reachable ignored effectful
calls still make their definitions reachable.

`@workflow` emits `defworkflow`; nested calls emit ordinary workflow `call`.
`@proc` emits `defproc` with omitted `:effects`, using inference.
`@pure` emits `defun`; its body must be pure according to the compiler. Do not
emit `:lowering`. `@proc(effects=())` deliberately imposes the existing
empty restriction. Explicit `uses_command(command)` and
`uses_provider(provider)` and `calls_workflow(workflow)` descriptors map to
existing effect clauses with compiler-resolved subjects, as checked upper
bounds. Imported `.orc`
procedures retain their own lowering declaration.

Supported operator overloads map only to existing operators: numeric arithmetic
and ordering, supported equality, and field projections admitted by the
compiler. `&`, `|` and `~` on traced Booleans write `and`, `or` and `not`,
with a Python `bool` admitted as either operand; nothing is flattened, so
`a & b & c` is `(and (and a b) c)`. Python gives `&` higher precedence than
`==`, so a comparison beside one needs parentheses; a forgotten pair fails at
build, as a non-Boolean operand at compile or as `python_symbolic_coercion`.
Generic list indexing is refused because it has no existing source
operator. Explicit helpers cover boolean combination, list length, a list's
first elements, its head and tail, a fallback for an absent value and string
construction: `all_of`, `any_of`, `not_`, `length`, `take(xs, n)`
(`list/take`), `first(xs)` (`list/head`, typed `T | None` for a traced
`list[T]`), `rest(xs)` (`list/rest`, typed as `xs`), `or_else(value,
fallback)` (`or-else`, typed `T` for a value typed `T | None`, else as the
fallback) and `concat`. Given a Python list, `first` and `rest` carry no type,
as `take` does, and the compiler checks the result. `all_of(*thunks)` and
`any_of(*thunks)` over zero-argument callbacks, including for pure operands,
are the short-circuiting forms; given one list argument instead (a Python list,
or a value typed as a list, which the compiler requires to be `List[Bool]`),
they emit the pure reductions `list/all` and `list/any`, and one argument that
is neither a callback nor a list is refused with `python_when_thunk_required`. `not_(value)` takes a symbolic Boolean value
directly:

```python
from orchestrator.py import all_of, any_of, not_

@pure
def within_limit(count: int, limit: int) -> bool:
    return all_of(lambda: count >= 0, lambda: not_(count >= limit))
```

No float equality, implicit mixed-number conversion or new pure operator is
created.

`bool`, `if`, `while`, `and`, `or`, `not`, iteration, `len`, `str`, formatting,
membership and Python collection mutation over symbolic values fail early.
Python protocols cannot overload these into arbitrary symbolic values safely.
Provide a diagnostic naming the corresponding helper. The keywords `and`, `or`
and `not` stay refused (`python_symbolic_coercion`); the operators `&`, `|`
and `~` above are their traced form. Ordinary Python can
factor **concrete build-time** values; this cannot express runtime branching.

### Branches, Matching And Loops

```python
@record
class Counter:
    count: int

@proc
def describe(attempt: Attempt) -> str:
    return match(
        attempt,
        Completed=lambda c: "completed",
        Blocked=lambda b: b.reason,
    )

@workflow
def bounded(limit: int) -> int:
    return loop(
        state=Counter(count=0),
        max=limit,
        body=lambda s: when(
            s.count >= 2,
            then=lambda: done(s.count),
            else_=lambda: cont(Counter(count=s.count + 1)),
        ),
        on_exhausted=lambda s: s.count,
    )
```

`when(condition, *, then, else_)` requires zero-argument thunks. Each thunk
is traced into its own lexical region; its effects stay in that branch.
Passing eager branch values is an error, including already-recorded effect
results. Both Python thunks run while building, but only the selected generated
branch executes at runtime. Build-time Python IO in either thunk remains author
code and is not made safe by symbolic tracing.

A callback of `when`, `match`, `loop` or `parallel_map` is any callable with the required
parameters: a lambda, or a function defined in the workflow body when an arm
needs more than one expression. The proposed update
[weighs the alternatives to callbacks](#control-flow) and recommends keeping
them.

`match(value, Case=lambda payload: ..., ...)` requires exactly the closed case
set; it lowers to `match`, with an arm-local typed payload binder. An arm cannot
leak that binder to another arm or outer scope. Join result types and
exhaustiveness are ultimately checked by the compiler.

`loop(state=..., max=..., body=..., on_exhausted=...)` lowers to bounded
`loop/recur`. Body and exhaustion receive distinct symbolic state binders.
Every body path ends in `cont(next_state)` or `done(result)`; exhaustion returns
the same result type as `done` and is mandatory, including when the bound is
zero. `cont` preserves the declared state type. These controls are only legal
inside the corresponding loop region; nesting preserves ownership. Python
`for`, `while`, and `cont(...) | done(...)` are not control syntax.

The trace representation contains declarations, expression references and
ordered lexical regions. Its job is hygienic source emission, not typechecking,
effect inference, scheduling or execution. Give generated bindings deterministic
local names; never use object addresses, line numbers or global counters as
semantic names. Emit ordered `let*` bindings so reuse and discarded effects have
ordinary `.orc` meaning.

A binder names its callee, so inserting a step renames only later uses of the
same callee. Within one workflow function, the first use of a command, prompt
(through its provider call), called definition, `when`, `match`, `loop`, `ask`,
`parallel_map`, `all_of` or `any_of` binds `_<callee>`; later uses bind `_<callee>_2`,
`_<callee>_3` and so on, skipping names already taken. A `when`, `match`,
`loop`, `parallel_map`, `all_of` or `any_of` takes its name before its arms are traced, so a
form nested in an arm never renames the enclosing form. A `when` or `match`
that ends a loop body with `cont`/`done` still reserves its name although it
emits no binder, so the next `when` in that function is `_when_2`. Characters outside
`[A-Za-z0-9_]` become `_`, and callees that become the same identifier (`a-b`
and `a_b`, a command `loop` and the `loop` form) share one counter, so
inserting one renames later uses of the other. Effect calls, `when`, `match`,
`loop`, `ask` and `parallel_map` accept `name="x"`, which is the binder verbatim. At its Python
line, the call is refused with `python_binder_name_taken` when the name is
already used in the function (parameters included), `python_binder_name_reserved`
for an `.orc` literal or form name such as `true` or `if`,
`python_binder_name_invalid` for a non-identifier, and
`python_binder_name_unbound` on a `when` or `match` that holds a loop's
`cont`/`done` and so has no binder. `all_of` and `any_of` refuse `name=` with
`python_binder_name_unsupported`. A called definition whose own parameter is
`name` receives `name=` as that argument, and its binder follows the callee
rule. The Python variable never names a binder. Match payload, loop state and
map item binders keep their `_case<n>`, `_loop<n>`, `_exhausted<n>` and
`_item<n>` counters. A
changed rule changes the program digest of an unchanged source once, so a
rebuild starts a new run; an existing run resumes from its retained `.orc`
snapshot.

## Modules And The `.orc` Bridge

Each defining Python module owns its declarations. Generated module identities
are `py/<qualified/module/name>`, independent of absolute checkout and output
directory. A file selected relative to a source root uses that same logical
module path; `__main__` and ephemeral import names never become identities.
Emit `<generated-source-root>/py/<qualified/module/name>.orc`, matching the
compiler's module resolver. Imports/re-exports preserve original ownership;
`__all__` selects Python module exports when present, otherwise public registered
definitions are exported. Reject duplicate logical modules and conflicting
provider/command binding names before publication.

```python
library = import_orc("library/review", source_root="workflows")

@workflow
def apply_review(text: str) -> str:
    return library.revise(text)
```

A relative `import_orc(source_root=...)` resolves from the Python file that
declares it. CLI `--source-root` and build/run `source_roots` paths resolve from
the current working directory.

`import_orc` registers a lazy module reference. At build, discover exports and
checked signatures using `compile_stage3_entrypoint` and its
`ModuleExportSurface`, procedure/workflow catalogs and type environment. Do not
parse `.orc` independently or recreate its type/effect inference. Calls emit
ordinary module imports and existing call forms. Imported types and prompts
retain compiler-owned descriptors and owners. Missing/private names fail at
their Python access site. Standard-library modules use the same bridge.

Concrete imported procedures, workflows, types and prompts must work. Existing
generic type application is expressed by subscripting a type handle, e.g.
`library.Decision[Notes, Blocker]`, and emits the existing applied type syntax;
the `.orc` compiler resolves its constraints. Imported callable specialization
is admitted only through a concrete signature that the existing compiler can
resolve; runtime Python callbacks or arbitrary generic Python functions do not
become ProcRefs. Do not advertise automatic support for every stdlib combinator.

## Build, Check, Run And Frozen Inputs

```python
artifact = build(
    "workflows/review.py", entry_workflow="draft",
    provider_externs_file="providers.json",
)
result = run(
    "workflows/review.py", entry_workflow="draft",
    provider_externs_file="providers.json",
    inputs={"task": "Describe the migration"},
)
```

```sh
orchestrator py build workflows/review.py --entry-workflow draft --provider-externs-file providers.json
orchestrator py check workflows/review.py --entry-workflow draft --provider-externs-file providers.json
orchestrator py run workflows/review.py --entry-workflow draft --provider-externs-file providers.json --input task="Describe the migration"
orchestrator py run workflows/review.py --entry-workflow draft --provider-externs-file providers.json --input task="Describe the migration" --frozen
orchestrator resume RUN_ID
```

The source file and `entry_workflow` select the definition using existing entry
selection rules; one exported workflow may be selected implicitly. There is no
additional `file:member` locator or live-object build API. Existing source-root,
provider-externs, prompt-externs and command-boundaries file options remain the
binding authority, with corresponding underscore-spelled Python keywords.
When a flag is absent the commands use a `providers.json`, `prompts.json` or
`commands.json` beside the source (`orchestrator/cli/defaults.py`). The Python
functions `build`, `check` and `run` apply the same default by calling the
commands' own `apply_manifest_defaults`; an explicit keyword wins, nothing is
printed, and `run()` does not read `inputs.json`
([the API beyond `run`](#the-api-beyond-run)).
Source-backed local modules are required. A fresh isolated worker imports and
traces the source; the
loader compiles the exact bytes it records, without using stale `sys.modules`
or timestamp-based `.pyc` caches. All project-local Python imports read through
this source-byte loader. Installed dependencies retain normal import behavior.
Import or tracing
exceptions become named frontend errors retaining their Python traceback and
source location. The worker returns only generated paths, source-map and
capture metadata; it does not serialize `TypedProgram` or use pickle. The parent
process performs existing closed compilation. Build is not a
hermetic Python environment; environmental IO and hidden dynamic inputs are
unsupported reproducibility inputs, not a sandbox guarantee.

The Python API uses `source_roots=(...)` for ordered additional roots and
`workspace_root=...` for build/check publication. Public run executes in the
current working directory, following the ordinary run owner's workspace rule.

Generation captures Python inputs and prompt files, emits source, preserves
copies of supplied binding manifests, and calls `build_closed_program_bundle` with an
ordinary `FrontendBuildRequest`. `build` returns the entry `.orc` path, generated
source root, source-map path, manifest paths, ordinary closed artifact path,
`build_key` and `program_digest`. No second runtime artifact schema is created.
Manifest snapshots preserve their existing binding meaning and cannot invent
defaults or broaden command/provider authority.
`check` performs the same trace and compiler validation without effects or
updating the frozen pin. CLI exit 2 denotes authoring/compile/frozen refusal;
`run` retains existing exit 0/1/2 semantics and `RunWorkflowResult`.
Python API calls propagate named frontend/compile exceptions for build failures;
`run` returns `RunWorkflowResult` after delegation to the ordinary runtime.

Keep each successful generated source/configuration snapshot in an immutable
directory under `.orchestrate/python/`, keyed by a digest of captured inputs
and emitted content. Do not overwrite files used by an existing run. A small
entry-specific pin records the ordinary closed `build_key`, generated snapshot
and frontend format version. Normal `build`/`run` may atomically update that pin
after successful compilation; `--frozen` requires a pin, rebuilds current source
without replacing it, and refuses a changed or missing input/configuration.
There is no implicit success when no prior build exists.

Frozen comparison covers the captured local Python sources, prompt bytes,
transitive `.orc` sources and manifests, in addition to the existing closed
build key; Python edits that emit identical `.orc` are still source changes.
Runtime `--input` values still have to be supplied for a frozen run. Frozen
mode checks captured source/configuration, not those runtime input values.
It does not freeze runtime command closures or workspace inputs: their existing
runtime freshness and replay rules remain binding. The immutable snapshot also
contains imported project-local `.orc` source and source-owned prompt assets
needed to rebuild the ordinary entry, with logical module paths and
asset-relative layout preserved. Packaged stdlib remains in the compiler's
installed root: copying it into another source root creates ambiguous imports.
Record its consumed source hashes for frozen comparison and retain normal
compiler/package drift checks on resume; do not claim the installation is
immutable. Runtime `input_file` prompts remain workspace-relative. Retain the
ordered source roots in the run recipe, reject duplicates, and never resolve an
import against the generator's incidental current directory. Use compiler read
traces and resolved asset bindings to capture this dependency graph; copying
arbitrary directories is not the contract.

`run` forwards the generated entry, roots, manifests and user inputs to existing
`run_workflow`, retaining workspace locks, validation and output contracts.
The saved ordinary run recipe references the retained snapshot. Resume does
not import Python or reconstruct a workflow from Python state. It uses the
existing recompile/digest, closure-evidence and memo contract. There is no promise
that editing a workflow preserves old effect identities or allows old runs to
resume; formatting-only provenance changes and exact checked-program identity
follow the compiler's existing rules.

## Source Maps And Diagnostics

Every emitted declaration, call and expression range maps to its Python
file/line/column and owning function; synthetic wrappers map to their owning
declaration. Missing fine-grained positions may use the function's declaration
span, but must not invent a location. Include captured source hashes and emitted
`.orc` ranges in a versioned `source-map.json` sidecar.

The sidecar belongs to the Python frontend. Evaluated `compile --emit-source-map`
is currently refused; this design does not reopen that historical emitter.
Compose compiler diagnostic `.orc` spans with this sidecar to show a Python
primary location and retain the original diagnostic code, generated location,
notes and import context. Unmapped imported `.orc` errors keep their real source
location. Generated source remains directly inspectable and compilable.
Runtime memo/site authority is unchanged; a Python source location may be an
additional display note, never a replacement identity.

## Implementation Boundaries And Acceptance

Keep the public exports in `orchestrator/py/__init__.py`, with only the modules
needed for declarations/tracing, emission and build/import/diagnostic handling.
The CLI group lives under `orchestrator/cli/commands/` and delegates to this API.
Reuse existing string escaping, diagnostics, manifest readers and run defaults
where available. Do not introduce dependencies, a new scheduling layer,
provider adapters or a second semantic type checker. No arbitrary line-count
ceiling substitutes for completing the contracts.

The implementation handoff has four substantive boundaries, all required:

1. Typed declarations, prompts, provider calls, straight-line tracing and
   compiler-checked source emission, including forward references.
2. Reusable procedures/pure functions, commands, branch regions, matching,
   bounded loops and explicit exhaustion.
3. Stable module ownership, `.orc` bridge, durable generation, diagnostics,
   frozen comparison, Python API and public CLI through the existing runtime.
4. Independent review and public command-only integration/recovery evidence,
   authoring guide/examples and documentation routing updates.

Required checks are behavioral and contractual, never literal prompt text:

- Compile valid/invalid declarations, mismatched results, invalid enum values,
  duplicate ownership, unsupported signatures and symbolic Python coercions.
- Build twice after a source edit with unchanged size/mtime and after module
  caching; compile captured current bytes. Exercise cross-module forward
  references and imported types with identical short names.
- Run a real local command workflow with a branch and bounded loop through
  `orchestrator py run`; verify result values, command counts and ordering.
  An unselected arm must produce no command attempt, and ignored calls in the
  selected arm must still execute. Include zero-budget exhaustion.
- Interrupt after a committed command, resume with ordinary `orchestrator
  resume`, and verify no repeated committed call. Repeated completed resume is
  read-only under the existing authority contract. Change or remove the
  original Python sources before resume to prove the retained `.orc` recipe
  never reimports Python.
- Build/import a real source library with a concrete procedure, workflow and
  nominal type; include an applied generic type where used. Relocate the source
  tree and repeat with stable logical module identity. Missing/private exports
  and old targets must fail normally.
- Frozen runs reject edits to Python, inline/file prompts, transitive `.orc`
  sources or bindings; missing pin refuses, failure does not replace the pin,
  and ordinary runs still retain their original generated files.
- A generated `.orc` program and a hand-authored mirror with the same declared
  module/definition/type names and configuration have identical compiler
  `program_digest` and effect sites. Use the existing digest and provenance
  handling; never recursively strip arbitrary `@` fields or semantic names.
  Separate behavioral parity tests may compare differently named programs.
- At explicit target 2.41, run a provider diagnosis, command verification, ask
  and conditional action through the real public lifecycle. Cover String,
  enum and closed-union answers; inferred and explicit-empty effects; typed
  Value/Doc/show inputs; prompt-file freeze versus runtime Doc divergence;
  source deletion before settlement/resume; original/generated attribution;
  serial loop visits and imported asking procedures. Test body-only ask,
  old-target refusal, and a default-target star import. Exercise all four host
  outcomes, crash/reply race boundaries and exact dispatch counts using local
  stand-ins. Source maps remain diagnostic evidence, never memo/site authority.
- Diagnostics name the Python call/declaration and preserve the original `.orc`
  location and compiler code. An imported `.orc` failure remains attributable.

Compilation and command-only evidence do not qualify live providers. No paid
provider invocation is required for this frontend's implementation checks.

## Implementation Evidence And Limits

The serial implementation is exercised by the declaration, control, procedure,
import, build and public CLI/recovery checks named in the
[implementation plan](../plans/2026-10-22-python-workflow-frontend-plan.md).
That plan owns the serial frontend evidence; the [host-input delivery
plan](../plans/2026-10-22-durable-host-input-plan.md) owns the additional
target-2.40 host integration evidence and acceptance checks. The [authoring guide](../python_workflow_drafting_guide.md)
provides the maintained local command recipe. Evidence is limited to compilation
and local deterministic commands, without live-provider or editor qualification.

### Original Feasibility Probes

The existing compiler was exercised directly with temporary ordinary source,
without production implementation or provider calls:

- Target-2.39 inferred and explicitly pure procedures, record loop state,
  `continue`/`done`, explicit exhaustion and union `match` compiled to a closed
  program successfully.
- A library-only module with an exported procedure compiled through
  `compile_stage3_entrypoint`; its exported canonical binding and resolved
  parameter/return signature are available without requiring an entry workflow.
- A `defprompt` owning its return type and a `provider-result` application
  compiled to one ordinary provider site with an existing provider extern.

These preimplementation probes established target-lowering and catalog
feasibility only; they were not implementation evidence for the Python tracer,
source map or freeze mechanism. Existing owner tests include
`test_workflow_evaluated_loops.py`, `test_workflow_evaluated_providers.py`,
`test_workflow_lisp_closed_program_names.py`, and the public CLI/resume suites.
The implementation plan tracks the public cross-boundary checks above.

The frontend writes the parallel map, `list/map-effect ... :parallel N
:workspace E`, through [`parallel_map`](#parallel-map); the
[parallel map plan](../plans/2026-12-02-python-frontend-parallel-map-plan.md)
owns its evidence, with stand-in commands only. It has no `Agent`, and no way
to pass a Python procedure where an imported `.orc` procedure takes a
`ProcRef`; the proposed update keeps both out, with
[today's reasons](#agent-sessions-and-procedure-references). A Python workflow
may reach either by calling, through `import_orc`, an `.orc` workflow whose
signature carries no `Agent` or `ProcRef`; that was not checked. None of these
omissions limits the workflow, procedure, branch, loop or map contracts in
this design.

Python imports and tracing execute trusted local code with the caller's
permissions, including during `check` and `--frozen`. These commands do not
sandbox code or certify the absence of build-time side effects. Durable
effects belong in `Provider`/`Command` so the existing runtime can own them.

The documentation hub, design index, capability matrix and
[CLI contract](../../specs/cli.md#python-authoring-frontend) route to the
implemented subset. Preserve ordinary `.orc` entrypoints and existing run data;
there is no migration or deletion of the Lisp frontend.

## Proposed Update: Provider Options, Parallel Map And Staying Current

**Status: proposed, with three parts built. Drafted for the owner on
2026-12-02.** It answers the owner's request for an
update of the Python API. The tranches and the owner's open decisions are in
[the extension of roadmap Phase 4](../plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#extension-of-phase-4).

Tranches A and B of that extension were selected on 2026-12-02 by the
coordinator under the owner's instruction ("once the designs are complete kick
off planning and execution"). They cover, in this section:
[Staying Current](#staying-current) (the coverage test);
[Provider Call Options](#provider-call-options); gaps 1 and 2 of
[One-File Style](#one-file-style) (a list or computed value as a fill, and the
manifest beside the source); the correction in
[The API Beyond `run`](#the-api-beyond-run); and the explicit keyword
parameters on `build` and `check` named under
[Packaging And Import Name](#packaging-and-import-name). The
[plan](../plans/2026-12-02-python-frontend-provider-options-plan.md) built
them, and its section "Where this plan departs from the design" lists what in
those subsections could not be built as written; the subsections above and
those named here state what is built.

Tranche C was selected by the owner on 2026-12-02 ("build it") and is
built under the
[parallel map plan](../plans/2026-12-02-python-frontend-parallel-map-plan.md).
It covers [Parallel Map](#parallel-map), with the list readers of "Reading
the result", and the operators on Booleans, item 1 of the recommendation in
[Control Flow](#control-flow). Those two subsections are corrected to the
coordinator's rulings on that plan's section "Where the design and the code
differ", and state what is built.

Every other subsection (the reference pair, the packaging case, the authoring
check, gap 3 of One-File Style apart from the guide's sentence) stays proposed
and is not selected.

For the parts not built, the sections above are the contract, and the guide,
the CLI contract and the capability matrix describe what is built. The Python
sketches in this section do not run on today's frontend unless the text says
so.

### What Was Examined

Each row was read from the code or checked with a provider-free probe (`py
check` on a scratch source, or the frontend's tests).

| Finding | Evidence |
| --- | --- |
| The frontend is healthy inside its subset | Its eight test modules pass (223 tests) on Python 3.13 and on 3.11, the declared floor. Generated source carries the compiler's current target |
| `run()` follows the `run` command's options, not its launch defaults | `run()` reads the command's parser, so `chat` and `max_cost_usd` arrive without an edit. The beside-the-source manifest default is applied after parsing and does not reach `build`, `check` or `run`: `check("w.py")` with a `providers.json` beside the source fails with `provider_result_provider_invalid` where `py check w.py` succeeds |
| Provider calls are behind the language | `Provider.__call__` takes `model`, `effort` and `timeout_sec`. `provider-result` also runs `:delivery` (with `:materialization-attempts` for phased delivery), `:fork-session`, `:continue-session` and, for a prompt extern, `:prompt-dependencies`. Three more keywords parse and are refused by the build (`:session-artifact`, `:context`, `:capture-context`; `closed_program_gap`), so there is nothing behind them to expose |
| A list cannot be a prompt fill | See [Prompts And Effects](#prompts-and-effects): a list or a computed value given as a fill is refused by the compiler. For a list the location reported is the workflow's `def` line, not the call |
| No parallel map and no `Agent`; the parallel map is reachable through `.orc` | A Python workflow that calls, through `import_orc`, an `.orc` workflow holding a four-way parallel map with a two-turn call builds today |
| Who writes Python | Three tracked sources: the command loop example, the durable approval example and the DAQ diagnosis demo under `experiments/adversarial_daq`. The owner's eleven paper workflows, in another repository, are hand-written `.orc` |
| What those eleven workflows use | Two-turn delivery 32 times, `list/head` with `or-else` 19, `loop-state` 16, the parallel map 12, `and` 11, `list/rest` 10, `loop/recur` 8, `:fork-session` 5. No agent, no procedure reference, no `match`, no import. Ten of the 21 runs recorded in that repository contain a parallel map |
| One workflow is tracked in both languages | `workflows/examples/durable_host_input/approval.orc` is 52 lines and `approval.py` 103. The workflow bodies are 25 and 26 lines, with the same nesting |
| Agents write `.orc` from the tutorial | Roadmap Phase 1's authoring check: three of three `claude-haiku-5-5` sessions given only the tutorial wrote a working workflow of 16 to 17 lines, as did three of three given the guide. It was one small task, which its plan records as at ceiling |

### Purpose, Audience And Acceptance Test

**Recommendation.** The Python frontend is for a person who will read and write
thirty lines of Python, will not write Lisp, and is deciding whether to adopt
the tool. The README's first paragraph offers that person Python as one of two
ways to author a workflow. It is not for the owner's own workflows, which are
`.orc` by choice. Nor is it for agent authors: in the one check on record they
wrote working `.orc` from the tutorial every time. Two things follow. The frontend's scope is
parity with the forms the maintained reference workflows use, not with the
whole language. And its test is the flagship workflow: if the four-referee
panel cannot be written in Python, the offer in the README is not kept.

**Acceptance test.** Two reference workflows, each tracked as an `.orc` source
and a Python source:

- the referee panel: a parallel map with a provider chosen per item, and a
  list of the map's results as a prompt fill;
- one revise-until-accepted loop with parallel reviewers: a bounded loop, a
  parallel map, two-turn delivery, a call forked from a session, and reading
  each reviewer's verdict out of the map's result.

For each pair one test, parametrized over the two sources as
`tests/test_workflow_host_input_e2e.py` is over `approval.orc` and
`approval.py`, runs both through the public commands with stand-in providers
and asserts, for every scripted scenario (accepted in the first round,
rejected and then accepted, never accepted):

- the same entry inputs, defaults and result type;
- the same result value;
- the same provider launches, compared between the two runs and never with
  literal text: provider, working directory, model, effort, launches per call
  (two for a two-turn call) and composed prompt.

**Is "compiles to the same checked program" the right test?** The subject is
right; that criterion is not available. `program_digest` covers the module name
and every binder name (a digest that ignores names is roadmap readiness item
R2, which is not started). The generated module is `py/<name>` and its binders
follow the callee (`_referee`, `_parallel_map`), where the hand-written file is
`panel` with `reports` and `r`. The emitter also binds every effect in a
`let*`, where the hand-written file returns a call in place. Equal digests
would need a Python source that copies the `.orc` names through `name=` and an
`.orc` renamed to `py/...`, which tests imitation, not authoring. The digest
comparison stays where it already is, as the check that emission is faithful:
generated source against a hand-written mirror that uses the generator's names
(`test_generated_mirror_preserves_digest_and_sites`). For the acceptance test,
"same" means the same observable behaviour under stand-ins, as listed above.

Neither test shows that the audience can write the workflow. The direct test
is an authoring check like Phase 1's, with the Python guide in place of the
tutorial; it needs provider spend and is a separate tranche.

**What this makes harder.** Each reference workflow becomes a maintained pair:
an edit to the `.orc` needs the same edit in Python. Scoping by a reference
set means a form that no reference workflow uses never reaches Python, however
useful it would be to someone.

### Provider Call Options

**Built.** `Provider(name, model=None, effort=None, timeout_sec=None, *,
delivery=None, fork_session=None, continue_session=None,
materialization_attempts=None)`, and the same keywords at the call, where they
override the declaration and `None` clears it. `model`, `effort` and
`timeout_sec` stay positional as well, since making them keyword-only would
break a positional caller; the four new options are keyword-only. A role is
then declared once:

```python
carbon = Provider("carbon", model="gemini-4-carbon", effort="high",
                  timeout_sec=2400, delivery="two-turn")
```

| `provider-result` keyword | Python | Written as |
| --- | --- | --- |
| `:model`, `:effort`, `:timeout-sec` | `model`, `effort`, `timeout_sec`, as today | An expression |
| `:delivery` | `delivery="composed"`, `"phased"` or `"two-turn"` | A keyword (`:two-turn`). The frontend checks only that the value is one plain token; the compiler owns the list of modes, so a new mode needs no Python change |
| `:materialization-attempts` | `materialization_attempts=2` | An integer literal; the compiler admits it only with phased delivery |
| `:fork-session` | `fork_session=`, a string or a traced `str` | An expression |
| `:continue-session` | `continue_session=`, a string or a traced `str` | An expression |
| `:prompt`, `:inputs`, `:returns` | The prompt application; `:inputs` and `:returns` are written for a `Prompt.extern` application | As today |

Not exposed, with the reason:

- `:prompt-dependencies` applies only to a prompt extern; a declared prompt
  takes file contents through `Doc` fills, and no Python source uses an extern
  with dependencies.
- `:session-artifact`, `:context` and `:capture-context` are refused by the
  build.

The frontend refuses an unknown keyword (Python's own `TypeError`, reported at
the call line as `python_import_or_trace_error`) and a `delivery` value that is
not a plain token (`python_provider_delivery_invalid`), which would otherwise
be written into the source as it stands. Everything else is refused by the
compiler or the runtime: a `delivery` outside the three modes and
`materialization_attempts` without phased delivery, out of 1 to 3 or not a
literal (`provider_phased_delivery_policy_invalid`), phased delivery without a
timeout (`provider_phased_timeout_required`), `fork_session` with
`continue_session` (`provider_result_session_operands_exclusive`),
`continue_session` with two-turn delivery
(`provider_result_session_two_turn_unsupported`), a computed session operand
(`provider_result_policy_operand_not_inline_lowerable`), and, at run time
before the call starts, two-turn delivery on a template that cannot resume a
session, and a two-turn fork of a Claude or Codex session
(`provider_session_fork_unsupported`). The four new options are written with no
source-map entry of their own, so a compiler refusal at one of their values is
shown at the Python call line. A refusal at the value of `model`, `effort` or
`timeout_sec` is shown at the workflow's `def` line, because each value keeps
an entry of its own whose Python location is the definition; removing those
entries would change the retained source map, and so the snapshot and frozen
pin, of every source that builds today with such an option.

**Footprint.** Keyword parameters on `Provider.__init__` and
`Provider.__call__` and the check `_delivery_token` in `declarations.py`, and
the writer method `emit_provider_option` in `emit.py`, which `emit_provider`
calls for each option. No existing source changes: no existing call passes the
new keywords.

**What this makes harder.** The parameter list is a second place that names
the language's provider options; the coverage test below is what holds the two
together. A `delivery` on the declaration makes it easy to put two-turn
delivery on every call of a role, including a call bound to a template that
cannot resume a session, which fails at run time and not at build.

### Staying Current

`run()` cannot fall behind the `run` command because it reads the command's
parser. The language has no parser object to read: each form's keywords are in
its own elaboration function. The smallest equivalent is a test.

**Built.** One test module,
`tests/test_workflow_python_language_coverage.py`, holds two pairs of tables
and three tests:

- `FORMS_WRITTEN` maps each public head of the form registry
  (`registered_form_heads()` without the `__` heads, 82 today) that Python
  writes to the Python construct that writes it; `FORMS_NOT_EXPOSED` maps
  every other public head to a sentence saying why Python does not write it.
  The first test asserts that the two are disjoint and together equal the
  registry's public heads, as
  `test_every_public_registered_head_has_text_and_no_other_head_does` does for
  hover text. A form added to the language fails the test until someone
  writes one line.
- `KEYWORDS_WRITTEN` and `KEYWORDS_NOT_EXPOSED` do the same, keyed by
  `(head, keyword)`, for every keyword the registry records
  (`FORM_TEXT[form].keywords` and `nested_keywords`) of each written form.
  This is the table that would have caught `:delivery` and `:fork-session`.
  It also records gaps nobody had listed, such as the `:description` of a
  record field, which a Python `@record` cannot write.
- The third test builds one fixture module, `FIXTURE`, that uses every
  written Python construct, reads the generated `.orc` back, and asserts that
  the public heads in it equal `FORMS_WRITTEN` and that the registry's
  keywords found under each head equal `KEYWORDS_WRITTEN`, so "written" is
  observed and not declared, for keywords as well as heads.

The registry's keyword text was tied to a parser's own data for `agent` only.
For `provider-result` the allowed keywords were a set local to
`_elaborate_provider_result`. That set is now the module constant
`_PROVIDER_RESULT_KEYWORDS`, as `agent_forms._AGENT_KEYWORDS` is, and the
hover-text test asserts that the registry's `provider-result` keywords
contain it. Parser, registry text and Python are then tied in a chain for the
form that drifted. This is the only production change of the coverage test,
and it changes no behaviour.

For launch defaults the equivalent is to call the one function the command
line calls ([the API beyond `run`](#the-api-beyond-run)).

**Alternatives.** Generating the Python parameter list from the registry at
import: an option would then appear in Python with nobody having decided how
its value is written, and an editor cannot complete a generated signature. A
table inside `orchestrator/py` that the emitter reads: the emitter would be
rebuilt around data for a check a test can make.

**What this makes harder.** Every new form or keyword in the language needs a
line in a Python test in the same change, written by someone who may not care
about Python. The line can be a reason not to expose it, so the cost is a
sentence, but it is a cost on every language change.

### Parallel Map

**Built.** The [guide](../python_workflow_drafting_guide.md#run-items-side-by-side)
has the recipe and the errors an author meets.

```python
reports = parallel_map(items, body, *, max, parallel, workspace, name=None)
```

writes `(list/map-effect ((ITEM items)) :max N :parallel K :workspace E BODY)`,
bound as `_parallel_map`; `BODY` is a region as every region is written,
`(let* (...) result)`.

- `items` is a traced `list[T]`, or a non-empty Python list of values of one
  type, which is written as a list literal. The frontend needs `T` to give the
  item its fields.
- `body` is a callable of one parameter. It is traced once, in its own region,
  with the item bound, as a `loop` body is traced with its state, and with no
  loop owner, so `cont` and `done` of an enclosing loop are refused in it; a
  loop written inside it keeps its own. Its effects stay in that region. If it
  returns `R`, the map returns `list[R]` in the order of `items`.
- `workspace` is a callable of the item that returns its directory, one pure
  `str` or path expression: `workspace=lambda r: r.dir`. It is traced under
  the item binder of the body, so the map writes `:workspace _item0.dir`.
- `max` and `parallel` are positive Python integers; the language requires
  literals for both in a parallel map.
- The map's binder is `_parallel_map` by the callee rule, or `name=`. The item
  binder is `_item<n>` with its own counter, as `_case<n>` and `_loop<n>` are.

| Refused | By | Cases |
| --- | --- | --- |
| While tracing | The frontend, at the `parallel_map(` line unless stated | `body` or `workspace` not a callable of one parameter (`python_match_binder_required`, as `loop` gives); `max` or `parallel` not a positive Python integer, a traced value included (`python_parallel_map_bound_invalid`); a workspace that binds a step or a value, which includes a field of a computed value (`python_parallel_map_workspace_effect`, naming the binder); an item type that cannot be read: an empty Python list, one of mixed types or of enum members, or a traced value not typed as a list (`python_parallel_map_items_untyped`); `cont` or `done` of an enclosing loop inside the body, at that call (`python_loop_control_owner_mismatch`, whose message, "requires an active loop body", is unchanged); the item used outside the body, where it is used (`python_scope_escape`) |
| At compile | The compiler, shown at a Python line of the map | In the body, a phased provider call (`parallel_provider_boundary`), host input (`parallel_host_input_boundary`) and `continue_session` (`parallel_session_append_boundary`), shown at the `parallel_map(` line, since the compiler reports them at the map form and not at the call inside it. A workspace that is not a pure `String` or path (`pure_expr_operand_type_mismatch`), shown at the workspace callback's line when the expression is made there and at the `parallel_map(` line when it begins with the item or is a Python literal |
| At run, before any item starts | The runtime | A list longer than `max` (`list_map_effect_cap_exceeded`), a literal list included; two items with one directory (`parallel_workspace_shared`); a directory that does not exist (`parallel_workspace_missing`) |

Two refusals of the table repeat the compiler's (`list_map_effect_workspace_invalid`
and `list_empty_type_context_required`); the frontend makes them because it
needs the item's type and because a workspace that binds a step cannot be
written as one expression. Two compile-time refusals of the language are not
in the table. `parallel_agent_boundary` cannot be reached from Python, which
holds no agent value. The run-reference restrictions reach Python only through
`import_orc` of a workflow that holds a run reference, and there they refuse
every Python map: beside a run reference a map's body must be one call, and
the frontend writes every body as a `let*` region, so the program is refused
with `list_map_effect_body_unsupported` at the map's line. Writing a one-step
body in place would lift this; it changes the generated text and the step
identities of every map and is not selected.

**The runtime's bounds today.** The frontend adds none and removes none; the
[Lisp guide's recipe](../lisp_workflow_drafting_guide.md#173-parallel-map-target-237)
owns them. The list is fixed before any item starts. `parallel` bounds this
map only: a nested map has its own bound and there is no limit across maps.
Each item needs its own existing directory; the runtime creates none.
Commands and providers start in the item's directory, typed paths stay
relative to the outer workspace, and no prompt is rewritten, so a prompt that
names a file needs an absolute path. A failed item does not cancel its
siblings; the run then fails with an item's error. `resume` reuses every
committed effect, and a failed or killed item whose files changed needs
`resume --accept-changes`. Under a spend cap each item is checked before it
starts, so a batch can exceed the cap by the calls already running. The
evidence is the capability matrix's: the public commands with stand-ins, one
run of five calls against a real provider, and one forked two-turn call in a
`:parallel 2` map against a real CLI. It supports no failure rate.

**Reading the result.** `first(xs)` writes `list/head` and has type `T |
None`; `rest(xs)` writes `list/rest`; `or_else(value, fallback)` writes
`or-else`. They sit beside `length` and `take`. The paper workflows read each
reviewer's verdict this way. Given a Python list rather than a traced one,
`first` and `rest` carry no type, as `take` does, and `or_else` takes the
fallback's.

**Not included.** The serial `list/map-effect` and the pure `list/map`: no
reference workflow needs them from Python. The item's index. A provider chosen
per item as data: in `.orc` and in Python the provider of a call is fixed at
build, so a provider per item is a branch in the body. In Python an ordinary
function can build that branch chain from a dictionary while the workflow is
traced; that needs no API.

**Footprint, by the sibling `loop`.** In `trace.py`: `parallel_map` and its
bound check, the three readers with `_item_type` and `_present_type`, five operator methods on
`Expr`, a `binder=` parameter on `Trace.region` so that the workspace reads
the body's item binder, and the kind `parallel_map` added to the sets of
`Trace.expression` and `Trace.validate_value` that choose what the parent
validates (the items only). In `emit.py`: `emit_parallel_map` and
`parallel_map_expectations`, each with one line of dispatch, in `_expression`
and in the closure `collect` of `binding_expectations`. The exports. No new
module and no change outside `orchestrator/py`.

**Tests.** A parallel map cannot be evaluated in process with an effect
handler, so the cases sit where they can run: the trace-time refusals and the
pure cases in the control module; the map's text against a hand-written
mirror by program digest in the procedures module; the compiler's refusals
and the line they are shown at in the build module; the kill and resume and
the run-time refusals through `py run` in the CLI module.

**What this makes harder.** The body is traced once, so Python cannot
specialise it per item even when the list is literal. An author who writes
`for r in PANEL:` over a Python list gets four serial calls and no diagnostic,
because that is legal Python; only a `for` over a traced list is refused. A
later serial map needs a second function, or optional arguments on a function
named "parallel". The text of a generated map (the direct workspace, the
`let*` body, `_item<n>` and `_parallel_map`) is covered by the program digest,
so changing it moves the digest of every Python source with a map. A
compiler refusal inside the body is shown at the map's line, and the author
must find the call in the body.

### Agent Sessions And Procedure References

**`Agent`: stays out; the reason changes.** The reason given was that an agent
needs its own API and must not look like a `Provider`. In the language an
agent turn is a `provider-result` on the agent, so the Python shape is known
and small: `reviewer = agent(claude, model=..., effort=...)` in a workflow
body would write `(agent providers.claude ...)`, and `reviewer(prompt(...))` a
turn. What keeps it out now:

- none of the owner's eleven paper workflows uses an agent, and one tracked
  example does;
- a turn costs more than a plain handoff, and a committed turn cannot be
  invalidated (capability matrix, "Stable agent instances");
- the session surface is still moving: an agent that forks a session is
  designed and not built, interactive task turns are new and still changing, and
  `agy` has no agent turns.

It opens when a reference workflow needs one conversation across steps.

**Procedure references: stay out; the statement narrows.** Python needs no
`proc-ref`, `bind-proc` or `let-proc` for its own composition. An undecorated
Python function called from a workflow is traced in place and can take
providers, prompt applications and other functions as arguments, and a
`Provider` with its options is the bound role that `.orc` builds with
`bind-proc`. One thing is deferred: passing a `@proc` to an imported `.orc`
procedure whose parameter is a `ProcRef`, which is how the standard library's
`std/improve` takes its hooks. Such a call fails today when the import's
signature is read (`python_import_type_owner`). It opens when a Python
workflow needs one of those library procedures. The change would be to write
`(proc-ref NAME)` for a `@proc` argument and to read `ProcRef` parameter types
from the compiler's signature.

**What this makes harder.** A Python author who needs a conversation across
steps, or a library loop that takes hooks, must write that part in `.orc` and
import it, which is the adoption cost this update is meant to lower. The
coverage test will say so in a line each.

### Control Flow

The criticism is that `when` and `match` with nested lambdas are not much
better than the Lisp. Measured on the tracked sources: the 20-line command
loop example has four lambdas, three of them nested; `approval.py` has five;
the DAQ diagnosis demo has ten, nested four deep.

The same workflow, the command loop example, in `.orc` and in each style:

```lisp
(defworkflow run ((limit Int)) -> Int
  (loop/recur ((count 0)) :max limit :on-exhausted count
    (if (= count 2)
      (done count)
      (continue (command-result work :argv ("python" "tool.py" count) :returns Int)))))
```

Callbacks as lambdas, today:

```python
@workflow
def run(limit: int) -> int:
    return loop(
        state=0, max=limit,
        body=lambda count: when(
            count == 2,
            then=lambda: done(count),
            else_=lambda: cont(work("python", "tool.py", count))),
        on_exhausted=lambda count: count)
```

Callbacks with a function defined in the body, which also works today:

```python
@workflow
def run(limit: int) -> int:
    def step(count):
        return when(count == 2,
                    then=lambda: done(count),
                    else_=lambda: cont(work("python", "tool.py", count)))
    return loop(state=0, max=limit, body=step, on_exhausted=lambda count: count)
```

Decorators:

```python
@workflow
def run(limit: int) -> int:
    @loop(state=0, max=limit, on_exhausted=lambda count: count)
    def result(count):
        @when(count == 2)
        class step:
            def then(): return done(count)
            def else_(): return cont(work("python", "tool.py", count))
        return step
    return result
```

`with` blocks:

```python
@workflow
def run(limit: int) -> int:
    turn = loop(state=0, max=limit)
    with turn.body() as count:
        with when(count == 2):
            turn.done(count)
        with otherwise():
            turn.cont(work("python", "tool.py", count))
    with turn.exhausted() as count:
        turn.done(count)
    return turn.result
```

Python `if` and `for` rewritten from the function's source:

```python
@workflow
def run(limit: int) -> int:
    count = 0
    for _ in bounded(limit):
        if count == 2:
            return count
        count = work("python", "tool.py", count)
    return count
```

**Callbacks (keep).** Nothing to build. An arm longer than one expression is a
function defined in the workflow body, at the price of reading the arm before
the form that uses it. Each traced expression records the Python line where it
was created, inside a lambda as anywhere else, so diagnostics and the source
map lose nothing to this style.

**Decorators.** A few lines per form to build. The arms read top-down and may
hold several statements. The cost is that the decorated name is bound to a
traced value while every Python tool takes it for a function or a class: the
type checker and the editor, which are the reason to choose Python, report an
error or show the wrong thing at each use. It is also a second spelling of
every control form, kept for good. Source maps and the frozen pin are
unaffected.

**`with` blocks.** About a week with diagnostics: context managers that open
and close trace regions. A `with` block has no value, so each branch reports
its value through a call, and the idiom a Python author reaches for first,
assigning a name in both branches and reading it afterwards, cannot work:
Python keeps the second assignment, a value that belongs to the second branch,
and the read fails with `python_scope_escape` far from its cause. The tail
position of `cont` and `done` is no longer visible in the syntax. It is a
second spelling of every control form. Source maps and the frozen pin are
unaffected.

**Rewriting from source.** This is the only style that reads as Python, and
that is its whole appeal. TensorFlow's AutoGraph is the known example. JAX
made the other choice: it traces, refuses a Python `if` on a traced value, and
asks for `lax.cond` and `lax.scan` with function arguments, which is the model
this frontend already has. What a rewriter has to decide, each with a
diagnostic for the cases it refuses:

- which names an `if` assigns and which are read after it. An `.orc` `if`
  yields one value, so two such names need a generated record type, a new
  named type in the program and in its digest;
- `return` inside a branch, and falling off the end of a loop, which here is
  the exhaustion value;
- which variables a loop carries, which become its state record;
- where a loop's bound comes from;
- a condition that is an ordinary Python value at build time. The `if` must
  then stay Python's own, so the same statement means two things depending on
  the type of its condition, the rule AutoGraph's users trip on;
- whether a plain function called from a workflow is rewritten too;
- lambdas, comprehensions, `try`, `with`, generators and closures.

It needs the source text when the function is decorated and must run the
rewritten function in the original's globals and closure. Python's `ast`
changes between minor versions, and the frontend supports every version from
3.11. Line numbers can be kept, so `author_site()` still finds the authored
line, but one Python `if` can produce several forms on one line, and a
traceback during tracing shows rewritten code. The frozen pin gains no input,
since the source bytes are already captured, but the emitted text then depends
on the rewriter and on the Python version's parser, so an upgrade of either
can move the digest of an unchanged source, which is versioning rule 3 each
time. A fair estimate is three to five engineer-weeks for `if`, a bounded
`for` and `match`, then a standing cost with every Python release and every
new language form. It is the "Python AST compiler" that this design's first
decision rules out, and the reasons given there hold.

**Recommendation: keep callbacks as the one mechanism, and remove the lambdas
that carry no information.**

1. **Built.** `&`, `|` and `~` on traced Booleans write `and`, `or` and `not`. The
   two-of-three majority in the paper's improve workflows is nine lambdas with
   `all_of` and `any_of`, and one line with operators: `(f.accept & a.accept)
   | (f.accept & n.accept) | (a.accept & n.accept)`. `all_of` and `any_of`
   stay for conditions that perform effects. Python gives `&` higher
   precedence than `==`, so a comparison needs parentheses; a forgotten pair
   fails loudly, as a non-Boolean operand at compile or as the existing
   coercion refusal, never silently.
2. Options on the `Provider` declaration, above, so that a call is short
   enough to sit in a lambda.
3. The guide shows a function defined in the workflow body for any arm longer
   than one expression, and its example is written that way.

Rewriting is worth reopening on one kind of evidence: people who can write the
callback form's semantics but fail on its syntax. No such record exists.

**What this makes harder.** Keeping callbacks leaves the first impression the
reviewer reported. Operators on Booleans add a second way to write a
conjunction beside `all_of`, and the precedence of `&` is a trap that Python
authors know from other libraries but still fall into.

**Is the Python form of the referee panel shorter or clearer than its
`.orc`?** No. The [sketch below](#sketch-the-referee-panel) is 58 lines against
31, and the one pair tracked today is 103 against 52. Each type and prompt
takes a class or a function in Python where it takes a line in `.orc`. The
workflow body is a little shorter in Python (12 lines against 18), because a
prompt application is built once and reused in three branches, and it has the
same nesting, because the nesting is the program: a provider chosen per item
inside a parallel map. A lazy arm needs a delimiter, and Python offers only
`lambda` and `def`.

What the Python API is for, then:

- a way in for a reader who will not write Lisp, in a language whose syntax,
  formatter and editor that reader already has;
- composition while the workflow is traced, with ordinary functions and data.
  A role is an object; a helper is a function; the provider branch per item
  can be built from a dictionary. In `.orc` these are `bind-proc`, `let-proc`
  or a macro;
- one file that also launches the run and reads its result. Each of the
  owner's workflow kits carries a `run.sh` beside its `.orc`.

It is not a shorter notation and should not be presented as one. If the first
purpose is not one the owner holds, the right size for this update is the
coverage test alone.

### One-File Style

A Python workflow is one file, as the owner's `.orc` files are, written this
way. All of it works; the three gaps listed after were found while drafting.

- Types are classes at the top of the file.
- Prompts are inline: a `@prompt(returns=T)` function whose parameters are the
  fills and whose body returns the template. Adjacent string literals in
  parentheses keep a long template on several source lines without adding
  newlines to it; a triple-quoted string would add them and change the
  prompt's bytes.
- Literal data are module constants. A string or a number is written in place
  wherever it is used; records are constructed at module level; a role is a
  `Provider(...)` value.
- Inputs are the workflow function's parameters, kept for values that change
  per run. A default writes `:default`: `seed: Doc = "ideas/seed.md"`.
- The launch is the file's own `if __name__ == "__main__":` block, calling
  `run(__file__, inputs=...)`. The build worker imports the file under its
  module name, so the block does not run there (checked with
  `check(__file__)`).

The gaps:

1. **A list or a computed value as a fill. Built.** A fill value that is not a
   literal, a traced name or a field of one is bound before the call, under
   the fill's name (`_rules`), as the author of `.orc` writes `(rules (list
   ...))` in `let*` ([prompts and effects](#prompts-and-effects)). This
   changes only sources the compiler refused.
2. **The manifest beside the source**, for the Python functions
   ([below](#the-api-beyond-run)). Built.
3. **The entry's name.** A workflow named `run`, as the `.orc` examples name
   theirs, shadows the imported `run` function in the same file. The guide
   names the entry after what it does, and says why.

Not proposed: provider bindings in the Python source, such as
`Provider("claude", template=...)`. The manifest stays the binding authority,
as it is for `.orc`. The same source runs against stand-ins by swapping that
file, which the tests and the owner's smoke manifests rely on.

**What this makes harder.** Binding a fill adds binders the author did not
write. They follow the callee rule, so inserting a call that binds a fill of
the same name renames the later ones and moves their digests, as for any
generated binder.

### The API Beyond `run`

**Recommendation: add nothing.** `run()` returns the run's
`RunWorkflowResult`: exit code, run id, run root, workflow outputs and usage.
`resume`, `report`, `message`, `input answer` and `invalidate` stay commands.

- No use is named. Every harness in this repository that launches or resumes
  a run does so with `python -m orchestrator` in a subprocess; none imports
  `orchestrator.py`.
- The commands' refusals print the next command to run. A Python wrapper would
  have to carry that advice in a second form.
- Each wrapper is another surface that can fall behind, which is the failure
  this update exists to prevent.

One use would justify `resume`: a Python program that drives a workflow with
`ask` from launch through answer to completion without a subprocess. Nobody
has it. If it appears, the pattern is `run()`'s: read the command's parser,
set the fields and call the command's function.

One correction, which is not an addition, and is built: `build`, `check` and
`run` apply `MANIFEST_DEFAULTS` from `orchestrator/cli/defaults.py`, so that
the functions and the commands find the same files. It changes behaviour for a
caller who has such a file beside the source and passes no keyword: the file
becomes a captured build input, and the build key, the program digest and the
snapshot can move, so a frozen pin made before the file was there refuses
(`python_frozen_changed`) until a normal build. No pair of source and
manifests changes its digest; what changes is which manifests a call
supplies. The versioning change list records it.

**What this makes harder.** A Python-only user must learn the command line for
everything after launch, and a notebook cannot resume a run without a
subprocess.

### Packaging And Import Name

Only what the repository shows.

- **Version floor.** `requires-python = ">=3.11"`. The frontend's tests pass on
  3.11.13 and 3.13.9. Nothing blocks.
- **Packaging.** `include = ["orchestrator*"]` packages `orchestrator.py`, which
  has no data files. `tests/test_packaging_contract.py` builds a wheel and runs
  the installed copy for the standard library and the language server, never
  for the Python frontend. The frontend starts its worker with `sys.executable
  -m orchestrator.py._worker` and puts the package's parent directory first on
  `PYTHONPATH`, which for an installed copy is `site-packages`. Nothing shows
  that this fails and nothing shows that it works. Proposed: one case in that
  test that runs `py check` on the example from the installed wheel in an
  empty directory.
- **Installation.** The README's route is a clone and `pip install -e
  ".[dev]"`. The repository records no published distribution, and whether
  the name `orchestrator` is free on a package index was not checked.
- **Import name.** `orchestrator.py` works, and the guide, the examples and
  three tracked sources use it. It reads as a file name, and a script called
  `orchestrator.py` in the working directory would shadow the whole package,
  which is as true of the distribution's name as of the subpackage's. Neither
  blocks an outside user. A rename changes the import line of every existing
  source; an alias is a second name to keep. Recommendation: no change.
- **Editor support.** There is no `py.typed`, and the public functions carry
  few annotations. An editor completes names and parameters and shows no
  parameter types. This does not block; it matters for the audience above.
  Built: `build` and `check` take explicit keyword parameters, as `run` does,
  where they took `**kwargs`.

**What this makes harder.** Leaving the name alone keeps the "is that a file?"
question in every first reading of the guide.

### What Must Not Change

1. Python stays a source generator. Nothing above adds a Python process to a
   run: the parallel map and the provider options are text in the generated
   `.orc`, and resume never imports Python.
2. Generated `.orc` and the checked program keep runtime identity. The source
   map stays display evidence.
3. No Python source that builds today changes its generated text. Each
   addition admits source that was refused before, which by
   [versioning rule 2](../../specs/versioning.md#targets-and-identity) is an
   entry in the change list and no new target. Two changes fall outside that
   and are named: the manifest default for API callers, above, and the pending
   change of the emitted loop form to the binder form
   ([surface coherence, I2b](workflow_lisp_surface_coherence.md)), which is
   not part of this update and moves the digest of every Python source with a
   loop.
4. The frontend checks nothing the compiler owns. Its refusals are limited to
   what only Python can see (the shape of a callback, a literal bound, a
   build-time type) and what protects the text it writes.
5. No new module in `orchestrator/py`, and no dependency.

### Footprint And Passages To Change When Built

| Part | Production code | Tests |
| --- | --- | --- |
| Coverage | The `provider-result` keyword set as a module constant in `workflow_lisp/expressions.py` | One new module, `tests/test_workflow_python_language_coverage.py`; one assertion in the hover-text test |
| Provider options, fill binding, manifest default | `declarations.py`, `emit.py`, `trace.py`, `build.py`; about 60 lines | Cases in the declarations, build and CLI modules; one generated-mirror digest case |
| Parallel map, list helpers, Boolean operators | `trace.py`, `emit.py`, `__init__.py`; about 80 lines | Cases in the control module; one public-command case with a kill and a resume |
| Reference pair | None | Two example pairs under `workflows/examples/`; one test parametrized over the two sources; one packaging case |

**The complexity limit.** The repository's limit is 12 per function. The
functions these changes extend are already past it, by a count of branch
points made for this draft: `ModuleGenerator._expression` 46,
`binding_expectations` 50 with its inner `collect` 39, `Trace.validate_value`
15 and `_build` 60. Each addition is therefore its own function, as
`emit_provider` and `emit_boolean_thunks` are, with one line of dispatch in the
existing chain. This update does not restructure those functions. Splitting
them is separate work that would change no generated text.

Passages a later implementation must change. A mark such as "changed (C)"
names the tranche whose build changed the passage; an unmarked passage is
unchanged:

- the [Python guide](../python_workflow_drafting_guide.md): its example; its
  paragraph on branches and loops, changed (C); and its last paragraph
  ("Agent sessions, parallel mapping ... are outside this serial frontend"),
  changed (C);
- the [capability matrix](../capability_status_matrix.md) row "Typed Python
  authoring" ("Implemented serial subset"; "Agent, parallel-map ... are
  excluded"), changed (C);
- the [CLI contract](../../specs/cli.md#python-authoring-frontend), for the
  Python functions' manifest default, changed (B);
- [versioning](../../specs/versioning.md#target-240-typed-host-input-and-bounded-python-authoring):
  a change-list entry for each tranche, changed (B, C), and the sentence
  "emits ordinary source at targets 2.35–2.40 (default 2.39)", changed (A):
  2.40 was then the default and the only admitted target.
- the README's "typed Python serial frontend" and "Generate a serial workflow
  from typed Python", the documentation hub's "serial Python generation" and
  "serial frontend limits", and the design index's "Serial subset
  implemented", changed (C);
- the Lisp guide's parallel-map recipe, whose list of what is unavailable
  names Python `parallel_map`, changed (C);
- the example registry in `workflows/README.md`, for the reference pair;
- this document: the sentences marked "Proposed", and the status line,
  changed (C).

### Sketch: The Referee Panel

It builds: `py check` passes with a `providers.json` beside it that binds
`providers.claude`, `providers.codex` and `providers.agy` to the
`claude_unrestricted_workspace`, `codex` and `agy` templates. It has not been
run; a run launches four providers and spends provider usage. The prompts are
shortened.

```python
"""The referee panel in one file: four referees in parallel, each in its own directory, then one synthesis.

    mkdir -p reviews/r{1,2,3,4} && python panel.py /absolute/path/manuscript.pdf
"""
import sys

from orchestrator.py import Provider, RelPath, Text, Value, parallel_map, prompt, record, run, when, workflow


class Report(RelPath, under="reviews", must_exist=True):
    pass


@record
class Referee:
    dir: str
    cli: str
    model: str
    effort: str


@prompt(returns=Report)
def referee(manuscript: Text, dir: Text) -> str:
    return ("Referee the manuscript at {manuscript} as an expert referee and then as its handling editor. "
            "Write the report to review.md in your current directory; your result is the path {dir}/review.md.")


@prompt(returns=Report)
def synthesize(manuscript: Text, reports: Value[list[Report]]) -> str:
    return ("Four referees reviewed the manuscript at {manuscript}; their reports are at {reports}. "
            "Write one synthesis for the authors to reviews/synthesis.md. Your result is that path.")


claude, codex, agy = Provider("claude"), Provider("codex"), Provider("agy")
PANEL = [
    Referee(dir="reviews/r1", cli="claude", model="claude-fable-5-2", effort="high"),
    Referee(dir="reviews/r2", cli="codex", model="gpt-6.2-astra", effort="high"),
    Referee(dir="reviews/r3", cli="agy", model="gemini-4-neon", effort="high"),
    Referee(dir="reviews/r4", cli="agy", model="gemini-4-carbon", effort="high"),
]


@workflow
def panel(manuscript: str) -> Report:
    def review(r):
        task = referee(manuscript=manuscript, dir=r.dir)
        return when(r.cli == "claude",
                    then=lambda: claude(task, model=r.model, effort=r.effort),
                    else_=lambda: when(r.cli == "codex",
                                       then=lambda: codex(task, model=r.model, effort=r.effort),
                                       else_=lambda: agy(task, model=r.model, effort=r.effort)))

    reports = parallel_map(PANEL, review, max=8, parallel=4, workspace=lambda r: r.dir)
    return claude(synthesize(manuscript=manuscript, reports=reports), model="claude-fable-5-2", effort="high")


if __name__ == "__main__":
    run(__file__, inputs={"manuscript": sys.argv[1]})
```
