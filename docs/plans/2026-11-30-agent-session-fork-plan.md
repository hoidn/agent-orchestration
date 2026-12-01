# Agents From An Existing Session: Plan

**What this page is.** The implementation plan for the [design](../design/agent_session_fork.md):
`(agent p :fork-session ID)` makes an Agent Session whose first turn forks a Claude Code or Codex
session named by its id and whose later turns continue the fork. It owns the order of work, the tests,
the documents that change, the live probe and its ledger. The design owns the behaviour. Status:
written 2026-11-30 and revised the same day after an independent review ("accept after fixes",
every finding accepted by the coordinator; the [ledger](#ledger) has the rulings); nothing built, no spend. Not copy-safe guidance.

## Prerequisites

- **The in-progress native-store work is committed.** On 2026-11-30 another session has uncommitted
  edits in the main checkout to `orchestrator/providers/native_store.py`, `native_store_claude.py`,
  `tests/agent_session_shims.py`, `tests/test_provider_native_store.py`, `specs/providers.md`,
  `specs/cli.md`, `docs/design/workflow_lisp_agent_sessions.md` and
  `docs/design/workflow_lisp_provider_context_values.md` (SDK task-notification segments and resume
  clean-up chains in the Claude walk). T1's shim and store tests and T3's store change start from
  that work as committed; slice 1's plan already names it a prerequisite of slice 2.
- **The design is accepted.** One independent review, "accept after fixes" (2026-11-30); its fixes
  are applied, including D8, the amendment to Agent Sessions.

## Owner Questions

| # | Question | Default |
| --- | --- | --- |
| Q1 | A forked agent runs under the source's recorded Claude system prompt (snapshot `on`), as a forked call does. Keep it? | Yes, as slice 1 D2: it is part of "the context of session X", grants nothing, and each turn's typed result is validated. The alternative, `--system-prompt-snapshot off` on the first turn of an agent only, would make agents and calls differ. Coordinator's ruling: default stands |
| Q2 | Keep abandoned forks (one per bootstrap) in the provider's home? | Yes, as slice 1 Q4. Coordinator's ruling: default stands |
| Q3 | Allow `:fork-session` on an agent constructed inside a loop (one fork per activation, each paying the whole context)? | Yes; the guide warns of the cost, as slice 1 D7 does for a parallel map of forks. Coordinator's ruling: default stands |
| Q4 | If probe turn 1 is unbound, may the coordinator print the row types and key names of the probe's fork file? | Yes, row types and key names only, never text or values. The fork file copies a probe-made seed, but that seed's transcript may carry the owner's injected global instructions (Claude Code delivers `CLAUDE.md` in the first user message), so nothing more is ever printed. Coordinator's ruling: default stands |
| Q5 | Where are the probe's answers recorded? | This plan's ledger, the capability matrix row and the Agent Sessions pointer line. The historical [PQ-1a record](../reports/2026-10-14-agent-sessions-pq1a-qualification.md) is not appended to (coordinator's ruling) |

## Approach

The operand follows `agent`'s `:model` through the frontend and the checker into the allocation's
`policy`. The first turn launches the agent's fresh command with slice 1's fork fragment, through a
FRESH request plus `fork_session`; later turns drop the key and resume the fork. The native-store
adapters read a fork from its origin, the first line of the run's first turn, and never decode the
copied history before it. Slice 1's preflight runs at allocation and at the first turn. One new
post-launch code, `agent_fork_appended_source`. No new module. What it makes harder later is in the
[design](../design/agent_session_fork.md#what-this-makes-harder-later).

## Footprint

About 200 production lines in 18 existing files, about 620 test lines (one new test file, additions to
the shim and to the native-store tests), about 130 documentation lines. Revised after review from 150
and 520: the Claude allowlist, the bounded Codex walk, the guards in the in-progress walk, the source
checks at every locator call, the source scan before a bootstrap.

| File | Change | Lines |
| --- | --- | --- |
| `workflow_lisp/agent_forms.py` | `:fork-session` in `_AGENT_KEYWORDS`; the perform's keyword args | 4 |
| `workflow_lisp/expressions.py`, `expression_traversal.py`, `functions.py` | `AgentExpr.fork_session`; child list; normalization | 5 |
| `workflow_lisp/typecheck_agents.py` | the inline-`String` check of `model`/`effort` covers `fork_session` | 3 |
| `workflow_lisp/closed/preparation_check.py`, the closed `agent` node builder (`closed/effects.py` or `agent_effects.py`) | `fork_session` allowed on an `agent` perform and kept as a policy key | 3 |
| `contracts/closed_program/check_agents.py` | `agent` policy may pin `fork_session` (inline `String`, like `model`) | 2 |
| `providers/registry.py` | `fork_store(template, command=None)` judges the command it is given | 4 |
| `providers/executor.py` | `_build_command` takes `fork_session` before a FRESH request's empty id; `fork_session` beside a RESUME request refused (`provider_session_fork_unsupported`); `session_preflight` and `session_source` take `agent=True` to judge `session_support.fresh_command` | 10 |
| `providers/native_store.py` | `_read_jsonl(path, origin)` (line 1 and lines at or after `origin` decoded); `fork_origin` for both adapters: Claude candidates by marker bytes with the `queue-operation`/promptless `attachment` allowlist, Codex backward walk with its stop rule and 16-line bound; `origin` on `head` and `completed_turn`; `prior_final_id` seeded with the origin row's outside parent and the `by_id` lookups of `_claude_follows`, `_claude_turns` and `_claude_resume_cleanup` guarded (as that code stands after the in-progress work); `_Codex._may_hold` decodes line 1 only | 75 |
| `workflow/evaluated/runtime.py` | `_check_session_source` also for an `agent` allocation | 4 |
| `workflow/evaluated/providers.py` | `launch_provider` passes `agent=True` to `session_source` for a launch with a FRESH request | 2 |
| `workflow/evaluated/agent_sessions.py` | `Receipt.origin` (default None, serialized only when set); no new mode | 5 |
| `workflow/evaluated/agent_turns.py` | first turn keeps `fork_session`, later turns drop it; first-turn preflight and the ASCII marker refusal; FRESH + fork launch; `fork_origin` and origin-bound `completed_turn`; the source check before `_head_or_refuse`, `_verify_completion` and `_head_unchanged`; `agent_fork_appended_source`; origin into receipt and proof | 40 |
| `workflow/evaluated/agent_turn_recovery.py` | the source check before `_native_facts`; `_native_facts` with the origin (receipt, or `fork_origin` for a pending first turn); before a no-locator bootstrap, the scan of the source past `session_source.json`'s size; missing evidence `memo_inconsistent`; refusals without bootstrap | 25 |
| `workflow/evaluated/memo_reducer_agents.py` | proof `origin` admitted iff the allocation has `fork_session`, equal to the predecessor's; a proof `locator` equal to `fork_session` refused | 12 |
| `cli/recovery.py` | recovery lines for `agent_fork_appended_source` | 5 |
| `tests/agent_session_shims.py` | Claude and Codex stand-ins honour a fork: a new id, a copied prefix with decoys, then the turn; modes `fork-ignored` (append to the source, naming it), `fork-ignored-silent` (append to the source, stdout cut before any session id) and `external-append` | 35 |
| `tests/test_provider_native_store.py` | origin unit tests (T1 item 9) | 120 |
| `tests/test_agent_fork_session.py` (new) | T1 items 1 to 8, 10 and 11 | 465 |

Deliberately not changed: `providers/usage.py` (`_has_history` already reads a fork as a launch with
history), the agent-turn coordinator classes and `invalidate` (D6 needs nothing new),
`orchestrator/py/emit.py`.

## Tasks

Tests first: T1 writes every test and sees each fail for the expected reason; T2 to T4 make them pass.
Stand-in `claude` and `codex` on `closed_path(...)` from `tests/agent_session_shims.py`; an autouse
fixture sets `CLAUDE_CONFIG_DIR` and `CODEX_HOME` to seeded temporary homes, so no test reads a real
home or reaches a real CLI. No test asserts prompt text. Subagent briefs say: no `git stash` (a WIP
commit instead), `mkdir -m 700` for a basetemp, pathspec commits.

### T1. Tests (6 h)

Seeded sources hold rows the adapters do not bind (a sidechain, an open last turn, task
notifications, a non-text content block, a line that is not JSON), so a test passes only if nothing
before the origin is decoded.

1. Compile: `:fork-session` on `agent` as a literal and as a workflow input; the closed `agent`
   node's `policy` holds `fork_session`; the checker accepts it. A program without it builds the same
   closed program and digests as the base commit.
2. Compile refusals by code: a non-`String` or effectful operand (slice 1's codes);
   `:continue-session` on `agent` (`agent_keyword_invalid`); `:fork-session` on an agent turn
   (`agent_turn_option_unsupported`, unchanged); a hand-edited closed `agent` node with another
   policy key (checker, `effect_shape`).
3. Preflight refusals before `started` (no memo row), at allocation, by code: a non-UUID id
   (`provider_session_id_invalid`); an unknown id and a Codex id given to a Claude agent
   (`provider_session_not_found`, naming the home); a seeded duplicate (`provider_session_ambiguous`);
   an `agy` agent and a Codex workflow template whose `fresh_command` carries `-s read-only`
   (`provider_session_fork_unsupported`). After seeding the source, `resume` completes the run. The
   source deleted after allocation and before the first turn: refused at the first turn with
   `provider_session_not_found`.
4. Clean run, Claude: two turns. Turn 1's argv is the fresh command plus `--resume SRC --fork-session`;
   turn 2's is the resume command on the fork's id, without `--fork-session`. The source is
   byte-identical. Both turns commit; both proofs carry the same `origin`; turn 1's attempt has
   `session_source.json`, turn 2's has none; turn 1's `usage.json` is read as a launch with history.
5. Clean run, Codex: turn 1 `codex exec fork SRC ... -` with the prompt on stdin; turn 2
   `codex exec resume FORK ...`. The seeded fork prefix holds the source's `session_meta` and events
   naming the source thread; both turns bind. Turn 1's usage is the upper bound
   (`includes_session_history`); turn 2's uses turn 1's stdout as baseline.
6. Reuse: after the run, delete the source and the fork; `resume` reuses both results and calls no
   stand-in.
7. Recovery of the forked first turn: (a) a failure before `launching`: the next attempt forks again;
   (b) kill after the stand-in completed and wrote its result, before the commit: `resume` commits
   the same attempt from the store, with no second launch; (c) an invalid typed result: `resume`
   bootstraps (`agent_bootstrap_restarted`), a second fork, the first marked abandoned and never
   adopted; (d) stand-in mode `fork-ignored`: turn 1 fails `agent_fork_appended_source`, and `resume`
   refuses again with no second launch (the stand-in's request log has one entry); (e) mode
   `fork-ignored-silent`: no locator, the source scan past the recorded size finds the marker,
   `agent_fork_appended_source`, no bootstrap; (f) the same mode with the source deleted before
   `resume`: `agent_turn_unresolved`, no bootstrap; (g) a receipt past `intent` whose
   `session_source.json` was removed: `memo_inconsistent`; (h) a run root outside the workspace under
   a non-ASCII path: the forked first turn refused before `started`
   (`provider_session_fork_unsupported`).
8. Later turns and invalidation: (a) mode `external-append` between turn 1 and turn 2: turn 2 refused
   `agent_session_diverged` before dispatch; (b) `invalidate` of a step before the committed forked
   turn: `invalidate_coordinator_committed`; (c) an edited program that changes the source after
   turn 1 committed: plan refused with the same code; before any turn committed: accepted, and the
   first turn forks the new source.
9. Store units (`tests/test_provider_native_store.py`): `fork_origin` finds the marker line, and for
   Codex its `task_started`; `head` and `completed_turn` with `origin` bind across a prefix of
   malformed lines; the marker also present in the prefix makes the turn unbound; a Claude origin row
   whose parent is inside the region is refused; `origin=None` keeps today's results on every
   existing fixture; Codex `locate` succeeds on a file whose later lines are malformed. Claude: a
   `queue-operation` row and a promptless `attachment` holding the marker before the origin bind; a
   copied `user` or `assistant` row holding it leaves the turn unbound. Codex: the walk binds at 16
   lines and fails at 17, and fails at a `task_complete`, a `session_meta`, another `thread_id` or a
   second `turn_id`. A forked first turn that launches a background `Bash` and receives its
   task-notification segment binds, with the notification's launch inside the region, and a
   notification whose launch lies only before the origin does not join.
10. Reducer: a proof with `origin` for an agent without `fork_session`, an `origin` differing
    from the predecessor's, and a `locator` equal to `fork_session` are `memo_inconsistent`.
11. Never the source: with a hand-edited receipt or predecessor proof naming the source id, each of
    `_head_or_refuse`, `_verify_completion`, `_head_unchanged` and `_native_facts` refuses before any
    adapter call (a counting adapter records none); `prepare_invocation` with `fork_session` and a
    RESUME request is refused.

Run `pytest --collect-only` on the new and changed test modules.

### T2. Frontend and checker (2 h, parallel with T3)

The frontend and checker rows of the footprint. Passes T1 items 1 and 2.

### T3. Providers and native store (5 h, parallel with T2, after the prerequisite)

`registry.py`, `executor.py`, `native_store.py`. Passes T1 item 9 and the preflight half of item 3.

### T4. Runtime (5 h, after T2 and T3)

`runtime.py`, `agent_sessions.py`, `agent_turns.py`, `agent_turn_recovery.py`,
`memo_reducer_agents.py`, `cli/recovery.py`. Passes T1 items 3 to 8, 10 and 11. Also writes the probe
program `experiments/provider_session_probe/agent_fork.orc` (inputs `source_session`, `model`; an agent
on `providers.probe` with `:fork-session source_session`; turn 1 returns `Recall`, the remembered
word; turn 2 asks for the word given in the previous answer and returns `Recall`; inline `defprompt`s,
module named for its file, no `:returns`, modelled on `fork.orc`) and the extern files
`claude_agent.json` (`{"providers.probe": "claude_unrestricted_workspace"}`) and `codex_agent.json`
(`{"providers.probe": "codex"}`); both pairs must compile. Nothing runs.

### T5. Documents (2 h, after the probe)

The design's Spec Impact list: [Providers](../../specs/providers.md) (agents paragraph and the
native-store origin reading), [CLI](../../specs/cli.md) (the new code), the frontend specification's
agent keyword list, the [drafting guide](../lisp_workflow_drafting_guide.md) recipe (bind the agent
to `claude_unrestricted_workspace` or `codex`, the cost of a long source, the experiment rule), the
[capability matrix](../capability_status_matrix.md) row, [versioning](../../specs/versioning.md),
the design's status line and its rows in the [design README](../design/README.md) and the
[index](../index.md), and the Agent Sessions pointer line (Q5). `python scripts/check_doc_links.py <changed files>`.

### T6. Verification and review (2 h)

Narrow selectors first: the new file; `tests/test_provider_native_store.py`;
`tests/test_provider_fork_session.py`; the agent-session modules
(`test_workflow_evaluated_agent_turns.py`, `test_workflow_evaluated_agent_turn_recovery.py`,
`test_agent_session_transport.py`, `test_workflow_lisp_agent_turn_admission.py`); the closed-program
checker, invalidate and edit-resume modules. Then `scripts/invariants/inv.sh` for the base and the tip
into two directories: `digests.json` byte-identical; `compile.json` equal to the base file plus the
probe program's rows. Then `pytest -q -n 16 --dist=worksteal --sample 10`, and the whole suite before
merging to `main`.

End to end: T1 items 4 to 8 drive the public `orchestrator run`, `resume` and `invalidate` with
stand-ins; the probe runs the same program against the real CLIs. One independent review of the diff
by a reviewer who wrote none of it.

Total: about 22 hours (T1 6, T2 2, T3 5, T4 5, T5 2, T6 2), plus the probe (about 1 hour of the
coordinator's time).

## Order And Collisions

Prerequisite, then T1, then T2 and T3 in parallel (disjoint files), then T4, then the probe on T4's
branch, then T5 and T6, then merge.

- T3 rewrites the reading entry points of `native_store.py` that the in-progress work also changes;
  it starts from that work committed, never from the main checkout's working tree.
- T1 edits `tests/agent_session_shims.py`, also in the in-progress work; same rule.
- The [run operator visibility plan](2026-11-29-run-operator-visibility-plan.md) edits other
  functions of `executor.py` and `registry.py`; whichever lands second rebases.
- `specs/providers.md` (T5) changes the native-store bullet the in-progress work edits; T5 lands after
  that work is committed.

## Probe

Written to be approved as it stands; nothing runs before the approval is a ledger row.

- **Purpose.** Stand-ins cannot show these:
  - the layout of a real fork file under D4's origin reading (the row types before a Claude origin,
    the distance of a Codex walk);
  - a forked agent's second turn resuming the fork;
  - the source left unchanged across both turns;
  - no replay on either turn's stdout;
  - the usage of both turns: the Codex baseline rule on a forked thread is unmeasured, and so is
    whether a Codex fork's upper bound holds the source's lifetime usage.
- **What runs.** T4's branch. Each probe is one `orchestrator run` of `agent_fork.orc` (two turns,
  two calls), plus a seed run only if the slice 1 seed is gone.
- **Never `resume`.** A run that stops is not resumed: a resume would bootstrap the first turn and
  pay for a second fork. It is recorded as it stands.
- **P4 and P5 are independent.** They use different CLIs, so P5 runs even after P4 fails closed
  (coordinator's ruling). Either one failing closed stops T4's merge.
- **Sources.** Probe-made sessions only, never one of the owner's: slice 1's seeds, Claude
  `580a6c1a-cfa6-4d9e-a87e-1a4c7c8ee4c0` (word `NONCE-7Q4`) and Codex
  `01a22b1b-f8a7-7681-be7a-a149b30a2249` (word `NONCE-8K2`), if still in the store.
  - Existence is checked by filename and size only, without reading the file:
    `find ~/.claude/projects -name "$S.jsonl" -printf '%s\n'` and
    `find ~/.codex/sessions -name "*$S.jsonl" -printf '%s\n'`. Exactly one line means the seed is
    present.
  - Otherwise make a new seed with `seed.orc`, as slice 1's tranche wrote it: Claude
    `R seed.orc F --input word=NONCE-4P1 --input model=claude-haiku-5-5 --max-cost-usd 0.05` with
    `claude_unrestricted.json`; Codex the same with `codex.json`, `NONCE-6J8` and `gpt-6-luna`.
    `S` is the session id the seed's stdout names. Its one call is counted inside the probe's cap.
- **Limits.** No retry. Measure-free figures only (exit status, ids, argv, file digests, positions,
  usage); no quality claim. A call cut off by a usage limit counts as made.
- **Credentials.** Claude: the owner's subscription. Codex: the ChatGPT login (`codex login status`
  first). No API key: every command runs under
  `env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u ANTHROPIC_API_KEY -u OPENAI_API_KEY`. No `agy` call.
- **Reading.** The source digest is `sha256sum` of the one file a filename search finds, as in
  slice 1. A fork file is read only through the runtime (its proofs and diagnostics) and through the
  two layout commands below, which print row types and key names, never text or values: the seed's
  transcript may carry the owner's injected global instructions (Q4).

**Setup.** If slice 1's scratch tree is still there (`/tmp/psc-probe.i7JOkw`, with `$P/A` and the
probe files), set `P` to it and copy T4's `agent_fork.orc`, `claude_agent.json` and
`codex_agent.json` into `$P/A`. If it is gone, rebuild it as slice 1's tranche did:

```sh
T=<checkout of T4's branch>; export PYTHONPATH=$T
P=$(mktemp -d /tmp/asf-probe.XXXXXX); mkdir -m 700 $P/A
(cd $P/A && git init -q); cp $T/experiments/provider_session_probe/* $P/A/
```

`R` is `python -m orchestrator run` and `F` is `--source-root . --provider-externs-file`.

**Layout commands**, run after the run, with `O` the `origin` from turn 1's proof and `K` the path
of the fork's file found by filename (`find ~/.claude/projects -name "<fork id>.jsonl"`, or
`find ~/.codex/sessions -name "*<fork id>.jsonl"`):

```sh
python - "$K" "$O" <<'PY'
import json, sys
lines = open(sys.argv[1], "rb").read().splitlines()
origin = int(sys.argv[2])
for n in range(max(1, origin - 3), min(len(lines), origin + 20) + 1):
    row = json.loads(lines[n - 1])
    payload = row.get("payload")
    kind = payload.get("type") if isinstance(payload, dict) else None
    print(n, row.get("type"), kind, sorted(row))
PY
```

For P4 the command gives the row types at the origin and on the three lines before it. For P5 it
gives the lines from the origin to the turn's first marker line, so the walk's distance can be
checked against D4's bound of 16.

| Probe | Calls | Each run must show | Cap |
| --- | --- | --- | --- |
| **P4 Claude**: `claude-haiku-5-5`, effort `low`, template `claude_unrestricted_workspace` | 0 or 1 seed; then `R agent_fork.orc F claude_agent.json --input source_session=$S --input model=claude-haiku-5-5 --max-cost-usd 0.10` in `$P/A` | Exit 0. Both turns committed with the seed's word. Turn 1's argv ends `--resume $S --fork-session`; turn 2 resumes the fork's id without `--fork-session`. The fork's id is not `$S`, and turn 2's locator is turn 1's. Both proofs carry one `origin`. The source's size and digest are unchanged after the run. `session_source.json` exists in turn 1 only. No seed row or seed prompt on either stdout. `init` shows `permissionMode` `bypassPermissions` and cwd `$P/A`. Record each `usage.json` (turn 1 read with history) and the layout command's row types at and before the origin, against D4's allowlist | 3 calls, USD 0.15 priced |
| **P5 Codex**: `gpt-6-luna`, effort `low` (Haiku cannot run under Codex), template `codex` | 0 or 1 seed; then `R agent_fork.orc F codex_agent.json --input source_session=$S --input model=gpt-6-luna --max-cost-usd 0.05` in `$P/A` | The same, with turn 1 `codex exec fork $S ... -` and turn 2 `codex exec resume <fork> ...`. Turn 1's usage is an upper bound (`includes_session_history`). Turn 2's usage is recorded as an answer: its own figure, or `baseline_above_total`. The walk distance comes from the layout command. **Usage comparison:** turn 1's recorded figures against the seed's in slice 1's ledger (P2b call 1: input 8,240, output 407, cache read 49,408; its fork, call 2: input 16,683, output 654, cache read 80,640). Figures at least the seed's plus a turn's own mean that the upper bound holds the source's lifetime usage; design D3 then states what the spend cap does with it | 3 calls, USD 0.10 priced |

Total: at most 6 calls, USD 0.25 priced.

**Fail-closed branches.** A probe stops, T4 does not merge, and the plan returns to the design on
any of these:
- the source digest changed;
- the fork's id equals the source's;
- turn 1 is unbound for a native-store reason (the real layout differs from D4's assumption,
  including a row type before a Claude origin that the allowlist does not name, or a Codex walk past
  16 lines);
- either stdout repeats a seed row;
- turn 2 is refused `agent_session_diverged` on the clean run.

An ambiguous answer, a usage limit or an infrastructure failure leaves a question open. It is
reported as unanswered, not retried and not resumed.

## Risks

- Every turn of a forked agent pays for the inherited context; a long source can overshoot a spend cap
  on one turn (slice 1 D7).
- Inherited instructions, and on Claude the recorded system prompt, pull on every turn, not one;
  validation catches a malformed result, not a biased one.
- Compaction inside a fork can leave a turn unbound (design D4).
- The origin rule depends on each CLI writing the run's turns after the copied history, in an
  append-only file; the probe checks one version of each.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Design and plan written by a design-and-planning subagent on `claude-opus-5-5` (Opus 5.5) as dispatched; `CLAUDE.md` names Fable for these roles. Evidence: code read at `a0dc22fe` (the worktree fast-forwarded to `main`); the main checkout's uncommitted edits to the files named under Prerequisites read with `diff` against `main`'s copies (worktree isolation refuses `git -C` on the main checkout), so the design adds a parameter to the walk they rewrite and edits none of their hunks. No model or provider call; no session transcript, credential file or `agy` store read. Not reviewed. Probe P4 and P5 proposed above; not approved; spend to date 0 |
| 2026-11-30 | **Independent review** of the design and this plan (`f1a80c59`): accept after fixes; the coordinator accepted every finding, and the same subagent (Opus 5.5) applied them after merging `main`. Major 1: a Claude origin is the first marker line that decodes as the locator's submitted user row. An earlier marker line is decoded and must be `queue-operation` or a promptless `attachment`; otherwise the turn fails closed. P4 records the row types at and before the origin. Major 2: the Codex walk back to `task_started` fails closed at a `session_meta`, a `task_complete`, another `thread_id` or a second `turn_id`, or past 16 lines. Major 3: the source check runs before every adapter call that takes a locator (`_head_or_refuse`, `_verify_completion`, `_head_unchanged`, `_native_facts`). The reducer refuses a proof whose locator is the source. Before a no-locator bootstrap, the source past `session_source.json`'s size is scanned bytewise for the marker; what that file records, and when it is written, is stated in D3. Major 4: the outside-parent root is specified against the in-progress Claude walk: `prior_final_id` seeded, `_claude_follows`' `by_id[current]` guarded, the `_claude_turns`/`_claude_resume_cleanup` lookups checked; a task-notification test added; the `native_store.py` estimate went from 50 to 75. Minors: `fork_session` refused beside a RESUME request; receipt mode `fork` dropped; `fresh_command` threaded through the launch-time `session_source`; the marker is ASCII-only, without `"` or `\` (one encoding under any JSON serialiser), and a non-ASCII one is refused before `started`; `:continue-session` on `agent` keeps `agent_keyword_invalid` with an agents-fork-only message; Q5 decided the reviewer's way (no PQ-1a append). Q1 to Q4: defaults stand; Q4 limited to row types and key names. Probe: never `resume`; P5 runs after a P4 that fails closed; seed existence by `find -printf '%s'`; setup if the scratch tree is gone; P5 `--max-cost-usd 0.05`; P5's usage comparison with slice 1's seed figures; D3 says what the cap does on a long Codex source. Footprint: about 200 production lines in 18 files and 620 test lines (was 150 in 17 and 520); about 22 hours. No provider call; spend to date 0 |
