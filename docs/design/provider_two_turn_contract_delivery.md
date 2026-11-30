# Two-Turn Contract Delivery

**What this page is.** The design for delivering a provider call's output contract in a second
turn of the call's own session, by a second non-interactive launch that resumes the session the
first launch created. The first turn carries the task; the second carries only the contract (the
result file, its fields, the output positions); correction turns resume the same session again.
It works with the templates the owner's workflows bind (`codex_unrestricted_workspace`,
`claude_unrestricted_workspace`, `agy`), with no interactive terminal.

**Status.** `Designed` on 2026-11-29 from the owner's request of that day ("feature request for us
to be able to use it", about the second turn for the reaction to the output contract). Not
implemented; the [plan](../plans/2026-11-29-two-turn-contract-delivery-plan.md) owns the work and
its probe tranche. Not copy-safe guidance. Until it lands, `provider-result` refuses
`:delivery :two-turn` (`provider_phased_delivery_policy_invalid`); a call gets its contract in the
same turn as its task (composed delivery), or in a second turn only through
[phased delivery](workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration), which
needs the built-in interactive `codex` template.

**What it owns and what it consumes.** It owns the `:two-turn` delivery value, its capability rule,
the turn sequence inside one provider attempt and its records. It consumes unchanged: the evaluated
prompt cut (`assemble_provider_prompt_with_cut`, `CanonicalPromptCut`), the phased task frame,
the ordinary provider result validation (`provider_result` in `workflow/evaluated/providers.py`),
the executor's session commands and its session-identity check, the usage reader, and the memo,
at-least-once recovery and resume of [evaluated execution](workflow_lisp_evaluated_execution.md).
It builds on the [calls from an existing session](provider_call_fork_session.md) branch, which
merges first. It changes nothing in phased delivery, Agent Sessions or the interactive adapter.

## The Question And The Answer

The coordinator's hypothesis: phased delivery needs an interactive client because it queues the
contract turn into a live client, while the three CLIs can continue a session non-interactively,
so the second turn can be a second launch that resumes the first launch's session.

It holds, read against the code and the installed CLIs (Claude Code `2.1.332`, `codex-cli 0.172.0`,
`agy 1.5.20`, help only):

- Phased delivery is built around one live client. Admission requires
  `interactive_terminal_turn_queue.v1`; the coordinator starts the client in a private tmux server,
  queues the contract turn into it, takes the candidate through the in-session
  `orchestrator provider-materialization-submit` door, and commits only after a natural zero-exit
  proof of that client. Only the built-in `codex` template declares the capability
  (`codex_provider(..., interactive_session=True)` in `providers/registry.py`). None of the
  coordinator, the submit endpoint, the tmux reservation or the commit proof is usable without a
  live client.
- Non-interactive resume exists for all three CLIs and the runtime already drives it:
  `ProviderSessionSupport` holds `fresh_command` and `resume_command` (with `${SESSION_ID}`) on
  `codex`, `codex_gpt55`, `claude_unrestricted_workspace`, `agy` and their `_metered` variants; the
  executor runs them for `ProviderSessionRequest(FRESH|RESUME)`, reads the session id from the
  transport (Claude `system/init`, Codex `thread.started`, agy `conversation_id`), and on a resume
  fails the call if stdout names another session. Agent turns use exactly this. A live smoke
  showed it on Codex (`codex-cli 0.162.1`, PQ-1a) and Claude; the fork branch's probe P3 showed an
  agy append by `--conversation` naming the same conversation and recalling the earlier turn.
- One gap: `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace` have no
  `session_support`. The plan adds it (D2).

What is reused from phased delivery is the part that does not depend on a live client: the byte
cut `T1 || T2 == C`, the task frame, the materialization count, the single deadline and the
separation of canonical and delivered bytes. The transport, the submit door, the candidate
freeze and the commit proof are not used; a two-turn call is an ordinary `provider` effect.

## Decisions

### D1. Surface: `:delivery :two-turn` on `provider-result`

```lisp
(fable (provider-result providers.fable :model "claude-fable-5-2" :effort "high" :timeout-sec 2400
         :delivery :two-turn
         :prompt (critique :outline s.outline :paper paper :reading reading :rules rules
                           :out out :round s.round :name "fable")))
```

