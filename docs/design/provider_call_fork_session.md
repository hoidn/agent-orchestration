# Provider Calls Forked From An Existing Session

**What this page is.** The design for starting one provider call from the conversation of an
existing Claude Code or Codex session, named by its session id: the call sees that session's
context, answers the run's prompt with a typed result, and leaves the source session as it was.

**Status.** `Designed` on 2026-11-29 from the owner's request of that day ("i want to be able to
start an agent / provider call with the llm context of a particular claude, codex or agy session
(by session id)"). Not reviewed, not implemented. Until the
[plan](../plans/2026-11-29-provider-session-context-plan.md) lands, `provider-result` refuses the
keyword below with `provider_result_keyword_invalid`, and the only way to continue a session by id
is outside a workflow (the CLIs themselves, or `prompt resume` for OMP sessions an orchestrator run
linked). Not copy-safe guidance.

**What it owns and what it consumes.** It owns the `:fork-session` operand, its per-CLI argv
mapping, its preflight diagnostics and its records. It consumes unchanged: effect identity, the
memo and resume of [evaluated execution](workflow_lisp_evaluated_execution.md); the provider
templates, executor and usage reader of [Providers](../../specs/providers.md); the read-only
native-store adapters (`orchestrator/providers/native_store.py`) for one lookup; the keyword path
of `:model` in [frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy).
It does not change [Agent Sessions](workflow_lisp_agent_sessions.md), whose "no cross-run import"
rule stands for agent turns.

## What Exists Today

| Surface | What it does | Takes a session id from outside the run? |
| --- | --- | --- |
| `ProviderSessionSupport` on templates (`orchestrator/providers/registry.py`) | `fresh_command` and `resume_command` with `${SESSION_ID}` on `codex`, `codex_gpt55`, `claude_unrestricted_workspace` and `agy`; plain `claude*` templates have none | No: only agent turns build a `ProviderSessionRequest` |
| `ProviderExecutor.prepare_invocation` (`providers/executor.py`) | Picks `resume_command` for `ProviderSessionMode.RESUME`, substitutes `${SESSION_ID}`, then checks that stdout names the same session (`_expected_session_id`) | Mechanism only; RESUME appends to the named session |
| Agent Sessions (`workflow/evaluated/agent_turns.py`, `agent_sessions.py`) | First turn FRESH, later turns RESUME on the locator committed by the predecessor; before each append the native head must equal the committed position (`agent_session_diverged`) | No: locators are runtime-owned; the design forbids importing another conversation |
| Native-store adapters (`providers/native_store.py`, `native_store_claude.py`) | Read-only `locate(id)`, `head`, `completed_turn` over `~/.claude/projects/**/<id>.jsonl` and `~/.codex/sessions/**/*<id>.jsonl` (or `CLAUDE_CONFIG_DIR` / `CODEX_HOME`); no agy adapter | Reads any session by id, but only agent turns call it |
| `prompt resume ID [--in-place]` (`orchestrator/prompt_resume.py`) | Interactive TTY fork (`--fork`) or in-place resume of an OMP session linked to a run visit | Yes, but OMP only, interactive, not a workflow step |
| `:session-artifact`, `:context`, `:capture-context` | Parsed by the frontend; refused by evaluated admission (`closed/effects.py`); portable context is `Retired` in the [capability matrix](../capability_status_matrix.md) | Retired |

So the executor can already put a session id into a CLI's argv, and the runtime can already find
a session file by id. What is missing is a way for an author to name a session, and a mode that
forks rather than appends.

## What The CLIs Offer

Help text read on 2026-11-29 from the installed CLIs; no call reached a model.

| CLI (version) | Exact help lines | Settled by help | To be verified by a stand-in or a live probe |
| --- | --- | --- | --- |
| Claude Code `2.1.332` | `-r, --resume [value]  Resume a conversation by session ID or name, or pick from a list`; `--fork-session  When resuming, create a new session ID instead of reusing the original (use with --resume or --continue)`; `--session-id <uuid>  Use a specific session ID for the conversation (must be a valid UUID)`; `--no-session-persistence  Don't save sessions to disk; they can't be resumed (only works with --print)`; `--system-prompt-snapshot <on\|off>` "... every later request and resume sends the record as-is" | A non-interactive fork exists: `-p --resume ID --fork-session`; the call gets a new session id | That the source file is byte-identical afterwards; whether a session made in another directory resumes (`-c` says "in the current directory", `--resume` says nothing); whether stream-json stdout replays earlier turns; whether a session open in an interactive window can be forked; whether `--model` may differ from the source's |
| Codex `codex-cli 0.172.0` | `codex exec fork`: `Fork a previous session by id into a new session`, `Usage: codex exec fork [OPTIONS] <SESSION_ID> [PROMPT]`, `[PROMPT] Optional prompt to send after forking. If '-' is used, read from stdin`, `--ephemeral  Run without persisting session files to disk`, `--json`, `-m`, `-c`, `--dangerously-bypass-approvals-and-sandbox`, `--skip-git-repo-check`; `codex exec resume`: `[SESSION_ID] Conversation/session id (UUID) or thread name. UUIDs take precedence`, `--all  Show all sessions (disables cwd filtering)` | A non-interactive fork exists and creates a new session; `exec resume` appends | That the source rollout is unchanged; that `exec fork` reads the prompt from stdin without `-`; whether cwd filtering applies to an explicit id; the new `thread_id` in `--json` |
| Antigravity `agy 1.5.20` | `--conversation  Resume a previous conversation by ID` (aliases `-r`, `--resume`); `-c, --continue  Continue the most recent conversation`; `agy conversations` has `list`, `clean`, `compact`, no fork | No fork: a call by id appends to the conversation | Whether a conversation is bound to a project or workspace (`--project`, `--new-project`); what the stream reports for an unknown id |

