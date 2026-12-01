# Provider Calls From An Existing Session

**What this page is.** The design for starting one provider call from the conversation of an
existing session named by its id. A Claude Code or Codex call forks the session by a launch flag:
it sees that session's context, answers the run's prompt with a typed result, and leaves the source
as it was. An Antigravity (`agy`) call forks through the CLI's interactive `/fork` command and then
runs as an ordinary resume of the fork (D9), or appends to the conversation when the author asks for
that in so many words (D3).

**Status.** `Designed` on 2026-11-29 from the owner's request of that day ("i want to be able to
start an agent / provider call with the llm context of a particular claude, codex or agy session
(by session id)"), revised twice the same day after independent reviews ("accept after fixes" both times) and two
owner answers: agy by "Opt-in append", scope "Provider calls first". Implemented by the
[plan](../plans/2026-11-29-provider-session-context-plan.md) with stand-in CLIs, then probed against
the real CLIs on 2026-11-29 (the plan's two probe tranches; results under "What The CLIs Offer").
Only agy's unknown-id behaviour is still unverified. The current contract is [Providers](../../specs/providers.md#provider-calls-from-an-existing-session).
Two points were settled while implementing: no run-reference child can reach a provider call, so
D3 adds no refusal of its own there; and a Codex sandbox or profile passed by `-c` is refused, not
offered (D5). The `agy` fork (D9) is designed and not built; its
[plan](../plans/2026-11-30-agy-fork-session-plan.md) holds the tasks and a gated live check. Until
it is built, `:fork-session` on an `agy` template is refused `provider_session_fork_unsupported`.
Not copy-safe guidance.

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
| Antigravity `agy 1.5.20` | `--conversation  Resume a previous conversation by ID` (aliases `-r`, `--resume`); `-c, --continue  Continue the most recent conversation`; `agy conversations` has `list`, `clean`, `compact`, no fork; `--disable-slash-commands  Disable slash command and skill expansion in print mode`. The vendor's [conversation guide](https://antigravity.google/docs/cli/conversations/) documents the interactive `/fork` (alias `/branch`): it "clones your entire conversation history up to the current turn into a new, independent session", "The CLI allocates a new unique session ID", "while keeping the existing workspace"; `/fork <project_id>` forks into another configured project | No headless fork: a call by id appends. A fork exists in the TUI only (D9) | What an unknown id does (exit status, stream); that an append's stream names the same `conversation_id`; workspace or project binding |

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
- **agy fork** (probe P3b, `agy 1.5.20`, `gemini-4-hydrogen` effort `low`, a scratch seed
  conversation `S`; the plan's ledger has every launch):
  - Headless `/fork` is refused, with zero tokens: `-p "/fork"` on `--conversation S` exits 2 with a
    `result` of status `ERROR`, "/fork is not available in print mode (a one-shot run has no
    conversation worth forking); pass --disable-slash-commands to send /fork to the model as literal
    text"; the same as a `--input-format stream-json` line.
  - `agy acp` offers `resume`, `close`, `load`, `list` and `additionalDirectories` as session
    capabilities; `session/fork` answers "Method not found", and the session's commands hold no
    `fork`.
  - The TUI forks. `agy --model M --effort E --conversation S` in a private tmux server (pane 160
    by 45), in a folder its TUI had never opened, first showed a trust dialog ("Do you trust the
    contents of this project?", rows `> Yes, I trust this folder` and `No, exit`), answered by hand.
    It then showed the header (`Antigravity CLI 1.5.20`, the account, the model, the directory), the
    source's turns, a promotional box ("Introducing Gemini 4 Neon … esc to dismiss") and the empty
    input prompt `>`. The keys `/fork` (typed, not pasted) brought up a one-row completion menu,
    `> /fork  Create a branch of the current conversation at this point, …`. A separate Enter a
    second later printed "Forked conversation." and "To go back, use: /resume S", with no model
    request. The keys `/exit` and Enter printed `Resume with -c (or command below):` and
    `agy --conversation=F`, naming the fork's new id `F` (a canonical UUID), and the process exited 0.
  - The store (`~/.gemini/antigravity-cli/conversations/<id>.db`, SQLite) gained exactly one new
    file, `<F>.db`, holding the source's steps; its `parent_references` row names `S`. The source's
    `.db` digest was unchanged after the fork and after a later turn on the fork.
  - A headless turn on the fork, `--conversation F` from a second directory, recalled a code word only
    the seed was given. Its stream names `F` throughout and continues the source's step index, so no
    source step is replayed.
  - That turn's `init.cwd` was the second directory, but asked to write "in your current working
    directory" the model wrote into the seed's directory: a fork keeps the source's workspace, as
    an append does (D3). Absolute paths in the prompt were honoured.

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
`orchestrator run main.orc ... --input source_session=<uuid> --input task="..."`. Bound to `agy`
(launched as `agy_metered`) the same call forks the conversation (D9); `:continue-session
conversation` appends to it instead (D3).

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
| `agy` with a `resume_command` (`agy`, `agy_metered`) | none: a fork step before the first launch, then the template's `resume_command` on the fork's id (D9) | agy, by file name only |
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

An agy call that must leave the conversation as it was forks it instead (D9). `:continue-session C`
on a template whose `command[0]` is `agy` and which has a `resume_command`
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
  For an agy append only the id is known; an agy fork records the source's `.db` size and digest
  and the fork's id (D9).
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
| `:fork-session` on a CLI that cannot fork, or a Codex template with an option fork does not accept; an agy fork when `tmux` is not on the `PATH` (D9); a Claude or Codex fork with `:delivery :two-turn` (D9) | `provider_session_fork_unsupported` |
| `:continue-session` on a template that is not agy with a `resume_command` | `provider_session_continue_unsupported` |
| Claude or Codex store has no session with that id: unknown id, a session of the other provider, another account, another `CLAUDE_CONFIG_DIR` / `CODEX_HOME`, a run with a private home. For an agy fork: no readable `<id>.db` in `$HOME/.gemini/antigravity-cli/conversations/` | `provider_session_not_found`, naming the CLI and the home searched |
| More than one file matches. Defensive: an id is unique within one home, so this needs a copied session file (for example one moved between Claude project directories); tested with a seeded duplicate | `provider_session_ambiguous` |
| (Claude, only if probe P1 shows `--resume` cannot cross directories; P1b showed that it can, so this row does not apply) the session's project directory is not the launch directory's | `provider_session_cwd_mismatch` |

The lookup is the adapter's existing `locate`: a filename glob for Claude; for Codex it also parses
the matching file to confirm the id in its header. It reads nothing into the run except the size and
digest above.

- **Homes.** Ordinary runs launch providers with the default homes (Agent Sessions D7), so an
  owner's session is visible to the call as it is to the owner. A run, kit or test with a private
  home cannot see it and gets `provider_session_not_found`; nothing is copied or linked into a
  private home, and no credential file is touched. An agy conversation is found in the home `agy`
  itself uses, `$HOME/.gemini/antigravity-cli`, by file name only (D9).
- **What the call can do.** The call runs with the template's own flags (permissions, sandbox,
  model, effort), with the run's workspace as its working directory. But the transcript, and
  probably the recorded prompt's environment block, give the model the source session's working
  directory and absolute paths into the owner's checkout. Under a template that bypasses permission
  prompts, a fork can therefore read and edit files outside the run's workspace. Those templates are
  `claude_unrestricted_workspace` (`bypassPermissions`) and every built-in Codex template
  (`--dangerously-bypass-approvals-and-sandbox`), and the `agy` templates
  (`--dangerously-skip-permissions`), whose fork also keeps the source's workspace as its own (D9).
  That is a limit the author accepts by using the operand with such a template.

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
([launches with history](../../specs/providers.md#launches-with-history)). An agy fork's launches
are read by the unchanged agy rule, which sums each launch's own steps (D9). A `<name>_plain` binding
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

### D9. agy: fork through the TUI's `/fork`, then resume the fork

`agy 1.5.20` forks only in its TUI: `/fork` is refused in print mode and as a stream-json input
line, and `agy acp` has no `session/fork` (probe P3b). So `:fork-session S` on a template whose
`command[0]` is `agy` and which has a `resume_command` (the built-in `agy` and `agy_metered`, or a
workflow template of that shape) runs a **fork step** inside the attempt, before its first launch.
The step makes no model request. It opens the TUI on `S` in a private tmux server, types `/fork`,
waits for the TUI to confirm, types `/exit`, and reads the fork's id `F` from the line the TUI prints
as it ends. The call then launches as an `agy` call that resumes a conversation it owns:
`ProviderSessionRequest(RESUME, F)` through the template's `resume_command`, so the argv names
`--conversation F`, and the executor's existing check fails a stream that names another
conversation. Stdout parsing, usage, result delivery and failure handling are those of that resume.

**The step.** Fixed bounds, outside `:timeout-sec`, which bounds the launches as for any call; the
bounds are constants, to be tuned after the first fork of a large conversation. The screen
conditions are those the probe's TUI showed (`agy 1.5.20`, pane 160 by 45; the plan's ledger), read
with `capture-pane -p -J`, line by line, with surrounding spaces ignored.

| # | What it does | Fails when |
| --- | --- | --- |
| 1 | Take the lock for `S` (Concurrency, below). List the file names in `$HOME/.gemini/antigravity-cli/conversations/` | |
| 2 | Reserve a private tmux namespace under `/tmp` and start its server with the launch's environment: the template's `env_unset` applied (no Google key or cloud variable reaches the TUI), the result locator and the site key set. Start one pane, sized 160 by 45, running `agy --model M --effort E --conversation S` (the probed argv: no `-p`, no `-i`, no prompt) in the call's launch directory, with the call's model and effort | tmux or the pane cannot start (`tmux_failed`) |
| 3 | Read the screen until it is *ready*: a header line holding `Antigravity CLI 1.5.20` (the version pin) and an empty input prompt, a line that is `>` alone. Other content (the source's turns, the promotional box "Introducing Gemini 4 Neon … esc to dismiss", the model line) is neither required nor refused | not ready within 60 s: a trust dialog (whose rows read `> Yes, I trust this folder` and `No, exit`), a first-run or update screen, another version, an error, an exited TUI (`unexpected_screen`); nothing has been typed |
| 4 | Type `/fork` as literal keys (`send-keys -l`). Read the screen until the completion menu shows one selected row for it: a line beginning `> /fork` followed by two or more spaces and its description. Then press Enter, a separate key | the menu does not show that row within 5 s (`unexpected_screen`); Enter is not pressed, so the text is never submitted |
| 5 | Read the screen until it shows `Forked conversation.` and `To go back, use: /resume S` | not within 120 s, or the TUI exits first (`fork_not_confirmed`); the pane is hung up |
| 6 | Type `/exit` as literal keys, wait 1 s, press Enter; wait for the TUI to exit 0 | not within 30 s, or another status (`exit_not_seen`); the pane is hung up |
| 7 | Read the final screen: a line `Resume with -c (or command below):` followed by a line that is exactly `agy --conversation=<F>`. Verify `F` (below) | `no_fork_id`, `fork_is_source`, `fork_not_new` |
| 8 | On every path, the adapter's cleanup: stop the pane's process group, the guarded kill of the server, proof of absence. Release the lock | a cleanup that cannot prove absence is logged; the step's own outcome stands |

**What may be typed.** The keys `/fork` once the screen is ready, Enter once the completion menu has
selected `/fork`, and the keys `/exit` and Enter once the fork is confirmed; nothing else, ever. Every
other path hangs up the pane (its process receives SIGHUP, as when a terminal window closes), which
discards any unsubmitted text. So a TUI that did not fork, and is still on `S`, has received at most
`/fork` and an Enter that its menu had bound to `/fork`, and no prompt reaches `S`. The argv never
carries `--disable-slash-commands`, and the version pin of step 3 keeps a release that might take
`/fork` as text from receiving it. Keys are typed, as in the probe, not pasted: the TUI's menu reacts
to typed characters.

**How `F` is established.**

- *Authority:* the exit line `agy --conversation=<F>` (step 7). It is the TUI's own statement of the
  conversation it ended on, specific to this process when another fork of `S` appears at the same
  moment.
- *Cross-checks*, all required before any launch: `F` is a canonical UUID; `F` is not `S`;
  `<F>.db` exists and was not among the names listed in step 1; the confirmation of step 5 named
  `S`.
- *Disagreement:* any failed check refuses the call (the reasons in the table); nothing is
  launched, and the message names `F` when the screen gave one.
- *The store is read by file name only.* No vendor SQLite file is opened, not even `F`'s.
  `parent_references` would add an undocumented protobuf layout as a dependency, and the version
  pin, the confirmation naming `S` and the newness check already make the check it would make.
- *The source's digest is evidence, not a gate.* Its size and SHA-256, taken before the step, go
  to `session_source.json` (D4). The owner's live conversation changes legitimately, and in
  SQLite's WAL mode a write can sit in `-wal` while the `.db` digest stays the same, so an unchanged
  digest proves less here than for Claude and Codex.

**Never the source.** D2's guarantee holds for agy by four guards: (1) nothing but `/fork` reaches
the TUI before the fork is confirmed; (2) `F` differs from `S` and is new, checked before the
launch; (3) every launch's argv names `F`, and a stream naming another conversation fails the call;
(4) the TUI argv carries no prompt. No launch of the call names `S`. The vendor's TUI opens `S` to
fork it; what the vendor writes beside `S` while doing so (its `-shm`) is the vendor's, as Claude's
and Codex's own fork mechanics are.

**Working directory and trust.** The step runs in the call's launch directory, the one every launch
of the attempt uses (two-turn D3). The fork keeps the source's workspace whatever that directory
is (vendor guide; probe P3b), so the directory decides only the TUI's trust state. In a folder its
TUI has never trusted, `agy` first shows a trust dialog. The step refuses there
(`unexpected_screen`) and does not answer it: answering would save trust in the owner's `agy`
settings, and nothing but `/fork` and `/exit` is typed. Its message tells the operator to open `agy`
once in that directory. No `--settings '{"trustedWorkspaces": [...]}'` is passed. A call launched
from the source's own workspace, as advised below, runs in a folder the owner's session already
uses.

**Result path and workspace: the rule for authors.** A fork takes the source's workspace as its
place, whatever directory it is launched from (vendor guide; P3b). The runtime tells a call where
its result goes two ways: the prompt's `- path:` line, relative to the run's workspace, and
`ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, absolute. P3's append from another directory resolved the
relative line against the conversation's first workspace and failed `provider_result_missing`.

- *An agy fork's result path is rendered absolute.* Such a call gets a rendering of its own,
  `file/2-absolute`: the `file/2` text, with the result file's absolute path on its `- path:` line.
  Its name is recorded in the step's `delivery` input part, as every rendering name is, so a
  committed step replays the rendering it was launched with. It is chosen for a fresh attempt only
  when the call has `:fork-session` and its bound template forks in the TUI; `runtime.prepare_effect`
  knows that template. So a fork launched outside the source's workspace still writes its result
  where the runtime reads it.
- *No other step moves.* Every other call keeps its rendering (`file/2`, `legacy`, `file/1`) and its
  digests, and no agy fork step exists before this change. `:continue-session` keeps its rendering
  and D3's workspace rule.
- *Cost.* The step's prompt, and so its input digest, now holds the workspace's absolute location.
  A run moved or copied whole after such a step committed sees that step's input as changed on
  `resume`.
- *Authors* write the paths in their prompt as absolute paths, since the fork's model takes the
  source's workspace as its place (P3b honoured absolute paths). Relative paths, declared output
  slots included, and files the model chooses to write resolve against the source's workspace.
  Running the call from the source's workspace is advice, not a requirement.
- `/fork <project_id>`, which forks into another configured project, might rebind the workspace and
  is not used.

**Failures.** Refusals before `started` (no memo row, the run stays resumable) use D5's codes:

| Condition | Code |
| --- | --- |
| `tmux` not on the `PATH` | `provider_session_fork_unsupported`, naming tmux |
| `S` not of agy's id form (D5) | `provider_session_id_invalid` |
| no readable `<S>.db` in the home | `provider_session_not_found`, naming the home |
| a Claude or Codex fork with `:delivery :two-turn` | `provider_session_fork_unsupported`, the message naming two-turn delivery |

A step that fails after `started` fails the attempt as `provider_preparation_failed` (the launch
could not be prepared), with `exit_info.error` `{"type": "agy_fork_failed", "reason": <the table's
reason>}`. Its message names the reason and never quotes the screen, which shows the source's
transcript. `resume` retries the attempt with a new step, as for any failed provider attempt.

**Cleanup and signals.** Every path ends in the step's cleanup, the same calls the adapter's
`recover_failed` makes for phased delivery. The pane's process group (from the helper's
`client.json`) is registered as a live invocation (`control.live_invocation`), so the run's signal
rules apply. The first signal ends the step: on the main thread `RunSignal` passes through the wait,
and on a worker thread the wait polls the registration's `cancellation_requested`. Cleanup runs
either way. The third signal SIGKILLs the TUI's group and exits without cleanup, which leaves the
tmux server. The server and the TUI carry the attempt's result locator, so after a SIGKILL of the
run, `resume` and `invalidate` refuse `resume_attempt_process_alive`, naming their pids, until the
operator ends them ([run operator visibility](run_operator_visibility.md#processes-and-interruption),
P2). No new recovery path is added.

**Concurrency.** Within one run, fork steps of one source run one at a time: each holds a lock keyed
by `S`, in the process, from its listing to its cleanup, a few seconds. A parallel map's launches
then run concurrently, each on its own fork. Two runs forking one source at the same moment are not
serialized and not established; the exit line and the newness check still keep each run on its own
fork. A source open in another `agy` process is the owner's usual case: the vendor shows an
advisory banner and recommends `/fork`, and the step proceeds when the screen is still ready
(step 3). What the fork copies from a source that is mid-turn in another session is the vendor's,
and it is not verified.

**Records and resume.**

- `session_source.json` (D4) for an agy fork is created after the step and before the first
  launch: `cli` `agy`, `session_id` `S`, `home`, the `size` and `sha256` of `<S>.db` taken before
  the step, and `fork_id` `F`. No screen text is recorded anywhere. The launch's `stdout.txt` names
  `F` too.
- Each attempt forks anew. A failed attempt's fork stays in the store, named in that attempt's
  `session_source.json` or its failure message, and is never reused: a launch that crashed may
  have left a partial turn in it. A crash inside the step can leave a fork that no record names;
  `agy conversations list` shows it. Orphaned forks are a stated cost, like D4's extra Claude and
  Codex forks.
- The node stays `repeat: rerun`: the source is never written, so a retry is safe. A committed step
  is reused without a fork step (D4).

**Metering.** The step writes no usage: it makes no model request. The reader is unchanged. Each
launch records the sum of its own `step_update` usages. A fork's stream continues the source's step
index without replaying it, and its `result.usage` is cumulative over the conversation, the
source's copied turns included: in P3b it was 24,988 tokens, the seed's 11,156 plus the launch's own
13,832. The reader never takes `result.usage` as the source, and `num_turns` above 1 skips the
fresh-conversation comparison, so the launch's usage is `complete`. A two-turn call merges its
launches by `sum`.

**Two-turn, parallel maps and open input.**

- *Two-turn.* Launch 1 resumes `F` with the task slice instead of starting a fresh conversation, and
  launches 2 and 3 resume `F` (two-turn D3, otherwise unchanged).
  - The compile-time refusal `provider_result_session_two_turn_unsupported`, and the independent
    checker's, now cover `:continue-session` only. A `:fork-session` with `:delivery :two-turn`
    compiles, and its preflight decides by the bound template.
  - That template may be `agy` or `agy_metered`. Otherwise (Claude or Codex) the call is refused
    before `started`: `provider_session_fork_unsupported`, with a message naming two-turn delivery.
    Their fork is the first launch's argv, and their resumed launches report session totals that
    would count the source's history; the two-turn design leaves that for later.
  - This moves one refusal from compile time to preflight, because the compiler does not know
    which CLI a provider extern is bound to. No Claude or Codex program that compiled before changes
    behaviour: one with `:fork-session` and two-turn did not compile. It now compiles, and its run
    is refused before any launch or memo row.
- *Parallel maps* admit `:fork-session` already. Each item has its own attempt, step and fork.
- *Open input* (`run --chat`) stays closed for every fork call, as the
  [providers contract](../../specs/providers.md#open-input-calls-run---chat) says.

**What is reused and what is new.**

- *Reused:* the private tmux namespace and its ownership records (`_interactive_terminal_lifecycle.reserve`),
  the tmux backend's server and pane start, its process status and its Enter key, and the cleanup
  `recover_failed` performs. Also the executor's environment build, the template's resume command
  and session-identity check, the live-invocation registry, `_ForkSource` evidence, and two-turn's
  launch loop.
- *Not reused:* the turn-queue adapter's `start`, `offer` and `offer_close`. They take a typed
  interactive capability whose command carries the prompt, and they paste text.
- *New:* reading the screen (`capture-pane -p -J`), typing literal keys (`send-keys -l`) and the
  pane's size in the backend; the step itself, in one new module; an agy branch in the preflight;
  the rendering name `file/2-absolute`. The interactive-calls
  design rejects the screen as an authority for a turn's end. Here the screen only gates typing (a
  screen that is not recognized refuses, at no cost) and names `F`, which the store must confirm.

**Rejected.**

- Headless `/fork` (refused by the CLI).
- `--disable-slash-commands` (it sends `/fork` to the model as a turn of `S`).
- ACP (no `session/fork`).
- Copying the store files (D2).
- Answering the trust dialog, or `--settings '{"trustedWorkspaces": [...]}'` (not verified on
  `1.5.20`; how it merges with the owner's settings is not established).
- Reading `parent_references`.
- Taking `F` from the store alone (a fork the owner makes at the same moment makes it ambiguous).
- Typing `/exit` on a path without a confirmed fork.

**Not established.**

- *The plan's live check, L1, settles:* the screen conditions in the runtime's own tmux server; a
  fork of a source open in another TUI that is idle; two forks of one source in turn, within one
  run; the TUI opened on the source from a directory other than its workspace; a fork launched from
  such a directory committing its result through the absolute path.
- *Not verified, and not covered by L1:* a source that is mid-turn in another session (L1's other
  TUI is idle); the fork time of a large conversation (the owner's is a 50 MB `.db` with a 16 MB
  WAL); two runs forking one source at once; what `/fork <project_id>` does to the workspace.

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
- The agy fork depends on one release's screen: its header, empty input prompt, completion row,
  confirmation and exit line, pinned to `agy 1.5.20`. Any other release refuses before typing, at
  no cost, until the conditions are checked again. It also depends on tmux, and on the store's file
  naming (`conversations/<id>.db`).
- An agy fork step's input digest holds the workspace's absolute location (`file/2-absolute`), so
  moving or copying a run whole changes it for such a committed step.
- The agy fork serializes per source within one process only. A cross-run lock would be a file
  lock in a private per-user directory.
- An agy fork call costs a few seconds before its first launch, and a parallel map of forks of one
  source pays them in turn.

## Out Of Scope

Appending on Claude or Codex; agents from a session (D6); exporting a context from
one provider into another; summarizing or editing a session; OMP (served by `prompt resume`); the
typed Python frontend (its emitter writes only the provider keywords it supports); copying sessions
into private homes; showing the source id in `report` or the dashboard; interactive sessions; an
author switch for Claude's system-prompt snapshot. For agy: `/fork <project_id>`; a result path
rendered absolute for `:continue-session` (it would move the prompt digest of existing append
steps); open input on an agy fork's task launch; reading the content of agy's store; a two-turn
Claude or Codex fork.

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

In the change that lands D9:

- [Providers](../../specs/providers.md#provider-calls-from-an-existing-session): the agy fork step,
  its pinned version and screen conditions, the evidence rules, the absolute result path and the
  author rule, its preflight rows and the reasons of `provider_preparation_failed`; the "Fork"
  column of the
  [launches with history](../../specs/providers.md#launches-with-history) table for agy; the
  quick-reference row (agy forks too); the
  [two-turn](../../specs/providers.md#two-turn-contract-delivery) refusal sentence.
- [CLI](../../specs/cli.md): the dispatched-attempt row names the agy fork step under
  `provider_preparation_failed`, with its `exit_info`.
- [Two-turn design](provider_two_turn_contract_delivery.md) and
  [frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy):
  the refusal covers `:continue-session` only; a Claude or Codex fork is refused at preflight.
- [Capability matrix](../capability_status_matrix.md): the row gains the agy fork, with what ran
  live.
- [Drafting guide](../lisp_workflow_drafting_guide.md#provider-calls-from-an-existing-session): the
  sentence "`agy` cannot fork" becomes the agy fork with its workspace rule and the trust remedy.
- [Dashboard chat](dashboard_chat.md) A4: the `agy` row's "`agy` cannot fork" becomes "type `/fork`
  first to leave it as it was", and so does the tab's text (`_APPENDS` in
  `orchestrator/dashboard/commands.py`); the comment on `INTERACTIVE_CONTINUE` in `registry.py`.
- [State](../../specs/state.md): the rendering name `file/2-absolute` beside `file/1` and `file/2`.
- [Versioning](../../specs/versioning.md): `:fork-session` with `:delivery :two-turn` admitted at
  compile time (refused before; no digest moves); the rendering `file/2-absolute`, selected only by
  agy fork steps, which did not exist before.
