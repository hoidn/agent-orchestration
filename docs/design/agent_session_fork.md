# Agents From An Existing Session

**What this page is.** The design for an Agent Session whose first turn starts from the conversation
of a session the run did not create, named by its id. It is slice 2 of the owner's request of
2026-11-29 ("i want to be able to start an agent / provider call with the llm context of a particular
claude, codex or agy session (by session id)"); slice 1, [provider calls from an existing
session](provider_call_fork_session.md), is built. It amends one decision of
[Agent Sessions](workflow_lisp_agent_sessions.md) ("There is no mailbox, fleet, cross-run import,
...") and is that amendment, to be reviewed as such (slice 1, D6).

**Status.** `Designed` on 2026-11-30; revised the same day after an independent review ("accept
after fixes", every finding accepted by the coordinator); nothing built. Implemented by the
[plan](../plans/2026-11-30-agent-session-fork-plan.md), which also holds the live probe for the
coordinator to approve. Not copy-safe guidance.

**What it owns and what it consumes.** It owns `:fork-session` on `agent`, the forked first turn's
launch, the native-store reading of a forked conversation (its *origin*), one post-launch refusal and
the records these add. It consumes unchanged: slice 1's argv table (`registry.fork_argv`), its id
form, preflight and its refusal codes, its `session_source.json` evidence and its usage rule for
[launches with history](../../specs/providers.md#launches-with-history); Agent Sessions' allocation,
turns, receipts, head check, bootstrap retry, coordinator rules and invalidation; the memo and
recovery of [evaluated execution](workflow_lisp_evaluated_execution.md).

## What Exists Today

- Allocation (`evaluated/agent_sessions.py`) pins provider, `policy` (the declared `:model` and
  `:effort` operands, zipped with the closed node's `policy` keys) and `config_digest` into the
  committed `Agent` descriptor. `agent` accepts `:model` and `:effort` only (`agent_forms.py`;
  anything else is `agent_keyword_invalid`).
- A first turn launches `ProviderSessionRequest(FRESH)` and is bound by
  `completed_turn(path, after=None, marker)`. `_successor` (`providers/native_store.py`) accepts
  `after=None` only for a file holding exactly one turn. A later turn is checked by `head` against its
  predecessor's committed position before it launches (`agent_session_diverged`).
- Both adapters decode the whole session file (`_read_jsonl`). The Codex `locate` decodes every line
  of each matching file to read its header (`_Codex._may_hold`), so slice 1's preflight decodes a
  Codex source in full, although its docstring says "nothing is read".
- The launch path already keys on `policy["fork_session"]`: `prepare_invocation(fork_session=...)`
  applies `fork_argv` to whatever command it chose, `launch_provider` writes `session_source.json`,
  and `_has_history` reads usage as a launch with history. With a FRESH request the executor fills
  `${SESSION_ID}` from the request's id (None), not from `fork_session` (`executor.py`, the
  `_build_command` call); that one line must change.
- `agy` has no native-store adapter, so an agent on `agy` is refused at its first turn
  (`agent_session_unavailable`); the [usage table](../../specs/providers.md#launches-with-history)
  says "agy has no agent turns".

Another session's uncommitted work in the main checkout (2026-11-30) teaches the Claude walk SDK
task-notification segments and resume clean-up chains, changes `completed_turn` to find the root row
by `promptId`, and edits the native-completion paragraph of [Providers](../../specs/providers.md) and
the Agent Sessions architecture section. Nothing here contradicts it; D4 threads one parameter
through the walk it rewrites, so the store task lands after that work is committed.

## Decisions

### D1. Surface: `:fork-session` on `agent`

```lisp
(defworkflow review-in-context ((source_session String) (task String)) -> Verdict
  (let* ((reviewer (agent providers.reviewer :model "claude-haiku-5-5" :effort "low"
                     :fork-session source_session))
         (first (provider-result reviewer :prompt (review :task task)))
         (second (provider-result reviewer :prompt (recheck :task task :notes first.notes))))
    second))
```

The operand is slice 1's: a `String` from the inline-lowerable subset of `:model` (a literal, a name or
a field, no effect), so a workflow input works, with slice 1's typing refusals. It travels where
`agent`'s `:model` travels: `agent_forms.py`, `AgentExpr`, traversal and normalization,
`typecheck_agents.py`, the WCC perform and `preparation_check.py`, the closed `agent` node's `policy`
key `fork_session`, and the independent checker (`check_agents.py`, which allows `model`/`effort`
today).

- **Agent, not turn.** The forked conversation is the agent: the first turn forks, every later turn
  resumes the fork. `:fork-session` on an agent turn stays refused `agent_turn_option_unsupported`
  (slice 1), so the source is named once, where the conversation is made.
- **`:continue-session` on `agent`** is refused at compile time with the existing
  `agent_keyword_invalid`, whose message for this keyword says that agents fork only and offers
  `:fork-session`: append to Claude or Codex was not chosen by the owner, and `agy` has no agent
  turns (D2).
- **Reads beside slice 1.** `(provider-result p :fork-session s ...)` is one forked call;
  `(agent p :fork-session s)` is a conversation forked once and continued. Same keyword, same value,
  same preflight codes.

Rejected: the keyword on the first turn (which turn is first is decided by control flow, so a turn
carrying it in a branch or loop would need a runtime refusal when it is not first, and the source would
not be part of the agent's identity); a workflow input read implicitly (hides the source); a new form
(`agent-from-session`) that repeats every `agent` rule.

Makes harder later: a typed session value (a fork's id returned for later use) would be a new type
beside this `String` operand; an agent that forks a *run-local* agent's conversation (a branch of the
designer) is a different feature (immutable checkpoints, [Provider Context
Values](workflow_lisp_provider_context_values.md)) and gets no help from this one.

### D2. Per CLI: Claude and Codex fork; `agy` is refused

| Agent template CLI | First turn | Later turns | Refused before launch |
| --- | --- | --- | --- |
| Claude, a template with session support (`claude_unrestricted_workspace`, or a workflow template whose `session_support` uses `claude_stream_json_stdout`) | the template's `fresh_command` with `--resume SRC --fork-session` appended (`fork_argv`); the argv probe P1b ran | `resume_command` on the fork's own id, as for any agent | a Claude `fresh_command` that already names a session (`provider_session_fork_unsupported`, slice 1's check) |
| Codex, `codex exec` templates with session support (`codex`, `codex_gpt55`, the `*_unrestricted_workspace` pair) | `fresh_command` as `codex exec fork SRC <options> -`, prompt on stdin; the argv probe P2b ran | `codex exec resume FORK ...`, as for any agent | an option `codex exec fork` does not take, or a sandbox or profile by `-c` (slice 1's allowlist, now applied to `fresh_command`) |
| `agy` | none | none | `:fork-session`: `provider_session_fork_unsupported` (`agy` forks provider calls only, through its TUI's `/fork`: [provider call fork design D9](provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork); `agent` refuses `:fork-session` on `agy`); `:continue-session`: compile time, `agent_keyword_invalid` |
| A plain `claude*` template, `gemini`, OMP | none | none | `provider_session_fork_unsupported`, at allocation (D5) rather than `agent_session_unavailable` at the first turn |

The first turn carries `ProviderSessionRequest(FRESH)` plus `fork_session`: a FRESH request selects
`fresh_command` and makes no session-identity check, which a fork would fail by design (its stdout names
a new id). `prepare_invocation` refuses `fork_session` beside a RESUME request
(`provider_session_fork_unsupported`), so no later turn can fork by mistake. `registry.fork_store`
gains the command to judge, so an agent's preflight judges the `fresh_command` it will fork with, not
the template's plain `command`; the launch-time check that writes `session_source.json` passes the
same command (`launch_provider` knows the launch carries a FRESH request).

Rejected: a `ProviderSessionMode.FORK` (FRESH already selects the right command and skips the identity
check; a new mode would touch every transport switch for one argv change); appending agent turns to
the source on Claude or Codex (the owner chose fork-only; an agent appends many turns, each a write to
the owner's conversation); an `agy` agent that appends (no `agy` store reader, so no head check, no
completion binding and no recovery: none of the Agent Sessions guarantees would hold).

Makes harder later: an `agy` agent needs an `agy` store reader first, then its own amendment for
append (never-repeat per turn, D3 of slice 1, across every turn of the agent).

### D3. Identity, predecessor and usage of the forked first turn

- **Identity.** `fork_session` is a key of the allocation's `policy`. It enters the allocation's input
  digest, the committed descriptor, `config_digest` and, through the `agent` input part, every turn's
  identity. An agent without it has the same closed program, descriptor, `config_digest` and digests
  as today.
- **Only the first turn forks.** `turn_policy` merges the allocation policy into each turn's policy;
  a turn with a predecessor drops `fork_session`, so later turns resume and write no
  `session_source.json`.
- **The agent's session id** is the fork's new id, read from the first turn's stdout as for a fresh
  turn. It becomes the receipt's and the proof's `locator`; the source id stays only in the descriptor
  and in the first turn's `session_source.json`. The author names the source, never the agent's
  locator, which stays runtime-owned (Agent Sessions, "Native locator").
- **Never the source.** No adapter call that takes a locator is ever made with the source id. The
  check (`locator == descriptor.policy["fork_session"]`) runs before each such call:
  - `perform_turn` → `_head_or_refuse`, before `locate`/`head` on the predecessor proof's locator
    (later turns);
  - `perform_turn` → `_verify_completion`, before `locate`/`completed_turn` on the session id the
    first turn's stdout names;
  - `_unresolved_or_failed` → `_head_unchanged` and recovery's `_native_facts`, before
    `locate`/`head`/`completed_turn` on the receipt's locator.

  A hit fails the turn `agent_fork_appended_source` (the CLI ignored `--fork-session` and appended to
  the owner's session), kept pending like `agent_turn_unresolved`; `resume` refuses it again and never
  bootstraps, because a second launch could append again. The memo reducer also refuses a committed
  proof whose `locator` equals the allocation descriptor's `fork_session` (journal-only,
  `memo_inconsistent`), so no later turn can inherit the source as its locator. The operator's
  recovery lines say that the source session may have received the run's prompt and that a new run
  is the way on. This is the one new code.
- **A first turn without a locator** (stdout lost before it named a session) is a bootstrap
  candidate today. For a forked agent, bootstrap first reads `session_source.json`, which
  `launch_provider` writes into the attempt directory at launch, after the intent receipt and before
  the CLI starts: `cli`, `session_id`, `home`, the source file's `size` and `sha256` at that moment,
  never its path. It then locates the source and scans the bytes past the recorded `size` for the
  attempt's marker, bytewise and undecoded as the copied history is (D7). A hit is
  `agent_fork_appended_source`, with no bootstrap. A receipt past `intent` whose
  `session_source.json` is missing or unreadable is `memo_inconsistent` (missing required evidence,
  never permission to retry). A source that is gone, unreadable or shorter than the recorded size
  cannot be scanned: the turn stays `agent_turn_unresolved`, with no bootstrap.
- **Predecessor.** The first turn has none (`proof.predecessor` null, receipt `position_before`
  null). Before launch the source is not head-checked: the preflight only locates it and checks that
  it opens (slice 1), and the fork takes the source as it is at launch, open turn or not, which is
  the CLI's business. After launch the fork file is bound by its origin (D4) with `after=None`.
- **Receipt mode.** `"fresh"`, unchanged: whether a first turn forked is read from the descriptor
  (`policy.fork_session`), which every receipt already binds through the agent identity. Recovery
  treats it as any fresh first turn: only `provider_preparation_failed` before `launching` proves
  non-dispatch, since a fork has no earlier head to compare.
- **Usage.** The first turn is a launch with history: `continued=True` (already, through
  `_has_history`) with no baseline. Claude records the launch's own `result.usage` (or the session
  total as an upper bound when a subagent ran); Codex records the thread total as an upper bound
  (`reason: "includes_session_history"`), counted by the spend cap and marked by `report`. The second
  turn's baseline is the first turn's `stdout.txt`, as for any agent, so a Codex second turn gets its
  own figure if the thread total continues across a fork exactly (to be measured, plan probe).
- **What the spend cap does on a long source.** Claude: the cap counts the first turn's own usage;
  the inherited context is paid as cache reads or writes inside it, so a long source costs more per
  turn but is not counted twice. Codex: if the forked thread's total includes the source's lifetime
  usage (slice 1 saw each fork's figures exceed its seed's; the probe compares them), the first turn's
  upper bound counts that lifetime against the cap. A capped run that forks a long Codex session can
  then be refused at its next call (`spend_cap_reached`) although little
  was spent. The author leaves headroom of at least the source's lifetime cost, or forks a short
  session.

Rejected: using the source's head as the first turn's predecessor position (it means decoding the
owner's transcript, and owner sessions hold rows the adapter does not bind, so one unsupported turn
anywhere in the history would make every forked agent unresolvable); recording the source digest as
an input part (slice 1 D4: the context is a hidden input; the digest is evidence).

Makes harder later: replay cannot show what context the agent started from, only whether the source
changed between attempts (`session_source.json` per attempt).

### D4. The fork's origin: bind only the run's own turns

A fork file holds a copy of the source history, then the run's turns. The adapters read it from an
**origin**, the first line of the run's first turn, and never decode a line of the copied history.
Lines before the origin that this run wrote are recognised by the attempt's marker, which only this
run can have written.

- **The marker** is the attempt's result path relative to the workspace, which the prompt renders.
  It is matched bytewise only when it is printable ASCII without `"` or `\`. Its bytes are then the
  same in every JSON encoding (`ensure_ascii` on or off; neither Python nor Node escapes `/`), so the
  match does not depend on how the CLI serialises. The path is built by the runtime from the run id,
  the effect digest and the attempt number. It can hold other characters only if the run root is
  outside the workspace under such a path. A forked first turn with such a marker is refused before
  `started` with `provider_session_fork_unsupported`, naming the run root.
- **Claude `fork_origin(path, marker) -> int | None`.** Candidates are the lines whose raw bytes
  contain the marker, in file order. Each candidate is decoded; lines without the marker are not. The
  origin is the first candidate that decodes as a submitted user row (`type: user`, not a tool
  result) of the locator's session carrying the marker in its text. Every earlier candidate was
  written by this run, so decoding it reads no copied history. Each must be one of these non-turn
  row types, or the turn fails closed:
  - `queue-operation`: Claude Code's queue record of a prompt taken from standard input, named in
    [Interactive Provider Calls](provider_interactive_calls.md);
  - `attachment` without `promptId`: the session-start chain `_claude_follows` already admits.

  Any other row type with the marker before the origin, including a copied history that happens to
  hold the marker, leaves the turn unbound. Probe P4 records the row types at the origin and on the
  lines just before it, so the allowlist is checked against a real fork.
- **Codex `fork_origin`.** Its first marker line is found the same way and decoded. From there it
  decodes backwards, one line at a time, to the turn's `task_started` event. It fails closed at:
  - the first decoded line that is a `session_meta` or a `task_complete`;
  - a line naming a `thread_id` other than the locator;
  - a line naming a `turn_id` other than the first one the walk saw;
  - a walk past 16 lines without a `task_started`.

  The 16-line bound is generous for the few context and message lines a turn writes before its
  prompt; the probe records the real distance. Every line the walk decodes belongs to the run's
  turn, unless it fails, and then it stops at that line.
- `head(path, origin=None)` and `completed_turn(path, *, after, prompt_marker, origin=None)` decode
  only lines at or after `origin` (Codex also its line 1, the fork's own `session_meta`, whose `id`
  must be the locator). Line numbers stay absolute, so a `NativePosition` means what it means today.
  With `origin=None` both behave exactly as today.
- **Claude, the outside parent as root.** This is specified against the Claude walk as the
  in-progress work leaves it. `_claude_turns` gains `origin`:
  - The records and `by_id` hold only lines at or after it; the origin row is the first submitted
    row (`_claude_users`). The origin row's `parentUuid` must not be in `by_id`, or the turn fails
    closed.
  - `prior_final_id` is seeded with that parent instead of None.
  - `_claude_follows` accepts the seeded parent without a `by_id` lookup: its final
    `by_id[current]` is guarded (`current == seed and current not in by_id`), so no `KeyError`
    can be raised.
  - The rewrite's other lookups never treat the seed as an in-region row. `_claude_turns` reads
    `by_id.get(prior_final_id, (0, {}))` when it tests a clean-up chain, and finds no line for the
    seed. `_claude_resume_cleanup` compares `parentUuid` with `prior_final_id` by value only. The
    task-notification group (`group`, `root`, `_claude_task_launch`) starts empty at the origin, so
    a notification can join only a launch made after the origin.
  - Every lineage, final, notification, clean-up and marker-uniqueness rule then applies inside the
    region unchanged.

  If that work lands with other lookups by id, T3 guards each the same way: an id outside the
  region is never looked up.
- Codex: the region's events must carry the fork's own `thread_id`; copied events, which name the
  source thread, and any copied `session_meta` stay outside it.
- **Where the origin is kept.** The first turn finds it with `fork_origin` after launch (and again on
  recovery of a pending first turn) and writes it to the receipt with `position_after`. Every later
  turn copies it from its predecessor's proof into its receipt before dispatch. The committed proof
  gains `origin` for a forked agent only. The memo reducer's exact proof shape admits it when, and
  only when, the allocation's descriptor has `fork_session`, and requires it equal to the
  predecessor's (journal-only, `memo_reducer_agents.py`). `Receipt` gains `origin` with default None,
  serialized only when set, so the receipts of other agents are byte-identical.
- **Failure is closed.** Any of these leaves the turn unbound:
  - no marker line, or a marker line before the origin of a type the allowlist does not name;
  - a Claude origin row whose parent is inside the region;
  - a Codex walk that stops by its rule;
  - an unsupported row after the origin;
  - a Codex layout without the fork's own `session_meta` at line 1.

  The existing first-turn rules then apply (`agent_turn_unresolved`; bootstrap on explicit `resume`,
  after D3's source scan).
- **Divergence** after the first turn is checked exactly as today, inside the region: a turn appended
  to the fork from the owner's shell moves the head, and the next turn refuses
  `agent_session_diverged`.

Rejected: the slice 1 D6 route of teaching the adapters every row an owner session can hold (the
in-progress work shows how long that list is, and an agent would still fail on the next unknown
shape); counting the source's lines to find the boundary (the copy may rewrite rows, so counts differ);
a second, empty launch to mark the boundary (a paid call and a write); recording a byte offset
instead of a line (positions are lines; one unit is enough).

Makes harder later: the adapters now have two reading modes; any later store rule (a new row type)
must hold inside a region whose first row has an outside parent. Compaction inside the fork (a long
source near its context limit) writes rows the walk may not bind; the turn is then unresolved, so the
advice of slice 1 D7 (fork a short or recently compacted session) matters more for agents.

### D5. Preflight: at allocation and again at the first turn

Slice 1's `_check_session_source` (`runtime.py`) runs, before `started`, for an `agent` allocation
whose policy has `fork_session`, and again for that agent's first turn in
`agent_turns.prepare_agent_attempt`, after the spend-cap check. Same codes, same texts, no new ones:
`provider_session_id_invalid`, `provider_session_fork_unsupported`, `provider_session_not_found`,
`provider_session_ambiguous`. A refusal writes no memo row; the run stays resumable. At launch,
`launch_provider` locates the source once more and writes `session_source.json`; a source gone by
then fails before any child is bound (slice 1). The receipt stays at `intent`, which `resume` reads as
not dispatched, so the next attempt may try again.

The allocation check fails a bad id before an earlier agent's paid turns; the first-turn check judges
the source when it is used, which may be long after allocation. A committed allocation is reused on
`resume` without a check, as any committed effect is.

Rejected: checking at the first turn only (a typo would surface after other agents' paid work);
checking at allocation only (the source can vanish in between).

### D6. Recovery, bootstrap, invalidation and edited programs

A forked first turn is a first agent turn; Agent Sessions' failure table applies with these readings:

| Boundary | Behaviour |
| --- | --- |
| Receipt `intent`, or the launch failed before `launching` | Not dispatched: the next attempt forks again (the source as it is then; slice 1 D4) |
| `launching`/`unknown`, process quiesced, a locator known | The source check (D3), then reconcile from the receipt's locator, or the stdout's: `fork_origin`, then `completed_turn(origin)`. A bound turn with an intact result commits without redispatch; otherwise bootstrap |
| `launching`/`unknown`, process quiesced, no locator | The source scan past the size in `session_source.json` (D3): a marker hit is `agent_fork_appended_source`; a source that cannot be scanned stays `agent_turn_unresolved`; otherwise bootstrap |
| Locator equals the source id | `agent_fork_appended_source`; never bootstraps |
| Completed native turn, invalid typed result | Bootstrap on explicit `resume`: the candidate fork is marked abandoned, the next attempt forks again, `agent_bootstrap_restarted` |
| Committed first turn | Reused on replay without the source or the fork; later turns resume the fork |
| Before a later turn, fork missing or advanced elsewhere | `agent_session_unavailable` / `agent_session_diverged`, as today |

Each bootstrap leaves an abandoned fork in the provider's home, as slice 1 leaves one per failed
attempt (its Q4). No step of a forked agent is `repeat: never`: the source is never written, so a
re-fork repeats paid work and workspace effects, as a fresh bootstrap does, and nothing in the owner's
conversation.

`invalidate` and `resume --accept-changes` need nothing new. A committed forked turn is a committed
agent turn, so a suffix holding it refuses `invalidate_coordinator_committed` (the edited-program plan
uses the same code); a dispatched uncommitted one refuses `invalidate_agent_session_advanced`. Changing
or removing `:fork-session` changes the allocation's inputs, which an edited-program plan may cancel
only while no turn of that agent is committed; then the next first turn forks the new source.

Rejected: `repeat: never` on the forked first turn (it would forbid the bootstrap that Agent Sessions
grants every first turn, for a write that never happens).

### D7. What is touched, and what is not

The repository's rule: the run never reads the owner's sessions under `~/.claude/projects`,
`~/.codex/sessions` or `~/.gemini/antigravity-cli` beyond what the CLI itself does on a fork.

| What | Read how | Kept |
| --- | --- | --- |
| Source, at allocation and first-turn preflight | Claude: a filename glob. Codex: a filename glob, then its first line decoded for the header `id` (the plan narrows `_Codex._may_hold` from the whole file to line 1, which also corrects slice 1) | Nothing |
| Source, at launch (`session_source.json`, written after the intent receipt, before the CLI starts) | Its bytes hashed (slice 1) | `cli`, `session_id`, `home`, `size`, `sha256`; never the path |
| Source, before bootstrapping a first turn with no locator (D3) | The bytes past the recorded `size` compared bytewise with the attempt's marker; never decoded, logged, stored or hashed | Nothing |
| Source, by the CLI | Whatever the CLI reads to fork | Not the run's |
| Fork file, before the origin (the copied history) | Bytes read and split at newlines; on the first turn and its recovery, compared bytewise with the attempt's marker; never decoded, logged, stored or hashed | Nothing |
| Fork file, lines before the origin that hold the marker (Claude) or lie between the turn's `task_started` and its first marker line (Codex) | Decoded: written by this run (D4); a Claude one must be an allowlisted non-turn row, a Codex walk stops at the first line that is not the fork's own or after 16 lines | Nothing |
| Fork file, Codex line 1 (the fork's `session_meta`) | Decoded; only `payload.id` is used. The payload may carry instruction text copied from the source; it is not kept | Nothing |
| Fork file, from the origin on (the run's own turns) | Decoded and walked, as any agent session today | Positions (turn id, line), origin line, locator |
| Attempt directory | `prompt.txt` holds the run's prompt only; `stdout.txt` the CLI's stream (P1b and P2b showed no source row repeated on stdout; the plan's probe checks a forked agent's second turn too) | As today |
| `agy` store, credential files, any session the author did not name | Never touched | — |

The Codex line-1 decode, the byte comparisons, and a decoded line that holds the marker but turns
out to be copied (the turn then fails closed) are the only contact with copied or owner content. The context reaches the model through the CLI, as in slice 1, together
with, on Claude, the source's recorded system prompt (slice 1 D2: kept, documented).

Under a template that bypasses permission prompts (`claude_unrestricted_workspace`, every built-in
Codex template) every turn of a forked agent can follow the inherited paths out of the run's
workspace (slice 1 D5); an agent has more turns to do it in. Tests run on seeded temporary homes with
stand-in CLIs on `closed_path(...)`. An experiment arm may use a forked agent only when its plan
declares the source sessions and how arms get equal context (slice 1 D5).

### D8. Amendment to Agent Sessions

The decision "There is no mailbox, fleet, cross-run import, automatic repair turn, snapshot, transcript
export or global registry" gains one exception: an agent may *start* from a session named by its id,
by fork, on Claude and Codex. Everything else in it stands: no import of a conversation into an
existing agent, no transcript export, no snapshot, no registry, and the conversation keeps one writer
(the run) from its first turn on. The Agent Sessions page carries a one-line pointer to this page.

## What This Makes Harder Later

Collected from the decisions: a typed session value beside the `String` operand (D1); an `agy` agent
(D2); replay cannot show the starting context (D3); two reading modes in the native-store adapters,
every later store rule holding inside a region whose first row has an outside parent, and compaction
inside a fork leaving a turn unresolved (D4); a CLI that renames its fork flags breaks forked agents
with forked calls (slice 1).

## Out Of Scope

Appending agent turns to an existing Claude, Codex or `agy` session; forking a run-local agent;
importing a session into an existing agent; `:fork-session` on an agent turn; an author switch for
Claude's system-prompt snapshot; copying sessions into private homes; showing the source id in
`report` or the dashboard; the typed Python frontend.

## Spec Impact

In the change that lands the code: [Providers](../../specs/providers.md) (in "Provider calls from an
existing session", a paragraph on agents: the per-CLI table of D2, the origin rule, the new code; in
the native-store bullet, the origin reading of D4, after the in-progress edit of that paragraph is
committed), the [CLI](../../specs/cli.md) diagnostics row for `agent_fork_appended_source`, the agent
keyword list of the [frontend specification](workflow_lisp_frontend_specification.md), the
[drafting guide](../lisp_workflow_drafting_guide.md) recipe, the
[capability matrix](../capability_status_matrix.md) row of slice 1, and a
[versioning](../../specs/versioning.md) entry under "Source admitted without a new target"
(`:fork-session` on `agent` was `agent_keyword_invalid`; no closed program, digest or effect identity
of compiling source moves).