Account and home: every CLI reads its sessions from the home it is given (`~/.claude`,
`~/.codex`, `~/.gemini/antigravity-cli`, or `CLAUDE_CONFIG_DIR` / `CODEX_HOME`) under the
subscription login of that home, so a session of another account or another home is simply not
found.

## Decisions

### D1. Surface: one optional operand on `provider-result`

```lisp
(defworkflow review-in-context ((source_session String) (task String)) -> Review
  (provider-result providers.review
    :prompt prompts.review :inputs (task)
    :fork-session source_session
    :returns Review))
```

Run with `providers.json` `{"providers.review": "claude_metered"}` and
`orchestrator run main.orc ... --input source_session=<uuid> --input task="..."`.

`:fork-session` takes a `String` from the same inline-lowerable subset as `:model` (a literal, a
name or a field, no effect), so it may be a workflow input. It travels the path of `:model`
through elaboration, typing, the closed node's `policy` (as `fork_session`) and the independent
closed-program checker. It is refused on an agent turn (`agent_turn_option_unsupported`, the
existing code) and with `:delivery phased` (`provider_result_fork_session_phased_unsupported`),
since both have their own launch protocols.

Rejected: a new form (`provider-fork`) duplicates every `provider-result` rule for one argv
difference; an `agent` option first (see D5); a `:session` operand on templates or
`providers.json` (a session is a per-call input, not provider configuration).

### D2. Fork, never append

The call forks: the source session is not modified by the run. Per CLI, the runtime changes only
the argv of the call's own template, from one table beside `_TRANSPORTS` in `registry.py`:

| Template CLI (`command[0]`) | argv change | Native store used by the preflight |
| --- | --- | --- |
| `claude` (every `claude*` built-in, their `_metered` variants, a workflow template whose command starts with `claude`) | append `--resume ${SESSION_ID} --fork-session` | Claude (`projects/**/<id>.jsonl`) |
| `codex` with `command[1] == "exec"` | insert `fork ${SESSION_ID}` after `exec` | Codex (`sessions/**/*<id>.jsonl`) |
| `agy`, `gemini`, `omp*`, anything else | none: refused before launch with `provider_session_fork_unsupported` | none |

`${SESSION_ID}` is filled by the executor's existing substitution. The invocation carries no
`ProviderSessionRequest`, so stdout parsing, usage reading, result delivery and failure handling
are those of the plain or metered template, unchanged; the session-identity checks keyed on a
session request (which would expect stdout to name the source id) do not apply to a fork.

agy can only append. Appending would put the run's prompt and the reply into the owner's
conversation, and a retry after a failure would append again. The design refuses it; an explicit
opt-in is owner question Q1.

