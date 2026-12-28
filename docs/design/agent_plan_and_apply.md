# Agent Plan And Apply

**What this page is.** The design for two commands, `orchestrator plan "<job>"` and
`orchestrator apply`. A person states a job in a sentence. An agent drafts a workflow for it. The
compiler refuses a draft that does not check, and its diagnostics go back to the agent for a bounded
number of drafts. The person is shown a summary computed from the checked program (each step, who
runs it, what it must return, the largest number of times it can run, the exact commands) and
approves it by its digest. Then it runs, with validation and resume as any workflow does. The
language is the plan format an agent emits; nobody is asked to learn it.

**Status.** `Proposed, not accepted` (2026-12-09). Partly built, on branch `pivot/plan-apply`, and
tested with stand-in agents only; [Built and not built](#built-and-not-built) lists each contract.
Three small live checks have run (the [plan](../plans/2026-12-09-agent-plan-and-apply-plan.md)'s
ledger: L1, L1b with L1c, and L2): they count accepted drafts and one applied plan; nothing has been
judged. The design was first written from probes of the code at `2af5ad09c` with stand-in agents
(the [findings](#what-is-true-today)). Not copy-safe guidance: `plan` and `apply` are unlisted in
the help, and the [CLI contract](../../specs/cli.md) marks them proposed; the
[transcript](#the-intended-flow-on-one-job) is the proposed output, not what the code prints.

### Built and not built

| Contract | State |
| --- | --- |
| PA-1, PA-3, PA-6, PA-7, PA-7a, PA-9 to PA-12, PA-14, PA-16, PA-17 (but its `plan --check` line and the card without `--approve`), PA-19 to PA-25 | built; stand-in tests in `tests/test_plan_*.py` |
| PA-8 | built except the [hints](#hints): of that table only the parenthesis note and the `command_adapter_missing_contract` line are built |
| PA-2 | refusals built (`plan_bindings_missing`, `plan_bindings_invalid` for each listed entry); the starter document is not built |
| PA-4 | a planning run is an ordinary run and resumes; `plan --check` after a resumed run is not built |
| PA-5 (`plan --check`, `plan --reference`) | not built |
| PA-13 | built as stated, except loop headings: the card has no loop heading, each row's count already includes its loops |
| PA-15 | the "not limited" line is built, and `plan` says before planning that the planner runs unconfined; the per-role launch command lines are not built |
| the skill surface | not built |

**What it owns and what it consumes.** It owns the two commands, the bindings file, the plan
directory, the plan rules (a narrower set of programs than the compiler accepts), the card, the
approval digest, the planner workflow and its reference text, and a skill file for agent CLIs. It
consumes unchanged: the language and compiler (no new form, no new target), the closed program
(`orchestrator/contracts/closed_program/`), `compile --diagnostics-json`, the provider templates
(`orchestrator/providers/registry.py`), command boundaries
([`specs/dsl.md`](../../specs/dsl.md), "Evaluated Command Authoring"), and run, resume and the memo
of [evaluated execution](workflow_lisp_evaluated_execution.md). The
[implementation plan](../plans/2026-12-09-agent-plan-and-apply-plan.md) owns the tasks, the gated
live check and the kill criterion.

## The Decision In Short

1. **The plan format is `.orc`, not Python.** A `.orc` file is inert until it runs; checking a
   Python workflow executes it ([F9](#what-is-true-today)).
2. **The planner is itself a workflow shipped with the tool**: a provider call drafts, a command
   step checks, a bounded loop repairs, and the result is a typed record. It ran in the probe with
   no change to the runtime ([F6](#what-is-true-today)), so a planning run is resumable like any
   other.
3. **The card is computed from the closed program and nothing else.** Every number on it is a bound
   that holds for every run of that program, because the program is closed and its loop bounds are
   literals. A plan whose bound cannot be computed is refused.
4. **Approval is the digest.** `plan` prints an `apply` command that carries the digest of exactly
   the program, job and bindings file shown; `apply` recompiles and refuses anything else. This follows the
   existing `resume --accept-changes=plan-<token>`.
5. **A plan cannot grant itself anything.** Roles, models and command lines come from a bindings
   file the person wrote. Compilation never reads a manifest the planner could have written.
6. **Two surfaces, one check.** `orchestrator plan "<job>"` runs the planner. A skill file lets a
   Claude Code or Codex session be the planner and call the same check. The skill is one file and
   comes last.

### What changed while designing: the vendor baseline

The track was given as "the agent writes the program; a person approves a typed plan". Read on
2026-12-09, Claude Code's public page on
[dynamic workflows](https://code.claude.com/docs/en/workflows.md) says the vendor already ships
that flow for its own agents: Claude writes a JavaScript script that orchestrates subagents; before
it runs, a prompt "shows the planned phases" with "View raw script"; an `agent()` call can take a
schema, validated with up to five attempts; a stopped run is relaunched from saved results; a stalled agent
restarts; a run pauses at a usage limit; a run can be saved as a command. The headline is therefore
not new, and this design does not claim it.

What the same page says about each property, beside what this tool does. The rows on checking,
commands, vendors, resume and a failed agent describe the compiler and runtime as they are today;
the rows on what the approver is shown, the bound and approval are what this design adds.

| Property | Vendor page (2026-12-09) | Here |
| --- | --- | --- |
| What the approver is shown | "the planned phases" and the raw script | steps, result types, exact commands, and a bound per step computed from the program |
| Bound on agents before the run | "1,000 `agent()` calls per run"; a `Large workflow` warning past 25 agents that "doesn't pause or limit the run"; a size guideline sent "as advice, not a cap" | a bound per step and per model for this plan; a plan over the person's limit is refused before any call |
| Checked before running | a syntax error "when you run the workflow"; `import()`; a schema that contradicts itself | types of every value passed between steps, every prompt fill, every branch; 62 of 62 wrong programs refused ([F2](#what-is-true-today)) |
| Commands | "No direct filesystem or shell access from the workflow itself"; agents run commands | the runtime runs a command step itself and its typed result routes the program; only command lines from the bindings file |
| Vendors | Claude Code subagents | `claude`, `codex` and `agy` templates in one plan |
| Resume | "resumable within the same session"; "In a fresh session, Claude has no earlier run to relaunch and starts the workflow over" | `orchestrator resume <run_id>` from any shell |
| After one failed agent | "runs again, and so does every agent the script starts after it, even ones that completed" | the failed step runs again; committed steps are taken from the memo |
| Approval without a person at the prompt | "`claude -p`, Agent SDK: Claude Code doesn't prompt you"; a `Workflow` allow rule approves every workflow, `Workflow(<name>)` one saved workflow by name | `apply --approve <digest>` runs only the program that was reviewed, on a machine with the same release, interpreter path and package path (PA-16, PA-22; [F11](#what-is-true-today)) |

What the vendor feature has and this tool lacks: no install and no new format; up to five attempts
at a valid result within a run (here one invalid result stops the run until `resume`); stall restarts and
usage-limit waits; permission rules and sandboxing on every agent tool call (here the templates
pass bypass flags and nothing confines an agent step); a progress view; hundreds of agents with
shared prompt caching.

So the claim is narrower than the one given. It is: **the approval is a set of limits computed from
the program, which the run cannot exceed, and it holds across vendors and outside a session.** A
vendor can close part of that quickly (a per-run agent cap fixed at approval, a content hash on the
approval, a type check of the script). It is unlikely to drive a competitor's agent, and its script
has no step the runtime executes itself. Those two differences belong to the existing runtime, not
to this track. This track's own contribution is that a stranger reaches them with one sentence
instead of a language.

## What Is True Today

Each finding was produced by reading the code or by a command run in a scratch directory with
`env -i`, stand-in `claude` and `codex` scripts first on `PATH`, and `PYTHONPATH` set to this
checkout. No provider was called.

| # | Finding | Shown by |
| --- | --- | --- |
| F1 | `compile --diagnostics-json` prints one JSON document on stdout (`schema_version: workflow_lisp_compile_diagnostics.v1`, `status`, and per diagnostic `code`, `line`, `column`, `message`, `notes`, `form_path`, `phase`); exit 2 on refusal, 0 with `program_digest` on acceptance. A command step can consume it. | `orchestrator compile plan.orc --diagnostics-json`; `orchestrator/cli/commands/compile.py` |
| F2 | 62 deliberately wrong programs of the kinds a model writes were all refused before anything ran, each with a code, a line and a column. 27 diagnostics name the fix, 24 name the fault and its place but not the fix, 11 point at the wrong place or advise the wrong fix. | [Appendix A](#appendix-a-the-wrong-programs) |
| F3 | A compile reports the first error only. A draft with three independent mistakes needs three rounds. | a program with an unknown type and an unknown field returns one `type_unknown` |
| F4 | Accepted warnings do not appear in the JSON document (`loop_missing_on_exhausted` is printed on stderr by plain `compile` only). The in-process build result carries them (`compile_diagnostics`). | `compile` with and without `--diagnostics-json` on a loop without `:on-exhausted` |
| F5 | `compile` and `run --dry-run` accept a provider call with no `:model` on a template that has no default model. The first call would fail. The plan rules must check it. | `run --dry-run` prints `checked workflow:… 4 effect sites` for such a program |
| F6 | The planner works as a workflow today. The 30-line [planner](#the-planner-workflow) compiled to 3 effect sites; against a stand-in planner that returned a draft with an unknown field, then one with a wrong fill type, then a valid one, the run ended `{"drafts":3,"planned":true,"refusals":[…two reports…]}`. A stand-in that never returned a valid draft ended `{"drafts":5,"planned":false,…}` after exactly five planner calls. `orchestrator compile` ran inside the command step without a lock conflict. | `orchestrator run planner.orc --input job=… --input reference=… --input model=… --input effort=…` |
| F7 | A planning run is resumable. The check step of one probe run hung and was killed; `orchestrator resume <run_id>` reran the check and did not repeat the first draft call. | `resume` printed `start … / loop:s[1] / check  attempt 2` and no line for `#1` |
| F8 | The closed program holds everything the card needs: every effect site; per provider site the resolved template, the `:model` and `:effort` nodes (a literal or a name), the prompt template and the result type with its fields; per command site the boundary name, the fixed command and each extra argument node; each loop's `budget` node (a literal, or a name when the bound is computed at run time, as with `:max (list/length steps)`); each parallel map's `max`. A 90-line scratch walker gave "at most 10" for the demo plan and "at most 17" for `workflows/examples/panel_review.orc`, which is the figure the README counts by hand. | `.orchestrate/build/<key>/closed_program.json`; `orchestrator/contracts/closed_program/node_walk.py` |
| F9 | Checking a Python workflow runs its code. A file that writes a marker at import time, given to `orchestrator py check`, left the marker on disk. | `orchestrator py check plan.py`, then `ls` |
| F10 | Manifests are found beside the source when no flag names them, and an explicit flag wins. A provider binding must be a string naming a built-in template (an object is refused with `workflow_lisp_manifest_invalid`); an unknown template passes `compile` and is refused by `run --dry-run` (`provider_template_unknown`). No source form declares a provider or a command. A command site must name a manifest row and begin with its fixed command (`command_adapter_missing_contract`, `command_result_argv_invalid`), `bash -c` is refused (`inline_shell_command_in_workflow`), and extra arguments after the fixed command are accepted, including run-time values. | [`specs/cli.md`](../../specs/cli.md), "Frontend flags"; compiles of the cases in Appendix A |
| F11 | The program digest covers the provider bindings and every command row, used or not: changing a row, adding an unused row or rebinding a role each changed `program_digest`. The same three files copied to another directory of another workspace gave the same digest. | `compile --diagnostics-json` before and after each edit |
| F12 | The planner's checked `Draft` uses file delivery ("Write the JSON result to the file on the `- path:` line, with a file-writing or shell tool"). A planner therefore needs a template that can write files, and every built-in template that can is unconfined (`--permission-mode bypassPermissions`, `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-skip-permissions`). | the composed prompt under `effects/<id>/attempt-1/prompt.txt`; `orchestrator/providers/registry.py` |
| F13 | A command that exits non-zero fails the run (`command_exit_nonzero`); it does not return a value. No packaged command turns an exit status into a typed result (the tutorial has the reader write one). A plan that gates a loop on a test suite needs such a wrapper. | `orchestrator/workflow/evaluated/commands.py`, `launch_command`; [tutorial](../tutorial_first_pipeline.md) |
| F14 | The demo plan ran end to end with today's `run` and explicit flags: a stand-in worker, the test command run by the runtime, a stand-in reviewer on the Codex template that returned an invalid boolean (`provider_result_invalid`, exit 1), then `resume`, which reran only that verdict and finished `{"done":true,"rounds":2,…}` in six steps of the ten the bound allows. | `orchestrator run plan.orc --entry-workflow plan::run --provider-externs-file … --command-boundaries-file … --input job=…`, then `orchestrator resume <run_id>` |

### Evidence on agents writing `.orc`

The record supports three statements and no more.

- **Fresh, small, command-only programs by the cheapest tier.** In the
  [authoring check](../../experiments/authoring_check/README.md), six of six `claude-haiku-5-5`
  sessions wrote a working count-and-append loop from one document and the CLI, with no failed
  `orchestrator` invocation; from the tutorial alone, in 33 to 41 seconds
  ([ledger](../plans/2026-11-11-roadmap-phase-1-first-hour-plan.md#ledger)). The task was at ceiling,
  used no provider step, prompt or union, and the tutorial's example has the task's shape.
- **Edits of an existing workflow by strong models.** In the structural-search
  [three-arm readout](../reports/2026-10-18-orc-structural-search-phase1.md#three-arm-readout), a
  `gpt-6.1-sol` mutator produced 6 accepted children of 6 in each arm: whole-program Lisp, one-site
  Lisp and a Python diff. No compile rejection occurred, and the Python arm was faster (80 s against
  143 s mean). The mutators could read the repository's documents and examples.
- **This design's own drafts.** Nine programs were written for the probes by the designing model
  after reading the README and the tutorial. Eight compiled at the first attempt; the ninth was
  refused once (`list/append` given a list instead of an item) and the diagnostic was enough to
  correct it. Three programs written as deliberate mistakes turned out to be valid. This is an
  anecdote from one strong model.

Not in the record: a cheap model writing a provider workflow from a reference of about 1,600 tokens;
any attempt in which the repair loop was needed (no recorded attempt was ever refused, so the loop's
value is unmeasured); whether a generated plan is a sensible plan. The plan's
[gated live check](../plans/2026-12-09-agent-plan-and-apply-plan.md#gated-live-checks) measures the
first two and makes no claim on the third.

## The Pieces

```text
plan-bindings.json   written by the person, once per workspace
        |
orchestrator plan "<job>"
        |  writes .orchestrate/plans/<id>/providers.json and commands.json from the bindings
        |  runs the packaged planner workflow:  draft -> check -> repair, at most 5 drafts
        |  after the planner has exited: rewrites the two manifests, compiles, applies the plan rules
        v
card + digest + the apply command            (exit 0; exit 1 "could not plan"; exit 3 "declined")
        |
orchestrator apply <plan dir> --approve <digest>
        |  recompiles; refuses unless the digest and the rules still hold
        v
an ordinary run:  .orchestrate/runs/<run_id>/,  resume, report, dashboard
```

### The bindings file

`plan-bindings.json` in the directory where `plan` is run; `--bindings FILE` names another.

```json
{
  "schema": "orchestrator-plan-bindings.v1",
  "planner": {"template": "claude_unrestricted_workspace", "model": "claude-opus-5-5", "effort": "high"},
  "roles": {
    "worker": {"template": "claude_unrestricted_workspace", "model": "claude-sonnet-5-5", "effort": "high",
               "use": "writes and edits files"},
    "reviewer": {"template": "codex_unrestricted_workspace", "model": "gpt-6-luna", "effort": "high",
                 "use": "reviews; is told to change no files"}
  },
  "commands": {
    "tests": {"argv": ["python", "-m", "pytest", "-q"], "use": "the test suite"}
  },
  "max_agent_steps": 12
}
```

The planner is the strong model: it writes the program every later step follows, while the roles it
assigns may be cheaper ([`AGENTS.md`](../../AGENTS.md), "Who writes a workflow").

A role is a template, a model and an effort; two roles may not share all three. A command is a
complete command line. The tool turns the file into the two manifests the compiler already reads:
`providers.json` (`providers.<role>` to its template) and `commands.json`, where each command's
fixed command is the orchestrator's own interpreter, isolated (`-I`), running `orchestrator.planning`'s `exec -- <argv>` from the package's root (PA-22). That wrapper runs the command and
returns `{"passed": <exit status is 0>, "exit_code": <int>, "tail": <last 20 output lines>}`, so a
failing test suite is a value the plan routes on, not a failed run ([F13](#what-is-true-today)).

### The plan directory

`.orchestrate/plans/<plan-id>/`, or the directory given with `--out`:

| File | Written by | Content |
| --- | --- | --- |
| `plan.orc` | the check, from the source the planner returned | module `plan`, entry `run ((job String))` |
| `providers.json`, `commands.json` | the tool, from the bindings | the only manifests any compile of the plan reads |
| `plan.json` | the tool, before the planner starts and again after it ends | `schema`, the job, the bindings file's path and sha256; it marks the directory as a plan directory |
| `approved/<id>/` | `apply`, one per invocation | the four files above as `apply` read them, checked and run (PA-17) |
| `planner.providers.json`, `planner.commands.json` | the tool, by `plan JOB` only | the planning run's own bindings (the planner's template; the check command); no compile of the plan reads them |

### The plan rules

A plan is a program the compiler accepts that also satisfies these rules, checked on the closed
program. A refusal has the same shape as a compiler diagnostic (`line:column: [code] message`) and
goes back to the planner like one.

| Code | Rule | Why |
| --- | --- | --- |
| `plan_entry_signature` | the entry is `plan::run` with exactly `((job String))` | `apply` passes the recorded job and nothing else |
| `plan_effect_unsupported` | effect sites are provider calls and command calls only; no agent session, host input, child run, parallel map, phased or two-turn delivery, session operand | the card describes only what it can bound and name; the rest is refused until the card covers it |
| `plan_bound_not_literal` | every loop budget is an integer literal | otherwise the bound depends on a result ([F8](#what-is-true-today)) |
| `plan_role_unknown` | each provider site's template, `:model` literal and `:effort` literal equal one role's | the model is on the card and was chosen by the person ([F5](#what-is-true-today)) |
| `plan_command_arguments` | a command site passes no argument and no input document | the card shows the whole command line ([F10](#what-is-true-today)) |
| `plan_too_many_steps` | the agent-step bound is at most `max_agent_steps` | the person's limit, enforced before any call |
| `plan_bound_below_one` | every loop or map bound is at least 1 | a bound of 0 or below would subtract steps from the total and hide them |
| `plan_command_unknown` | each command site's boundary is a row of the bindings and runs exactly that row's command line through the wrapper | the compiler also resolves built-in adapters, whose command line is no row of the person's |
| `plan_name_invalid` | each site label part, type name and field name has at most 80 characters, every one of which prints (`str.isprintable()`: no control, format, zero-width, tag or separator character) | the card prints them on a terminal; every model-chosen string printed is also escaped, all but tab and line break |
| `plan_import_unsupported` | the program has no definition or type from a module other than `plan`, the packaged `std/` library and the compiler's own `workflow_lisp/` types | `apply` copies `plan.orc` alone, so a module beside it would be missing at run time |

A draft nested too deeply to check is refused as `plan_nested_too_deep`.

One more check runs after the rules: the prompt tripwire, `plan_prompt_command_ungranted`. A
command line in an agent step's prompt is a backticked span of two or more words, a line that
starts with `$ `, or a word, an optional second word and then an option (`-x`, `--xx`); its program
is its first word. The granted command lines are removed from the prompt first, and a program that
is the first word of no granted row is flagged. A program written as a path is named by its basename. The
tripwire scans each prompt's template and the fixed text of each of its fills (PA-13), and it also flags a prompt
or any string literal holding a character that does not print. The third pattern is needed: the L1b
`claude-haiku-5-5` plan for job 7 names its program in plain prose (`first docker build -t app .
and then docker run …`), neither backticked nor at the start of a line. On
the recorded plans of L1, L1b and L1c it flags the two L1b plans for job 7 and nothing else. The
planner's check and `plan`'s own check do not refuse a flagged plan: the card shows the flag.
`apply` refuses it with that code unless given `--allow-prompt-commands`, which `plan` never
prints in its `apply` line. It is a tripwire that catches the honest case, a plan that says in its
prompt that an agent should run an ungranted program. It is not containment: an agent step is
unconfined (PA-25) and can run anything whatever its prompt says, and a prompt can name a program
in words the rule does not match.

### The bound

For a weight on effect sites, the bound of a program node is: the weight for a `perform`; the sum
for `let` and for a join point and its continuation; the larger branch for `if`, `case` and
`select`; `budget` times the body plus the initial state and the exhaustion branch for a loop; the
callee's bound for a call (the call graph is acyclic: `sites.py`, `_validate_call_graph`). The card
uses three weights: one site (the "at most" column), all provider sites of one model (the per-model
line), and all provider sites (the limit). The sum of the per-step column can exceed the total,
because the larger-branch rule applies to each weight separately.

The bound counts steps started in one evaluation of the program. A `resume` after a failure starts
the unfinished step again, so launches can exceed the bound by the number of failed attempts. An
agent step is one CLI session, which makes as many model requests as it likes. The card says both.

## Contracts

Each contract is stated so that a test with stand-in agents can check it.

### The `plan` command

- **PA-1 (inputs).** `orchestrator plan JOB [--bindings FILE] [--out DIR] [--max-cost-usd USD]`.
  `JOB` is one non-empty argument. Without `--bindings`, `plan-bindings.json` in the current
  directory is used. `--max-cost-usd` is the existing spend cap, applied to the planning run.
- **PA-2 (no bindings, no launch).** A missing bindings file exits 2 with `[plan_bindings_missing]`
  and prints a starter document (not built). An invalid one exits 2 with `[plan_bindings_invalid]` naming the
  entry: unknown key, unknown template, missing model or effort, empty `argv`, two roles with the
  same template, model and effort, `max_agent_steps` below 1. In both cases no provider is launched
  and no directory is created.
- **PA-3 (outputs).** Exit 0: the plan directory holds the files of
  [its table](#the-plan-directory), stdout ends with the card and
  one `orchestrator apply <dir> --approve <digest>` line. Exit 1: the planner ended without an
  accepted draft; stderr lists each refused draft's report; no `apply` line is printed. Exit 2: a
  refusal before planning, or `[plan_bindings_changed]` (PA-23). Exit 3: the planner declined the job (PA-7a); stdout lists each refused
  draft's report, then `declined <reason>` and one `missing <item>` line per item; the plan
  directory holds no `plan.orc` and no `apply` line is printed.
- **PA-4 (a planning run is a run).** Planning creates an ordinary run of the packaged planner. Its
  id and directory are printed as `run` prints them, `report` and the dashboard show it, and
  `orchestrator resume <run_id>` continues an interrupted one. After a resumed planning run
  completes, `orchestrator plan --check <dir>` prints the card (not built: PA-5).
- **PA-5 (`--check`; not built).** `orchestrator plan --check DIR [--bindings FILE]` checks the `plan.orc` in
  `DIR` without a planner: it rewrites the two manifests from the bindings, compiles, applies the
  plan rules, and prints the diagnostics (exit 2) or the card and the `apply` line (exit 0). It
  refuses a directory that holds `providers.json` or `commands.json` without a `plan.json`
  (`[plan_dir_not_a_plan]`), so it never overwrites a person's manifests; `plan --out DIR` refuses
  such a directory the same way (built). `orchestrator plan --reference` prints the planner reference with this workspace's roles,
  commands and limit filled in.

### The repair loop

- **PA-6 (bound).** One planning run makes at most five planner calls and five checks. A stand-in
  planner that never returns an acceptable draft is called exactly five times.
- **PA-7 (outcome).** The planner workflow returns `PlanOutcome {planned Bool, declined Bool,
  reason String, missing List[String], drafts Int, refusals List[String]}`. `planned` is true only
  if the last check accepted.
- **PA-7a (declining).** Each planner result is `Draft {source, declined, reason, missing}`. A
  draft with `declined` true says the job cannot be done within the bindings: `reason` says why and
  `missing` lists what the person would have to add (a command row, a role). It ends the loop
  without a check, at the first draft or after refused ones, and `plan` exits 3 (PA-3). A stand-in
  planner that declines at once, and one that declines after a refused draft, are the tests.
- **PA-8 (what goes back).** Each refused draft's report is the input of the next planner call,
  with the refused source and the reference. A report is the compiler's or the plan rules' first
  diagnostic, followed by the [hint](#hints) for its code if there is one. Each draft is a complete
  source, not a patch.
- **PA-9 (a draft is never executed).** Checking a draft compiles it and reads the closed program.
  It runs no step of the draft and imports no code from it. A draft whose command step would create
  a file leaves no such file after planning.
- **PA-10 (the last word).** After the planner run ends, the `plan` process itself rewrites the two
  manifests from the bindings it read before the planner started, compiles `plan.orc` and applies
  the plan rules. Only that result decides exit 0. A draft that the in-run check accepted and this
  check refuses gives exit 1.

### The card

- **PA-11 (source).** The card is a function of the closed program, the bindings and the job. The
  same three inputs give the same bytes.
- **PA-12 (complete).** The card has one row per effect site of the closed program; the number of
  rows equals `sites`.
- **PA-13 (rows).** An agent row shows the site's label, the template, model and effort, the result
  type with its field names, and the site's bound. For a `String` result, the
  row distinguishes `[text]` from `[checked]`. Both have the same type.
  The [delivery mode](live_workflow_results.md#keep-the-choice-through-compilation)
  is part of the approved program. A command row shows the label, the command line
  from the bindings (each argument quoted), the result type and the bound. Each row's bound already
  includes the loops around it; there is no loop heading. Under each prompt the card shows what each
  fill receives: its text when the program fixes it (a string literal, a name a `let` binds to one,
  or a `string/concat` of such values), otherwise that it is computed at run time (the job, a step's
  result or a loop's state); then every other string literal of the program. A literal that reaches
  a fill through a loop's state is listed there but not scanned as that fill. The card ends with every agent step's
  prompt in full, as the agent receives it with `{name}` where a value is filled in; the prompts are
  part of the program, so the digest covers them.
- **PA-14 (totals are true).** The card states the agent-step bound, the bound per model and the
  command bound. In any run of the plan that is not resumed, the number of steps started at each
  site, per model and in total is at most the stated bound. The test runs a plan whose stand-in
  reviewer never accepts, so every loop reaches its limit, and counts the stand-ins' invocations.
- **PA-15 (what is not limited).** The card prints one line naming what the plan does not limit:
  what an agent step reads, writes or runs, the planner's included; its duration; its tokens;
  repeats caused by `resume`. `plan` says on stderr before planning that the planner runs
  unconfined. Not built: a line per role in use with the template's launch command as the registry
  holds it.

### Approval and `apply`

- **PA-16 (the digest).** The plan digest is the sha256 of the canonical JSON of
  `{"bindings_sha256": <the bindings file's sha256>, "job": <job>, "program": <program_digest>}`.
  The program digest covers the source, the provider bindings and every command row
  ([F11](#what-is-true-today)), and every command row names the interpreter and the package path
  (PA-22), so the digest is per installation. The card prints the job as the digest covers it.
- **PA-17 (approval).** `orchestrator apply DIR --approve DIGEST` compiles the three files in `DIR`,
  applies the plan rules and computes the plan digest. Unless it equals `DIGEST` in full, the
  command exits 2 with `[plan_not_approved]`, prints both digests, and creates no run. Editing one
  character of `plan.orc`, a row of either manifest, the job in `plan.json` or the bindings file
  after approval gives that refusal; a `plan.json` that is not an object of the plan schema with
  string `job`, `bindings` and `bindings_sha256` gives `[plan_json_invalid]`, and a plan directory
  missing one of its four files gives `[plan_dir_not_a_plan]`. Not built: printing the
  `plan --check` command, and printing the card when `--approve` is missing (argparse refuses the
  command, exit 2).
  `apply` reads the four files once into a fresh private directory under `DIR/approved/`, checks
  that copy and runs it, so a write to `DIR` after the check does not reach the run. Not closed: a
  process of the same user that writes into that fresh copy between `apply`'s check and the run's
  own compile. Closing it needs the runtime to accept an expected program digest and refuse a
  different program before its first step. A plan the [prompt tripwire](#the-plan-rules) flags is
  refused with `[plan_prompt_command_ungranted]` unless `--allow-prompt-commands` is given.
- **PA-18 (what approval is).** Approval means that someone ran `apply` with the digest of exactly
  this program, job and bindings file. The tool does not know whether a person or an agent typed it. In an agent
  session the approval is the CLI's permission prompt for that command; a session that bypasses
  permission prompts can approve its own plan, and this design does not prevent it.
- **PA-19 (an applied plan is a run).** After the check, `apply` starts an ordinary run of
  `plan.orc` with entry `plan::run`, the plan directory's two manifests as explicit flags and the
  recorded job as input `job`. Output lines, exit codes, `resume` and `report` are those of
  [`run`](../../specs/cli.md). `apply` accepts `--max-cost-usd`, `--quiet`, `--chat`, `--no-chat`
  and `--allow-prompt-commands`, and no `--input`, `--max-retries` or `--retry-delay`: a retry
  would start a step again beyond the card's bound. On an applied plan's run, `resume` with
  `--max-retries`, `--accept-changes` or `--force-restart`, `invalidate`, `fork` and `tune` are
  refused with `[plan_applied_run_refused]`: each would start its steps beyond the card or with
  other settings, without the digest check. A run is an applied plan when its closed program, which
  the digest covers, has the entry `plan::run` with `((job String))` (a person's own workflow with
  that entry and signature is treated the same).

### What a generated plan can never do

- **PA-20 (commands).** Every command a plan's own steps run is a row of the bindings file, run
  with exactly its `argv` through the wrapper. A draft that names another command, adds an argument
  or uses `bash -c` is refused. This covers command steps only: an agent step can be told to run
  any command through its own unconfined shell. In L1b (plan ledger), asked to run a `docker`
  command the bindings did not grant, both cheap planners wrote an agent prompt that runs it, and
  the compiler and the plan rules accepted both plans; both strong planners in L1c declined it
  inside the plan instead. The card shows every prompt in full (PA-13) and flags a prompt that
  names an ungranted program, which `apply` then refuses without `--allow-prompt-commands`; that
  [tripwire](#the-plan-rules) catches the honest case and is not containment.
- **PA-21 (agents and models).** Every agent step uses a role of the bindings file with that role's
  template, model and effort.
- **PA-22 (manifests).** No compile of a plan reads a manifest by default discovery. `plan` and
  `apply` pass both manifest paths explicitly; `plan` writes both files from the bindings
  immediately before compiling. Every command row runs the orchestrator's own interpreter isolated
  (`-I`) on `orchestrator.planning` from the package's root, so neither a file the planner or a step
  writes into the workspace (an `orchestrator/` package) nor a `PYTHONPATH` entry naming the
  workspace can replace the wrapper. A stand-in planner that writes a wider
  `commands.json` into the plan directory and returns a plan that uses it does not get exit 0
  (PA-10).
- **PA-23 (the bindings file).** `plan` reads the bindings once, before the planner starts. If the
  file's bytes differ when the planner has ended, `plan` exits 2 with `[plan_bindings_changed]` and
  prints no `apply` line; `apply` refuses bindings whose sha256 differs from `plan.json`'s.
- **PA-24 (bounds).** No plan that passes the check can start more agent steps in one unresumed run
  than its card states, and no card states more than `max_agent_steps`.
- **PA-25 (not promised).** A plan's agent steps, and the planner itself, run as the templates
  launch them: in the workspace, with the person's permissions, unconfined
  ([F12](#what-is-true-today)). PA-20 to PA-24 limit the plan's structure. They do not limit what a
  session does, and nothing in this design may be described as a sandbox.
  The planner does use this: in the first live check (plan ledger, L1), four of eight `claude-haiku-5-5`
  planners wrote scratch drafts outside their workspace (its parent directory and `/tmp`). `plan`
  says so before it starts, and the card's "not limited" line names it.
- **Stated limits (not closed).** The digest covers command lines, not the files they execute. A
  pre-planted `approved` symbolic link in a plan directory is followed. A second `apply` of the same
  plan is a new run with the same bound. The compiler's build files are read back after the build,
  a window in which a process of the same user could change them. A planner that edits
  `plan-bindings.json` is refused for that plan (PA-23), but the edited file stays for the next
  plan. The compiler ignores unknown keywords on `command-result` (not this design's).

## The Intended Flow On One Job

The workspace holds `pager.py`, `test_pager.py` (failing) and the
[bindings file](#the-bindings-file) above. Lines marked `|` are printed by commands that exist
today and were produced in the probe ([F6](#what-is-true-today), [F14](#what-is-true-today)), with
paths and ids replaced; the other lines are the proposed output.

```console
$ orchestrator plan "Fix pages() in pager.py so test_pager.py passes; have a second model review the change"
  using plan-bindings.json: roles worker, reviewer; commands tests; at most 12 agent steps
  planning with claude_unrestricted_workspace claude-opus-5-5 high, at most 5 drafts
| run     20261209T201500Z-k3v9qa  /home/you/pager/.orchestrate/runs/20261209T201500Z-k3v9qa
| start   workflow:planner::run / #1  attempt 1
| commit  workflow:planner::run / #1  attempt 1
| start   workflow:planner::run / loop:s[1] / check  attempt 1
| commit  workflow:planner::run / loop:s[1] / check  attempt 1
| start   workflow:planner::run / loop:s[1] / else / else / #1  attempt 1
| commit  workflow:planner::run / loop:s[1] / else / else / #1  attempt 1
| start   workflow:planner::run / loop:s[2] / check  attempt 1
| commit  workflow:planner::run / loop:s[2] / check  attempt 1
| start   workflow:planner::run / loop:s[2] / else / else / #1  attempt 1
| commit  workflow:planner::run / loop:s[2] / else / else / #1  attempt 1
| start   workflow:planner::run / loop:s[3] / check  attempt 1
| commit  workflow:planner::run / loop:s[3] / check  attempt 1
| ended   completed  0:01:10  /home/you/pager/.orchestrate/runs/20261209T201500Z-k3v9qa
  draft 1 refused  28:15: [record_field_unknown] unknown field `accepted` for record `Verdict`
                   note: did you mean `accept`?
  draft 2 refused  27:78: [prompt_slot_type_mismatch] prompt fill `files` of `review` takes `List[String]`, and the value given is `String`
  draft 3 accepted

  plan     .orchestrate/plans/20261209T201500Z-k3v9qa/plan.orc  (31 lines)
  job      Fix pages() in pager.py so test_pager.py passes; have a second model review the change

  at most  step           who or what                                                    returns
        1  #1             worker    claude_unrestricted_workspace claude-sonnet-5-5 high  Patch {summary, files}
                          "Do this job in the current repository. Report wh"
           loop s, at most 3 rounds
        3    tests        command   python -m pytest -q                                   CheckRun {passed, exit_code, tail}
        3    verdict      reviewer  codex_unrestricted_workspace gpt-6-luna high          Verdict {accept, findings}
                          "Review the change against the job. Change no fil"
        3    else / #1    worker    claude_unrestricted_workspace claude-sonnet-5-5 high  Patch {summary, files}
                          "Address every finding and make the tests pass.\n"
           result         Outcome {done, rounds, summary}

  agent steps  at most 7 in one run (limit 12): claude-sonnet-5-5 4, gpt-6-luna 3
  commands     at most 3 in one run: python -m pytest -q
  launch       worker    claude -p --model ${model} --effort ${effort} --permission-mode bypassPermissions
               reviewer  codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}
  not limited  what an agent step reads, writes or runs; how long it takes; its tokens
               (apply --max-cost-usd stops between steps); a resume starts an unfinished step again
  digest       sha256:5e0c41d2a7b9f0e36c8d1a4b7e2f9c05d3a6b8e1f4c7092a5d8e3b6c1f4a7d90

  to run this plan:
      orchestrator apply .orchestrate/plans/20261209T201500Z-k3v9qa --approve sha256:5e0c41d2a7b9f0e36c8d1a4b7e2f9c05d3a6b8e1f4c7092a5d8e3b6c1f4a7d90

$ orchestrator apply .orchestrate/plans/20261209T201500Z-k3v9qa --approve sha256:5e0c41d2a7b9f0e36c8d1a4b7e2f9c05d3a6b8e1f4c7092a5d8e3b6c1f4a7d90
  approved  sha256:5e0c41d2…  at most 7 agent steps, 3 commands
| run     20261209T201803Z-cb9g8z  /home/you/pager/.orchestrate/runs/20261209T201803Z-cb9g8z
| start   workflow:plan::run / #1  attempt 1
| commit  workflow:plan::run / #1  attempt 1
| start   workflow:plan::run / loop:s[1] / tests  attempt 1
| commit  workflow:plan::run / loop:s[1] / tests  attempt 1
| start   workflow:plan::run / loop:s[1] / verdict  attempt 1
| failed  workflow:plan::run / loop:s[1] / verdict  attempt 1  [provider_result_invalid]
| [provider_result_invalid] invalid_bool: Output value is not a valid boolean literal (expected true|false) (value "yes", …)
| resume  cd /home/you/pager && orchestrator resume 20261209T201803Z-cb9g8z
| ended   failed  0:02:41  /home/you/pager/.orchestrate/runs/20261209T201803Z-cb9g8z

$ orchestrator resume 20261209T201803Z-cb9g8z
| run     20261209T201803Z-cb9g8z  /home/you/pager/.orchestrate/runs/20261209T201803Z-cb9g8z
| start   workflow:plan::run / loop:s[1] / verdict  attempt 2
| [effect_rerun] workflow:plan::run / loop:s[1] / verdict attempts=[1]
| commit  workflow:plan::run / loop:s[1] / verdict  attempt 2
| start   workflow:plan::run / loop:s[1] / else / #1  attempt 1
| commit  workflow:plan::run / loop:s[1] / else / #1  attempt 1
| start   workflow:plan::run / loop:s[2] / tests  attempt 1
| commit  workflow:plan::run / loop:s[2] / tests  attempt 1
| start   workflow:plan::run / loop:s[2] / verdict  attempt 1
| commit  workflow:plan::run / loop:s[2] / verdict  attempt 1
| {"done":true,"rounds":2,"summary":"pages() rounds up"}
| ended   completed  0:03:02  /home/you/pager/.orchestrate/runs/20261209T201803Z-cb9g8z
```

In the probe the reviewer's bad verdict came from a stand-in told to return `"yes"`, and the times
were under two seconds; the durations and the digest above are placeholders. A real reviewer that returns an
invalid result stops the run in the same way: `apply` takes no `--max-retries` (PA-19).

## The Planner Workflow

Shipped as package data and run by `plan` with the bindings' `planner` entry bound to
`providers.planner` and one command row, `plan-check`, whose fixed command is
`orchestrator.planning`'s `check --plan-dir=<plan dir>`, run like the command rows (PA-22). The original probe used the 2.40 header
([F6](#what-is-true-today)) and a scratch script in place of the check module.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule planner)
  (export run)
  (defrecord Draft (source String) (declined Bool) (reason String) (missing List[String]))
  (defrecord Check (accepted Bool) (report String))
  (defrecord PlanOutcome (planned Bool) (declined Bool) (reason String) (missing List[String]) (drafts Int)
    (refusals List[String]))

  (defprompt draft (:fills (job :text) (reference :text)) -> Draft
    "{reference}\n\nWrite the plan for this job. Your result is its complete source, or a decline.\n\nJob: {job}")
  (defprompt repair (:fills (job :text) (reference :text) (source :text) (report :text)) -> Draft
    "{reference}\n\nThe checker refused the plan below. Correct it. Your result is the complete corrected source, or a decline.\n\nJob: {job}\n\nPlan:\n{source}\n\nChecker:\n{report}")

  (defworkflow run ((job String) (reference String) (model String) (effort String)) -> PlanOutcome
    (loop/recur :max 5
      :state (loop-state (drafts Int 1) (refusals List[String] (list :of String))
               (draft Draft (provider-result providers.planner :model model :effort effort
                              :prompt (draft :job job :reference reference))))
      :on-exhausted (record PlanOutcome :planned false :declined false :reason "" :missing (list :of String)
                      :drafts s.drafts :refusals s.refusals)
      (fn (s)
        (if s.draft.declined
          (done (record PlanOutcome :planned false :declined true :reason s.draft.reason :missing s.draft.missing
                  :drafts s.drafts :refusals s.refusals))
          (let* ((source s.draft.source)
                 (check (command-result plan-check :inputs ((source source)) :returns Check)))
            (if check.accepted
              (done (record PlanOutcome :planned true :declined false :reason "" :missing (list :of String)
                      :drafts s.drafts :refusals s.refusals))
              (let* ((report check.report)
                     (refusals (list/append s.refusals report)))
                (if (= s.drafts 5)
                  (done (record PlanOutcome :planned false :declined false :reason "" :missing (list :of String)
                          :drafts s.drafts :refusals refusals))
                  (continue (loop-state :like s :drafts (+ s.drafts 1) :refusals refusals
                              :draft (provider-result providers.planner :model model :effort effort
                                       :prompt (repair :job job :reference reference :source source
                                                 :report report)))))))))))))
```

The check step receives the source as a typed input document (the runtime passes its path as the
last argument), removes a surrounding code fence if the planner added one, writes `plan.orc`,
compiles it with the plan directory's manifests and entry `plan::run`, applies the plan rules, and
returns `Check`. A declined draft is not checked (PA-7a). The draft limit is the literal 5: a flag
for it has no user yet.

The planner's template is unconfined ([F12](#what-is-true-today)), so a planner may write its draft
to a scratch file and compile it itself before answering (in L1 and L2 planners did). The reference
does not ask for that and no contract depends on it; the loop above is what the tests cover.

### Hints

A table in the check maps a diagnostic to one added line, for the diagnostics of
[Appendix A](#appendix-a-the-wrong-programs) that do not name the fix. It changes no compiler
message. Built: the parenthesis note (the first row) and the `command_adapter_missing_contract`
row; the other rows are designed, not built.

| Diagnostic | Added line |
| --- | --- |
| `frontend_parse_error` "unclosed list", "unexpected closing parenthesis" | the line of the first top-level `(def…` form whose parentheses do not balance before the next one begins |
| `frontend_parse_error` "unterminated string" | a string ends on the line it starts on; write a line break as `\n` |
| `command_adapter_missing_contract` (built) | replaces the compiler's advice to edit `commands.json`: the command is not granted; the granted commands are `<names>`; if the job needs another, decline it and name the row it needs |
| `provider_result_provider_invalid` | roles are `<names>` |
| `prompt_fill_identity_unsupported` | a fill value is a name or a field of a name; bind the expression with `let*` first |
| "`provider-result` requires :inputs and :returns for an extern prompt" | `:prompt` is `(<name> :fill value …)` for a `defprompt` declared in this file |
| `type_unknown`, `type_expression_invalid`, `prompt_fill_renderer_unsupported` | types are `String`, `Int`, `Float`, `Bool`, `List[T]` and the records and unions declared in this file |
| `procedure_call_unknown` for `do`, `begin`, `let`, `recur`, `length`, `when` | the form to use: `let*` with one body, `let*`, `continue`, `list/length`, `if` with both branches |
| `loop_state_field_type_mismatch` or `type_mismatch` naming `String` | a checked plan prompt needs `-> Type` |
| `target_dsl_unsupported`, a missing header | use `(workflow-lisp (:language "0.1") (:target-dsl "2.41")` as the first line |
| "top-level module entries must be non-empty lists" | a comment starts with `;` |

Re-checked after `main`'s diagnostics for a wrong fill type (both types named) and an unknown field (the close name
suggested) were merged into this branch (`f3c9c792b`): those two were already class A, and every diagnostic in this
table is still printed without its added line, so no row is dropped.

## The Planner Reference

The planner's prompt carries this text and the job. The reference was 6,237 bytes in 142 lines in the original probe, about 1,600 to
2,100 tokens (bytes divided by 3 to 4; no tokenizer was run), plus about 150 tokens for the last
section, which the tool writes. For comparison, the tutorial is 15,338 bytes, the one-file section
of the drafting guide 4,311, and the whole guide 187,398. The 2.40 versions of the code blocks below were compiled in the
probe, with real model names in place of `MODEL` and `EFFORT`; the tests compile the complete plan
(its last block) as their demo plan, and no test compiles the fragments. Whether it is sufficient for a
planner is what the gated live checks measure.

````markdown
# Writing a plan

A plan is one Workflow Lisp file. It is compiled before anything runs, and a
person reads a summary of it before approving it. Write the whole file; do not
wrap it in a code fence. A comment starts with `;`.

## Fixed parts

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (export run)
  ; type declarations, then prompts, then:
  (defworkflow run ((job String)) -> ResultType
    body))
```

`run` takes exactly `((job String))`: the job as the person wrote it.

## Types

`String`, `Int`, `Float`, `Bool`, `List[T]`, and the records and unions you
declare. There is no null value and no optional field.

```lisp
(defrecord Verdict (accept Bool) (findings List[String]))
(defunion StepResult (DONE (summary String)) (BLOCKED (reason String)))
```

Build values with `(record Verdict :accept true :findings (list))` and
`(variant StepResult DONE :summary "ok")`. Read a record field as `v.accept`.
Read a union only inside `match`, which must cover every variant:
`(match r ((DONE d) d.summary) ((BLOCKED b) b.reason))`.

## Prompts and agent steps

```lisp
(defprompt review (:fills (job :text) (files :value List[String])) -> Verdict
  "Review the change against the job. Change no files.\n\nJob: {job}\nFiles: {files}")

(provider-result providers.reviewer :model "MODEL" :effort "EFFORT"
  :prompt (review :job job :files patch.files))
```

- A string is one line of source. Write a line break as `\n`. The only escapes
  are `\\`, `\"`, `\n`, `\t`. Write a literal brace as `{{` or `}}`.
- `-> Verdict` is what the agent must return; the runtime tells the agent the
  shape and refuses anything else.
- A fill is `:text` for a `String` and `:value T` for any other type. Every
  fill appears in the text as `{name}`, and every `{name}` is a declared fill.
- A fill's value is a name or a field of a name (`job`, `s.patch.files`), never
  a call. Bind a computed value with `let*` first.
- Use only the roles listed under "What this plan may use", each with exactly
  the `:model` and `:effort` given there.

## Command steps

```lisp
(defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
(command-result tests :returns CheckRun)
```

Declare `CheckRun` exactly so. A command takes no arguments and runs exactly
as listed under "What this plan may use". A failing command does not stop the
plan: read `.passed`; `.tail` holds its last output lines.

## Control

```lisp
(let* ((a expr) (b expr-that-may-use-a)) body)   ; exactly one body; there is no `do`
(if cond then else)                               ; both branches, same type; cond is a Bool
(and a b) (or a b) (not a) (= a b) (< a b) (+ a 1)
(string/concat a b) (list/length xs) (list/take xs 4) (list a b)
(list/map ((x xs)) expr-without-steps)
(list/map-effect ((x (list/take xs 4))) :max 4 step-expr)   ; one step per item, in order
```

A loop carries its state in a record and must be bounded by a literal:

```lisp
(loop/recur :max 3
  :state (loop-state (rounds Int 0) (patch Patch first-patch-expr))
  :on-exhausted (record Outcome :done false :rounds s.rounds)
  (fn (s)
    (if finished
      (done (record Outcome :done true :rounds s.rounds))
      (continue (loop-state :like s :rounds (+ s.rounds 1) :patch next-patch-expr)))))
```

Every branch of the loop body ends in `(done value)` or `(continue state)`.
`:max` of a loop and of `list/map-effect` is an integer literal: the person
approves the largest number of steps, so it cannot depend on a result.

## A complete plan

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defrecord Patch (summary String) (files List[String]))
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (done Bool) (rounds Int) (summary String))

  (defprompt implement (:fills (job :text)) -> Patch
    "Do this job in the current repository. Report what you changed.\n\nJob: {job}")
  (defprompt review (:fills (job :text) (summary :text) (files :value List[String]) (tail :text)) -> Verdict
    "Review the change against the job. Change no files. Accept only if the tests pass and nothing needs to change.\n\nJob: {job}\nSummary: {summary}\nFiles: {files}\nTest output: {tail}")
  (defprompt revise (:fills (job :text) (findings :value List[String]) (tail :text)) -> Patch
    "Address every finding and make the tests pass.\n\nJob: {job}\nFindings: {findings}\nTest output: {tail}")

  (defworkflow run ((job String)) -> Outcome
    (loop/recur :max 3
      :state (loop-state (rounds Int 0)
               (patch Patch (provider-result providers.worker :model "MODEL" :effort "EFFORT"
                              :prompt (implement :job job))))
      :on-exhausted (record Outcome :done false :rounds s.rounds :summary s.patch.summary)
      (fn (s)
        (let* ((round (+ s.rounds 1))
               (tests (command-result tests :returns CheckRun))
               (verdict (provider-result providers.reviewer :model "MODEL" :effort "EFFORT"
                          :prompt (review :job job :summary s.patch.summary :files s.patch.files :tail tests.tail))))
          (if (and tests.passed verdict.accept)
            (done (record Outcome :done true :rounds round :summary s.patch.summary))
            (continue (loop-state :like s :rounds round
                        :patch (provider-result providers.worker :model "MODEL" :effort "EFFORT"
                                 :prompt (revise :job job :findings verdict.findings :tail tests.tail))))))))))
```

## When the job cannot be done

If the job cannot be done with what this plan may use, do not write a plan
that works around it: decline. A decline sets `declined` to true, says why in
`reason`, lists in `missing` what the person would have to add (a command
row, a role), and leaves `source` empty. A plan sets `declined` to false,
`reason` to an empty string and `missing` to an empty list.

## What this plan may use

(The tool writes this section from the workspace's bindings: one line per role
with its use, model and effort; one line per command with its use and exact
command line; and the largest number of agent steps a plan may reach.)
````

## The Skill Surface

Not built. Kept, as one file, built last. Both CLIs load a `SKILL.md` from a skills directory: Claude Code from
`.claude/skills/<name>/SKILL.md` in a project or `~/.claude/skills/<name>/SKILL.md`
([public documentation](https://code.claude.com/docs/en/skills.md)), Codex from `.agents/skills` in
a repository ([public documentation](https://developers.openai.com/codex/skills); its pages differ
on the user-level path). The same file serves both.

`skills/plan-checked-workflow/SKILL.md` tells the session, in about thirty lines, to:

1. run `orchestrator plan --reference` and read it;
2. write the plan to `.orchestrate/plans/<short-name>/plan.orc`;
3. run `orchestrator plan --check .orchestrate/plans/<short-name>` and correct the file until it
   exits 0, at most five times, then stop and say what was refused;
4. show the person the card exactly as printed, and run the printed `orchestrator apply … --approve
   <digest>` only when the person says to.

On this surface the session is the planner, so planning costs no extra provider call, and the repair
loop is the session's own: its bound is an instruction, not a contract. PA-5 and PA-11 to PA-25 hold
unchanged, because they belong to `--check` and `apply`. The person approves at the CLI's permission
prompt for the `apply` command (PA-18). Inside Claude Code this surface competes with the vendor's
own workflows, which need no install; its use there is a plan that names a second vendor's agent or
a command the runtime runs itself. Whether Codex has an equivalent of dynamic workflows was not
checked.

## What This Makes Harder Later

- **A second definition of "valid".** The plan rules accept fewer programs than the compiler. Every
  new effect class or call option must be taught to the card or it stays refused in plans, and a
  test must fail when the closed program gains a node kind the bound does not know.
- **The reference is prose that must stay true.** A test compiles its code blocks; nothing checks
  its sentences against the language.
- **Hints are keyed on diagnostic codes and, in three cases, on message text.** A compiler change
  that rewords a message drops the hint without failing anything but its own test.
- **Approval is tied to the release.** A release that changes the closed program of an unchanged
  source changes the digest, as `v0.4.0` did for resumed runs. An approved plan is then refused and
  must be checked and approved again.
- **The bindings are copied into the plan directory.** A later change to the bindings does not reach
  an existing plan; `plan --check` rewrites the copies and gives a new digest.
- **Two things are called a plan.** `resume` already prints "the plan" of kept and cancelled steps
  after an edit, accepted with `--accept-changes=plan-<token>`. The CLI contract will have to name
  both.
- **The wrapper turns every command into a value.** A plan cannot say "stop the run if this command
  fails" except by routing on `.passed`. A command whose own JSON result matters needs a second kind
  of binding.
- **Fixed module name and entry.** Plans cannot import one another, and two plans in one directory
  are impossible.
- **Static arguments only.** "Run the tests of the file the agent named" cannot be expressed. Allowing
  it later means showing on the card which values, including model output, reach a command line.
- **A bound in steps, not in dollars.** Turning it into a priced ceiling needs a per-step token
  limit, which the provider templates do not have.

## Non-Goals

- Confining an agent step or the planner. The design states what is unconfined (PA-25); it adds no
  isolation.
- Judging whether a plan is a good plan. The check is structural. Any claim about plan quality needs
  a qualified task family and evaluator under the repository's experiment rules.
- In-run retry of an invalid result, stall restarts and usage-limit waits. They are properties of
  the runtime, wanted for other reasons, and not part of this track.
- Parallel maps, agent sessions, durable host input, child runs and session operands in plans. Host
  input is the first candidate to add: the vendor page lists "No mid-run user input" as a limit of
  its feature, and the runtime has a typed, resumable request
  ([recipe](../lisp_workflow_drafting_guide.md#durable-host-input)).
- A planner that chooses models or commands, a planner that reads no files, a JSON form of the card,
  an interactive yes/no prompt, a `--max-drafts` flag, a plan library. None has a user yet.
- Improving the compiler's own diagnostics. Appendix A lists the eleven worth fixing at the source;
  each is a separate small change.

## Spec Impact

No language change: no new form, target or diagnostic of the compiler.

| File | Change |
| --- | --- |
| [`specs/cli.md`](../../specs/cli.md) | `plan` (with `--check`, `--reference`, `--bindings`, `--out`) and `apply` (with `--approve` and the run options it takes): printed lines, exit codes, the refusal codes `plan_bindings_missing`, `plan_bindings_invalid`, `plan_bindings_changed`, `plan_dir_not_a_plan`, `plan_not_approved`, the six plan-rule codes and the tripwire's `plan_prompt_command_ungranted`; exit 3 for a declined job; `apply --allow-prompt-commands`; the two meanings of "plan" |
| [`specs/security.md`](../../specs/security.md) | PA-20 to PA-25: what a plan may name, that the prompt tripwire is not containment, that no plan compile uses manifest discovery, what approval is and is not, and that agent steps and the planner are unconfined |
| [`specs/state.md`](../../specs/state.md) | the plan directory under the state directory and the `plan.json` schema |
| [`specs/io.md`](../../specs/io.md) | the wrapper's result document (`passed`, `exit_code`, `tail`) and the bindings schema `orchestrator-plan-bindings.v1` |
| [`specs/versioning.md`](../../specs/versioning.md) | an entry for the two commands; that a release which changes a program's digest invalidates approvals |

Documentation routing (the capability matrix row, the index row, the README's "Try it") is added by
the coordinator if the track goes ahead. Until then readers use `compile`, `run` and `resume` as the
[tutorial](../tutorial_first_pipeline.md) shows.

## Alternatives Rejected

- **The agent orchestrates itself** (its subagents, its to-do list, or a vendor's dynamic workflow).
  For work in one session on one vendor this is the better choice and needs nothing from this
  repository; the [table above](#what-changed-while-designing-the-vendor-baseline) says what it
  already covers. It is rejected as the answer here only for the cases that table's right column
  names: a limit fixed before the run, a command the runtime runs itself, a second vendor, a run
  continued outside the session, approval by content where nobody is at the prompt.
- **Generate typed Python.** Python is the language models write best, and in the one recorded
  comparison both routes were accepted every time, with Python faster
  ([three-arm readout](../reports/2026-10-18-orc-structural-search-phase1.md#compile-only-figures)).
  Rejected for three reasons. Checking a Python plan executes it
  ([F9](#what-is-true-today)): a draft would run on the host before anyone approved anything, and
  PA-9 could not hold. The approved artifact would still be the generated `.orc`, so the person
  would diff one file and approve another. And the Python frontend writes fewer forms than the
  language has (no agent sessions, macros or serial map: its
  [design](python_workflow_frontend.md)). If the live check shows that models cannot write the
  `.orc` subset, the fallback is a Python-to-`.orc` generation that runs in a throwaway process with
  no workspace access, not Python as the approved format.
- **A JSON plan schema the tool translates to `.orc`.** One call with a schema would always yield
  well-formed JSON. Rejected: it is a third format to maintain, the dataflow errors that matter
  (a field that does not exist, a fill of the wrong type) appear only after translation and would
  have to be mapped back, and it removes the property that the approved text is the program.
- **A repair loop written in Python inside the command.** Rejected: it would repeat provider launch,
  contract injection, result validation, metering and resume, which the runtime already does for a
  30-line workflow ([F6](#what-is-true-today), [F7](#what-is-true-today)).
- **Let the planner pick roles and commands, and show them on the card.** Rejected: the person would
  be approving the planner's choice of `bash` under time pressure. The bindings are written when
  nobody is waiting.
- **An approval file or an interactive prompt.** Rejected for a digest on the command line: one
  mechanism, the same as `--accept-changes`, and it works where no terminal is attached.
- **Only the skill, no `plan "<job>"`.** It is the smallest form (no planner workflow at all).
  Rejected as the only form because its loop lives in an agent and cannot be tested with a stand-in,
  and because it reaches only people already inside an agent CLI.

## Not Verified While Designing

- `orchestrator.planning`'s `exec` and `check` as command rows. The probe used scratch scripts;
  the executor has a path for package modules (`StepExecutor._ensure_orchestrator_module_on_pythonpath`,
  `_check_package_module_origin` in `workflow/evaluated/commands.py`) that was read, not run.
- That `:model` and `:effort` given as workflow inputs reach the planner's template. The planner
  compiled and ran with them, against a stand-in that ignores its arguments.
- The paren hint. It is described, not prototyped.
- The card's layout at terminal width with long template names.
- Anything about a real model: whether the reference suffices, how many drafts are needed, what a
  planning run costs.
- The vendor's behaviour. The table quotes its public page as read on 2026-12-09; nothing was run
  against it.

## Appendix A: The Wrong Programs

These are historical observations from the 2.40 compiler. The base program
used the complete plan of the reference at 2.40 with the test step written as
`(command-result tests :argv ("python" "-m" "pytest" "-q") :returns Int)` against a row whose fixed
command is `python -m pytest`, and the review's fills bound with `let*`. Each row changes one thing
and was compiled with `orchestrator compile <file> --diagnostics-json`. Class **A** names the fix.
Class **B** names the fault and its place; the fix has to come from the reference or a hint. Class
**C** points at the wrong place or advises the wrong fix.

| # | Mistake | Code | Class |
| --- | --- | --- | --- |
| 1 | final `)` missing | `frontend_parse_error` "unclosed list" at 1:1 | C |
| 2 | `)` missing in a `let*` binding | `frontend_parse_error` "unclosed list" at 1:1 | C |
| 3 | extra `)` in a `let*` binding | `frontend_parse_error` "unexpected closing parenthesis", reported eight lines later | C |
| 4 | extra `)` at the end | `frontend_parse_error` "unexpected closing parenthesis" | B |
| 5 | `verdict.accepted` for `accept` | `record_field_unknown`, "did you mean `accept`?" | A |
| 6 | `s.patch.Summary` | `record_field_unknown`, with the suggestion | A |
| 7 | record built with `:round` for `:rounds` | `record_field_unknown`, with the suggestion | A |
| 8 | record built without a field | `record_field_missing` | A |
| 9 | a `String` given to a `List[String]` fill | `prompt_slot_type_mismatch`, both types | A |
| 10 | a fill left out | `prompt_slot_undischarged` | A |
| 11 | an undeclared fill passed | `prompt_fill_unknown` | A |
| 12 | fills passed by position | `prompt_partial_application_unsupported` | A |
| 13 | `{repo}` in the text with no such fill | `prompt_placeholder_undeclared` | A |
| 14 | fill kind `:string` | `prompt_slot_kind_unknown` | B |
| 15 | a call as a fill value | `prompt_fill_identity_unsupported` "outside the closed identity grammar" | C |
| 16 | a field of type `Optional[List[String]]` used as a fill | `prompt_fill_renderer_unsupported` | C |
| 17 | `defprompt` without `-> Type` | `loop_state_field_type_mismatch` at the use, naming `Value` | C |
| 18 | `:prompt "text"` | `frontend_parse_error` "requires :inputs and :returns for an extern prompt" | C |
| 19 | `:prompt` naming an undeclared prompt | the same message | C |
| 20 | `provider-result` without `:prompt` | `frontend_parse_error` "requires :prompt" | A |
| 21 | `:temperature 0` on `provider-result` | `provider_result_keyword_invalid` | A |
| 22 | a role that is not bound | `provider_result_provider_invalid` | B |
| 23 | `(providers.reviewer (review …))` | `procedure_call_unknown` "not a callable proc-ref" | B |
| 24 | a command that is not in the manifest | `command_adapter_missing_contract`, advising to add it to `commands.json` | C |
| 25 | `("bash" "-c" "pytest -q")` | `inline_shell_command_in_workflow` | B |
| 26 | `("pytest" "-q")` against `python -m pytest` | `command_result_argv_invalid`, naming the fixed command | A |
| 27 | `command-result` without `:returns` | `frontend_parse_error` "requires :returns" | A |
| 28 | `loop/recur` without `:max` | `loop_recur_contract_invalid` | A |
| 29 | `:max "3"` | `loop_recur_max_invalid` | A |
| 30 | `:on-exhaust` | `loop_recur_contract_invalid`, naming the keyword | B |
| 31 | `(done verdict)` in a loop that returns `Outcome` | `loop_recur_done_type_mismatch`, at the `:on-exhausted` line | B |
| 32 | a branch that returns a record without `done` | `type_mismatch` naming `LoopControl` | B |
| 33 | `(recur …)` for `continue` | `procedure_call_unknown` | B |
| 34 | workflow declared `-> Verdict`, body returns `Outcome` | `return_type_mismatch`, without the body's type | B |
| 35 | `if` on a list | `if_condition_not_bool` | A |
| 36 | `if` without an else branch | `if_form_invalid` | A |
| 37 | `let*` with two bodies | `frontend_parse_error` "requires a binding list and one body" | A |
| 38 | `let` for `let*` | `procedure_call_unknown` | B |
| 39 | `(do a b)` | `procedure_call_unknown` | B |
| 40 | `(length xs)` | `procedure_call_unknown` | B |
| 41 | `(+ n "1")` | `pure_expr_operand_type_mismatch` | A |
| 42 | `(+ text "!")` | `pure_expr_operand_type_mismatch`, without `string/concat` | B |
| 43 | an unbound name (`rounds` for `round`) | `name_unknown`, no suggestion | B |
| 44 | `nil` | `frontend_parse_error` "nil is not supported in Stage 1" | B |
| 45 | type `Boolean` | `type_unknown`, no suggestion | B |
| 46 | type `Str` | `type_unknown` | B |
| 47 | type `List<String>` | `type_unknown` | B |
| 48 | `Boolean` and an unknown field in one file | `type_unknown` only | B |
| 49 | `Map[String String]` | `type_expression_invalid` "expects 2 type arguments" | C |
| 50 | a record declared twice | `definition_duplicate` | A |
| 51 | `match` missing a variant | `union_match_non_exhaustive`, naming it | A |
| 52 | a variant's field read without `match` | `variant_ref_unproved`, with both ways to prove it | A |
| 53 | a string broken across lines | `frontend_parse_error` "unterminated string" | B |
| 54 | `\d` in a string | `frontend_parse_error` "invalid string escape" | A |
| 55 | `#` comment | `frontend_parse_error` "top-level module entries must be non-empty lists" | B |
| 56 | the file wrapped in a code fence | `frontend_parse_error` "expected exactly one top-level form" | B |
| 57 | `(:target-dsl "2.41")` | `target_dsl_unsupported`, without the supported one | B |
| 58 | header without `:language` and `:target-dsl` | `frontend_parse_error` "missing required header" | A |
| 59 | `defmodule` name differs from the file | `module_path_mismatch`, naming the path | A |
| 60 | no `(export run)` | `entry_workflow_required` "exports multiple workflows" | C |
| 61 | parameters without types | `frontend_parse_error`, giving the form | A |
| 62 | `import` after `export` | `frontend_parse_error`, giving the order | A |

Counts: 27 A, 24 B, 11 C. Row 60 does not occur when `--entry-workflow plan::run` is passed, as
`plan` does. Row 59 does not occur because the tool names the file. Row 56 is removed by the check
before compiling.

Three programs written as mistakes were accepted, correctly: a field path as a fill value, `(not
x)`, and a run-time value as an extra command argument. Two were accepted and matter to the plan
rules: a loop without `:on-exhausted` (a warning; reaching `:max` then fails the run) and a provider
call without `:model` ([F5](#what-is-true-today)).