`providers.json` is unchanged (`{"providers.fable": "claude_unrestricted_workspace", ...}`).

- The rules of `:delivery :phased` apply, through the same checks: the prompt is a fragment
  application in place with a nonempty generated contract suffix; `:timeout-sec` is a positive
  `Int` literal; `:materialization-attempts` is a literal in `1..3`, default `2`, and counts
  contract turns. Refusals reuse `provider_phased_delivery_policy_invalid` and its reasons, with
  the message naming `:two-turn`.
- Refused as for phased: on an agent turn; with `:capture-context` or `:session-artifact`. Refused
  with `:fork-session` or `:continue-session` (`provider_result_session_two_turn_unsupported`, beside
  the fork branch's phased refusal).
- Admitted where phased is not: inside a parallel map and its helpers. Each item is its own attempt
  with its own session.
- Closed program: class `provider`, policy `delivery: "two-turn"` and
  `materialization_attempts`, both literals. The independent checker admits `delivery` on a
  `provider` node as `composed` or `two-turn`, requires the attempts literal and the positive
  timeout literal with `two-turn`, and refuses attempts otherwise. A program without the keyword
  builds the same closed program and digests as before.

Rejected: `:delivery :phased` choosing its transport from the bound template. The template is
operational configuration, not effect identity, so one source would run under two different crash
and proof contracts depending on `providers.json`; and the built-in `codex` template has both
capabilities.

### D2. Capability: resumable session support, checked before `started`

A template can deliver in two turns when its `session_support` has a `fresh_command`, a
`resume_command` with exactly one `${SESSION_ID}`, and a `metadata_mode` among
`claude_stream_json_stdout`, `codex_exec_jsonl_stdout` and `agy_stream_json_stdout` (the codecs that
bind a session id and check it on resume). This is the existing explicit declaration Agent Sessions
use; no new field. It is never inferred from the provider name, from `interactive_session_support`
or from the plain command.

- Checked in `runtime.prepare_effect` next to the fork branch's session preflight, through the
  executor's own template lookup, before `started`: a template without it is refused
  `provider_two_turn_unsupported`, naming the template. No memo row, no launch, no fallback to one
  turn. OMP templates (`omp_json_stdout`, parent-materialized results) and plain `claude*`,
  `gemini` are refused.
- Built-in templates that pass: `claude_unrestricted_workspace`, `agy`, `codex`, `codex_gpt55`, their
  `_metered` variants; after the plan's task T3 also `codex_unrestricted_workspace` and
  `codex_gpt55_unrestricted_workspace`, which gain `session_support` with their own flags:
  fresh `codex exec --json --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check
  --model ${model} --config model_reasoning_effort=${reasoning_effort}`, resume the same with
  `resume ${SESSION_ID}` after `exec` (every flag is in `codex exec resume --help`).
- A workflow template declares it with `session_support` in its definition, as for agent turns.
- The launch uses the session commands, which carry each CLI's stream output, so a two-turn call on
  a plain template is metered (D6).

### D3. The turn sequence, inside one attempt

`resolve_provider_input` returns the cut for a `two-turn` node as it does for phased, rendered with
the current file rendering (`file/2`); `C` is byte-identical to what composed delivery would send.

| Turn | Launch | Bytes delivered | After it exits |
| --- | --- | --- | --- |
| 1, task | `fresh_command` (`ProviderSessionRequest(FRESH)`) | `F_task || T1` (the phased task frame, unchanged) | Exit 0 and a session id `S` from the transport, or the attempt fails; no contract turn is launched |
| 2, contract | `resume_command` with `S` (`RESUME`) | `F_contract || T2` | `provider_result(...)` validates the result file and output positions |
| 3, 4, correction | `resume_command` with `S` | `F_retry(diagnostics) || T2`, never `T1` | Same validation; at most `materialization_attempts` contract turns in all |

- `F_contract` and `F_retry` are the phased materialization frames without `submit_command` and
  without submit keys, under their own schema id `provider_resumed_turn_frame.v1`
  (`provider_phased_delivery/frames.py` gains that variant). `F_retry` carries the failed
  validation as phased diagnostic rows (code, reason, canonical value), built by the phased
  bindings' existing `_validation_diagnostic`.
- A valid contract turn ends the sequence and the attempt returns its result path as an ordinary
  provider attempt does; the runtime validates and commits as for any provider call. An invalid
  last contract turn fails the attempt with the validator's code (`provider_result_missing`,
  `provider_result_invalid`); a plain `resume` retries with a new attempt.
