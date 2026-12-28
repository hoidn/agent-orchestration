# Two-Turn Contract Delivery

**What this page is.** The design for giving a checked provider call its output contract in a
second turn of the same session. The task normally starts a fresh session. The headless contract
launch resumes it with the result file, shape and output positions. A validation failure allows
one correction in that session.

**Scope.** The original launch sequence below describes a fresh headless task. Current delivery
also supports [eligible native terminal tasks](../../specs/providers.md#interactive-task-turns-run---chat)
under `--chat` and [Pi sessions](../../specs/providers.md#pi-transport-and-sessions).
An [`agy` fork](../../specs/providers.md#agy-fork) resumes the fork from launch 1 with closed
input even under `--chat`. The interactive `agy` task and the separate fork step trust the launch
directory for their terminal sessions. Review [provider access](../../specs/providers.md#provider-access-decision)
before running either route.

**Current Pi extension.** Pi also supports `:delivery :two-turn`, with a fresh
persistent task session and closed contract/correction launches on the exact
checked native UUID/file. Only `pi` defaults to RPC. Headless tasks on
`pi_metered` and `pi_plain` keep input closed. Explicit `--chat` selects
the native TUI on all three bindings subject to its prerequisites.
Pi's resumed launches report their own usage, so their usage is summed. The
[Pi contract](../../specs/providers.md#pi-transport-and-sessions) owns these
rules and their stand-in/synthetic SDK qualification limits. The original
three-CLI decisions and probes below do not establish Pi behavior.

**Status.** `Designed` on 2026-11-29 from the owner's request of that day ("feature request for us
to be able to use it", about the "second turn for reaction to the output contract"). Reviewed once
("accept after fixes", applied). Implemented the same day with stand-in CLIs, reviewed, probed
against the three CLIs on 2026-11-30 (one run each, checks 1 to 5 passed; a resumed Claude launch
reports the session's usage totals, and so does Codex (second probe), so D6's merge is `last` for
both and `sum` for agy) and merged to `main` (`dad222ff`). The current contract is
[Providers](../../specs/providers.md#two-turn-contract-delivery), and the guide's
[recipe](../lisp_workflow_drafting_guide.md#two-turn-contract-delivery) is the copy-safe form; this
page keeps the decisions and their reasons. The
[plan](../plans/2026-11-29-two-turn-contract-delivery-plan.md) holds the work, the probe tranche
and the owner's questions. Besides it, a second turn exists only as
[phased delivery](workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration),
which needs the built-in interactive `codex` template.

**What it owns and what it consumes.** It owns the `:two-turn` delivery value, its capability rule,
the launch sequence inside one provider attempt, and how that attempt is timed, metered and
recorded. It consumes unchanged: the canonical prompt cut (`assemble_provider_prompt_with_cut`,
`CanonicalPromptCut`), the ordinary result validation (`provider_result` in
`workflow/evaluated/providers.py`), the executor's session commands and session-identity check,
the usage readers, and the memo, at-least-once recovery and `resume` of
[evaluated execution](workflow_lisp_evaluated_execution.md). It builds on the
[calls from an existing session](provider_call_fork_session.md) branch, which merges first. It
changes nothing in phased delivery, Agent Sessions or the interactive adapter, and imports nothing
from them.

## What The Owner Asked, And What This Gives

The owner asked for the second turn that reacts to the output contract, usable in workflows bound
to the three unrestricted templates. This design gives exactly that, per call, plus one correction
turn in the same session when the result does not validate.

- **It is not phased delivery on more templates.** Phased delivery queues the contract into a live
  client, takes the candidate through an in-session submit door and commits on a proof of that
  client's natural exit. All of that needs a live client; none of it is needed to send a second
  turn. Here the second turn is a second launch.
- **What the author gets.** The task turn holds the author's prompt and no contract text, so a long
  task is worked without the result file in view. A result that fails validation (a wrong path, a
  missing field) is corrected in the session that did the work, where a composed call fails and
  pays for the task again. The fork branch's first Codex probe failed in just this way: the model
  wrote its result to a path one character short.
- **What it costs.** One more launch per call, which re-reads the conversation (mostly as cache
  reads), and a task turn that does not know the result's shape. A prompt whose work depends on
  that shape should say what the result means, as the owner's prompts already do ("Your result is
  whether you accept, and that path"), or stay composed.

## What Exists Today

Read in the code at `1e17aa68` and in the help of the installed CLIs (Claude Code `2.1.332`,
`codex-cli 0.172.0`, `agy 1.5.20`); no call reached a model.

| Fact | Where |
| --- | --- |
| Phased delivery requires `interactive_terminal_turn_queue.v1`; only the built-in `codex` template declares it. Its coordinator, endpoint, ledger and terminal adapter are about 12,000 lines built for one client | `providers/registry.py` (`codex_provider(..., interactive_session=True)`), `workflow/provider_phased_delivery/`, `providers/interactive_terminal.py` |
| Non-interactive resume is already driven by the runtime: `ProviderSessionSupport` holds a `fresh_command` and a `resume_command` with `${SESSION_ID}` on `codex`, `codex_gpt55`, `claude_unrestricted_workspace`, `agy` and their `_metered` twins. For `ProviderSessionRequest(FRESH or RESUME)` the executor runs them in their own process group, returns the session id it read from the stream, and on a resume fails the call if the stream names another session | `providers/executor.py` (`prepare_invocation`, `_expected_session_id`), `providers/session_transport*.py` |
| `launch_provider` already takes a `session_request`; agent turns launch through it | `workflow/evaluated/providers.py`, `agent_turns.py` |
| The cut `T1 \|\| T2 == C` is computed for every provider node, whatever its prompt form; `resolve_provider_input` keeps it only for a phased node | `workflow/evaluated/prompts.py`, `providers.py` |
| Resume was run against real CLIs for Claude and Codex (Agent Sessions smokes on Claude Code `2.1.300` and `codex-cli 0.162.1`: a second turn returned a secret only the first was given) and for an agy append (`--conversation`, the fork branch's probe P3: the same conversation named, the earlier turn recalled). None of them ran on the versions installed now | the reports and ledgers of those plans |
| Gap: `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace` have no `session_support` | `providers/registry.py` |
| Gap: a call launched in its own workspace (a parallel-map item with `:workspace`) gets a block before the cut whose last sentence, "Write the structured result to ORCHESTRATOR_OUTPUT_BUNDLE_PATH.", is contract text; it would land in the task slice | `workflow/evaluated/prompts.py` (`assemble_provider_prompt_with_cut`, `logical_workspace`) |
| Gap: the spend cap judges a `provider` node by its template's plain transport (`command_metadata_mode`), so it would refuse a two-turn call on a plain template as unmetered although its launches are metered | `workflow/evaluated/spend_cap.py` (`_unmeterable`) |

## Decisions

### D1. Surface: `:delivery :two-turn` on `provider-result`

```lisp
(fable (provider-result providers.fable :model "claude-fable-5-2" :effort "high" :timeout-sec 2400
         :delivery :two-turn
         :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                           :out out :round s.round :name "fable")))
```

`providers.json` is unchanged (`{"providers.fable": "claude_unrestricted_workspace", ...}`).

- **Checked provider calls only.** Use an explicit result contract on a fragment or
  prompt extern with `:inputs` and `:returns`. A `Prompt[T]` parameter must resolve to
  a checked declaration. Any `:timeout-sec` form or
  none, inside a parallel map. The phased restrictions (prompt in place, literal timeout, no
  parallel worker) come from the live client and from a deadline read before inputs resolve;
  neither exists here, so none is copied.
- **Once per role, not once per call.** Because a `Prompt[T]` parameter is admitted, the author's
  own role procedure carries the keyword, and each role is bound once with `bind-proc` as in the
  [roles recipe](../lisp_workflow_drafting_guide.md#roles-bind-a-provider-once):

  ```lisp
  (defproc ask2 :forall (T)
      ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :effort effort :timeout-sec timeout :delivery :two-turn :prompt prompt))
  ```

  `std/ask` is unchanged: its `ask` stays composed, and no second library procedure is added until
  a use asks for one.
- **Refused at compile time.** An implicit text prompt, including through a role,
  fails with `provider_text_delivery_unsupported`. On an agent turn (`agent_turn_option_unsupported`, the existing
  code); with `:continue-session` (`provider_result_session_two_turn_unsupported`, beside the fork
  branch's phased refusal); with `:materialization-attempts`, which stays a phased keyword (the
  existing refusal). The number of contract turns is fixed (D3).
- **Which of those refusals is required.** `:continue-session` must be refused: the contract and
  correction launches would append to the owner's conversation again, against that operand's
  never-twice rule. `:fork-session` compiles and is decided at preflight by the bound template, since
  the compiler does not know which CLI a provider extern is bound to
  ([fork design D9](provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork)):
  an `agy` fork runs its fork step first and every launch, the task's included, resumes the fork; a
  Claude or Codex fork, whose fork is the first launch's argv, is refused
  `provider_session_fork_unsupported` before `started`, the message naming two-turn. So `compile`,
  `--dry-run` and the language server do not flag a Claude or Codex two-turn fork.
- **Closed program.** Class `provider`, policy `delivery: "two-turn"` as a literal. The independent
  checker admits `composed` or `two-turn` on a `provider` node and refuses `two-turn` beside
  `continue_session` and on `provider_phased`. A program without the keyword
  builds the same closed program and digests as before.
- **Identity.** The `policy` part of the input digest already hashes `delivery`, so a two-turn call
  and its composed twin are different effects, and no new input part is needed. Adding the keyword
  to a call of a run in progress is a source edit like any other (`resume` prints a plan and the
  command that accepts it).

Rejected surfaces:

- **`:delivery :phased` choosing its transport from the bound template.** A phased call is its own
  effect class with its own crash and proof contract, chosen at compile time; whether a template
  has an interactive client is registry data read at run time. One source would run under two
  contracts depending on `providers.json`, and the built-in `codex` template has both capabilities.
- **A property of the binding** (`<name>_two_turn` twins in `providers.json`, as `_metered` is).
  Delivery changes the bytes the model is given and adds a correction turn; metering changes
  neither. It belongs where the call is written, and twins would multiply with `_metered`.
- **A workflow-wide default in the module header.** A new language surface with its own rules for
  agent turns, session operands and imported procedures. It is additive later and is an
  [owner question](../plans/2026-11-29-two-turn-contract-delivery-plan.md#owner-questions).

### D2. Capability: resumable session support, checked before `started`

A template can deliver in two turns when its `session_support` has a `fresh_command`, a
`resume_command`, and a `metadata_mode` among `claude_stream_json_stdout`,
`codex_exec_jsonl_stdout` and `agy_stream_json_stdout` (the codecs that read a session id and check
it on resume). This is the declaration Agent Sessions already use; no new field. It is never
inferred from the provider's name, from `interactive_session_support` or from the plain command.

- Checked in `runtime.prepare_effect` beside the fork branch's session preflight, through the
  executor's own template lookup, before `started`: a template without it is refused
  `provider_two_turn_unsupported`, naming the template. No memo row, no launch, no fallback to one
  turn. OMP templates, plain `claude*` and `gemini` are refused.
- Built-ins that pass today: `claude_unrestricted_workspace`, `codex_unrestricted_workspace`,
  `codex_gpt55_unrestricted_workspace`, `agy`, `codex`, `codex_gpt55` and their `_metered` and
  `_plain` twins (a twin keeps its template's session commands).
- `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace` gain `session_support`
  built from their own flags: fresh `codex exec --json --dangerously-bypass-approvals-and-sandbox
  --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}`;
  resume the same after `codex exec resume ${SESSION_ID} -`. Every flag is in `codex exec resume
  --help`, and `-` is the prompt argument that help promises reads stdin. The existing `codex` and
  `codex_gpt55` session commands are not touched: they are part of agent-session pins. No agent is
  pinned to the two unrestricted templates today (an agent on them is refused), so no pin moves.
  The change also lets agent turns use them. Nothing new refuses that, and it has not run against
  the real CLI: the spec and the capability-matrix row say so.
- A workflow template declares the capability with `session_support` in its definition, as for
  agent turns.
- The launches use the session commands, which print each CLI's stream, so a two-turn call is
  metered on a `<name>_plain` binding too (D6).

### D3. The launch sequence, inside one attempt

`resolve_provider_input` returns the cut for a two-turn node, rendered with the current file
rendering (`file/2`). Without a launch workspace `C` is byte-identical to what the composed twin
would send; with one, a single sentence sits on the other side of the cut (below).

| Launch | Command | Bytes delivered | After it ends |
| --- | --- | --- | --- |
| 1, task | `fresh_command` (`ProviderSessionRequest(FRESH)`) | `T1`: the task as the author wrote it, with its inputs and dependencies (and, with a launch workspace, the sentences that say where relative paths resolve) | Exit 0 and one session id `S` from the stream, or the attempt fails and no contract launch is made |
| 2, contract | `resume_command` with `S` (`RESUME`) | `T2`: the contract suffix, exactly as composed delivery would append it | `provider_result(...)` validates the result file and the output positions |
| 3, correction | `resume_command` with `S` | `R \|\| T2`, never `T1` | The same validation; a failure fails the attempt |

- **No protocol frame.** The first two launches deliver `T1` and `T2` and nothing else, so what the
  model receives over the call is `C`, split at the cut. The phased frames are JSON headers that
  tell a live client which phase it is in and how to submit; without a live client they have no
  function, and they would put protocol text in front of the author's prompt.
- **A launch workspace.** A call launched in its own workspace (a parallel-map item with
  `:workspace`) gets a block before the cut: where typed and declared relative paths resolve, and
  "Write the structured result to ORCHESTRATOR_OUTPUT_BUNDLE_PATH." That last sentence is contract
  text with no shape. For a two-turn node it is rendered at the end of the contract suffix instead;
  the path sentences stay in the task slice, where the task needs them. A composed call's bytes do
  not change, so no existing digest moves. `prompt.txt` is still the two slices joined, but for
  such a call it is not byte-identical to its composed twin's.
- **`R`** is one line saying the result did not pass, then the diagnostic the operator would see
  (the validator's code and message), bounded in length. Its wording is the runtime's and is not an
  input: it depends on the failure, and no test asserts it.
- **Two contract turns at most**: the contract, then one correction. A valid result ends the
  sequence and the attempt returns its result path as an ordinary attempt does; the runtime
  validates again and commits as for any provider call. A result still invalid after the correction
  fails the attempt with the validator's code (`provider_result_missing`, `provider_result_invalid`).
- A launch that exits nonzero, times out or names another session fails the attempt with the
  executor's existing codes. So does a launch that exits 0 while its stream ends in an error marker
  (`is_error`, which the executor returns as session metadata and agent turns already check); it
  fails as `provider_exit_nonzero`. No later launch is made.
- Every launch runs in the same working directory with the same environment
  (`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` included), so the result path does not move. An agy append
  launched from another directory wrote into the conversation's first workspace (fork branch,
  probe P3); one directory per attempt avoids it.
- Every checked provider node has a result contract, so `T2` is never empty.

### D4. The guarantees, with separate processes

| Guarantee | How it holds |
| --- | --- |
| One checked effect | An ordinary `provider` effect: one `started` row, one attempt directory, one memo commit |
| One attempt | One ordinal and one session; two or three processes, one after another |
| The task offered once | Only launch 1 carries `T1`. A new attempt offers it again, as a composed or phased rerun does |
| Bounded submissions | At most two contract turns, so at most three launches |
| One deadline | With a timeout: `deadline = t0 + timeout_sec`, `t0` taken before launch 1; each launch's process timeout is the remaining whole seconds, and a launch is not started with less than one second left (`provider_timeout`). Without a timeout no launch has one, as for a composed call |
| The call's own session | Launches 2 and 3 resume the id launch 1 printed, and the executor fails a launch whose stream names another |
| Processes end with their launch | Session launches run in their own process group, which the executor ends on a timeout |
| Honest metering | Every launch is read from its own stream and merged into the attempt's one `usage.json` (D6); whether a resumed launch reports its own usage is measured by the probe before anything is claimed |
| Spend cap | Checked once, before `started`, as for every call; later launches are not gated (D6) |
| No double effect | Inside an attempt, only the bounded correction repeats the contract turn. Across attempts the ordinary at-least-once rule applies (D5) |
| Parallel maps | Admitted: each item is its own attempt with its own session |

Not carried over from phased delivery, because there is no client to prove anything about:
candidate absence, freeze and restore; the submit door; the natural-exit proof.

### D5. Crash, kill and `resume`

A two-turn attempt is an ordinary provider attempt, so the existing rule decides. In every row the
composed twin, interrupted at the same moment, does the same.

| Interrupted | On `resume` |
| --- | --- |
| Before or during the task launch | `effect_rerun`; next ordinal; fresh session; the task again |
| Between launches (the task done) | The same. The task is paid again and runs over the workspace as attempt 1 left it |
| During a contract launch | The same |
| After a valid contract launch, before the commit | The same (at-least-once) |
| After the commit | Memo reuse; no launch |

**Rerunning the whole call is the right first answer.**

- It adds no new hazard. A composed call killed in its last seconds, or one whose result is
  invalid, already runs its task again over files it edited. Two-turn removes the second case (the
  correction turn) and leaves the first.
- The exposed window is short: the gap between launches and the contract launch, seconds against a
  task of minutes.
- When the run is killed between launches no process of the attempt exists, and nothing sends the
  contract later: the loop died with the run. When it is interrupted or terminated during a launch
  (SIGINT, SIGTERM, SIGHUP), it ends that child's process group, as for any provider call; a child that outlives a run
  killed with SIGKILL makes `resume` refuse `resume_attempt_process_alive`
  ([run operator visibility](run_operator_visibility.md#processes-and-interruption), P1 and P2),
  and every launch here carries the attempt's result locator, so P2's scan covers them unchanged.

**Re-sending only the contract to the recorded session is a later slice.** It would save the task's
cost in that window and nothing else, and it is a new recovery path. It needs, per CLI: a durable
record that the task launch finished in session `S` (slice 1 writes none; the stream in
`stdout.txt` is evidence, not resume authority); the same input digest as the interrupted attempt;
proof that no launch of the old attempt still runs (P2); and a check that the session's last turn
ended, which exists for Claude and Codex and not for agy. The session is the run's own, so the fork
branch's never-repeat rule does not apply.

### D6. Records, metering and the spend cap

The attempt directory keeps what every provider attempt keeps, and no new file:

- `prompt.txt`: `C`, which is also the bytes of the first two launches in order.
- `stdout.txt`, `stderr.txt`, `activity.txt`: opened once; each launch appends, so the dashboard
  and `report` read one stream as for any call. `stdout.txt` is the raw stream of every launch in
  order and names the session.
- `usage.json`: the merge of the launches. Each launch's stdout is read by `usage_from_stdout` on
  its own bytes (the readers take the last `result` or `turn.completed` line, so the concatenation
  cannot be read as one call). The merge holds the rows of every launch that reported, in order;
  `complete` only when every launch reported complete usage; `reported_cost_usd` their sum when
  every launch gives one; `unknown` only when no launch reported.
- **The merge rule is per CLI, and the probe selects it for Claude and Codex.** Summing is right
  only if a resumed launch reports its own usage and not the session's total. For agy it does: the
  reader sums the steps of the launch's own stream and never reads the cumulative `result.usage`,
  and the fork probe's append reported less input than its seed (4,964 against 12,906), which a
  total could not. For Claude and Codex it was not established when this was written; the probes
  of 2026-11-30 (T-C, T-X2) showed both report the session's totals, so both are `last`
  ([Providers](../../specs/providers.md#two-turn-contract-delivery) states the rules as built).
  The reasoning before the probes: the fork branch's Codex probe
  printed input 8,240, output 407, cache read 49,408 for a seed call and 16,683 / 654 / 80,640 for
  a fork of it, which is consistent with a `turn.completed.usage` that is cumulative over the
  thread and does not settle it. The default is `sum`; a CLI the probe shows to be cumulative gets
  `last` (the last reporting launch is the attempt's usage). The probe compares output tokens
  only, so a CLI whose input is cumulative and whose output is per launch would be judged `sum`
  and over-count input. A wrong `sum` over-counts, the safe direction under a cap. The same
  question applies to resumed agent turns and, for Codex, to forks; the probe's answer is reported
  to their owners (answered since by [launches with history](../../specs/providers.md#launches-with-history):
  they are read with the session's history excluded, or record the session total as an upper bound).
- **Spend cap.** For a two-turn node the cap's meterability check reads the session transport, as
  it does for agent turns, so a plain session template is not refused as unmetered. The cap is
  checked once, before `started`. It is not checked between launches: refusing the contract launch
  would throw away a task already paid for and make the rerun pay for it again, and the later
  launches are the small part of the call. A capped run can overshoot, as today, because a call
  that passed the check runs to its end: serially by one call, and in a parallel map by every item
  running at once, each of which passed the check before its own start and makes up to three
  launches. An attempt cut off before it wrote `usage.json` is unmetered under a cap, as today.
  agy's Gemini models stay unpriced, so a capped run refuses them.

## Rejected Alternatives

- **Interactive transports for Claude and agy** (terminal key driving, the submit door, a
  natural-exit proof per CLI). The phased machinery is about 12,000 lines for one client; two more
  clients would need their own key grammar and live qualification. Nothing the owner asked for
  needs a live client.
- **Reusing the phased frames** (as an earlier draft of this design did, with a new schema id and
  the submit keys removed). See D3: protocol text with no function here, and a dependency of the
  ordinary provider path on the phased package.
- **One process with streaming input.** Claude and agy take `--input-format stream-json`; Codex has
  no such mode, so two mechanisms would be needed, and the process still dies with the run.
- **Two agent turns written by the author.** Each turn needs its own typed result and commit, there
  is no correction, and agy has no native-store adapter and so no agent turns.
- **A per-attempt turn record** (`turns.json`). Nothing in slice 1 reads it; the probe and an
  operator read `stdout.txt`. The slice that re-sends the contract adds the record it needs.
- **A per-call number of contract turns.** `:materialization-attempts` can be admitted here later
  without moving any existing identity; no use asks for it yet.
- **Pinning the Claude session id before launch** (`--session-id <uuid>`). Codex and agy have no
  equivalent, and slice 1 does not need to find a session without its stream.

## What This Makes Harder Later

- A provider attempt can hold several processes. A later per-process feature (a stall signal, an
  interrupt) has to cover each launch.
- Two keywords, `:phased` and `:two-turn`, name one idea an author has. If phased delivery is later
  retired or given this transport, one keyword goes and source migrates.
- Re-sending the contract after a crash needs a durable record this slice does not write. Adding it
  is additive, but attempts made before it can only rerun.
- The capability rests on each CLI's resume flag and on the session field of its stream, and the
  merge rule on how each CLI version reports a resumed launch's usage. A rename fails closed at the
  identity check; a change in usage reporting does not fail and needs the probe repeated.
- Session support on the two unrestricted Codex templates also opens agent turns on them, which
  have not run against the real CLI.
- The result-locator sentence of a launch workspace now has two places, before the cut for a
  composed call and after it for a two-turn call. A change to that block must keep both.
- A header default (D1) would have to decide what it does for calls this design refuses.

## Out Of Scope

Re-sending the contract after a crash; agent turns delivered in two turns; combining with
`:continue-session`, or with a Claude or Codex fork; a workflow-wide default; a change to `std/ask`; a per-call
number of contract turns; the launches shown separately in `report` or the dashboard; a spend-cap
check between launches; OMP templates and plain templates without session support; the typed
Python frontend; interactive transports; any claim about result quality.

## Spec Impact

In the change that lands the code: [Providers](../../specs/providers.md) (a section beside the
phased one: capability, launch sequence, deadline, records, the merge rule, the crash rule; a
quick-reference row; the two Codex templates' session commands, with the note that agent turns on
them have not run against the real CLI), [CLI](../../specs/cli.md) (the
`provider_two_turn_unsupported` row and the spend cap's meterability rule), the delivery keyword of
[frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
the [drafting guide](../lisp_workflow_drafting_guide.md) (a recipe beside phased delivery, with the
role procedure, the cost of a rerun after a crash between launches, and the cap's overshoot in a
parallel map), a [capability matrix](../capability_status_matrix.md) row with the probed CLI
versions, and a [versioning](../../specs/versioning.md) entry under "Source admitted without a new
target".

## Evidence Required Before Promotion

The plan's tests with stand-in CLIs (both sides of every refusal, the launch sequence and its bytes
per CLI, the correction, the deadline, kills between and during launches, committed reuse, a
parallel map with and without `:workspace`, a role procedure, the capped run, the merge), an `orchestrator run` smoke of a
one-file workflow, and the [probe tranche](../plans/2026-11-29-two-turn-contract-delivery-plan.md#probe-tranche):
one run per CLI showing the same session on every launch, the result committed from context the
contract turn did not restate, and the merge rule each CLI needs. Until the probe passes, the
capability matrix row says "not run against the real CLIs; metering unverified".
