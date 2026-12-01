# Provider Calls From An Existing Session

**What this page is.** The design for starting one provider call from the conversation of an
existing session named by its id. A Claude Code or Codex call forks the session: it sees that
session's context, answers the run's prompt with a typed result, and leaves the source as it was.
An Antigravity (`agy`) call, which cannot fork, appends to the conversation, and only when the
author asks for it in so many words.

**Status.** `Designed` on 2026-11-29 from the owner's request of that day ("i want to be able to
start an agent / provider call with the llm context of a particular claude, codex or agy session
(by session id)"), revised twice the same day after independent reviews ("accept after fixes" both times) and two
owner answers: agy by "Opt-in append", scope "Provider calls first". Implemented by the
[plan](../plans/2026-11-29-provider-session-context-plan.md) with stand-in CLIs, then probed against
the real CLIs on 2026-11-29 (the plan's two probe tranches; results under "What The CLIs Offer").
Only agy's unknown-id behaviour is still unverified. The current contract is [Providers](../../specs/providers.md#provider-calls-from-an-existing-session).
Two points were settled while implementing: no run-reference child can reach a provider call, so
D3 adds no refusal of its own there; and a Codex sandbox or profile passed by `-c` is refused, not
offered (D5). Not copy-safe guidance.

**What it owns and what it consumes.** It owns the `:fork-session` and `:continue-session`
operands, their per-CLI launch, their preflight diagnostics and their records. It consumes
unchanged: effect identity, the memo and resume of
[evaluated execution](workflow_lisp_evaluated_execution.md), including the existing
`must_not_repeat` refusal of commands; the provider templates, executor, session-identity check and
usage reader of [Providers](../../specs/providers.md); the read-only native-store adapters
(`orchestrator/providers/native_store.py`) for one lookup; the operand path of `:model` in
[frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy).
It does not change [Agent Sessions](workflow_lisp_agent_sessions.md) (D6).

## What Exists Today

| Surface | What it does | Takes a session id from outside the run? |
| --- | --- | --- |
| `ProviderSessionSupport` on templates (`orchestrator/providers/registry.py`) | `fresh_command` and `resume_command` with `${SESSION_ID}` on `codex`, `codex_gpt55`, `claude_unrestricted_workspace`, `agy` and their `_metered` variants; plain `claude*` templates have none | No: only agent turns build a `ProviderSessionRequest` |
| `ProviderExecutor.prepare_invocation` (`providers/executor.py`) | For `ProviderSessionMode.RESUME` picks `resume_command`, substitutes `${SESSION_ID}`, and then requires stdout to name that same session (`_expected_session_id`) | Mechanism only; RESUME appends to the named session |
| Agent Sessions (`workflow/evaluated/agent_turns.py`, `agent_sessions.py`) | First turn FRESH, later turns RESUME on the locator the predecessor committed; before each append the native head must equal the committed position (`agent_session_diverged`) | No: locators are runtime-owned and the design forbids importing a conversation |
| Native-store adapters (`providers/native_store.py`, `native_store_claude.py`) | Read-only `locate(id)`, `head`, `completed_turn` over `~/.claude/projects/**/<id>.jsonl` and `~/.codex/sessions/**/*<id>.jsonl` (or `CLAUDE_CONFIG_DIR` / `CODEX_HOME`); no agy reader | Can find any session by id; only agent turns call it |
| `must_not_repeat` commands (`closed/effects.py`, `runtime.prepare_effect`, `effect_inputs`, `rebase.py`, `cli/recovery.py`) | A node with `repeat: never` is refused `lexical_restore_pending_effect_unsafe` once it has any earlier attempt; an edited-program plan may not cancel its commit; `invalidate` of the step lets it run again, and so, by an existing defect, does `invalidate` of any earlier step (D8) | Not a session surface; reused by D3 |
| `prompt resume ID [--in-place]` (`orchestrator/prompt_resume.py`) | Interactive TTY fork or in-place resume of an OMP session linked to a run visit | Yes, but OMP only, interactive, not a workflow step |
| `:session-artifact`, `:context`, `:capture-context` | Parsed by the frontend, refused by evaluated admission (`closed/effects.py`); portable context is `Retired` in the [capability matrix](../capability_status_matrix.md) | Retired |

## What The CLIs Offer

Help text read on 2026-11-29 from the installed CLIs; no call reached a model. Behaviour help does
not settle is listed for the [plan's probes](../plans/2026-11-29-provider-session-context-plan.md#probe-tranche).

| CLI (version) | Exact help lines | Settled by help | To be verified |
| --- | --- | --- | --- |
| Claude Code `2.1.332` | `-r, --resume [value]  Resume a conversation by session ID or name, or pick from a list`; `--fork-session  When resuming, create a new session ID instead of reusing the original (use with --resume or --continue)`; `--no-session-persistence  Don't save sessions to disk; they can't be resumed (only works with --print)`; `--system-prompt-snapshot <on\|off>`: "the prompt is rendered on the conversation's first request ... and recorded; every later request and resume sends the record as-is, even when a later launch passes different text, until the conversation is compacted. off: never record; the prompt is rendered fresh every request" | A non-interactive fork exists (`-p --resume ID --fork-session`) and gets a new session id | Source file byte-identical; cross-directory resume (`-c` says "in the current directory", `--resume` says nothing); replay of earlier turns on stdout; whether the fork reuses the source's recorded system prompt and whether `--system-prompt-snapshot off` restores the run's own |
| Codex `codex-cli 0.172.0` | `codex exec fork`: `Fork a previous session by id into a new session`, `Usage: codex exec fork [OPTIONS] <SESSION_ID> [PROMPT]`, `[PROMPT] Optional prompt to send after forking. If '-' is used, read from stdin`; its options are a subset of `codex exec`'s: it lacks `-s/--sandbox`, `-C/--cd`, `--add-dir`, `-p/--profile`, `--color`, `--oss`, `--local-provider`, `--approve-for-me`. `codex exec resume`: `[SESSION_ID] Conversation/session id (UUID) or thread name. UUIDs take precedence`, `--all  Show all sessions (disables cwd filtering)` | A non-interactive fork into a new session exists; `-` reads the prompt from stdin; `exec resume` appends | Source rollout unchanged; cwd filtering for an explicit id; replay on stdout |
| Antigravity `agy 1.5.20` | `--conversation  Resume a previous conversation by ID` (aliases `-r`, `--resume`); `-c, --continue  Continue the most recent conversation`; `agy conversations` has `list`, `clean`, `compact`, no fork | No fork: a call by id appends | What an unknown id does (exit status, stream); that an append's stream names the same `conversation_id`; workspace or project binding |

Probed on 2026-11-29 (the plan's ledger has every call):
- **Claude.** Probe P1b ran under `claude_unrestricted_workspace_metered`. A fork:
  - commits its typed result and gets a new session id;
  - leaves the source file's size and SHA-256 unchanged;
  - repeats no row of the source on stdout;
  - takes tools, permission mode and cwd from the launch;
  - works from a second directory as well.

  The fork keeps the source's recorded system prompt; `--system-prompt-snapshot off` makes the
  launch's prompt apply (D2). Under plain `claude_metered` the result file could not be written,
  because the default permission mode denies the write.
- **Codex.** Probe P2b ran under `codex_metered`. `codex exec fork ID … -` reads the prompt through
  `-`, gets a new thread id, leaves the source rollout unchanged, repeats no event of the source,
  and works from a second directory: no cwd filtering for an explicit id.
- **agy.** Probe P3 ran under `agy_metered`. An append names the same `conversation_id`. It works
  from the conversation's own workspace; from another directory, see D3. An unknown id was not
  probed.

Account and home: each CLI reads sessions from the home it is given (`~/.claude`, `~/.codex`,
`~/.gemini/antigravity-cli`, or `CLAUDE_CONFIG_DIR` / `CODEX_HOME`) under that home's login, so a
session of another account or another home is not found.

## Decisions

### D1. Surface: two optional, mutually exclusive operands on `provider-result`

```lisp
(defworkflow review-in-context ((source_session String) (task String)) -> Review
  (provider-result providers.review
    :prompt prompts.review :inputs (task)
    :fork-session source_session
    :returns Review))
```

Run with `providers.json` `{"providers.review": "claude_unrestricted_workspace"}` (or `codex`;
the template must be able to write the result file in the run's workspace; a built-in name
launches its metered twin and records usage) and
`orchestrator run main.orc ... --input source_session=<uuid> --input task="..."`. For agy the call
names `:continue-session conversation` with `agy` instead.

Both operands take a `String` from the inline-lowerable subset of `:model` (a literal, a name or a
field, no effect), so either may be a workflow input. They travel every place that enumerates
`:model` on a provider call: elaboration and its keyword set, macro hygiene, the expression child
list, procedure normalization, the provisional typing of a call through a `Prompt[T]` parameter,
typing, the WCC payload and its transform, the closed node's `policy` (`fork_session`,
`continue_session`) and the independent closed-program checker (the plan's footprint lists the
files). Compile-time refusals: both on one call
(`provider_result_session_operands_exclusive`); either on an agent turn
(`agent_turn_option_unsupported`, the existing code); either with `:delivery phased`
(`provider_result_session_phased_unsupported`); `:continue-session` inside a parallel worker,
including through called helpers (`parallel_session_append_boundary`, in the compiler's
`refuse_parallel_effects` walk and in `check_agents.find_parallel_effect`, which matches by effect
class today and which the independent checker also calls, so a hand-edited closed program is
refused too), since two concurrent appends would interleave in one conversation.

Roles and wrappers: `std/ask`'s `ask` keeps its signature, so a role made with
`(bind-proc (proc-ref ask) ...)` cannot fork. The recipe is the author's own `defproc` with
`Provider`, `String` and `Prompt[T]` parameters, exactly like `ask` plus a `session` parameter:

```lisp
(defproc ask-in-session :forall (T)
    ((who Provider) (model String) (session String) (prompt Prompt[T])) -> T
  (provider-result who :model model :fork-session session :prompt prompt))
```

Bound by `bind-proc`, each call of such a role is its own provider step with its own identity.

Rejected: a new form (`provider-fork`) duplicates every `provider-result` rule for one launch
difference; an `agent` option first (D6); a session on templates or in `providers.json` (a session
is a per-call input, not provider configuration); a single operand with a mode string (the
appending case should be visible in the source by its own keyword).

### D2. Claude and Codex: fork, never append

The source session is never modified by the run. The call is the call's own template with its argv
changed, from one table beside `_TRANSPORTS` in `registry.py`; it carries no
`ProviderSessionRequest`, so stdout parsing, usage reading, result delivery and failure handling are
those of the plain or metered template, and the session-identity check (which would expect stdout
to name the source id) does not apply.

| Template CLI (`command[0]`) | argv change | Preflight store |
| --- | --- | --- |
| `claude` (every `claude*` built-in, its `_metered` and `_plain` twins, a workflow template whose command starts with `claude`) | append `--resume ${SESSION_ID} --fork-session` | Claude |
| `codex` with `command[1] == "exec"` | insert `fork ${SESSION_ID}` after `exec`; append `-` as the last token (fork's help promises stdin only for `-`) | Codex |
| anything else | `:fork-session` refused before launch, `provider_session_fork_unsupported` | none |

`${SESSION_ID}` is filled by the executor's existing substitution. A Codex template carrying an
option `codex exec fork` does not accept is refused before launch with
`provider_session_fork_unsupported`, naming the option. The check is an allowlist of fork's options
from its help text, pinned to `codex-cli 0.172.0` in the table; every built-in Codex template passes
it. `:continue-session` on a Claude or Codex template is refused before launch
(`provider_session_continue_unsupported`): the owner chose append for agy only in this slice.

Claude's system prompt and project instructions. Two channels carry the source session's
instructions into a fork, and only one of them is a flag's business:

- **The transcript.** Claude Code delivers project instructions (`CLAUDE.md`) inside the first user
  message, not in the system prompt, so they are part of the copied history and reach every fork
  whatever any flag says.
- **The recorded system prompt.** Help says the prompt is recorded on a conversation's first
  request, `--system-prompt` and `--append-system-prompt` included, and that every later request
  and resume sends the record as-is. A fork may therefore run under the source's recorded system
  prompt and its tool descriptions rather than the run's.

Slice 1 ships the fork with the CLI default (snapshot `on`). That record is part of "the context of
session X" the owner asked for, and it grants nothing: tools, permission mode, model and working
directory come from the launch flags, which probe P1 checks in the stream's `init` line, and the
typed result is validated as for any call. Probe P1 measures both questions with markers set by
`--append-system-prompt` (so a marker lives only in the recorded system prompt, never in the
transcript): does the fork reuse the record, and does `--system-prompt-snapshot off` on the fork
make the launch's prompt apply instead?

- If `off` restores the launch's prompt and the inherited record broke the probe's typed result,
  `--system-prompt-snapshot off` becomes the fourth token of the Claude fragment.
- If `off` restores it and nothing broke, the default stays and the spec documents the flag's
  effect.
- If `off` still shows the source's marker, a fork always runs under the source's recorded system
  prompt. The spec states that as a limit. The fallback for an author who needs the run's own system
  prompt is not to fork: an ordinary call, with what it needs from the session handed over as an
  artifact.
- If the typed result failed under the inherited record and `off` does not help, the plan stops and
  returns to design.

Probe answer (P1b, 2026-11-29): the fork reuses the record (the source's marker), its typed result
committed under it, and `off` makes the launch's prompt apply (the launch's marker). That selects
the second branch: the default stays, and the spec documents the flag's effect.

An author-facing switch is out of scope until a use asks for it.

Rejected: a `fork_command` field on `ProviderSessionSupport` (plain `claude` and `claude_metered`
have no session support, and a session request brings the session-identity check, which a fork
fails by design); a new `ProviderSessionMode.FORK` (same reason); copying a session file to fork
it ourselves (that copies a transcript, and the CLIs' formats are not ours).

### D3. agy: append, by explicit opt-in

`:continue-session C` on a template whose `command[0]` is `agy` and which has a `resume_command`
(`agy`, `agy_metered`) sends `ProviderSessionRequest(mode=RESUME, session_id=C)` through the
template's existing `resume_command` (`--conversation ${SESSION_ID}` with stream-json output). The
executor's existing check then requires the stream to name conversation `C`; a stream naming
another conversation fails the call. Usage is read from the same stream.

The run's prompt and the reply land in the owner's conversation, so the step must never append
twice:

- **Non-repeatable.** The closed node carries `repeat: "never"`, the existing `must_not_repeat`
  marker of commands; the checker admits `never` on a provider node only with `continue_session`
  in its policy. Every route the runtime already guards for such a node follows: a retry or a
  `resume` after any earlier attempt of the step is refused `lexical_restore_pending_effect_unsafe`
  before launch, an edited-program plan may not cancel its commit, and (after D8) `invalidate` of
  an earlier step may not cancel it either.
- **Crash between launch and commit.** The conversation may already hold the turn. `resume`
  refuses the step with `lexical_restore_pending_effect_unsafe`; the operator sees the existing
  recovery lines: the step "declares that it must not be repeated, and its last attempt did not
  finish", "check whether that attempt took effect: a new run performs it again", and the command
  for a new run. Nothing is appended. (While a process of that attempt is still alive, `resume`
  refuses `resume_attempt_process_alive` first, before this check;
  [run operator visibility](run_operator_visibility.md#processes-and-interruption), P2.)
  The interrupted-visit recovery of ordinary provider calls
  must not apply to this step: the `never` refusal runs before attempt allocation in
  `runtime.prepare_effect` and in the resume preflight (`effect_inputs`), and a plan test pins
  that `resume` neither re-dispatches nor adopts the pending attempt.
- **After commit.** The result is reused. `invalidate` of the step itself is the existing explicit
  consent for a `must_not_repeat` effect: the next `resume` appends exactly once more. `invalidate`
  of any *earlier* step must not re-append behind the operator's back. Today it does, for every
  `must_not_repeat` effect, commands included. `invalidate_suffix` (`memo.py`) cancels the chosen
  commit and every later active commit without reading `repeat`. `_retry_baseline` (`attempts.py`)
  then returns None for a cancelled commit, so the `never` refusal does not fire and a plain
  `resume` runs the step again. D8 closes that existing defect for every never-repeat step.
- **Run references.** No run-reference child can reach a `:continue-session` call, so slice 1 adds
  no refusal of its own. A path child's program must have no effect site
  (`run_ref/closed_path._require_closed_effects`), checked when the child compiles, before its run
  authority is published, on the first run and on every retry of the parent, and it is compiled
  without provider externs. A confined child refuses every provider effect before `started`.
  Bundle-mode children are retired. Calls of procedures and imported workflows run in the parent's
  memo. Test 8(i) of the plan pins this. A future run-reference kind that admits provider effects
  must add `provider_session_continue_in_run_ref`, or keep the child's memo across parent retries,
  before it ships.
- **A second `orchestrator run`** of the same program with the same conversation id appends again.
  That is by design: a new run is a new set of effects. The spec and the guide say so.
- **Workspace.** Run a `:continue-session` step from the workspace the conversation was started in.
  Probe P3 (2026-11-29) launched an append from another directory: the stream named the same
  conversation, but the model wrote its result into the conversation's first workspace. Its earlier
  paths had pulled the write there, outside the run's own workspace. The step then failed closed
  with `provider_result_missing`. The runtime has no agy store reader and cannot know a
  conversation's first workspace, so nothing is refused before launch. This is a documented limit
  (coordinator's ruling, the plan's ledger): from another directory, files may be written outside
  the run's workspace.
- **Id not found.** There is no agy store reader, so existence is not checked before launch;
  only the id's form is. An unknown id fails at launch, from agy's own failure. If probe P3 shows a
  stable signature for it in `agy 1.5.20` (an exit status with a stream `result` status or a stderr
  line), the failure is classified `provider_session_not_found` from that signature, pinned to the
  version; otherwise it stays the ordinary `provider_exit_nonzero` with the reply excerpt. Either
  way the attempt was started, so the step is not retried in that run and the operator starts a new
  run with the corrected id. A probe result showing that agy accepts an unknown id by starting a new
  conversation under it would make the identity check pass on a conversation the owner never had;
  the plan stops there and returns to design. P3 did not reach its unknown-id call, so the fallback
  applies: the ordinary launch failure code, no `provider_session_not_found` for agy (not verified).

Rejected: checking existence with `agy conversations list` (its output format is not a contract
and it reads every conversation's metadata); copying an agy conversation to fake a fork (copies a
transcript); allowing retries after a not-found failure (would rest on an unproven claim that
nothing was appended).

### D4. Identity, records and resume

- **Identity.** Each operand is one key of the node's `policy`, so the id enters the existing
  `policy` part of the resolved-input digest; the provider is already part of the identity through
  the template. The transcript, its hash and the source's head are not inputs: the context is a
  hidden input. A program without the keywords builds the same closed program and digests as
  before.
- **Evidence.** At launch (the preflight only locates the source and checks it opens), for Claude and Codex, the runtime records the source file's size and
  SHA-256 in the attempt directory (`session_source.json`: CLI, id, size, digest) as evidence of
  what was forked, not as an input part. It names the home searched, never the located file's path.
  For agy only the id is known.
- **Records.** The id appears where every operand value appears: in the closed program if it is a
  literal, in the run's inputs if it is a workflow input. The attempt directory keeps what every
  provider attempt keeps (`prompt.txt` with the run's prompt only, `stdout.txt`, `stderr.txt`,
  `usage.json`, `result.json`); a metered template's stdout names the new session id (fork) or the
  same one (append). No transcript is read into a record, provided the CLIs do not replay earlier
  turns on stdout; that is one gate of the plan, checked by the probes before the runtime task
  merges.
- **A committed fork step is never re-run** when the source session advances later: the memo hit is
  decided before any preflight and needs neither the source nor its digest. Re-forking from the
  newer state needs a new run (with the same or another id) or an explicit `invalidate` of the step.
- **A failed or interrupted fork attempt** is retried by `resume` like any provider call; the next
  attempt forks the source as it is then. Each attempt leaves its own forked session in the
  provider's home (owner question Q4 keeps them).

### D5. Preflight, isolation and safety

Before `started` (a refusal writes no memo row and the run stays resumable), next to the spend-cap
check in `runtime.prepare_effect`. It resolves the template through the executor's own lookup, the
same function `prepare_invocation` uses, so it judges the template that will launch: for a
built-in name its `<name>_metered` twin (`ProviderRegistry.plain_call`,
[run operator visibility](run_operator_visibility.md#usage-by-default), M1).

| Condition | Diagnostic |
| --- | --- |
| Claude or Codex id not a canonical UUID (`8-4-4-4-12` hex); agy id not `[A-Za-z0-9][A-Za-z0-9_-]*`. A UUID cannot be read as a flag, keeps the Codex lookup from globbing and parsing many rollouts, and stops a session *name* from being accepted | `provider_session_id_invalid` |
| `:fork-session` on a CLI that cannot fork, or a Codex template with an option fork does not accept | `provider_session_fork_unsupported` |
| `:continue-session` on a template that is not agy with a `resume_command` | `provider_session_continue_unsupported` |
| Claude or Codex store has no session with that id: unknown id, a session of the other provider, another account, another `CLAUDE_CONFIG_DIR` / `CODEX_HOME`, a run with a private home | `provider_session_not_found`, naming the CLI and the home searched |
| More than one file matches. Defensive: an id is unique within one home, so this needs a copied session file (for example one moved between Claude project directories); tested with a seeded duplicate | `provider_session_ambiguous` |
| (Claude, only if probe P1 shows `--resume` cannot cross directories; P1b showed that it can, so this row does not apply) the session's project directory is not the launch directory's | `provider_session_cwd_mismatch` |

The lookup is the adapter's existing `locate`: a filename glob for Claude; for Codex it also parses
the matching file to confirm the id in its header. It reads nothing into the run except the size and
digest above.

- **Homes.** Ordinary runs launch providers with the default homes (Agent Sessions D7), so an
  owner's session is visible to the call as it is to the owner. A run, kit or test with a private
  home cannot see it and gets `provider_session_not_found`; nothing is copied or linked into a
  private home, and no credential file is touched.
- **What the call can do.** The call runs with the template's own flags (permissions, sandbox,
  model, effort), with the run's workspace as its working directory. But the transcript, and
  probably the recorded prompt's environment block, give the model the source session's working
  directory and absolute paths into the owner's checkout. Under a template that bypasses permission
  prompts, a fork can therefore read and edit files outside the run's workspace. Those templates are
  `claude_unrestricted_workspace` (`bypassPermissions`) and every built-in Codex template
  (`--dangerously-bypass-approvals-and-sandbox`). That is a limit the author accepts by using the
  operand with such a template.

  When it is not wanted, use `claude` (launched as `claude_metered`). It passes no bypass flag, so its permission rules
  come from the owner's Claude settings, and print mode denies an edit that needs approval. That
  includes the write of the call's own result file: probe P1 failed `provider_result_missing` under
  this template, so it needs an allow rule for `Write` in the run's workspace. Codex
  has no built-in alternative: `codex exec fork` accepts no `-s/--sandbox`. A sandboxed Codex fork
  would need a workflow template passing the sandbox through `-c`, which is not verified. It inherits the source conversation, and on Claude
  possibly its recorded system prompt (D2), so instructions from the owner's session can pull
  against the run's prompt; validation catches a malformed result, not a biased one.
- **Tests** use stand-in `claude`, `codex` and `agy` on `closed_path(...)`, with `CLAUDE_CONFIG_DIR`
  and `CODEX_HOME` set by an autouse fixture to seeded temporary homes, so no test reads a real home
  or reaches a real CLI.
- **Experiments.** A session's context is an input the memo cannot see or freeze. An experiment arm
  may not use `:fork-session` or `:continue-session` unless the experiment's plan declares it: the
  source sessions (provider, id, how they were made) and how arms get equal context. The default
  experiment kits use private homes, where a Claude or Codex call is refused anyway.

### D6. Agents: slice 2, after an amendment to Agent Sessions

`(agent providers.claude :fork-session id)` (first turn forks, later turns continue the fork) is
out of this slice by the owner's answer. The concrete blocker: the first turn of an agent is
verified with `completed_turn(path, after=None, ...)`, and `_successor` in `native_store.py`
accepts `after=None` only for a session holding exactly one turn, while a fork holds the copied
history. Owner-made sessions also carry rows the adapter is only now learning (background-task
notifications and resume clean-up notices, uncommitted work of another session). Slice 2 needs an
amendment to the Agent Sessions decision "There is no mailbox, fleet, cross-run import, ...",
reviewed as such, not an exception granted by this design.

That amendment is written and reviewed, and not built: [Agents from an existing session](agent_session_fork.md)
(2026-11-30) with its [plan](../plans/2026-11-30-agent-session-fork-plan.md). Until it is built,
`:fork-session` on `agent` or on an agent turn is refused.

### D7. Metering and the spend cap

Nothing changes in the price table. The inherited context is billed as the provider reports it:
cache reads when the prompt cache still holds the prefix, otherwise cache writes or input for the
whole context, on every call. As designed, the usage reader was unchanged too; since the defect
backlog's change of 2026-11-30 a fork or an append records only its own usage, and where its stream
gives none (a Codex fork, which has no baseline; a Claude fork that ran a subagent) the session's
total as an upper bound, which the cap counts and `report` marks `≤`
([launches with history](../../specs/providers.md#launches-with-history)). A `<name>_plain` binding
records `unknown` (a built-in name records usage by default), so under `--max-cost-usd` the call
is refused as unmetered (existing rule); agy's Gemini
models have no price row, so a capped run refuses them as unpriced (existing rule).

The cap is checked before each call, not during one, so a single call on a long session can
overshoot it by the price of that whole context. What the author can do: bind a built-in name or
its `_metered` twin, not `<name>_plain`, under a cap; leave headroom of at least one long call below the cap; fork a short or recently
compacted session; for a parallel map of forks, remember that each item pays for the context.
`report`'s ordinary rates understate long-context requests (existing limit).

### D8. `invalidate` refuses a suffix holding another never-repeat commit

For every never-repeat step (`must_not_repeat` commands and `:continue-session` calls):
`invalidate STEP` refuses `invalidate_must_not_repeat_committed`, naming the steps, when the suffix
it would cancel holds an active commit of a `repeat: never` node other than `STEP` itself.

- **Where.** In `invalidate_suffix`, next to the existing `invalidate_coordinator_committed`
  refusal, and before any write.
- **Which node.** It is read in the program that wrote the commit, with the lookup
  `rebase._refuse_repeat` already uses (`authority.program_at(offset)`, `site_nodes`, the
  dynamic-index fallback). That lookup moves into one shared helper for both callers.
- **What the operator sees.** The recovery line names the refused steps and the remedy: a fresh
  `run`, or `invalidate` of a never-repeat step itself when no other one lies after it.
- **Edits.** `resume --accept-changes` plans already refuse to cancel such a commit (`rebase.py`);
  this makes `invalidate` agree with them.
- **Existing defect.** This fixes an existing defect of commands, recorded in the defect backlog
  (the plan's task T7). It changes the outcome of `invalidate` for runs that hold a
  `must_not_repeat` command behind the chosen step: those runs repeated the command silently, and
  now `invalidate` refuses.

Rejected: a flag that lets `invalidate` cancel never-repeat commits anyway (no use has asked for
it; a fresh run does the same openly).

## What This Makes Harder Later

- A session is a raw `String`. A typed session value (for example returning the fork's id so a
  later call can continue it) would be a new type beside these operands, which would stay as a
  compatibility path.
- Replay is weaker for these steps: an uncommitted step uses whatever the source holds at the time,
  and no record shows what the context was (the digest in `session_source.json` says only whether
  it changed).
- The argv table and the Codex allowlist tie forking to two CLIs' flag spellings and one Codex
  version; a CLI that renames `--fork-session` or `exec fork`, or changes fork's options, breaks
  forks for every template of that CLI until the table follows.
- The preflight depends on each CLI's session-store layout through the adapters; a layout change
  fails closed (`provider_session_not_found`).
- A provider node may now be `repeat: never`; any later recovery feature for provider calls must
  honour it, as commands already do.

## Out Of Scope

Appending on Claude or Codex; forking agy; agents from a session (D6); exporting a context from
one provider into another; summarizing or editing a session; OMP (served by `prompt resume`); the
typed Python frontend (its emitter writes only the provider keywords it supports); copying sessions
into private homes; showing the source id in `report` or the dashboard; interactive sessions; an
author switch for Claude's system-prompt snapshot.

## Spec Impact

In the change that lands the code: [CLI](../../specs/cli.md) (the `invalidate` refusal of D8 and
its diagnostics row), [Providers](../../specs/providers.md) (a section on calls from an existing
session: argv per CLI, the Codex allowlist with its pinned version, the agy append with its
non-repeat rule, the run-reference refusal and the second-run rule, the path limit under bypass
templates, preflight codes, records, metering), the keyword set of
[frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
the [drafting guide](../lisp_workflow_drafting_guide.md#8-structured-provider-results), a
[capability matrix](../capability_status_matrix.md) row with the probed CLI versions, and a
[versioning](../../specs/versioning.md) entry under "Source admitted without a new target" (source
refused before; no closed program, digest or effect identity of compiling source moves).