- A turn that exits nonzero, times out or names another session fails the attempt with the
  executor's existing codes, and no later turn is launched.
- Every turn runs in the same working directory with the same environment
  (`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` included), so the result path does not change. agy writes into
  the conversation's first workspace when resumed elsewhere (fork-branch probe P3); one cwd avoids it.

### D4. Today's promises, and what each becomes

| Phased promise | With separate processes |
| --- | --- |
| One checked effect | One ordinary `provider` effect; one memo commit |
| One attempt | One attempt ordinal and directory, one session, 2 to 4 processes |
| The task offered once | Once per attempt: only turn 1 carries `T1`; a rerun attempt offers it again, as phased does |
| Bounded submissions | `materialization_attempts` counts contract turns; each turn's exit is its submission |
| One shared deadline | `deadline = t0 + timeout_sec`, `t0` taken before turn 1; each turn's process timeout is the remaining whole seconds; a turn with less than one second left is not launched (`provider_timeout`) |
| Canonical bytes against delivery bytes | `prompt.txt` holds `C`; the `prompt` input part is its digest; a new `turn_protocol` part binds `provider_resumed_turn_frame.v1`; delivered turns are outcome evidence in `turns.json` (D6) |
| Natural shutdown of the client | Each process exits 0 under the ordinary executor; there is no client to close, no tmux server, no submit endpoint |
| Candidate absence, freeze, restore | Not used: validation after each contract turn, with the ordinary rule for files that existed before the call |
| Kill and resume | Ordinary at-least-once recovery (D5) |
| Metering | Each turn's usage read from its own stdout and merged into one `usage.json` (D6) |
| Parallel workers refused | Admitted |

### D5. Crash, resume and re-sending the contract

A two-turn attempt is an ordinary provider attempt, so the existing at-least-once rule decides:

| Interrupted | On `resume` |
| --- | --- |
| Before or during turn 1 | `provider_attempt_interrupted_rerun`; next ordinal; fresh session; task offered again |
| Between turns (turn 1 complete) | The same. The task is paid again; attempt 1's session stays in the provider's home, unused |
| During a contract turn | The same. Workspace output positions written by the old attempt stay; the new attempt's turns overwrite them, and a stale file can pass validation if the new turn leaves it untouched, as for a rerun composed call today |
| After a valid contract turn, before the memo commit | The same (at-least-once) |
| After the commit | Memo reuse; no launch |

**The run's session can be found again.** `stdout.txt` grows while each turn runs and its first
lines name the session (Claude `system/init`, Codex `thread.started`, every agy line); `turns.json`
records it once turn 1 has exited. Slice 1 uses it as evidence only.

**Re-sending the contract turn to the same session after a crash is not done in slice 1.** The
session is the run's own, so the fork branch's never-repeat rule (which protects the owner's
conversation) does not apply, and the contract turn's effect is idempotent (write the same files).
What a re-send would have to prove after a crash:

