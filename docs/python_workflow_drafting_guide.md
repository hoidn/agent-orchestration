# Typed Python Workflows

Generate Workflow Lisp from typed Python and run a local command loop.

Status: informative current-authoring guide. The [Python frontend
design](design/python_workflow_frontend.md) owns generation; [CLI](../specs/cli.md)
and [evaluated execution](design/workflow_lisp_evaluated_execution.md) own execution
and recovery.

## What It Is

Python authoring registers typed declarations and traces symbolic expressions
into ordinary `.orc` files. It adds no interpreter or scheduler. The compiler
checks generated source, and the evaluated runtime owns commands, provider calls,
validated results and memo reuse. Ordinary `run` still requires `.orc`; Python
source enters through `py build`, `py check` or `py run`. YAML remains retired.
Python imports and tracing execute trusted code with your permissions, including
during checking and frozen builds. They are not sandboxed.

## Run The Local Example

1. Obtain this repository, use Python 3.11 or newer, and install its dependencies
   using the [repository setup](../README.md#try-it). Run from the repository
   root. Open [the workflow](../workflows/examples/python_command_loop.py),
   [command manifest](../workflows/examples/python_command_loop.commands.json)
   and [output-bundle tool](../workflows/examples/python_command_loop_tool.py).
   These inputs need no provider account or network.
2. Run this sequence. `limit` controls the iteration budget.

```sh
python -m orchestrator py build workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file workflows/examples/python_command_loop.commands.json
python -m orchestrator py check workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file workflows/examples/python_command_loop.commands.json
python -m orchestrator py run workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file workflows/examples/python_command_loop.commands.json --input limit=3
python -m orchestrator py run workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file workflows/examples/python_command_loop.commands.json --input limit=0
python -m orchestrator py check workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file workflows/examples/python_command_loop.commands.json --frozen
```

3. Inspect the generated entry at `source_path` in the build/check JSON, and its
   `source_map_path`. The map supplements diagnostics; generated source and the
   checked program retain runtime identity. Retained sources, configuration and
   the map live below `.orchestrate/python/`; the compiler artifact lives at
   `.orchestrate/build/<build_key>/closed_program.json`. Use
   `artifact_paths.closed_program` from the build/check JSON to locate it. Find
   each run directory under `.orchestrate/runs/`; its `state.json` view shows
   `bound_inputs`,
   `workflow_outputs` and completed `steps`. With `limit=3`, the integer result
   is 2 after two work commands; with `limit=0`, exhaustion returns 0 without a
   work command. The tool writes its validated integer through the runtime's
   output bundle. `py run` prints the same lines as `run`: on stderr the `run`
   line, a `start` and a `commit` line for each work command and a closing
   `ended` line; on stdout the result.

## Run Through The Python API

From the repository root, the public API runs the same local example and
returns the ordinary structured runtime result:

```sh
python - <<'PYTHON'
from orchestrator.py import run

result = run(
    "workflows/examples/python_command_loop.py",
    entry_workflow="run",
    command_boundaries_file="workflows/examples/python_command_loop.commands.json",
    inputs={"limit": 3},
)
assert result.exit_code == 0
print(result.run_id)
print(dict(result.workflow_outputs))
PYTHON
```

The runtime workspace is the current working directory, as with ordinary `run`.
`build`, `check` and `run` use a `commands.json`, `providers.json` or
`prompts.json` beside the source when the keyword is absent, as the commands
do; an explicit keyword wins. `run()` does not read an `inputs.json` beside the
source: pass `inputs=` or `input_file=`.

## What Happens

- Build imports captured local source in a fresh worker, traces reachable
  definitions, emits source and a Python source map, and invokes ordinary closed
  compilation. Successful build/run updates an entry-specific frozen pin.
- Check validates through the same path without runtime effects or pin updates.
  Frozen mode requires an existing pin and refuses changed captured Python,
  prompt, imported `.orc` or manifest inputs, even if generated source is equal.
  Installed dependencies and hidden environmental IO are not frozen inputs.
- Run delegates the retained source roots, manifests and inputs to ordinary
  execution. Resume uses that saved `.orc` recipe without importing Python;
  use `python -m orchestrator resume RUN_ID`, replacing `RUN_ID` with the run
  directory's name. Existing closure freshness,
  compiler drift and memo rules still apply.

## Author Your Own Workflow

Import declarations from orchestrator.py. Required parameter/return annotations
cover primitives, string-valued enums, records, closed variant unions, paths,
supported lists and optional types. Decorators register workflows, procedures
and pure helpers; source-backed local modules are required. Native Python
conditionals, iteration and coercions cannot consume symbolic runtime values.

Use lazy when branches, exhaustive match arms and bounded loop with explicit
continuation, completion and exhaustion. Branch callbacks are traced at build
time; only the selected generated branch performs runtime effects. The example
shows these controls without provider spend. `&`, `|` and `~` combine traced
Booleans and write `and`, `or` and `not`; Python's own `and`, `or` and `not` on
a traced value are refused (`python_symbolic_coercion`). `&` binds tighter
than `==`, so parenthesise each comparison, `(a == 1) & (b == 2)`; without the
parentheses the build fails. `all_of` and `any_of` stay for conditions that
perform effects, since they evaluate their callbacks only as needed.

Generated step names follow the callee: the first `work(...)` call in a
function binds `_work`, the next `_work_2`. Inserting a call of another callee
leaves these names, and the steps' recorded identities, unchanged. Pass
`name="x"` to an effect call, `when`, `match`, `loop`, `ask` or
`parallel_map` to fix a step's
name against any insertion. A called workflow or procedure that has its own
parameter `name` takes `name=` as that argument instead. The
[design](design/python_workflow_frontend.md#branches-matching-and-loops)
owns the rule and its refusals.

A prompt fill takes a Python list, an enum member or a computed value such as
`concat(task, "!")`: the frontend binds it before the call as `_<fill>`
(`_rules`) and passes the name, since the compiler takes only a literal, a
name or a field of one in place. An empty list is refused by the compiler;
give it an item or pass a typed parameter.

Package 0.5.0 defaults `TARGET` to 2.41 in every module. An older
value refuses when the generated source is compiled (`target_dsl_unsupported`,
see [Migrating from an older target](lisp_workflow_drafting_guide.md#migrating-from-an-older-target)).
Procedures infer effects; explicit effect descriptors are a checked upper bound.
Supply repeatable `--source-root` paths for additional source libraries, select
an exported entry with `--entry-workflow`, and supply the relevant provider,
prompt, command or imported-bundle manifests. When a manifest flag is absent,
a file named `commands.json`, `providers.json` or `prompts.json` beside the
source is used (an explicit flag wins; the CLI prints `using <file> beside
<source>`), by the commands and by the Python functions alike. The [design](design/python_workflow_frontend.md#public-authoring-surface)
documents the declaration API and concrete `.orc` imports.

## Call A Provider

`Prompt`, `@prompt` and `Prompt.extern` require `returns=`. For a
provider, `returns=str` generates a checked string contract. The decorated
function's `-> str` describes the template. An imported Lisp prompt keeps
its original delivery, including [plain text](lisp_workflow_drafting_guide.md#plain-text-and-checked-results)
when the declaration omits the arrow. Use an eligible Codex route for that
case. The `ask` host answer has its own `returns=` rule below.

[Review provider access](../specs/providers.md#provider-access-decision)
and [check workspace trust](../specs/security.md#provider-access-threat-model).
This example spends provider calls. Save it as `review.py` in a trusted
directory with a `providers.json` containing
`{"providers.review":"claude_unrestricted_workspace"}`. This binding
allows host access without permission prompts.

```python
import sys

from orchestrator.py import Provider, Text, Value, prompt, record, run, workflow


@record
class Result:
    ok: bool


@prompt(returns=Result)
def work(task: Text, rules: Value[list[str]]) -> str:
    return "{task} {rules}"


reviewer = Provider("review", model="claude-haiku-5-5", delivery="two-turn")


@workflow
def review(task: str, session: str, effort: str = "low") -> Result:
    rules = ["Be brief.", "Name the file."]
    reviewer(work(task=task, rules=rules), effort=effort, timeout_sec=600)
    return reviewer(work(task=task, rules=rules), effort=effort, delivery=None, fork_session=session)


if __name__ == "__main__":
    run(__file__, inputs={"task": sys.argv[1], "session": sys.argv[2]}, chat=False)
```

Check the source and binding from that directory. For execution, choose
one of the last two commands with an authenticated Claude Code CLI on PATH.
Replace `SESSION_ID` with an existing session ID to fork from.

```sh
python -m orchestrator py check review.py --entry-workflow review
python -m orchestrator py run review.py --dry-run --no-chat --input task="Review the parser." --input session=SESSION_ID
python review.py "Review the parser." SESSION_ID
python -m orchestrator py run review.py --no-chat --input task="Review the parser." --input session=SESSION_ID
```

The file launches itself through `run(__file__, ...)`. The `py run` command
imports it without running that block. Both find `providers.json` beside the
source.

`Provider` and its call take seven options: `model`, `effort`, `timeout_sec`,
`delivery` (`"composed"`, `"phased"` or `"two-turn"`),
`materialization_attempts` (with phased delivery), `fork_session` and
`continue_session`. A value given at the call replaces the declaration's, and
`None` at the call clears it, as the second call above clears two-turn
delivery. The compiler and the runtime refuse the combinations they do not
admit; [providers](../specs/providers.md#two-turn-contract-delivery)
says what each delivery mode and [session operand](../specs/providers.md#provider-calls-from-an-existing-session)
does. Two-turn delivery on a template that cannot resume a session fails when
the run starts, not at build, and a fork of a Claude or Codex session cannot be
delivered in two turns: that is why the forked call above passes
`delivery=None`.

A list such as `rules` is bound before each call that uses it as a fill. Name
the entry after what it does: a workflow named `run` hides the imported `run`
function in the same file.

## Run Items Side By Side

`parallel_map(items, body, *, max, parallel, workspace, name=None)` runs
`body` once per item, at most `parallel` items at a time, each in its own
directory. It writes the language's parallel map; for what the runtime does
on failure, kill, resume and under a spend cap, follow the
[Lisp guide's recipe](lisp_workflow_drafting_guide.md#173-parallel-map-target-237).
Write the map in `.orc` instead (and call it through `import_orc` if the rest
stays Python) when the work must differ by item beyond a branch on the item,
when the map is to be serial, or when the program holds a run reference; the
limits are below. [`panel_review.orc`](../workflows/examples/panel_review.orc)
is a complete `.orc` map of provider calls, a provider per item, inside a
bounded review loop.
This example needs no provider. Save it as `checks.py` in an empty directory:

```python
from orchestrator.py import Command, parallel_map, record, workflow


@record
class Checked:
    repo: str
    passed: bool


check = Command("check", returns=Checked)


@workflow
def run(repos: list[str]) -> list[Checked]:
    return parallel_map(repos, lambda repo: check("python", "check.py", repo),
                        max=8, parallel=2, workspace=lambda repo: repo)
```

Beside it, `commands.json` is
`{"check": {"stable_command": ["python", "check.py"], "closure": []}}`,
`inputs.json` is `{"repos": ["repos/alpha", "repos/beta", "repos/gamma"]}`,
and `check.py` writes a `Checked` value:

```python
import json, os, sys
from pathlib import Path

Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(
    json.dumps({"repo": sys.argv[1], "passed": Path("README.md").exists()}))
```

Every item needs its own directory, which must exist before the run; the
runtime creates none. A command starts in its item's directory, so
`check.py` is looked up there and each directory needs its own copy:

```sh
for r in alpha beta gamma; do mkdir -p repos/$r && cp check.py repos/$r/; done
touch repos/beta/README.md
python -m orchestrator py run checks.py --input-file inputs.json
```

The run prints a `start` and a `commit` line for `par-map:_item0[0]` to `[2]`
as they happen, then the results in the order of the items, with `passed`
true for `repos/beta` only. `python -m orchestrator resume RUN_ID` continues
a run killed in the map, also with the Python source deleted, and dispatches
no committed step again.

- **The work per item is traced once.** It differs by item only through a
  branch on the item, such as `when(r.lane == "fast", then=..., else_=...)`;
  a provider per item is such a branch. A Python `for` over a Python list,
  comprehensions included, is not a map: it writes one step after another,
  and nothing warns.

  ```python
  checks = [check("python", "check.py", r) for r in REPOS]   # one step after another
  checks = parallel_map(REPOS, lambda r: check("python", "check.py", r), max=8, parallel=2, workspace=lambda r: r)
  ```

- **The bounds.** `max` and `parallel` are positive Python integers, written
  into the map as literals. A list longer than `max` is refused when the run
  starts.
- **The items.** A traced `list[T]`, or a non-empty Python list of values of
  one type. For a list of enum members, or of mixed types, pass a typed
  parameter instead.
- **The workspace** is one pure expression of the item: a string or path,
  relative to the run workspace or absolute. No prompt is rewritten, so a
  prompt that names a file needs an absolute path.
- **The result** is a list in the order of the items, typed `list[R]` when
  the work returns `R`. `first(xs)` (typed `T | None`), `rest(xs)` and
  `or_else(value, fallback)` read it, as in
  `or_else(first(checks), Checked(repo="", passed=False)).passed`. Given a
  Python list instead of a traced one, `first` and `rest` carry no type, and
  `or_else` takes the fallback's.
- **Names.** The map binds `_parallel_map`, or `name=`; the item is
  `_item<n>`.

| Code | When, and where it is shown | Meaning |
| --- | --- | --- |
| `python_match_binder_required` | While tracing, at the `parallel_map(` line | `body` or `workspace` is not a callable of one parameter. A `@workflow` given as `body` is refused this way; to call a workflow per item, wrap it, `lambda r: worker(r)` |
| `python_parallel_map_bound_invalid` | While tracing, at the map's line | `max` or `parallel` is not a positive Python integer: `0`, `True`, `2.0` or a traced value such as a workflow parameter |
| `python_parallel_map_items_untyped` | While tracing, at the map's line | The item type cannot be read: an empty Python list, one of mixed types or of enum members, `rest` of a Python list, or a traced value not typed as a list |
| `python_parallel_map_workspace_effect` | While tracing, at the map's line | The workspace calls a command or provider, or reads a field of a computed value; the message names the binder found |
| `python_loop_control_owner_mismatch` | While tracing, at the `cont(` or `done(` | The work per item calls `cont` or `done` of a loop around the map. The message says "requires an active loop body" because the work per item is a region of its own with no loop; return a value from it and decide `cont` or `done` on the map's result. A loop written inside the work keeps its own |
| `python_scope_escape` | While tracing, where the item is used | The item is used outside the work per item |
| `parallel_provider_boundary`, `parallel_session_append_boundary`, `parallel_host_input_boundary` | At compile, at the `parallel_map(` line, not at the call that causes it | The work per item makes a phased provider call, passes `continue_session` or asks for host input |
| `list_map_effect_body_unsupported` | At compile, at the map's line | The program also calls, through `import_orc`, a workflow that holds a run reference. Beside one, a map's body must be one call, and a Python map's body never is; the message, "body must be one ... call", says so. Write that map in the `.orc` module |
| `pure_expr_operand_type_mismatch` | At compile, at the workspace callback's line or the map's | The workspace is not a string or path |
| `list_map_effect_cap_exceeded`, `parallel_workspace_shared`, `parallel_workspace_missing` | When the run starts, before any item | More items than `max`; two items with one directory; a directory that does not exist |

After a refusal at run the CLI still prints a `resume` line, but `resume`
refuses again until the cause is fixed: a missing directory created afterwards
lets it finish the run, while a list over `max` or a shared directory is in the
run's inputs or source and needs a new run.

## Ask For A Durable Decision

Use `ask` with a string or fully applied typed prompt and `returns=...` to bind
an ordinary generic `HostReply[A]`. Match its ANSWERED, CANCELLED and EXPIRED
cases; compare an enum answer with supported equality inside lazy `when`
branches using `then` and `else_`. `host_input` is the descriptor for explicit
procedure effect restrictions. A question can use local, decorated or imported
prompts with ordinary Text/Value/Doc fills; provider-only `Prompt.extern`
questions are unsupported.

Follow the complete [Lisp/Python approval example](../workflows/examples/durable_host_input/README.md)
for a local recording provider diagnosis, command verification, typed evidence,
settlement and conditional action. It supplies every manifest and the provider
shim, needs no credentials and makes no network request. The first run exits
successfully while suspended. External answer/cancel records a reply; ordinary
resume continues. Serial loops and imported asking procedures share the Lisp
runtime's request identity and recovery rules. One request is pending at a time;
parallel-worker and child-run asks refuse.

`timeout_sec=None` has no deadline; a reached timeout must be an exact positive
integer. `show` contains typed file paths for frozen presentation evidence.
Runtime Doc bytes remain semantic replay inputs. Explicit evidence override
cannot waive document/producer divergence or unsafe paths. The
[host CLI contract](../specs/cli.md#evaluated-host-input-target-240) owns strict
JSON answers, principal attribution, cancellation and resume-only expiration.

Agent sessions, the serial `list/map-effect` and the pure `list/map`, macro
authoring and Python runtime callbacks or ProcRef construction are outside this
frontend. Existing Lisp library
features do not automatically become Python APIs. The
[language coverage test](../tests/test_workflow_python_language_coverage.py)
lists, each with the reason, every public form of the form registry that
Python does not write, and every keyword the registry records for a form
Python writes that Python does not write. It reads the registry, so a keyword
a parser admits without a registry entry is caught only for `provider-result`,
`agent`, `defprompt` and `run-ref`, whose registry text a test ties to the
parser. To use something Python does not write, write that part in an `.orc`
module and call it from Python through `import_orc`
([modules and the `.orc` bridge](design/python_workflow_frontend.md#modules-and-the-orc-bridge)).
Local command and compile checks establish mechanics, not live-provider
qualification or editor proof.
