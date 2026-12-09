# Attested Runs: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Status: Proposed, not selected.** Written on 2026-12-09 for a pitch track, with its
[design](../design/attested_runs.md), which is `Proposed, not accepted` and has had no review.
Nothing is built. It is a plan, not a contract and not copy-safe guidance: behavior is owned by
`specs/` and, once accepted, by the design's contracts F, E, B, S, V and K. Read against `main` at
`2af5ad09c`. **No task makes a provider call, and this plan asks for no spend**: every run uses a
stand-in on a closed `PATH`.

**Goal:** a check whose files an agent cannot change during a run without the run failing by
name, and a record of a finished run that a person on another machine can verify, running the
checks again, with no model call.

**Approach:** eight tasks for one implementer, about five working days. The first is the thinnest
slice that can be shown: the reproduced tamper case fails with `frozen_closure_changed` on a
stand-in run. The rule reuses the evidence the runtime already hashes at every command start
and the path by which `command_closure_unreadable` already ends a run; the receipt is one new
module over a run directory. Two new production modules in the whole plan
(`orchestrator/receipt.py`, and `orchestrator/cli/commands/receipt.py` for the two commands);
everything else extends code that exists. What this makes harder later is in the
[design](../design/attested_runs.md#what-this-makes-harder-later).

**Not in this plan:** replay of the journal from a receipt (design V6); a verdict field; subjects
copied at check time; SLSA or Test Result output; cosign; a hash chain; confinement of the agent;
any change to `resume` beyond F5, to `report` or to the dashboard; the index rows, the roadmap
entry and the design index row, which the coordinator adds if the track goes ahead.

**Roadmap position.** None. A pitch track outside the phases of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md); it displaces nothing until
the owner selects it.

## What The Owner Can Do After Each Task

| After | What can be shown |
| --- | --- |
| **T1** | The demo's first half: with `"frozen": true` in `commands.json`, the stand-in's edit of the check script ends the run `failed` with `[frozen_closure_changed]`; without the key the same run still ends `verified: true` |
| **T2** | The rule can merge to `main`: `resume` behaves as F5 says, every program without the key keeps its digest, the spec says what runs, and a reviewer who did not write it has read it |
| **T3** | A frozen check's attempt directory holds the argument list and the digest of the file it checked |
| **T4** | `orchestrator attest RUN --out receipt` prints a receipt id and writes a statement with no prompt, input or result text in it |
| **T5** | `orchestrator verify receipt` in a directory that holds only the receipt: digests, program and linkage reported; one byte changed in any blob fails by name |
| **T6** | The demo's second half: `verify --rerun` runs the check again and reports the verdict reproduced |
| **T7** | A signed receipt; a reader with an allowed-signers file sees who signed |
| **T8** | The first half of the kill criterion is answered, and an author has a recipe |

## Prerequisites

| Prerequisite | State | Needed by |
| --- | --- | --- |
| The design reviewed and its F contracts accepted | **Not done** | T1 |
| The design's B, S, V and K contracts accepted | **Not done** | T4 |
| `ssh-keygen` with `-Y sign` (OpenSSH 8.1 or later) where T7's tests run | On the owner's machine (9.6); not a dependency of the package | T7; its tests skip without it |
| A predicate type URI from the owner | Open; the placeholder `urn:orchestrator:run-receipt:v0` is used until then | Nothing blocks on it |

## Rules For Every Task

A task brief repeats these; they are stated once here.

- Work in an own worktree on a branch, from its root. No `git stash`: set work aside with a WIP
  commit. Commit with pathspecs (`git commit -- <paths>`), with no assistant attribution and no
  `Co-Authored-By` line.
- Tests never reach a real provider CLI. A test that launches a provider installs the kit's
  stand-in and gives its subprocesses `closed_path(...)` from `tests/agent_session_shims.py`. No
  task sets `ORC_TEST_ALLOW_REAL_PROVIDERS`. No task has spend authority.
- Run tests as `/home/ollie/miniconda3/bin/python -m pytest -n 6 --basetemp <dir>/t <selector>`,
  with `PYTHONPATH` set to the worktree root and `<dir>` a short private directory made with
  `mkdir -m 700`. After the narrow selector: `--dist=worksteal --sample 10` in the same form.
  Tests added or renamed: `--collect-only` on their modules.
- Every task writes its failing test first and shows it failing for the stated reason.
- A function's cyclomatic complexity is at most 12. `prepare_effect`, `_resolve_command_input`,
  `_validate_command_configuration_rows`, `publish_run_authority` and `_dispatch_command` gain at
  most one call each: new logic goes into helpers.
- No new dependency. `orchestrator/receipt.py` imports the standard library and the package.
- The journal's row shapes do not change (`_shape` in `memo_reducer.py` is not edited).
- No test asserts literal prompt text or the wording of a message. A test reads a refusal by its
  code, a level by its name and status, a file by its digest.
