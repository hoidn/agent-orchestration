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
   output bundle. The run command itself can be silent.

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
shows these controls without provider spend.

Generated step names follow the callee: the first `work(...)` call in a
function binds `_work`, the next `_work_2`. Inserting a call of another callee
leaves these names, and the steps' recorded identities, unchanged. Pass
`name="x"` to an effect call, `when`, `match`, `loop` or `ask` to fix a step's
name against any insertion. A called workflow or procedure that has its own
parameter `name` takes `name=` as that argument instead. The
[design](design/python_workflow_frontend.md#branches-matching-and-loops)
owns the rule and its refusals.

A prompt fill takes a Python list, an enum member or a computed value such as
`concat(task, "!")`: the frontend binds it before the call as `_<fill>`
(`_rules`) and passes the name, since the compiler takes only a literal, a
name or a field of one in place. An empty list is refused by the compiler;
give it an item or pass a typed parameter.

The module's `TARGET` defaults to 2.40, the only admitted target; an older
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

Unlike the local example, this one launches a provider CLI and spends provider
usage. Save it as `review.py` in an empty directory, with a `providers.json`
beside it that binds the role to a template (`{"providers.review":
"claude_unrestricted_workspace"}`); the source names no template, so the same
file runs against another binding or a stand-in.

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

Run it from that directory, with `SESSION_ID` the id of an existing Claude
Code session to fork from:

```sh
python review.py "Review the parser." SESSION_ID
python -m orchestrator py run review.py --no-chat --input task="Review the parser." --input session=SESSION_ID
```

The file launches itself through `run(__file__, ...)`; `py run` imports it
without running that block. Neither passes a manifest: both find
`providers.json` beside the source.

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

Agent sessions, parallel mapping, macro authoring and Python runtime callbacks
or ProcRef construction are outside this serial frontend. Existing Lisp library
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
