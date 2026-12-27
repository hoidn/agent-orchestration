# Live Workflow Sessions Implementation Plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Let an operator find an exact occurrence, leave a running workflow and return to its conversation without redirecting input or holding completion.

**Architecture** — Derive one navigation tree from verified evaluated history. The terminal and dashboard share selection with the editor. Only the authenticated interaction writer can admit live input.

**Tech Stack** — Python, evaluated memo reducer, Unix sockets, subprocesses, pseudoterminals, existing HTML dashboard and pytest.

**Spec** — [L2 sessions](../design/live_workflow_sessions.md) and [parent design](../superpowers/specs/2026-12-26-live-workflows-design.md#joining-leaving-and-returning).

## Global Constraints

- Task 1 can proceed independently on 2.40. Live records and attachments depend on the [L1 writer](../design/live_workflow_interaction.md).
- Preserve existing reader admission, historical bytes, ordinary batch, chat, interrupt and resume semantics. Browsing never executes source, contacts a provider or repairs a run.
- Keep dashboard navigation read-only. Selections grant no authority. Never retry unknown delivery.
- Use stand-ins with `closed_path` from `tests/agent_session_shims.py`. Collect new tests with `pytest --collect-only -q MODULE` before each narrow run. Follow [shared verification](2026-12-26-live-workflows-roadmap.md#verification) at merge and phase gates.

## Review Focus

1. A retry with the same label must keep its predecessor inspectable and unreachable for input.
2. An advanced conversation must still show the earlier exchange without exposing later turns.
3. A forged dashboard request must never acquire a second input channel.
4. Losing the launching terminal must leave independent progress and locks intact.
5. A stale native binding must discard pending input even on immediate reconnection.

---

Paths below use `E` for `orchestrator/workflow/evaluated/`, `C` for `orchestrator/cli/` and `D` for `orchestrator/dashboard/`. Each commit covers only the listed task changes.

### Task 1. Project every attempt from one prefix

**Files** — Create `E/live_sessions.py` and `tests/test_live_sessions.py`. Modify `E/views.py` and `specs/observability.md`.

**Interfaces** — Share the capture inside `load_evaluated_view`. Export `project(run: Path) -> Projection` and `resolve(run: Path, selection: str, action: str) -> Node` for CLI, dashboard and L4.

- [x] In `test_attempts_survive_retry`, run `tests/stand_in_kit.py`'s `build_kit(tmp_path, ("claude", "claude"))` with `item1` set to `fail_first:1`, `--no-chat --max-retries 1 --retry-delay 0`. Filter that activation's attempts. Reuse `_tree_bytes` from `tests/test_workflow_evaluated_invalidate.py`.

```python
assert [(n.attempt, n.status) for n in attempts] == [(1, "failed"), (2, "completed")]
assert resolve(run, attempts[0].key, "inspect") == attempts[0]
assert attempts[0].key != attempts[1].key
assert _tree_bytes(run) == before
```

- [x] Run `pytest -q tests/test_live_sessions.py`. Expect missing resolver.
- [x] Build `Projection(revision, frontier, status, nodes, sessions)` from `snapshot.entries` through `snapshot.complete_bytes`. Keep `steps` unchanged. Use `authority.program_at(start.offset)` and the `site_nodes`/`class_in` lookup illustrated in `D/source_view.py`. Link proven parents, labels, source origins, branch and iteration paths, attempts, outcomes, invalidations, agent predecessors and session order. Mark unknown relationships explicitly.
- [x] Derive opaque keys from canonical workspace, runs root, scanned directory, checked header identity, kind, revision and occurrence. Exclude unrelated frontier changes. Bind source nodes to authored expressions including unexecuted ones and link shared uses. L4 owns byte ranges, pinned digests and apply checks.
- [x] Exercise rebase and invalidation with older attempts still inspectable. Refuse absent or ambiguous keys, wrong roots and corrupt authority without fallback. Run `pytest -q tests/test_live_sessions.py tests/test_workflow_evaluated_views.py tests/test_dashboard_source_tab.py` and expect all green.
- [x] Commit `feat: project evaluated attempts for shared navigation`.

**Evidence** — The attempt reader landed in `fe663325e`. Independent review
found ambiguous handling of an older workspace. `de00f6795` rejects a wrong
directory when the checked locator or conventional layout identifies the
workspace. For an external legacy root, pass the same workspace to projection
and resolution. The narrow selector above plus
`tests/test_workflow_evaluated_lineage_readers.py` passed 126 tests. A read
of 18 retained runs matched the existing status and frontier. After the fix,
13 reader tests passed and review cleared the change. The shared 10% sample
at seed 261621 passed 2,952 with 100 skips. No live provider was used.
This step supplies inspection only.

### Task 2. Preserve the exchange at completion

**Files** — Modify `E/runtime.py`, `E/memo_reducer.py`, `E/live_sessions.py`, `tests/test_workflow_evaluated_agent_turns.py` and `specs/state.md`.

**Interfaces** — Add `exchange(run: Path, selection: str) -> Exchange` in `E/live_sessions.py`. Return sanitized text, omissions and evidence status.

- [x] In `test_historical_exchange`, adapt the four-turn `fixture` and `PLAN` to L1. Read the first designer turn after the second commits, then tamper with the attachment.

```python
assert exchange(run, first.key).text == first_exchange
attachment.write_bytes(b"substituted")
assert exchange(run, first.key).status == "corrupt"
assert turns(memo_of(root)[3], classes)["a1"]["value"] == {"text": "d1"}
```

- [x] Run `pytest -q tests/test_workflow_evaluated_agent_turns.py -k historical_exchange`. Expect missing exchange.
- [x] Before `finish_effect` appends a live provider or agent commit, freeze its bounded, sanitized exchange as owner-only `exchange.txt` through confined `WorkspaceFiles`. Validate `exchange_digest` in `_Reducer.committed` separately from coordinator proof. Preserve this binding during pending-turn recovery. Surface missing, truncated or corrupt evidence independently of result validation. Never reconstruct from a mutable session head.
- [x] Check symlink substitution, missing bytes and recovery without redispatch. Require `pytest -q tests/test_workflow_evaluated_agent_turns.py tests/test_workflow_evaluated_agent_turn_recovery.py tests/test_workflow_evaluated_memo.py` to pass.
- [x] Commit `feat: bind recorded exchanges to completed attempts`.

**Evidence** — The first historical selector lacked the exchange reader.
`d87f62707` bound private display bytes to the committed attempt. Review
reproduced four issues. `959f83376` bounded work before rendering,
resynced a staged file and its directory after a post-rename interruption,
preserved a pending start on publication failure and removed extra journal
reads for ordinary calls. The re-review approved the fixes. The turn,
recovery and memo selector passed 164 tests and 63 adjacent checks passed.
The final module collected 36 tests. All 11 historical exchange checks
passed, including tampering, unavailable native history and zero additional
dispatches on recovery. The recovery test uses the actual writer's finish
path. L1 Task 5 still owns interrupted public dispatch.

**Integration** — At `38f618b30` the combined session, interaction, turn,
memo, reader, view, resume, chat, observation and invalidation selectors
passed 388 tests. The ten-percent suite passed with 3,001 passed and
92 skipped (seed 895439). All checks used closed-path stand-ins.

### Task 3. Join through the writer and close alternate routes

**Files** — Create `C/commands/join.py` and `tests/test_live_join.py`. Modify `C/main.py`, `E/{live_sessions,live_control,providers,operator_messages,views}.py`, `D/{run_page,commands,server,terminal,projection,models}.py`, `specs/cli.md` and `specs/security.md`.

**Interfaces** — `join_command(args: Namespace) -> int` consumes Task 1 and L1's `E/live_control.py` operation `submit(run_root: Path, command: Control) -> Decision`.

- [x] In `test_retry_during_steer`, deliver one operator steer, pause the next submission, commit a sibling, then retry the target. In `test_managed_routes`, forge a Chat POST and invoke the terminal wrapper directly.

```python
assert sibling_progress_key == selected.key == dashboard_key
assert acknowledgements == [selected.key] and sibling_inputs == []
assert stale_refused and writes_to_retry == []
assert not posted_messages and not launched_terminals
```

- [x] Run `pytest -q tests/test_live_join.py`. Expect unrecognized command.
- [x] Register `join RUN [--state-dir DIR] [--select KEY]` for terminals only. Open the navigator or exact node without starting work. Show bounded activity, sensitive-output warnings, exchanges, routes, request deadlines, delivery and action exclusions at one frontier. Escape terminal controls and HTML. Render a shell-quoted join command without credentials or native locators.
- [x] Require current launch policy, adapter support and same-owner socket authentication. Join an invocation that used `--no-chat` and require `assert can_inspect and not can_write`. Recheck on resume. Submit exact-turn steers and explicit request answers. Bind revision, site, activation, attempt, generation, native turn and applicable request or tick. Keep approvals and durable input on their existing paths.
- [x] Show unopened, busy and idle leads. Enable serialized conversation after the first program commit. L1 checks scope, generation and expected predecessor again after higher-priority questions. Preserve normal costs and tool restrictions. On refusal retain focus and offer refresh. On writer loss allow inspection only.
- [x] Suppress managed legacy message queues, continuation links, direct POST and terminal attachment. Test advanced predecessors, closed scopes, unknown delivery after reconnect and unchanged replay. Verify that JSON and Markdown reports have no writable attachment commands for managed turns. Check ordinary chat still works. Expect `pytest -q tests/test_live_join.py tests/test_operator_messages.py tests/test_dashboard_{chat_tab,write_path,terminal}.py` to pass.
- [x] Commit `feat: join exact occurrences through the interaction writer`.

**Evidence** — The unrecognized command and managed routing tests failed before
`b27b24fd6`. The route selector passed 326 tests, including dashboard
POST, terminal wrapper, ordinary chat and CLI owner controls. The
146-test integration repeat passed after fixing a legacy question with
no usable answer. Review reproduced queued drafts inheriting a new lead
predecessor. `5fea75590` corrected capture and sibling ordering.
`e63c204db` closed the interval during blocked terminal output. Five
pseudoterminal cases reproduced misdelivery before those fixes.
All 16 join tests passed on repeat and the reviewer approved.
The coordinator also launched a checked lead in a quoted workspace,
detached, addressed the same lead again, inspected its earlier exchange
and replayed. Two closed-path calls used one session, and the original
value and journal stayed unchanged. An initial dashboard test and a
separate external-state test saw the generic control failure on an
answer. No indeterminate submission was retried. The focused checks and
fresh-fixture repeats passed. The dashboard scans its local workspace.

### Task 4. Separate terminal and executor lifetimes

**Files** — Modify `C/main.py`, `C/commands/{join,evaluated,run}.py`, `E/authority.py`, `tests/test_live_join.py`, `specs/cli.md` and `docs/workflow_monitoring.md`.

**Interfaces** — Add `launch_joined(args: Namespace) -> int` in `join.py`, calling the ordinary run path in a child.

- [x] In `test_disconnect_then_rejoin`, use `Pty` from `tests/test_dashboard_terminal.py` with a live-target variant of the kit's two-item workflow. Disconnect after publication, release one sibling, rejoin the other and exercise Task 3's retry race using `converse_block_fail` followed by success. Release workers and reap test processes in teardown.

```python
assert run_writer_active(run) and kit.launches("item0") == 1
rejoined.write(b"\x03")
assert rejoined.finish() == 0
assert executor_done.wait(timeout=60)
assert project(run).status == "completed"
```

- [x] Run `pytest -q tests/test_live_join.py -k disconnect_then_rejoin`. Expect unknown `--join`.
- [x] Reject nonterminals, dry runs and either explicit chat flag before spawning. Give the child its own OS session, disconnected stdin, private logs and both locks. Report errors or identity and logs over a private startup channel at `publish_run_authority`. Print rejoin instructions before attachment and on attachment failure.
- [x] Follow only a unique outer entry lead when its first program turn starts. Preserve manual focus. Test absent, ambiguous and unused leads without synthetic turns. Restore terminal settings and release input on EOF, detach, Ctrl-C or loss. Clean detach returns zero. While attached propagate executor exit.
- [x] Run `pytest -q tests/test_live_join.py tests/test_launch_and_messages.py tests/test_run_lock.py`. Require progress with a client attached and after terminal loss.
- [x] Commit `feat: detach the workflow executor from its launching navigator`.

**Evidence** — The launcher at `2408d57f7` passed the disconnect, same-terminal
rejoin, signal, streaming, preflight and exit checks. Review caught a
false focus when a worker asked a responder that had no program turn.
The regression failed before `b2b83eae3` and then passed. The writer's
reservation now proves the exact agent even on a failed first turn.
The reviewer approved, and 129 tests passed across joins, controls,
sessions and agent turns, including `test_managed_routes` with the L1
admission fix.

The first coordinator rehearsal hung because the test reader retained
a blocking descriptor on an idle terminal. The silent-child regression
and all 405 dashboard tests passed after `0e241b8e5`. With that change
integrated at `272b04fe7`, the public CLI passed launch, hangup, rejoin,
lead conversation, historical inspection and replay on the stand-in.
The [installed Pi rehearsal](2026-12-26-live-provider-compatibility.md#launched-navigator-through-pi)
also passed. Native access is separate.

### Task 5. Qualify optional adapter actions separately

**Files** — Modify `orchestrator/providers/{bundled/adapter,pi/adapter,pi/store}.py`, `E/{live_sessions,live_control,live_routing,live_interaction,agent_turns,agent_turn_recovery,memo_reducer_agents}.py`, `C/commands/join.py`, `specs/{state,providers}.md` and `docs/capability_status_matrix.md`. Create `tests/test_live_session_capabilities.py`.

**Interfaces** — `native_actions(node: Node) -> frozenset[str]` in `E/live_sessions.py` returns independently evidenced actions.

- [x] Parameterize `test_native_actions` over stand-ins, including a closed Pi file with later turns, a missing checkpoint, an agy continuation and a synthetic adapter proving an exact clone.

```python
assert native_actions(unverified) == frozenset()
assert "fork" not in native_actions(advanced)
assert "fork" in native_actions(verified_clone)
assert buffered_after_revocation == []
```

- [x] Run `pytest -q tests/test_live_session_capabilities.py`. Expect missing capability checks.
- [x] Require verified attempt and turn for viewing. Require observable boundaries and exclusive writer-mediated input for typing. Revoke and discard on handoff, disconnect, retry, turn end or writer restart. Test two clients and no completion hold. Fall back to transcript or read-only viewing.
- [x] Test an altered Pi history with matching identifiers. Before offering a fork, compare the checked source bytes with a digest recorded at completion and require an exact closed checkpoint. A missing proof, changed header, symlink or ambiguous session must refuse. Verify the clone is idle, has a new identity and retains the selected context before accepting any text. Keep confirmed input and spend separate from navigation.
- [x] Require confirmation and an exact-position clone into a distinct conversation with isolated or disabled writes for exploratory forks. Prove unchanged original, workflow outputs and replay. Record exclusions per adapter wherever proof is absent.
- [x] Require `pytest -q tests/test_live_session_capabilities.py tests/test_provider_fork_session.py tests/test_workflow_evaluated_interactive_turn.py` to pass. Stand-ins establish no live-provider qualification. Leave native entry, writable access and historical fork open individually until each has a positive installed-adapter demonstration.
- [x] Commit `feat: gate native session actions on adapter evidence`.

**Evidence** — The initial native selection tests failed on absent capability checks. `f3fce623c` and `479f0ef9d` added independent gates. Two failures in the larger check exposed early input and a timeout. After `822507dbc`, `b28883b23` and the interrupt fixes, 522 checks passed and one skipped across the three named modules, join, projection and invalidation smoke. Independent task review approved. The [installed check](2026-12-26-live-provider-compatibility.md#pi-fork-through-the-join-terminal) exercised decline and confirmation of a separate tool-free Pi 1.10.0 fork. The verified managed head, original result, worktree and replay stayed fixed. No other provider, earlier head, native view or exclusive native typing is qualified here. Recorded exchanges remain available without native access.

Independent whole-plan review found launcher checkout drift, interrupted launch and fork cleanup, stale predecessor display, missing conversation outcomes and unbounded scope history. `27de89bbe` addressed them. An isolated checkout launch and a two-turn lead under a pseudoterminal passed. The first sample exposed an uncertain reply after handoff and passed on unchanged repeat. A dropped-response test then reproduced it deterministically. `d6ae79dee` refuses an obsolete draft before transmission. The next ten-percent sample (seed 583396) passed 3,135 and skipped 99. An integration run also exposed a race in the invalid-responder test. `6bb7bf7a8` drives both valid orders, preserving the distinct receipts, refusal and no-resend checks. All 31 recovery tests passed. Re-review approved both fixes.

On Linux with Python 3.11.18, `python -m scripts.ci.checks release` at `6bb7bf7a8` passed all six distribution builds and clean installs, ten frozen release cases and the unsampled suite (30,604 passed, 1,022 skipped and two expected failures). The suite used stand-ins. See the [compatibility ledger](2026-12-26-live-provider-compatibility.md) for installed versions, failed attempts, limits and usage. This is a local verification record.

**Follow-up on the operator lock.** Two parallel timing runs exposed false refusals of a live writer. Under competing locks, a global Linux lock-table scan can omit a continuously held row. `1168e54cb` and `bc7d0f267` added and bounded a second check for the exact whole-file exclusive FLOCK on the peer's open descriptor. The peer PID, lock inode and retained run directory must still match. The fallback examines up to 4,096 descriptors and rejects incomplete or oversized candidate records (4 KiB limit). No proof means no input.

At `bc7d0f267`, 239,000 probes with 226 stable locks and 13 other writers saw 1,983 omissions from the global table. A repeat global scan found 1,750. The descriptor check and the combined predicate missed none. Independent review accepted the positive listener round trip under a forced omission, the held-but-unlocked negative and bounded reads. The 50 CLI tests passed. On Linux with Python 3.11.18, the 10% worksteal sample passed 3,050 tests with 107 skips (seed 519993). The merged timing check at `7177115e5` passed 329 cases, including the CLI, live journal, join, both timing forms, turn recovery, command lifecycle and invalidation smoke. The [timing plan](2026-12-26-live-timing-plan.md) owns the subsequent full run.