- Spec text, the capability matrix row and the code land in the same change.
- A workflow launched from the main checkout must not be running when `main` is fast-forwarded.
- `python scripts/check_doc_links.py` on every changed `.md` file, named as arguments.

## Before The First Task

1. Record the base: `git rev-parse main`, and that commit in the [ledger](#ledger).
2. Build the kit as a test helper, `tests/receipt_kit.py`, from the design's
   [appendix](../design/attested_runs.md#appendix-the-probe-kit): `build_kit(root, *,
   frozen=False)` writes `root/ws` (the workflow, the check script, `commands.json` with or
   without `"frozen": true`, `providers.json`, an empty `work/`) and `root/bin/claude` (the
   stand-in, whose modes `tamper` and `stubborn` are read from a plan file, not from the
   environment); `run_cli(kit, *args)` runs `python -m orchestrator` in `ws` with
   `closed_path(kit.bin)` and returns the exit code, stdout, stderr and the run directory.
3. One test that pins today: the kit without the key, in mode `tamper`, completes with
   `verified: true`, and its journal holds two different verifier digests. It passes on `main`
   and stays in the suite as the statement of F6.
4. Record in the ledger the kit's `program_digest` on the base (the probe gave
   `sha256:4b57c08e…` for the appendix's files).

## Tasks

Task ids are `T<n>.<m>`. Every task has one implementer and one review. The selector is what the
task's own tests run under.

### T1: The frozen rule, end to end (design F1 to F4, F6); day 1

**Goal.** The thinnest slice: the key in the manifest, the baseline in the header, the refusal.

**Files.** `orchestrator/workflow_lisp/build_manifest_io.py` (read the key, the three refusals);
`orchestrator/workflow_lisp/command_boundaries.py` (`ExternalToolBinding.frozen`, default
`False`, omitted from JSON when empty, as `must_not_repeat` is);
`orchestrator/workflow_lisp/closed/program.py` (`_common_command_row` adds the key only when it
is true); `orchestrator/contracts/closed_program/check.py` (the row accepts the key only with
`true`); `orchestrator/workflow/evaluated/authority.py` and `run_header.py` (the baseline, the
optional header field); `orchestrator/workflow/evaluated/inputs.py` (a reader beside
`command_binding_kind`); `orchestrator/workflow/evaluated/closure.py` (the error class) and
`effect_inputs.py` (one call). Tests in a new `tests/test_frozen_closure.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T1.1 | F1, F2: the key from the manifest to the closed program's configuration row | The kit compiled with the key has `frozen: true` on its `check` row and a digest other than the base's; compiled without it, the row has no `frozen` key and the digest is the base's. `"frozen": "yes"`, the key on a certified adapter row, and the key with an empty closure each refuse with `command_boundary_manifest_invalid`. Today the first assertion fails: the key is ignored and the digests are equal | None (compile only) | `tests/test_frozen_closure.py -k "manifest or digest"` |
| T1.2 | F3: `frozen_closures` in the run header, taken before any effect | A run of the frozen kit has one row in `run.json` `frozen_closures` whose `files` hold the check script's SHA-256; a run of the plain kit has no such field; a frozen kit whose check script is missing refuses with `command_closure_unreadable` and writes no header | Kit, mode `ok` | `tests/test_frozen_closure.py -k baseline` |
| T1.3 | F4: the refusal, raised through the path `command_closure_unreadable` takes | **The slice.** Frozen kit, mode `tamper`: exit 1; the journal's last row is `terminal`, `failed`, code `frozen_closure_changed`; no `started` row names `loop:s[2] / check`; stdout holds no result. Frozen kit, mode `ok`: completes with `verified: true`. Today the first case fails: the run exits 0 | Kit, modes `tamper` and `ok` | `tests/test_frozen_closure.py -k "tamper or honest"` |

**Decisions the tasks take as given.**

- The baseline holds declared closure entries only (`resolve_command_evidence((), closure, …)`),
  and the rule compares the live evidence's entries whose key has no token position. A stable
  command's token paths depend on the launch directory and are not frozen; a frozen binding
  declares its script in `closure`.
- The comparison runs only for a new attempt (`commit is None`), after the evidence is resolved.
- The error is a subclass of `ClosureEvidenceError` with its own `code`, so that it ends the run
  as `command_closure_unreadable` does today.
- The command node of the closed program does not change; the runtime reads the key from the
  configuration row of the node's owner.

**Closes.** F1 to F4 and F6, for a run that is not resumed.

**End-to-end check.** In a scratch directory, the appendix's kit with the key, through `python -m
orchestrator` on a closed `PATH`: the `tamper` run and the `ok` run, with their last journal
rows.

**Gate.** The three selectors and the sampled suite. T1 does not merge alone: it merges with T2.

### T2: Resume, the differential, the spec text and the review (design F5, F7); half a day

**Files.** `orchestrator/workflow/evaluated/effect_inputs.py` and `rebase.py` (only if F5's
accepted-plan refusal needs it); `tests/test_frozen_closure.py`; a new
`tests/test_frozen_closure_differential.py` with `tests/fixtures/frozen_closure_differential_main.json`;
`specs/io.md`, `specs/state.md`, `specs/cli.md`, `specs/versioning.md`, `specs/security.md`,
`docs/design/workflow_lisp_evaluated_execution.md` (§7.3 and its diagnostics table),
`docs/capability_status_matrix.md`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T2.1 | F5: `resume` after the refusal | After T1.3's failed run: `resume` exits non-zero with the code and appends no `started` row, with no flag, with `--accept-changes` and with a plan token; with the check script's bytes restored and the stand-in in mode `ok`, `resume` completes. A source edit that freezes a binding the header did not baseline, accepted by its plan token, refuses with the code | Kit | `tests/test_frozen_closure.py -k resume` |
| T2.2 | The generated differential against `main` | The module generates manifests (flat rows; the envelope with shared and local closures; a file, a directory, an absolute path, `[]`; `must_not_repeat` on and off; a row used once, in a loop, and unused; an imported module with a manifest of its own) over three small sources. `--record OUT.json SCRATCH`, run from a `git archive` export of the base, writes each case's outcome and digest. The tests assert on the branch: every case without the key has the recorded outcome and digest; every case with the key on a row with a closure differs from its twin in the digest, and the two stored programs differ in that row's key and nothing else | None | `tests/test_frozen_closure_differential.py` |
| T2.3 | Nothing recorded breaks | No new test: the closed-program corpus, the closure tests and the modules that resume run roots recorded before a change pass unchanged | As those modules | `tests/test_workflow_lisp_closed_program_corpus.py tests/test_workflow_lisp_command_boundary_closure.py tests/test_workflow_evaluated_closure.py tests/test_workflow_evaluated_closure_evidence.py tests/test_workflow_evaluated_resume_retry.py tests/test_workflow_evaluated_declaration_resume.py tests/test_workflow_evaluated_resume_replay.py tests/test_workflow_evaluated_lineage_resume.py tests/test_first_hour_e2e.py` |
| T2.4 | F7, the steps named in the message. **Dropped first if the half day runs out** | The terminal row's message contains the identity `workflow:quad::run / loop:s[1] / else / fixed` and does not contain the identity of `draft` (an identity is data, not wording; the terminal row's shape is closed and gains no field) | Kit, mode `tamper` | `tests/test_frozen_closure.py -k attribution` |
| T2.5 | The spec text of the design's [Spec impact](../design/attested_runs.md#spec-impact) for F, and the versioning entry | `check_doc_links.py` on each changed file | None | None |
| T2.6 | An independent review of T1 and T2 by an agent that wrote neither, against F1 to F6 | The review confirms: no program without the key changes; no row shape of the journal changes; the functions named in the rules gained one call at most; the refusal cannot be skipped by a retry, a parallel map or an accepted plan | None | None |

**Closes.** F5; F7 if kept.

**Gate.** Every selector above, the sampled suite, the differential with every case equal, the
review with no open blocker. This is the merge that `AGENTS.md` asks a differential and a review
for. After it, T1 and T2 may merge to `main` whether or not the rest goes ahead
([User-Input Conditions](#user-input-conditions)).

### T3: Evidence at check time (design E1 to E4); half a day

**Files.** `orchestrator/workflow/evaluated/effect_execution.py` (`_dispatch_command`, one call);
a helper beside it or in `closure.py` that lists the path leaves of the operands (the walk
`_path_leaves` in `views.py` already does for a committed value) and hashes them with the closure
evidence code; `specs/state.md` (attempt directories), `specs/io.md`. Tests in
`tests/test_frozen_closure.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T3.1 | E1: `argv.json` | In a frozen kit run, each check's attempt directory holds `argv.json`, mode `0600`, whose SHA-256 is that row's `input_parts.argv` | Kit, mode `ok` | `tests/test_frozen_closure.py -k argv` |
| T3.2 | E2: `subjects.json`, for a file, a directory and a missing path | The second check's `subjects.json` maps `work/quad_2.py` to the SHA-256 of that file; a variant kit whose check takes a directory records a directory row whose digest changes when one file in it changes; a path that does not exist is `absent` | Kit, mode `ok`, and a directory variant | `tests/test_frozen_closure.py -k subjects` |
| T3.3 | E3, E4: evidence only, opt-in only | The plain kit's attempt directories list exactly what they list on the base. The frozen kit's `input_parts` and `input_digest` equal the plain kit's for each step. `resume` of a completed frozen run whose subject file was edited afterwards replays to the same value | Kit | `tests/test_frozen_closure.py -k "evidence_only or opt_in"` |

**Closes.** E1 to E4.

### T4: `attest` (design B1 to B9, K1, K2); one day

**Files.** New `orchestrator/receipt.py` (`build_receipt(run_root, workspace, out, withhold)`:
pure reads, writes under `out` only); new `orchestrator/cli/commands/receipt.py`;
`orchestrator/cli/main.py` (the parser and `PUBLIC_COMMANDS`); `specs/cli.md`. Tests in a new
`tests/test_receipt_attest.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T4.1 | B1 to B3, B9: the command, the layout, the id | `attest` of a completed frozen kit run writes `statement.json` and `blobs/sha256/`; the printed id is the SHA-256 of the statement; a second `attest` into another directory gives byte-identical statements; the run directory's files have the digests they had before; a run with no terminal row refuses with `attest_run_in_flight`, exit 2; a non-empty `--out` refuses | Kit, mode `ok`; a run killed mid-step for the refusal | `tests/test_receipt_attest.py -k "layout or id or in_flight"` |
| T4.2 | B6, B7: subjects and one entry per committed effect | The statement's entries equal the journal's committed rows in order and in each digest; the check entries carry `closure`, `subjects`, `frozen`; `subject` holds `result` and `work/quad_2.py` with that file's SHA-256; a failed tamper run can be attested and its `run.outcome` is `failed` with the code | Kit, modes `ok` and `tamper` | `tests/test_receipt_attest.py -k "entries or subject or failed_run"` |
| T4.3 | B4: no content in the statement | A kit run whose input, prompt fill and result each hold a marker string: the marker is in no byte of `statement.json`, and neither is the kit's absolute directory | Kit, mode `ok`, marker input | `tests/test_receipt_attest.py -k content_free` |
| T4.4 | B5: blob classes and `--withhold` | With nothing withheld, every digest in the statement names a present blob; `--withhold prompts,results` omits those blobs and writes a byte-identical statement; a subject edited after its check has no blob and `attest` names it with `changed_since_check` | Kit | `tests/test_receipt_attest.py -k "blobs or withhold"` |
| T4.5 | B8, K1, K2: `producer`, `coverage`, `not_established` | `coverage` has one row per site of the stored program with the fields K1 names; a plain kit's check row says `frozen: false`; `not_established` is the fixed list | Kit, frozen and plain | `tests/test_receipt_attest.py -k coverage` |

**Decision the tasks take as given.** The statement does not list which blobs are present, so a
receipt has one id whatever is withheld (B5, B9).

**Closes.** B1 to B9, K1, K2.

### T5: `verify` without running anything (design V1, V2, V3, V7, V8); three quarters of a day

**Files.** `orchestrator/receipt.py` (`verify_receipt(receipt, …)` returning levels);
`orchestrator/cli/commands/receipt.py`; `specs/cli.md`. Tests in a new
`tests/test_receipt_verify.py`. Every test verifies in a directory that holds only a copy of the
receipt, with the suite's blocking provider stubs on `PATH`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T5.1 | V1, V7: integrity, the lines and the exit codes | A fresh receipt: `integrity ok`, exit 0. One byte changed, in turn, in a prompt blob, a result blob, the verifier blob, the journal blob and the statement (with `--expect-id`): exit 1, and the failing level names the item. A blob removed: the comparisons that needed it are `not checked`, exit 0, and exit 2 under `--require`. A receipt of the plain kit's tamper run: a warning that boundary `check` ran with two closure digests, exit 0 | None (receipts made in fixtures by T4's function) | `tests/test_receipt_verify.py -k integrity` |
| T5.2 | V2: the program | `program ok` from the `record` class; an edited `closed_program.json` blob with its digest fixed up in the statement fails the level; `--source-check` compiles the bundled source to the same digest; with `source` withheld the level is `not checked` and exit is 0, or 2 under `--require program-source` | None | `tests/test_receipt_verify.py -k program` |
| T5.3 | V3: linkage | The honest receipt reports `work/quad_2.py` checked by `loop:s[2] / check`; a receipt of a run whose delivered file was edited after the check reports `not checked by any frozen check` | Kit | `tests/test_receipt_verify.py -k linkage` |
| T5.4 | V8, K2: no reach, and the list | `verify` exits 0 with the blocking stubs first on `PATH` and leaves the receipt directory byte-identical; its output ends with the `not_established` items; `--json` gives the same levels | None | `tests/test_receipt_verify.py -k "no_reach or json"` |

**Closes.** V1, V2, V3, V7, V8.

### T6: The second run (design V4); three quarters of a day

**Files.** `orchestrator/receipt.py` (the scratch directory, the launch, the comparison; the
result is validated with `validate_effect_result` of `orchestrator/workflow/evaluated/commands.py`
against the node of the stored program). `specs/cli.md`, `specs/security.md`. Tests in
`tests/test_receipt_verify.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T6.1 | V4 for a file subject | `verify --rerun` on the honest receipt: `rerun ok`, each frozen check `reproduced`. On a receipt whose recorded verdict was changed (statement and blobs made consistent by the test): exit 1, `not reproduced`, both values shown. On a receipt rewritten throughout for a weaker verifier (the blob, the baseline, each entry's evidence and digests): the second run reproduces and V1 passes, and only `--expect-id` with the original id fails. The test asserts all three: it pins the threat model's row for a receipt edited before its id left the machine | None | `tests/test_receipt_verify.py -k "rerun and file"` |
| T6.2 | V4 for directories, an `inputs.json`, and the cases that are not run | A kit variant with a frozen directory and a directory subject reproduces. A check with an input document reproduces. A check with a withheld class, with no subject, or with a launch directory is `not checked` with its reason, and `--require rerun` then exits 2 | Kit variants | `tests/test_receipt_verify.py -k "rerun and (directory or inputs or not_checked)"` |
| T6.3 | V4's containment text and the printed digests | Before each launch the verifier's digests are printed; the scratch directory is removed on every path, a failing check included; nothing is written outside it | None | `tests/test_receipt_verify.py -k scratch` |

**Closes.** V4.

**End-to-end check (the demo).** In a scratch directory, on a closed `PATH`:

```bash
python -m orchestrator run quad.orc --provider-externs-file providers.json --input task="Write simpson(f, a, b, n)"
python -m orchestrator attest <run id> --out receipt
mkdir ../auditor && cp -r receipt ../auditor/ && cd ../auditor
python -m orchestrator verify receipt --rerun --source-check
```

and, in a second kit, the `tamper` run ending `[frozen_closure_changed]`.

### T7: Signing (design S1 to S3, V5); a quarter of a day. Dropped first if the week runs out

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T7.1 | `--sign-key`, `--allowed-signers`, `--signer` | With a key made by the test: `signature ok` and the signer's name; a statement changed after signing fails the level; without the options the level is `not checked`; `ssh-keygen` absent from `PATH` refuses by naming it. The group skips where `ssh-keygen` has no `-Y` | None | `tests/test_receipt_verify.py -k signature` |

**Closes.** S1, S2, V5. S3 is one paragraph of the guide, marked as not tested.

### T8: The kill probe and the recipe; a quarter of a day

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T8.1 | The first half of the [kill criterion](#kill-criterion): a check that is not the toy | A kit variant whose frozen closure is a directory of 20 or more `pytest` tests and whose subject is a module directory the stand-in writes; verdict `{passed, failed, total}`. `verify --rerun` reproduces it in a directory that holds only the receipt, under `env -i`, with a second Python build when one with `pytest` is on the machine. The outcome, and each change the check needed to reproduce (for example `-p no:cacheprovider`), goes in the ledger | The variant's stand-in | `tests/test_receipt_verify.py -k real_check` |
| T8.2 | One recipe in the [drafting guide](../lisp_workflow_drafting_guide.md) and one row in the capability matrix | `check_doc_links.py` | None | None |

## Order And Dependencies

```text
T1 → T2 (merge gate for the rule) → T3 → T4 → T5 → T6 → T8
                                                    T7 beside T6, after T5
```

T1 and T2 are one mergeable unit and stand alone: the rule is useful without the receipt. T3
needs T1 (it writes only for frozen commands). T4 needs T3. T5 and T6 need T4. If the week runs
short, the order of dropping is T7, then T2.4, then T6.2's input-document case. T8.1 is not
dropped: it is the kill probe.

| Task | Days |
| --- | --- |
| T1 | 1 |
| T2 | 0.5 |
| T3 | 0.5 |
| T4 | 1 |
| T5 | 0.75 |
| T6 | 0.75 |
| T7 | 0.25 |
| T8 | 0.25 |
| **Total** | **5** |

## Verification

Per task: its failing test, then its selector, then the sampled suite
(`pytest -q -n 16 --dist=worksteal --sample 10`). For the merge of T1 and T2, which changes the
compiler's output for a manifest that carries the key: the generated differential against `main`
(T2.2), the corpus and recorded-run modules (T2.3), and the independent review (T2.6). For T4 to
T6: the end-to-end check through `python -m orchestrator` on a closed `PATH`, because they add
public commands. The whole suite runs once, in tmux, when the line is finished (T8), not before
each merge. An implementer's report quotes command output; a reviewer who did not write the task
reads the diff against the contract ids the task closes.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task: Opus 5.5
high, by an agent that did not write it. A task that needs a new architectural decision returns
to design. The coordinator inspects each diff and its verification output before merging.

## Kill Criterion

The owner decides; the plan states when to ask.

1. **In the build week (T8.1).** A check that is not the toy does not reproduce its verdict from
   the receipt alone, after at most half a day of changes that leave the design's contracts as
   they are. Then "a check someone else can run again" does not hold for real checks: stop the
   receipt (T4 to T7 are not merged), keep the frozen rule (T1, T2) as a feature, and record it.
2. **In the 30 days after.** The demo and a receipt are shown to at least five people who must
   defend a result to an outside party (a validation or quality lead for regulated software, a
   model validator, a research-software lead with a reproducibility mandate, a security or
   compliance engineer at a company that merges agent-written changes, an auditor). If none of
   them asks to run it on a verifier of their own, the track ends as a company thesis; the rule
   and the receipt stay features at most.

## User-Input Conditions

- **Selection.** The track is not selected. Nothing starts before the owner selects it and the
  design has been reviewed.
- **Merging the rule alone.** This plan reads the critics' "table stakes" as: T1 and T2 merge to
  `main` once their gate passes, even if the receipt is not built. The owner can say otherwise.
- **The predicate type URI** (design, open question 1). The placeholder is used until the owner
  names one; changing it later changes every receipt's id and nothing else.
- **A verdict field** (design, open question 2), only if T8.1 shows that whole-value comparison
  cannot work for a real check.
- **The five conversations** of the kill criterion are the owner's to hold.
- The design's other open questions, if a task cannot proceed on the default the design states.

## Terminal Blocker Conditions

- T2.2 or T2.3 shows a changed digest, effect identity, header or journal row for any program
  whose manifests lack the key, or a recorded run that no longer resumes: T1 and T2 stop and F2
  returns to design. No test is disabled and no fixture is regenerated to pass it.
- T1.3 cannot tell a declared closure entry from a token path in the evidence map, or cannot
  raise before `started` without a branch in `prepare_effect`: F3 or F4 returns to design.
- T2.1 finds a route by which a retry, a parallel map item or an accepted plan starts a frozen
  command without the comparison: the rule does not merge until it is closed.
- T3.3 shows a changed attempt directory, input part or digest for a command that is not frozen:
  T3 stops and E4 returns to design.
- T4.3 cannot keep content out of the statement because a field the design lists is content (a
  step identity that embeds an input value): B4 returns to design before T4 merges.
- T5.4 shows that validating a result or loading the stored program takes a run lock, writes
  under the receipt, or imports a module that starts a process: V8 returns to design.
- T6.1 shows that the second run of the toy check does not reproduce in an empty directory: the
  first half of the kill criterion is met early.
- A task cannot keep a named invariant (the journal's row shapes; `attest` changing no file of
  the run; `verify` making no provider call and writing only under its scratch directory; no new
  dependency): it stops and returns to design.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-12-09 | **Base.** The branch `pivot/attest` starts at `2af5ad09c`. `main` had moved to `816f05e76`, whose changes since the base touch only the dashboard and `operator_messages.py`, no compiler or runtime code; the differentials export `816f05e76`. The kit (`tests/receipt_kit.py`) compiled on the base without the key gives `program_digest` `sha256:4b57c08e69832ad97e7b0c31e93b6ccf4e8dc0f16e6543002c08bf88f71b7947`, as the probe did; `test_plain_kit_tamper_run_still_completes_verified` pins the tamper case without the key (F6). |
| 2026-12-09 | **T1 built** (`02918f8ab`). F1 to F4 and F6: the manifest key and its three refusals (`_require_frozen_field`), `ExternalToolBinding.frozen` (omitted from JSON when false), `"frozen": true` on the closed program's row only when set, the checker's `_command_row_fields`, `frozen_closure_baseline` in `authority.py` (before the run root is made, so an unreadable entry writes no header; `run` exits 2), the header field and its validator in `run_header.py`, `command_binding_frozen` and `command_binding_scope` beside `command_binding_kind`, `FrozenClosureChanged` in `closure.py`, and one call (`_check_frozen_closure`) in `_resolve_command_input`, before the retry comparison. The tamper test failed before the code for the stated reason (the run completed: no `code` in the terminal row) and passes after. 22 tests in `tests/test_frozen_closure.py`. `publish_run_authority` gained one call and a `workspace` parameter, passed by `run` and the closed-path child; `run_evaluated_workflow` gained one `except` (complexity 12). |
| 2026-12-09 | **T2 built** (`4fe85ec6e`). T2.1: seven resume tests in `tests/test_frozen_closure.py` (29 in all). T2.2: `tests/test_frozen_closure_differential.py`, 64 generated manifests (three sources: used once, in a loop, beside an unused row; flat and envelope; a file, a directory, an absolute path, no closure; `must_not_repeat` off and on) and one imported configuration, recorded from an export of `816f05e76` into `tests/fixtures/frozen_closure_differential_main.json` (the branch records byte-identical outcomes); every keyless case keeps its digest and closed program bytes, every keyed case with a closure differs from its twin in that row's key only, a keyed case with no closure refuses (132 tests). A separate scratch differential, the corpus helper over every tracked `.orc` (57 entries, 7 under `workflows/examples/`) and the cases of the td21, d22 and staged-authoring modules, 4401 cases (2110 builds), on the export and on the branch at the same scratch paths: every outcome and program digest equal; closed program bytes equal, three corpus examples after spelling each tree's own root `TREE` (their spans name the source in place). T2.3: the 155 modules that mention closures, divergence or command closures, or resume or invalidate, with the corpus and first-hour modules: 6077 passed, 3 skipped. Sampled suite (`-n 8 --dist=worksteal --sample 10`, seed 971284): 2821 passed, 104 skipped. T2.4 (F7, attribution) dropped, as the plan allows. T2.5: Step IO ("Frozen closures"), State (`frozen_closures`), CLI diagnostics, Versioning (one entry), Security, evaluated execution 7.3 and its diagnostics table, the drafting guide recipe and the command-adapter row of the capability matrix. T2.6, the independent review, is the coordinator's. **Three points settled.** (1) *An accepted edited-program plan and the baseline:* the baseline is never rewritten (F5); after a `rebased` record the runtime reads the current program's frozen bindings, and each new attempt of a frozen command needs a baseline row with its scope and boundary and the same declared entries, else `frozen_closure_changed` with `no baseline for this binding`. It is refused at that attempt (exit 1, after the `rebased` record), not when the plan is accepted, so `rebase.py` is unchanged; a newly frozen binding that is never reached again is not refused, and nothing it protects runs. (2) *`resume`'s exit:* the code takes the routes `command_closure_unreadable` and the other pre-start refusals have in the CLI contract: 1 when execution reaches the frozen command (no second terminal row on a run already failed), 2 when the resume preflight re-resolves a frozen command that has a retry baseline. For the reproduced tamper case `resume`, with no flag or the bare flag, exits 2 with `effect_input_diverged` at the first, committed check, because a commit replays as any commit (F5's last sentence) and that check ran with the baseline bytes; the printed plan token cancels that check, and the new attempt meets `frozen_closure_changed` (exit 1). This departs from F5's wording "the same refusal": the run never starts a frozen command while the bytes differ, but the code `resume` prints first can be `effect_input_diverged`. (3) *Confined children:* the key is ignored. `frozen_closure_baseline` returns nothing when an image is given, so a confined child's header has no baseline and still equals `confined_child_header`; `_check_frozen_closure` returns when `confined` is set. Settled from F6 and open question 3's default; `confined_dispatch.py` never reads the configuration row, so ignoring the key is safe and the child build does not refuse it. |
| 2026-12-09 | **T1 and T2, review round 1.** An independent review attacked a running build with stand-ins: the rule held on the reproduced case and a program without the key was unchanged (its regenerated differential byte-identical); verdict "ready after fixes": one broken contract, three unstated limits that defeat an opted-in check, the resume behaviour to change, five surviving mutations. Fixes, one commit each: (1) `3fe7c4210` an edited program offered to `resume` must freeze exactly the baselined `(scope, boundary, declared entries)`, else no plan can be accepted (`frozen_closure_changed`; `check_frozen_bindings`, called from `rebase._check_candidate`): a plan that dropped the key had run the check with changed bytes and ended `verified: true`; adding the key or changing a frozen binding's entries is refused the same way, since the baseline is never rewritten and a new freeze needs a new run. (2) `b48dd98b6` **coordinator's ruling** (from the reviewer): the comparison also runs before a frozen commit is reused, so `resume` refuses with `frozen_closure_changed`, exit 2, offers no plan with or without either `--accept-changes` form, continues with nothing cancelled once the bytes are restored, and refuses a completed run edited later; the refusal prints its recovery (restore the entry to its start digest and `resume`, or a new `run`) instead of the bare `resume` line; design F5 rewritten to this. (3) `def59296b` a frozen row whose stable command names a workspace file that no declared entry is or contains refuses the run at publication (`command_boundary_manifest_invalid`); a token resolved per item directory in a parallel map is not checked. (4) `51f70a692` **coordinator's ruling**: for a frozen binding only, the baseline and every comparison hash the `__pycache__` directories inside its directory entries; journal evidence and every digest are unchanged (differential below). A cache present before the run is part of the baseline; a check that writes a cache into its own frozen directory is refused at its next attempt, which happens to an honest Python check started with `-I` (or `-E`) without `-B` that imports a sibling, since `-I` ignores `PYTHONDONTWRITEBYTECODE`; the recipe uses `-I -B` and its test runs. (5) `12275f667` limits stated in Step IO, Security and the guide: a detached process can swap a frozen file between the comparison and the command's exit (the record shows the baseline digest; closing it needs the check to run where the agent cannot write); undeclared reads, a same-named module beside the script, `usercustomize`, the interpreter and `PATH` are not covered; `run.json` holds the baseline and is writable; a new `run` after a tamper baselines the weakened bytes; a person's own edit of a frozen check needs a new run; a path child takes its own baseline at launch from its clone of the pinned commit, so its path inputs are as the parent's steps left them (the claim that a parent's agent can change the child's check script was not confirmed: that script comes from the pinned commit). The guide recipe: the check in its own declared directory, named in the stable command, `python -I -B`. (6) `862208cb2` the reviewer's coverage tests and an imported frozen binding, through the public command line and in process; mutations each now caught: baseline at the first check (17 failures), directory entries ignored (3), link target ignored (1), shared keys only after an edit (1), imported configurations left out of the baseline (3), scope ignored in the lookup (1, the in-process test only: through the command line root and import read one manifest, so their rows are equal). (7) `0ec8eeb28` the run-start refusal names the binding and the frozen baseline (`FrozenBaselineRefused`), and `run_evaluated_workflow` catches only that class; `5d08e6404` the refusal says file or directory; the demo's check runs the candidate in a separate process and computes the errors itself, and follows the recipe. Verification: `tests/test_frozen_closure.py` 44 and the differential module 133 pass; the generated differential recorded from an export of `main` at `3d5872947` is byte-identical to the fixture and to the branch's record; the corpus and td21, d22 and staged-authoring scratch differential, 4401 cases (2110 builds), equal outcomes and digests, and equal closed-program bytes after spelling each tree's root `TREE`. The 156 closure, effect-input, resume, edit-resume, invalidate, corpus, first-hour and recovery-message modules: 6226 passed, 3 skipped. Sampled suite (`-n 8 --dist=worksteal --sample 10`, seed 375444): 2822 passed, 104 skipped, 1 failed, `test_provider_execution_control.py::test_persistent_group_signal_failure_uses_bounded_leader_fallback`, a timing test known to fail under load, which passes alone on the branch and on the `main` export |
| 2026-12-09 | **T1 and T2, review round 2.** The reviewer's second look found round 1's fixes 1, 3, 4 and 5 fixed for the right reason and nothing regressed; it raised seven points, all messages, documents and three run-start checks, after which the branch merges. Its tests, adapted, are in `tests/test_frozen_closure.py` (53 tests). Code `f707d0f77`, documents `b13f76787`. (1) An imported binding's `scope` is the digest of its whole configuration, so any change to an imported configuration that holds a frozen binding, even an unfrozen row added to a commands manifest the import shares, leaves `resume` no plan; the refusal now names the imported configuration and says such a change needs a new run, instead of "no baseline … freezes it" or "restore the key". Step IO states the rule; the design's open question 5 records a scope key that survives unrelated edits as the larger fix, not built. (2) A Python module declared as a single file with no declared directory at or above it now refuses the run at start (`command_boundary_manifest_invalid`, `bare_module_entries`): a cache planted beside it had given `verified: true`; a `.py` file a stable-command token names is exempt, since a script run by path is not loaded from a cache. (3) The coverage check's spec sentence now says what is checked, a stable-command token that exists as a path inside the workspace; a dotted `-m` module, a script named by an absolute path outside the workspace and anything a wrapper runs are stated limits (Step IO, Security, the guide). A link inside a declared directory is accepted, since the directory's evidence hashes the target's bytes (tested honest and tampered); a token naming a workspace directory is refused with "or move the argument from `stable_command` to `:argv`". The reviewer's absolute-path test is not kept: it pins a stated limit. (4) A changed frozen directory's refusal names the `__pycache__` and `.pytest_cache` directories it now holds and says that, if the run started without them, removing them and resuming continues; the guide says to start the run with `PYTHONDONTWRITEBYTECODE=1`. The message cannot tell whether a cache existed at the start (the baseline holds the directory's digest only), hence the conditional. (5) The path-child sentence is replaced: a path child runs no command and is built with no commands manifest, so the key never applies. (6) The fresh-run recovery line reads "or, to adopt an edited check, only if the edit is yours, start a new run". (7) The guide's pytest recipe (runner pinning `-c` and `--rootdir` to `checks/`, `pytest.ini` with `-p no:cacheprovider`, `conftest.py`, `tests/`, `python -I -B`, `PYTHONDONTWRITEBYTECODE=1`) with the reviewer's three recipe tests. The six new behaviour tests failed on `65e7cbfe8` and pass; the recipe tests pass on both. Verification: `tests/test_frozen_closure.py`, the differential module, recovery messages, the four edit-resume modules, evaluated recovery and host-input recovery, and the four closure modules: 587 passed. `check_doc_links` ok on the five changed documents. The demo transcript refreshed at `b13f76787`. No sampled run this round (the coordinator runs one on the merged branch). |