Rejected: a `fork_command` field on `ProviderSessionSupport` (the plain `claude` and `claude_metered`
templates have no session support, and a session request pulls in the executor's
session-identity checks); a new `ProviderSessionMode.FORK` (same reason); copying a session file to fork it
ourselves (that copies a transcript, and the CLIs' file formats are not ours).

### D3. Identity, records and resume

- **Identity.** `fork_session` is one key of the node's `policy`, so the session id enters the
  existing `policy` part of the resolved-input digest. The provider is already part of the
  identity through the template. The transcript, its hash and the source's head position are
  not inputs: the context is a hidden input (see D4, Experiments). A program without the keyword
  builds the same closed program and digests as before.
- **Records.** The source id appears where every operand value appears: in the closed program if
  it is a literal, in the run's inputs if it is a workflow input. The attempt directory keeps what
  every provider attempt keeps (`prompt.txt` with the run's prompt only, `stdout.txt`,
  `stderr.txt`, `usage.json`, `result.json`); a metered template's stdout names the fork's new
  session id. Nothing reads the transcript into a record. Whether a CLI's stdout replays earlier
  turns is an open item of probes P1 and P2; if one does, the template's stdout would hold
  transcript text and the plan stops at that gate.
- **`resume` after the step committed.** The memo hit is decided before any preflight, so the
  committed result is reused without opening, or needing, the source session.
- **`resume` after a failed or interrupted attempt.** The next attempt forks the source again as
  it is then (the owner may have added turns). Each attempt leaves its own forked session in the
  provider's home; nothing deletes them.

### D4. Preflight, isolation and safety

Before `started` (a refusal writes no memo row and the run stays resumable), next to the spend
cap check in `runtime.prepare_effect`:

| Condition | Diagnostic |
| --- | --- |
| The id is not `[A-Za-z0-9][A-Za-z0-9_-]*` (so it can never be read as a flag) | `provider_session_id_invalid` |
| The template's CLI cannot fork (D2) | `provider_session_fork_unsupported` |
| The CLI's native store has no session with that id: unknown id, a session of the other provider, another account, another `CLAUDE_CONFIG_DIR` / `CODEX_HOME`, or a run with a private home | `provider_session_not_found`, naming the CLI and the home searched |
| More than one file matches | `provider_session_ambiguous` |
| (Claude, only if probe P1 shows `--resume` cannot cross directories) the session's project directory is not the launch directory's | `provider_session_cwd_mismatch` |

The lookup is the adapter's existing `locate` (a filename glob for Claude; for Codex it also parses the
matching file to confirm the id in its header). It reads nothing into the run.

- **Homes.** Ordinary runs launch providers with the default homes (Agent Sessions D7), so an
  owner's session is visible to the call as it is to the owner. A run, kit or test with a private
  home cannot see it and gets `provider_session_not_found`; nothing is copied or linked into a
  private home, and no credential file is touched.
- **What the call can do.** The fork runs with the template's own flags (permissions, sandbox,
  model, effort) in the run's workspace. It inherits the source conversation, including Claude's
  recorded system prompt (`--system-prompt-snapshot` on by default), so instructions from the
  owner's session can conflict with the run's prompt; the typed result is still validated as for
  any call.
- **Tests** use stand-in `claude` and `codex` on `closed_path(...)` with `CLAUDE_CONFIG_DIR` and
  `CODEX_HOME` set to seeded temporary homes; no test reaches a real CLI or a real home.
- **Experiments.** A session's context is an input the memo cannot see or freeze. An experiment
  arm may not use `:fork-session` unless its plan declares the source sessions (provider, id,
  how they were made) and states how arms get equal context; the default experiment kits use
  private homes, where the call is refused anyway.

### D5. Agents: a later slice, not this one

`(agent providers.claude :fork-session id)` (the first turn forks, later turns continue the fork)
is the natural second step, but it needs the native-store adapter to recognize a completed turn
after a copied history and to read sessions the owner made interactively (background tasks,
notifications, compaction). The adapter that work depends on is being changed by another session
(task notifications and resume clean-up rows in `native_store_claude.py`). Slice 2 is owner
question Q2 and waits for that work and for probe evidence on owner-made sessions.

### D6. Metering

Nothing changes in the usage reader or the price table. The inherited context is billed by the
provider and reported as it is: as cache reads when the provider's prompt cache still holds the
prefix, otherwise as cache writes or input for the whole context, on every forked call. A plain
template records `unknown`, so under `--max-cost-usd` the call is refused as unmetered (existing
rule); use a `_metered` template. The cap is checked before each call, not during one, so one
fork of a long session can overshoot it. `report`'s ordinary rates understate long-context
requests (existing limit), which a fork of a long session is likely to be.

## What This Makes Harder Later

- A session is a raw `String`. A typed session value (for example returning the fork's id so a
  later call can continue it) would be a new type beside this operand, which would stay as a
  compatibility path.
- Replay is weaker for these steps: an uncommitted step forks whatever the source holds at the
  time, and no record can show what the context was. An experiment cannot freeze it.
- The argv table ties forking to two CLIs' flag spellings; a CLI that renames `--fork-session` or
  `exec fork` breaks forks for every template of that CLI at once (the stand-in tests pin the
  shape; the probes pin the behavior).
- The preflight depends on each CLI's session-store layout through the adapters; a layout change
  fails closed (`provider_session_not_found`).

## Out Of Scope

Appending to a source session (owner question Q1), agent seeding (D5), exporting a context from
one provider into another, summarizing or editing a session, agy forks, OMP (served by
`prompt resume`), the typed Python frontend, copying sessions into private homes, showing the
source id in `report` or the dashboard, and interactive sessions.

## Spec Impact

In the change that lands the code: [Providers](../../specs/providers.md) (a section on forked
calls: argv per CLI, preflight codes, records, metering), the keyword set of
[frontend specification §22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy),
the [drafting guide](../lisp_workflow_drafting_guide.md#8-structured-provider-results), a
[capability matrix](../capability_status_matrix.md) row and a
[versioning](../../specs/versioning.md) entry under "Source admitted without a new target"
(source refused before; no closed program, digest or effect identity of compiling source moves).