- No turn of the old attempt still runs. Every turn carries the attempt's
  `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, so the existing environment scan (`run_process_alive`) and the
  [run operator visibility](run_operator_visibility.md) design's P2, once it lands, find a surviving
  turn of any CLI. Without that proof two writers share one session: Claude accepted overlapping
  appends in the PQ-1a probe, Codex excludes a second active writer, agy is unknown.
- The session's last turn completed. A native-store head check exists for Claude and Codex, none
  for agy.
- How many contract turns were used. `turns.json`, written before each launch, gives this.

A later slice could resume the contract turn for Claude and Codex with those checks; agy would stay
at a full rerun. It saves the task turn's cost on a crash and nothing else.

### D6. Records and metering

The attempt directory keeps what every provider attempt keeps, with the turns in sequence:

- `prompt.txt`: `C`, the canonical composition (the bytes composed delivery would send).
- `stdout.txt`, `stderr.txt`, `activity.txt`: opened once for the attempt; each turn appends, so the
  dashboard and `report` read one stream as for any call. The streams are closed once with the
  concatenated stdout of all turns, which `AttemptStream.close` reconciles unchanged.
- `turns.json`, rewritten atomically before and after each launch: the session id, and per turn its
  phase, the delivered-turn projection from `frames.py` (byte counts and SHA-256 of frame, slice
  and turn), exit status and usage status. Content-free; not an input part and not resume authority.
- `usage.json`: each turn's `usage_from_stdout` merged (rows concatenated; `unknown` if any turn's
  is; `complete` only if all are; the reported cost summed when every turn reports one). The usage
  readers count one `usage.json` per attempt, unchanged. Every contract turn re-reads the
  conversation, mostly as cache reads.
- The spend cap is checked once per call, before turn 1, as for every call: a two-turn call can
  overshoot it by its later turns. agy's Gemini models stay unpriced, so a capped run refuses them.

## Rejected Alternatives

- **Interactive transports for Claude and agy** (tmux key driving, the submit door, natural
  shutdown proof per CLI): the phased coordinator, endpoint and adapter recovery are about 12,000
  lines built for one client; two more clients would need their own key grammar and live
  qualification. Nothing the owner asked for needs a live client.
- **One process with streaming input.** Claude and agy take `--input-format stream-json` (a turn per
  stdin line); Codex has no such mode, and the executor writes the prompt and closes stdin. It would
  not change crash recovery: the process dies with the orchestrator either way.
- **Two agent turns written by the author.** Every agent turn needs its own typed result and
  commit, there is no correction loop, and agy has no native-store adapter, so no agent turns.
- **Pinning the Claude session id before launch** (`--session-id <uuid>`): it would let a crashed
  attempt find its session without reading stdout, which slice 1 does not need, and Codex and agy
  have no equivalent.

## What This Makes Harder Later

- A provider attempt can now hold several processes. A later per-process feature (a stall signal,
  interrupt handling from the [run operator visibility](run_operator_visibility.md) design) has to
  cover each turn; its live-process check (P2) needs nothing, since every turn carries the
  attempt's result locator.
- Two delivery values share `:materialization-attempts` and the phased error code; separating their
  diagnostics later changes codes authors may already match on.
- The capability rests on each CLI's session field in its stream and on its resume flag spelling;
  a CLI that renames them breaks two-turn delivery for its templates (it fails closed, at the
  identity check). Codex resume is relied on to read the prompt from stdin without `-` (probed).
- Adding `session_support` to the two unrestricted Codex templates also makes them usable for agent
  turns, which refused them before.
- Re-sending the contract after a crash (D5) needs a head check per CLI, which agy lacks;
  `turns.json` already keeps the session id and the counts, so the record format need not change.

## Out Of Scope

Re-sending the contract turn after a crash; agent turns delivered in two turns; a prompt passed
through a `Prompt[T]` parameter or a `std/ask` role (in place only, as for phased); combining with
`:fork-session` or `:continue-session`; showing the turns in `report` or the dashboard; a spend-cap
check between turns; OMP templates; the typed Python frontend; interactive transports.

## Spec Impact

In the change that lands the code: [Providers](../../specs/providers.md) (a section beside the
phased one: capability, turn sequence, frames, records, metering, crash rule), the delivery keyword
of [frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
the [drafting guide](../lisp_workflow_drafting_guide.md) (a recipe next to phased delivery), a
[capability matrix](../capability_status_matrix.md) row with the probed CLI versions, and a
[versioning](../../specs/versioning.md) entry under "Source admitted without a new target".

## Evidence Required Before Promotion

The plan's tests with stand-in CLIs (both sides of every refusal, the turn sequence per CLI,
corrections, the deadline, kills between and during turns, committed reuse, a parallel map), an
`orchestrator run` smoke of a one-file workflow, and the probe tranche: one two-turn run per CLI
showing the same session on every turn, the contract turn's result committed from context, and both
turns metered. Until the probe passes, the capability matrix row says "not run against the real CLIs".
