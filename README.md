# Agent Orchestration

<img src="docs/assets/orc-mark.svg" alt="The Workflow Lisp (.orc) logo: an orc's head with a pointed ear and a single tusk" width="96" align="right">

A compiler and runtime that turns LLM-agent workflows into typed, checked,
replayable programs.

**[Watch ORC repair a 3D model](workflows/README.md#the-vent-workshop).**
A greenhouse vent jams just past 4°. Two inspectors check the same animated
file. Follow the failed fit check to the revised crank. A separate recovery
drill shows which work survives an interrupted inspection. This example
uses [a 2.40 installation](workflows/README.md#the-vent-workshop) with the
[3D project](https://github.com/hoidn/3dmodeling) and runs offline after setup. In the
[second rehearsal](workflows/README.md#one-spare-for-two-roofs), one crank
has to clear two roofs. See which design calls survive a restart.

A workflow is a program in Workflow Lisp (`.orc`), authored directly or generated
from the [typed Python frontend](docs/python_workflow_drafting_guide.md).
Its steps invoke coding agents and shell commands. The compiler checks, before
anything runs, what each step must produce, which provider and command effects
it can invoke, and how its outcome routes the rest of the program. The runtime
validates declared results, verifies the source of plain text replies
and can resume a run from its last committed effect. Each run has a directory
under `.orchestrate/runs/<run_id>/` holding state, composed prompts, logs,
and the checked program with the source location of every node.

A 90-second tour: the language, a run that fails and is resumed, and the
dashboard's artifacts and chat (recorded with stand-in agents, time compressed).

https://github.com/user-attachments/assets/f3ea7408-5625-4f22-b3c8-b86d9ced6d80

The full walkthrough, 14 minutes on YouTube, is recorded with real agents:
Claude Code, Codex and Antigravity referee a manuscript while an editor agent
rules. It covers the language and its editor support, a live run in the
dashboard, chat with a finished referee, the compiler and evaluator, and a
refused result followed by `resume`. One fault is injected on purpose.

<a href="https://www.youtube.com/watch?v=14lZrTkK3jI"><img src="https://img.youtube.com/vi/14lZrTkK3jI/maxresdefault.jpg" alt="The full walkthrough on YouTube (14 minutes): click to watch" width="480"></a>

## Motivation

Most agent frameworks check one call at a time. A schema validates what a
single model call returns, and the host language carries the result to the
next call. What is not checked is the pipeline: that a later prompt is filled
only from fields an earlier step is guaranteed to produce, that every outcome
is handled, that workflow iteration is bounded, which effects a step can
invoke, and what can be reused when a run dies halfway. Those obligations live
in glue code and prompts, and they surface at run time, one failure at a time.

Here the pipeline is the program, and the program is checked as a whole
before it runs. Each step has a known result type. The compiler checks
that every prompt is filled only with values that exist and have the right
shape, that every outcome is routed somewhere, and that workflow iteration
is bounded. It also resolves provider and command effects, enforcing authored
restrictions where present. During execution, the writer checks the result
before committing it for use by later steps.

With `providers.codex` bound to the built-in `codex` provider, an ordinary
call such as `(providers.codex "Summarize the draft.")` returns the final
assistant text. Quotation marks and whitespace survive. Declare `-> String`
on a named prompt for a checked string or `-> Value` for JSON. See [plain text and checked results](docs/lisp_workflow_drafting_guide.md#plain-text-and-checked-results)
for supported bindings and an example through the same helper.

## Example

Claude drafts a plan. Codex reviews it. Claude revises the plan with that
feedback. Codex executes the revised plan. This is
[`workflows/examples/plan_review_execute.orc`](workflows/examples/plan_review_execute.orc),
and it compiles with the command in its header. When the plan is a real design
document, [`design_review_execute.orc`](workflows/examples/design_review_execute.orc)
keeps it as a markdown file under `docs/design/` and passes its typed path.

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule plan_review_execute)
  (export run)

  (defrecord Plan (steps List[String]))
  (defrecord Feedback (findings List[String]))
  (defrecord Execution (summary String))

  (defprompt draft-plan (:fills (task :text)) -> Plan
    "Plan this task as ordered steps, naming the files each step touches. Change no files.\n\nTask: {task}")
  (defprompt review-plan (:fills (task :text) (steps :value List[String])) -> Feedback
    "Review this plan: what would make it fail or leave the task's scope? Change nothing.\n\nTask: {task}\nPlan: {steps}")
  (defprompt revise-plan (:fills (task :text) (steps :value List[String]) (findings :value List[String])) -> Plan
    "Revise the plan so that every finding is addressed. Change no files.\n\nTask: {task}\nPlan: {steps}\nFindings: {findings}")
  (defprompt execute-plan (:fills (task :text) (steps :value List[String])) -> Execution
    "Execute this plan in the current repository.\n\nTask: {task}\nPlan: {steps}")

  (defworkflow run ((task String)) -> Execution
    (let* ((draft (provider-result providers.claude :model "claude-opus-5-5" :effort "high"
                    :prompt (draft-plan :task task)))
           (feedback (provider-result providers.codex
                       :prompt (review-plan :task task :steps draft.steps)))
           (revised (provider-result providers.claude :model "claude-opus-5-5" :effort "high"
                      :prompt (revise-plan :task task :steps draft.steps :findings feedback.findings))))
      (provider-result providers.codex
        :prompt (execute-plan :task task :steps revised.steps))))
)
```

`-> Plan` and `-> Feedback` fix the contracts: the runtime appends the required fields,
their types and the result location to the composed prompt, parses what the
agent writes, and validates it before the next call can use it. A field
access such as `feedback.findings` is checked at compile time against the
declared record, so a prompt can only be filled with a value that exists and
has the right type. Compiling this module yields a closed program with exactly
four effect sites, known before anything runs. If the last call fails, resume
takes the first three results from the memo and runs only the execution again.
Provider names bind to agent CLIs in a small manifest outside the program, so
the same source runs against different agents.

| Codex's answer to `review-plan` | Result |
| --- | --- |
| `{"findings":["Step 2 edits a file that does not exist"]}` | Claude's revise prompt is filled with a list of strings |
| `{"findings":"add tests"}` | a string is not a list of strings; rejected |
| `{"findings":["add tests", 7]}` | wrong element type; rejected |
| `{}` | required field missing; rejected |

The compile-time check needs no run. Fill `review-plan`'s `:steps` with
`draft`, the whole record, in place of `draft.steps`, and `compile` exits 2
before any agent is called (its first line, directory left out):

```text
plan_review_execute.orc:30:63: [prompt_slot_type_mismatch] prompt fill `steps` of `review-plan` takes `List[String]`, and the value given is `Plan`
```

A second example adds a loop and parallel calls. Claude writes a document;
Claude, Codex and Gemini (through Google's `agy` CLI) review it side by side; unless all three accept,
Claude revises it with their verdicts, for at most four rounds. This is
[`workflows/examples/panel_review.orc`](workflows/examples/panel_review.orc),
and it compiles with the command in its header.

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule panel_review)
  (import std/ask :only (ask))
  (export run)

  (defpath Doc :kind relpath :under "drafts" :must-exist true)
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (converged Bool) (doc Doc) (rounds Int))

  (defprompt write (:fills (task :text)) -> Doc
    "Write the document this task asks for as a new file under drafts/. Your result is its path.\n\nTask: {task}")
  (defprompt judge (:fills (task :text) (doc :doc Doc)) -> Verdict
    "Review the injected document against the task. Accept it only if nothing needs to change. Change no files.\n\nTask: {task}")
  (defprompt revise (:fills (task :text) (doc :doc Doc) (verdicts :value List[Verdict])) -> Doc
    "Revise the injected document so that every finding is addressed, as a new file under drafts/. Your result is its path.\n\nTask: {task}\nReviews: {verdicts}")

  (defworkflow run ((task String)) -> Outcome
    (let* ((claude (bind-proc (proc-ref ask) :who providers.claude :model "claude-opus-5-5" :effort "high" :timeout 1800))
           (codex (bind-proc (proc-ref ask) :who providers.codex :model "gpt-6.2-astra" :effort "high" :timeout 1800))
           (gemini (bind-proc (proc-ref ask) :who providers.gemini :model "gemini-4-neon" :effort "high" :timeout 1800)))
      (loop/recur :max 4
        :state (loop-state (rounds Int 0) (doc Doc (claude (write :task task))))
        :on-exhausted (record Outcome :converged false :doc s.doc :rounds s.rounds)
        (fn (s)
          (let* ((round (+ s.rounds 1))
                 (verdicts
                   (list/map-effect ((who (list "claude" "codex" "gemini"))) :max 3 :parallel 3
                                    :workspace (string/concat "reviews/" who)
                     (cond ((= who "claude") (claude (judge :task task :doc s.doc)))
                           ((= who "codex") (codex (judge :task task :doc s.doc)))
                           (else (gemini (judge :task task :doc s.doc)))))))
            (if (list/all (list/map ((v verdicts)) v.accept))
              (done (record Outcome :converged true :doc s.doc :rounds round))
              (continue (loop-state :like s :rounds round
                          :doc (claude (revise :task task :doc s.doc :verdicts verdicts))))))))))
)
```

`:max 4` bounds the loop, and running out of rounds is not an error:
`:on-exhausted` makes it an `Outcome` with `converged` false, carrying the
author's last revision, which no reviewer has read. Compiling this module
yields five effect sites, which the loop and the map run at most seventeen
times: one draft, then four rounds of three reviews and one revision. The
three reviews of a round run at the same time, each in its own directory
under `reviews/`, which must exist before the run, and each verdict is
validated against `Verdict` on its own: a verdict whose `accept` is not a
boolean is not committed and fails the run, while the other two reviews
finish and commit. `Doc` is a path type that must exist under `drafts/`, so a
draft or revision naming a file that is not there is rejected before any
reviewer is launched. If the run dies in round 3, `resume` takes the draft,
the first two rounds and every round-3 verdict already committed from the
memo, and launches only the calls that did not finish.

Branching is typed the same way: a reviewer that may approve or request
changes returns a tagged union, and `match` must cover every variant. The
bundled `std/improve` helper packages a review-and-revise loop over such a
union; see the maintained
[`workflows/examples/improve_experiment_proposal.orc`](workflows/examples/improve_experiment_proposal.orc)
and its [complete recipe](docs/lisp_library_reference.md#target-239-local-hooks).
Procedure effects are inferred by default; optional restrictions remain
checked, and reusable procedures compose inline without an authored lowering
strategy. The [authoring guide](docs/lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239)
explains the contract.

## What is checked, and where

| Obligation | Discharged by | When |
| --- | --- | --- |
| The shape of an agent's result | A declaration supplies a checked contract. For [plain text](docs/lisp_workflow_drafting_guide.md#plain-text-and-checked-results) the adapter identifies the final reply of that turn. | The compiler records the choice. The runtime verifies the result before any consumer sees it. |
| Routing on an outcome | Tagged unions; exhaustive `match`; variant fields unreachable without proof | compile time, with a runtime guard in the lowered program |
| Which effects a procedure may invoke | Inferred provider and command identities, checked against the definition's effect contract; imported procedures retain theirs | compile time |
| Identity of a command's declared dependencies | A closure declaration binds the bytes of declared implementation files; it does not restrict access to undeclared files or OS resources | declaration checked at compile time; byte evidence checked at run/resume from target 2.35 |
| Which artifact paths are accepted | Path types with a root and an existence requirement | compile time, and at run time when a result carrying the path is validated |
| Bounded workflow iteration | Bounded loops with a typed exhaustion outcome; no unbounded source recursion | compile time |
| Pure computation | A closed operator set whose failures are refusals rather than exceptions; compile-time folding must agree with the runtime evaluator on shared golden vectors | both |
| Publishing a result | The writer validates the result and commits the effect to the journal. A reader can reconstruct the view from that history. | run time |
| Resume | Every effect has a semantic identity; a committed result is taken from the memo rather than rerun | run time |

Reports, logs and dashboards are views. A later step reads the committed
result. In plain text mode that value is the final assistant reply.

Path validation does not confine a provider process or roll back its edits.
Loop bounds do not impose a timeout on an external call. The
[provider contract](specs/providers.md) defines process cleanup and
timeout policy; ordinary provider execution uses the trusted host workspace.

## Execution model

```text
typed Python source -> generated .orc source (optional authoring route)
.orc source
  -> frontend AST
  -> macro and import expansion, compile-time procedure specialization
  -> typecheck
  -> core-calculus elaboration (ANF)
  -> scope, effect, and proof analysis
  -> closed program
  -> evaluation with an effect memo, on disk, resumable
```

- **The middle end is a small core calculus in ANF**, roughly ten constructs:
  atoms, `let`, effect performs, variant inject and case, join points, bounded
  recursion, calls, halt.
- **The compiled artifact is a closed program.** Loops are bounded, there are
  no runtime closures, and the effect vocabulary is fixed. The compiler records
  every effect site and how each ordinary provider call returns its result.
- **Evaluated execution** at target 2.41 computes values in a
  lexical environment. Pure intermediate values need no stored copy. The
  evaluator can reuse a committed effect only when the recorded inputs and
  result still match the checked program.
  Resume evaluates the program again from its entry and takes each committed
  result from the memo. What a reader sees as "steps" is a view derived from
  the memo and the program. An agent keeps its native conversation
  across turns, with a typed result and a memo commit per turn
  ([agent sessions](docs/lisp_workflow_drafting_guide.md#agent-sessions-target-238)).
- **Identity is semantic and versioned.** It derives from the effect's site
  and the activations that reached it, loop ordinals included, under the run's
  schema version; never from source spans, file paths, or formatting. Resume
  fails closed on a run whose schema it does not know instead of replaying
  into a program with a different meaning.
- **Program and effect authority.** The checked closed program is what runs.
  The memo journal is the authority for committed effects. Reports and state
  projections are derived views and are never parsed as execution authority.

Deeper reading:
[core calculus and middle end](docs/design/workflow_lisp_core_calculus_middle_end.md),
[evaluated execution](docs/design/workflow_lisp_evaluated_execution.md),
[frontend specification](docs/design/workflow_lisp_frontend_specification.md),
and the normative [spec index](specs/index.md).

## Experiments

| Study | What was measured | Outcome |
| --- | --- | --- |
| [Workflows versus a single agent call](docs/reports/2026-09-28-orc-versus-single-call.md) | A real compiler defect, six runs per configuration, two blind model judges per batch, 8-point rubric | Generate-four-select-one with a stronger judge from another model family: +0.83 and +1.02 over the candidate-group mean. With the author's own model as reviewer or selector: between -0.5 and +0.44. Review-and-revise with a stronger reviewer from another family: +0.58 |
| [Workflows versus single calls, rerun on the evaluated route](docs/reports/2026-10-14-orc-versus-single-call-evaluated.md) | The same defect and criterion, frozen before any run; six runs per workflow and six single calls, sandboxed agents, two blind judges | Review-and-revise replicated (+0.67 over its first patch, no run worse); generate-four-select-one fell one run short (4 of 6 runs gained, mean +1.02); both scored under half a point above the single calls |
| [Design lessons](docs/orc_workflow_design_lessons.md) | What a workflow must add that the agent cannot give itself | Gains come from independent candidates and from a judge with different knowledge than the author |

## Scale and provenance

| | |
| --- | --- |
| First commit | 2025-09-14 |
| Commits through the measured snapshot | 6,416 |
| Python in `orchestrator/` | 189,753 code lines; 220,821 total lines in 388 files |
| Test source | 690 test modules; 11,738 test function definitions |
| Contract history at the measured snapshot | DSL v1.1 through v2.40. See [current versions](#versions-and-compatibility). |
| Agent CLIs driven | Codex, Claude Code, Google Antigravity (`agy`), Gemini CLI, oh-my-pi |
| Runtime dependencies | `jsonschema`, `PyYAML`, and for the dashboard's rendering `markdown-it-py` and `latex2mathml`; Python 3.11+ and `bash` |

Counts are pinned to `e1405835a` (2026-12-09), using committed files.
Python counts use `scc` 4.1.0 with `--no-config --no-gitignore --no-ignore
--include-ext py`, including the demo package. Test counts use
`tests/**/test_*.py` and its `test_*` function/async-function definitions;
they are source counts, not collected parametrized cases or coverage.

Much of the compiler and runtime was built by agent runs driven by this
runtime: design, plan, implement, and review loops whose plans, reviews, and
closeout evidence are checked in under `docs/plans/` and `docs/reports/`.
The same runtime has driven autonomous design-to-review tranches on physics
codebases outside this repository, among them ptychographic reconstruction and
EPR spectroscopy simulation; those runs used an earlier YAML frontend that has
since been retired in favor of `.orc`.

## Roadmap

See the [idea backlog](TODO.md) for open proposals, the
[roadmap](docs/plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
for selected work and the [capability status matrix](docs/capability_status_matrix.md)
for what works today.

- **Live workflows** (partial). Try the
  [named branch example](docs/lisp_workflow_drafting_guide.md#174-named-branches)
  to run two commands in separate workspaces and combine their results
  without calling a model. To let a Pi lead answer a Codex worker
  or steer a single exposed attempt, try
  [questions and steering](docs/lisp_workflow_drafting_guide.md#175-questions-and-steering).
  To hold work until a reviewer judges a document ready, use
  [`when-ready`](docs/lisp_workflow_drafting_guide.md#177-wait-for-evidence-before-starting-work).
  For feedback while a named branch runs, try
  [`every`](docs/lisp_workflow_drafting_guide.md#178-review-a-named-branch-at-intervals).
  Start with `run --join --editable` to [follow the lead](docs/workflow_monitoring.md#launch-and-rejoin-a-workflow)
  and [edit a future expression](docs/workflow_monitoring.md#edit-a-future-expression).
  The ORC navigator shows recorded exchanges. Native viewing and exclusive
  typing into a managed turn remain unavailable.
  Check [adapter support](docs/capability_status_matrix.md) and the
  [roadmap](docs/plans/2026-12-26-live-workflows-roadmap.md) for other actions.
- **Interactive calls in more agent CLIs** (built for Claude Code, Codex and
  `agy`; an `agy` call's launch directory is trusted for its session only).
  Under
  `run --chat`, a two-turn call runs its task turn in the agent's own
  terminal UI, where a person can attach and type, and its typed result is
  still collected and validated in a second, headless turn of the same
  session. Left: reading the task turn's usage, which a run under
  `--max-cost-usd` needs before its calls can take a terminal. See the
  [guide](docs/workflow_monitoring.md#type-into-a-live-call)
  and [`specs/providers.md`](specs/providers.md#interactive-task-turns-run---chat).
- **Provider isolation** (partial). Ordinary evaluated runs give providers
  host access and warn on stderr before dispatch. `run --dry-run` shows
  provider and ordinary command access separately. The standalone Bubblewrap
  backend masks runtime state and shares the host network. Read the
  [threat model](specs/security.md#provider-access-threat-model) and the
  [proposed change of default](specs/cli.md#provider-access-migration)
  before choosing a workspace or automating provider runs.

## Try it

```bash
git clone https://github.com/hoidn/agent-orchestration.git
cd agent-orchestration
python3 -m venv .venv && source .venv/bin/activate   # Python 3.11 or later; on Debian or Ubuntu, first: apt install python3-venv
pip install -e ".[dev]"
python -m orchestrator --help
```

To write, run, fail and resume your first pipeline from an empty directory,
with no model calls, follow the
[first-pipeline tutorial](docs/tutorial_first_pipeline.md). For a
provider-free Python check and local command run, follow the
[typed Python guide](docs/python_workflow_drafting_guide.md#run-the-local-example).
Both authoring routes use the same compiler and evaluated runtime.

### Try the smaller installation

The full install above includes all adapters. To try the local packaging
pilot, build the [release artifacts](docs/release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback)
from a clean checkout with the development dependencies installed. Use a
fresh environment outside the checkout so the source tree cannot supply
missing modules.

```bash
trial=$(mktemp -d)
python -m scripts.ci.distributions . "$trial/dist"
python -m venv "$trial/core"
(
  cd "$trial" || exit 1
  core/bin/python -m pip install dist/orchestrator_core-*.whl
  core/bin/orchestrator --help
)
```

The core can compile workflows and run the command-only tutorial.
For Pi, add the matching adapter with
`"$trial/core/bin/python" -m pip install "$trial"/dist/orchestrator_pi-*.whl`.
The adapter still needs a separately installed Pi CLI for live calls.
Use a separate environment for the full package because the layouts share
files. These component names describe local builds. No public package
registry is required to supply ORC.

### First compile check

Compile a workflow without running any provider:

```bash
python -m orchestrator compile \
  workflows/examples/plan_review_execute.orc \
  --entry-workflow plan_review_execute::run \
  --provider-externs-file workflows/examples/inputs/plan_review_execute/providers.json
```

Dry-run the example above with its provider bindings and a task:

```bash
python -m orchestrator run workflows/examples/plan_review_execute.orc \
  --entry-workflow plan_review_execute::run \
  --provider-externs-file workflows/examples/inputs/plan_review_execute/providers.json \
  --input-file workflows/examples/inputs/plan_review_execute/inputs.json \
  --dry-run
```

To experiment, edit the example in place or copy it under the same file
name: a module's file is named after its `defmodule`, and the compiler
refuses a copy under another name (`module_path_mismatch`).

Drop `--dry-run` to run it for real. The example calls the `claude` and
`codex` CLIs, so both must be installed and logged in. A run that stops
partway, or that you interrupt with Ctrl-C, resumes from its last committed
effect ([interrupt a run](docs/runtime_execution_lifecycle.md#interrupt-a-run)):

```bash
python -m orchestrator resume <run_id>
```

A read-only language server over the same compiler gives editors diagnostics,
go-to-definition, find-references, hover, an outline, completion and
highlighting (names from the server, the rest from a Vim syntax file generated
from the compiler): install the `[lsp]` extra and run
`python -m orchestrator.lsp`; for Neovim, put the checkout's `editors/nvim` on
the `runtimepath` and it starts the server for each `.orc` file
([setup](docs/workflow_lisp_language_server_setup.md)).

Inspect a run:

| Question | Where |
| --- | --- |
| What did each step produce, and what failed? | `.orchestrate/runs/<run_id>/state.json`, the effect memo `memo.jsonl` beside it, or `orchestrator repl --run-id <run_id>` |
| What request did the workflow record? | `.orchestrate/runs/<run_id>/effects/<effect>/attempt-<n>/prompt.txt` holds the rendered prompt or the [native command before dispatch](specs/providers.md#native-provider-commands). |
| Readable report | `python -m orchestrator report --run-id <run_id> --format md` |
| What is a running call doing now, and is it still writing? | `tail -f` the stream path `report` prints under "In Flight", or the dashboard's Activity tab; both `report` and the dashboard say how long ago the call last wrote output (`last output 12s ago`, or `no output yet`); see [watch a running run](docs/workflow_monitoring.md#watch-a-running-run) |
| Local read-only dashboard | `python -m orchestrator dashboard --workspace "$(pwd)"` |
| Which form of the `.orc` source ran a step? | the Source tab of the dashboard's run page; see [watch a running run](docs/workflow_monitoring.md#watch-a-running-run) |
| Follow the lead, switch between attempts or inspect an earlier exchange | Add `--join` to `run`, or use `python -m orchestrator join RUN` from the same workspace. [Detach and rejoin](docs/workflow_monitoring.md#launch-and-rejoin-a-workflow) without stopping the executor. |
| Edit a future step | Start with `--editable` and [select a source expression](docs/workflow_monitoring.md#edit-a-future-expression) in the navigator. Confirm the preview to change this run. The checkout stays unchanged. |
| Answer a managed question, steer one attempt or talk to an idle lead | Use the [live controls](docs/workflow_monitoring.md#answer-a-live-question) in a second terminal. Check the current route and key before submitting. |
| Message an ordinary call or reopen its conversation | Use `python -m orchestrator message <run_id> "text"` for a call with open input. The [Chat tab](docs/workflow_monitoring.md#watch-a-running-run) lists the available actions for that step. |
| Work in an ordinary call's native terminal | Start the run with `--chat` and follow the [attachment instructions](docs/workflow_monitoring.md#type-into-a-live-call) for [eligible calls](specs/providers.md#interactive-task-turns-run---chat). |
| Headless email alerts when a run waits for input, completes, fails, crashes or goes quiet (`STALLED`) | `python -m orchestrator monitor --config <file>`; see [`docs/workflow_monitoring.md`](docs/workflow_monitoring.md#event-meanings) |

If agent behavior looks wrong, read the composed prompt before changing
workflow logic. If routing looks wrong, read `state.json` and the declared
contracts before changing prompts.

## Versions and compatibility

Each workflow names a target in its header. The current header uses
`(:target-dsl "2.41")`. The table records earlier tagged releases.

| Release | Executes |
| --- | --- |
| `v0.4.0` (2026-12-01) | Target 2.40. Eight compiler corrections change the compiled program of sources that use the affected forms; a run of such a source recorded by `v0.3.0` is refused by `resume` with `resume_program_changed` ([compatibility table](specs/versioning.md#compatibility-table)) |
| `v0.3.0` | Target 2.40 only; the last release that resumes those runs as recorded |
| `v0.2.1` | Targets 2.35 through 2.40; the last release that compiles 2.35 through 2.39 and continues runs recorded at them |
| `v0.2.0` | Targets 2.35 and 2.36; 2.37 adds parallel `list/map-effect` and 2.38 adds agent sessions and command-only confined child workflows |
| `v0.1.0` (2026-10-13) | Targets 2.14 through 2.34 on the earlier flat runtime, and 2.35 through 2.37 |

The current checkout (package version 0.5.0) compiles only target 2.41.
Python uses it by default. Source, imports, REPL and language server
analysis require that target throughout the module graph. Before changing
a header, [check any omitted return declarations](docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target).
Use `run --dry-run` to inspect delivery without calling a provider.

`report`, the dashboard and the monitor still read evaluated runs at
2.35 through 2.40. To continue one, keep the original source and use
a separate [compatible installation](docs/release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback).
For 2.40 the verified local recovery tag is `archive/last-2.40-b014f8486`.
For 2.35 through 2.39 use `v0.2.1`. See the table above for older
compiler-specific exceptions. For flat-profile runs through 2.34, use
`archive/retired-run-readers-2026-11-11`.
[`specs/versioning.md`](specs/versioning.md#version-gating-summary) records
what each target admits.

## Reading paths

| Goal | Read |
| --- | --- |
| Map of the documentation | [`docs/index.md`](docs/index.md) |
| Whether a surface is implemented, partial, designed, or legacy | [`docs/capability_status_matrix.md`](docs/capability_status_matrix.md) |
| The execution model in prose | [`docs/orchestration_start_here.md`](docs/orchestration_start_here.md) |
| Author a `.orc` workflow | [`docs/lisp_workflow_drafting_guide.md`](docs/lisp_workflow_drafting_guide.md) |
| Call a provider skill or built-in from `.orc` | [Slash commands and a runnable Codex review](docs/lisp_workflow_drafting_guide.md#native-provider-commands) |
| Author a workflow in typed Python (it generates `.orc`) | [`docs/python_workflow_drafting_guide.md`](docs/python_workflow_drafting_guide.md) |
| Which example to copy | [`workflows/README.md`](workflows/README.md#which-example-should-i-copy) |
| Normative contracts | [`specs/index.md`](specs/index.md) |
| Design principles behind the language | [`docs/design/workflow_language_design_principles.md`](docs/design/workflow_language_design_principles.md) |

## Repository map

| Path | Purpose |
| --- | --- |
| [`orchestrator/`](orchestrator/) | Typed Python source generator, Workflow Lisp frontend and compiler, the `std/` library modules, validator, evaluator, providers, CLI, dashboard, language server |
| [`specs/`](specs/) | Normative DSL, CLI, state, provider, IO, security, and versioning contracts |
| [`docs/`](docs/) | Guides, design docs, plans, and reports |
| [`workflows/`](workflows/) | Runnable examples, library workflows, templates, and prompt assets |
| [`experiments/`](experiments/) | Material of the studies cited above: workflows, rubrics, ratings, harnesses |
| [`tests/`](tests/) | Unit, compiler, runtime, workflow, and fixture tests |

## License

Functional Source License, Version 1.1, MIT Future License
(`FSL-1.1-MIT`). See [`LICENSE.md`](LICENSE.md).
