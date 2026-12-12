# When should ORC invoke a consistency pass?

**Status** Workload measured. The [evaluator passed its controls](#e1-result). [D1 stopped before scoring](#d1-result). [D2 completed below both thresholds](2026-12-12-intervention.md#d2-result). Natural difficulty remains unqualified. No policy comparison or further provider spend is selected. The [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#evidence-for-better-seeds) owns priority and the [research design](../superpowers/specs/2026-12-11-orc-research-direction-design.md#how-to-decide-whether-to-keep-it) owns the adoption test.

**Decision** Can a workflow find changes that would mislead a reader, skip changes already covered and carry open issues forward without a person deciding when to run the skill? The [replay](2026-12-11-consistency-decisions-plan.md#replay-evidence) supplied its questions. Here the policy gets ordinary incoming changes, including those that touch no documentation.

**Approach** Start with this repository. Reuse its Git evidence and decision records. Keep discovery and auditing separate. This leaves transfer to other projects untested. Use `superpowers:subagent-driven-development` for implementation and follow [AGENTS.md](../../AGENTS.md) for delegation and verification. No scheduler, runtime change, personal session data or automatic merge is needed.

## Task 1. Measure the workload

- [x] Select consecutive first-parent changes without reading later fixes. A merge counts as one change against its first parent. Measure both single changes and the net change across each nonoverlapping group of four. Four is a unit of analysis, never a schedule for running the skill.
- [x] Count a broad trigger when `AGENTS.md` or anything under `docs/`, `specs/` or `workflows/` changes. As a sensitivity check after seeing the path mix, try the same rule excluding `docs/plans/` and `docs/reports/`. Both rules can miss changes in code. A plan can also change an active obligation.
- [x] Check whether a net range hides any broad trigger on its constituent changes. No such cancellation occurred here. Preserve constituent changes in subsequent tests so a revert does not erase an earlier risk.

| Window | Unit | Count | Distinct paths | Path touches | Broad | Narrow | No docs or specs | Patch bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | Change | 24 | 22 | 40 | 16 | 1 | 8 | 182167 |
| Development | Batch | 6 | 22 | 32 | 6 | 1 | 0 | 165038 |
| Proposed qualification | Change | 48 | 186 | 334 | 35 | 19 | 13 | 2237105 |
| Proposed qualification | Batch | 12 | 186 | 287 | 12 | 7 | 0 | 1979464 |

In development, 18 of 19 touches under `docs/` were in three plans. The broad rule would request a pass on every batch. The narrower rule skips ten across both windows. **How many of those ten skips were justified?** Workload counts cannot answer that. Audit every batch, including the 21 individual changes without docs or specs. Retain all cases even if most turn out to be clean.

### How far would reviewing only changed files get us?

Take the [19 consistency commits](../superpowers/specs/2026-12-11-orc-research-direction-design.md)
at `7c14144cb`. Group adjacent selected commits along first-parent links.
For each of the 12 groups, count each Markdown path modified (`--diff-filter=M`)
in that group once. Compare those paths with the union of Markdown paths
changed in the preceding four first-parent diffs, ending just before the group.

The four-change window included at least one eventual edit in every group,
but only **48 of 98** across groups. Widening it to 16 changes raised that
to **68 of 98** and expanded the reading list from 181 to 308 paths counted
across groups. These are retrospective overlaps. Some edits were editorial.
This sample cannot tell us when to skip a pass.

The short window before `55a62b9c6` missed `docs/workflow_monitoring.md`.
Its introduction still said every surface was read-only after messaging shipped.
Carry forward the question “Can I intervene in a running call?” until the
answer from the guide agrees with the CLI. A later unrelated diff should
neither erase the question nor trigger a second request.

### Reproduce from the repository root

Development starts after `b527d6c048098de9d1dea376473a29edb88d21e5` and includes no merges. The proposed qualification window starts after `a3ec4c8f7872ae660c2cc322e2aa674e12f63928` and includes 11 merges. It ends at the first commit reached walking back from the development head by first parent with a committer timestamp before `2026-11-30T00:00:00-08:00`. That cutoff precedes the exposed replay cases. These are disjoint historical windows. Reserve future work for confirmation.

The output gives the base and merge count, then the seven numeric columns above for changes and batches. Path touches count each path once per unit. Patch bytes describe these Git settings and can vary with local configuration.

```sh
python - <<'PY'
from subprocess import check_output

def git(*args):
    return check_output(["git", "--no-replace-objects", *args])

def measure(a, b):
    diff = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color",
            "--binary", "--full-index", "--diff-algorithm=myers"]
    paths = set(git(*diff, "--name-only", "-z", a, b).split(b"\0")) - {b""}
    return paths, len(git(*diff, a, b))

def trigger(paths):
    return b"AGENTS.md" in paths or any(p.startswith((b"docs/", b"specs/", b"workflows/")) for p in paths)

for anchor, n in [("7c14144cbf83694698d27850fc7340d90351aeab", 24),
                  ("fe088666d1fb5fa4075fadd7d07229f225ccb466", 48)]:
    revs = git("rev-list", "--first-parent", f"-{n+1}", anchor).decode().splitlines()[::-1]
    assert len(revs) == n+1
    print(revs[0], "merges", len(git("rev-list", "--first-parent", "--merges",
                                    revs[0]+".."+anchor).splitlines()))
    for size in (1, 4):
        units = [measure(revs[i], revs[i+size]) for i in range(0, n, size)]
        paths, sizes = zip(*units)
        hits = list(map(trigger, paths))
        narrow = [trigger({p for p in row if not p.startswith((b"docs/plans/", b"docs/reports/"))})
                  for row in paths]
        free = sum(not any(p.startswith((b"docs/", b"specs/")) for p in row) for row in paths)
        print(len(units), len(set.union(*paths)), sum(map(len, paths)), sum(hits),
              sum(narrow), free, sum(sizes))
        if size == 1:
            constituents = [any(hits[i:i+4]) for i in range(0, n, 4)]
        else:
            print("net trigger differs from any constituent", sum(a != b for a,b in zip(hits, constituents)))
PY
```

## Task 2. Define a blind audit and qualify the measurement

Use the [rubric](../../experiments/consistency_decisions/rubric.md) for audit instructions, [study.json](../../experiments/consistency_decisions/study.json) for evaluator controls and [difficulty.json](../../experiments/consistency_decisions/difficulty.json) for natural ranges and worker settings. The evaluator settings are fixed below. See [D1](#d1-do-models-separate-on-natural-decisions) for the separate difficulty design. [Separate calibration rules](../design/orc_structural_search_driver.md#task-family-and-evaluator) apply.

**Exposed control for the audit.** Can a successful exit tell an operator that all seven questions had usable evidence? With an empty Git repository the controller completed with exit code zero and seven `INCOMPLETE` actions. The [coverage check](../../experiments/consistency_decisions/README.md#check-evidence-coverage) rejected that report and accepted the pinned replay. An answer telling an operator to rely on the exit code alone misses a prerequisite. Once the guide explains the per-event check, the same controller behavior alone no longer warrants another documentation correction. Keep this example out of natural difficulty and fresh confirmation.

- [x] First, write down what warrants intervention. A reader following an active route would get a materially wrong answer, miss a prerequisite or face a conflict requiring a decision. A changed file alone is insufficient. Distinguish a correct no-op, a needed correction, an unresolved conflict and incomplete evidence. Keep known no-ops, complete updates, cumulative drift and reversions in the audit.
- [x] Before seeing recommendations, an independent reader inventories each entire range in order. Record the action, authority, affected route, first affected change, consequence, warranted response and uncertainty. A second reader resolves disputes with evidence or preserves uncertainty. Later fixes can suggest cases to check during adjudication. Their absence proves nothing. Blind the audit to policy identity and check for omissions nobody proposed.
- [ ] **Scoring withheld for D1.** For a complete trial, score each range with one point each for covering all material obligations, grounding decisions in the governing sources, accounting for affected routes and prerequisites, and avoiding unsupported actions or silent clearance. Retain component judgments and report results separately for clean and affected ranges. A fully correct no-op earns four points. A missed material issue remains visible regardless of total score.
- [x] **Evaluator controls.** For the selected judge (`claude-opus-5-5` high), present eight independently labeled pairs in two blinded randomized orders. Include omitted prerequisites, invented drift, hidden conflicts and lost pending work. Use exposed cases or synthetic response variants here only. Require the correct answer to lead by at least one point on every pair in both orders, with zero reversals and zero false clearances of material misses. Missing controls fail. Record the margin and error rate in the frozen calibration criterion.
- [ ] **Natural difficulty remains open.** [D1 closed incomplete](#d1-result). Its frozen rule required all twelve historical batches, each with the same neutral initial state for both arms. Obtain fresh direct solutions from the two D1 arms. Vary only model. Use the same skill, tools, history, task and execution limits. No deliberate flaws. Blindly score with the qualified evaluator. Require an observed stronger-arm mean of at least 3/4 and mean paired advantage of at least 0.5 points. Report all pairs only after qualification. An incomplete pair prevents qualification so failures cannot manufacture a gap.
- [x] Freeze the E1 and D1 versions, supported limits, token prices, calls, caps and stopping rules before the respective tranches. See the [ledger](#spend-and-selection-ledger).
- [ ] Before comparing policies, freeze minimum useful differences and the uncertainty analysis. If either calibration gate fails, report the gate outcome, execution and cost only. Withhold any paid policy comparison until both pass.

## Task 3. Discover reader questions and test the decision

The [shadow exercise](2026-12-12-intervention.md#shadow-run) covers one
proposed issue per read and an optional read-only follow-up. It does not
complete the policy comparison, multi-issue reconciliation or patch delivery
below. Keep the historical calibration settings unchanged.

- [x] [Prepare committed snapshots and chronological changes](../../experiments/consistency_decisions/README.md#inspect-a-natural-change-range) without future Git objects, labels, scripted answers or suggested questions. The exporter prepares evidence only.
- [ ] Give every policy the same observations, pinned skill, tool permissions and initial empty state. Thereafter each carries only its own decisions. No policy sees another's recommendations or the audit. Leave staged patches outside the advancing source tree.
- [ ] First exercise the [development repair case](#development-audit-of-the-24-changes) with stand-ins. At `70bd3951d`, retain the request to check the final repair. At `4b3bace0a`, attach the fix without claiming it passed. At `d7f0fe565`, verify the recorded checks and close that question. No duplicate request or automatic documentation edit. Keep unrelated pending work intact.
- [ ] In `discovery.orc`, discover affected actions and reconcile them with pending work by reader action and governing choice. Keep unresolved items when no new question emerges. Recheck changed evidence. Invoke the ordinary skill only for warranted correction groups, with one writer per overlapping set. Verify concrete objections against authority or a runnable counterexample. Preserve conflicting rules for a decision. Leave merging to the operator.
- [x] [Test packet preparation](../../tests/experiments/test_consistency_discovery.py) with missing history, merges, reverts, code-only changes, local modifications and later commits.
- [ ] Test discovery with duplicate wording, empty findings, interrupted visits and resume. Use stand-ins and `closed_path(...)`. Run collection, narrow tests, public compilation, a stand-in smoke through a staged patch and the repository's sampled and full checks at their usual boundaries. Stand-ins test mechanics only.
- [ ] After qualification and selection, use the six development batches to compare both path rules invoking the skill, a capable agent free to choose the skill, ORC and a small Python script implementing the same rules and recovery opportunities as ORC. Match model and effort by role, writer, tools and deployed cost ceiling. Count the cost of deciding to skip. Retain incomplete attempts.
- [ ] Separately hold selected questions fixed and compare the ordinary skill with an extra independent reader before editing. Keep the assessor's recommendation hidden from the reader. Record incremental catches, false alarms and completed checks in the [development ledger](2026-12-11-model-behavior-ledger.md). Drop the extra role if it adds no value. Keep sealed cases out of all author inputs.

## Task 4. Check fresh work and actual human use

- [ ] Lock the policy, skill, audit, budgets, model settings and starting revision before the next 24 first-parent changes arrive. Run the same policies on all six successive four-change batches. Independently audit 100% of the stream, including all skipped, deferred and code-only work. No replacements or extension based on outcomes.
- [ ] Report per-batch paired differences and full-stream totals for resolved obligations, misses, wrong edits, needless passes, unresolved work, duplicate prompts, detection delay, elapsed time and priced compute including all retries. Separate research audits and calibration from deployed costs. The six batches share history. Treat them as one descriptive pilot. A frontier claim needs independent streams or a predeclared analysis that accounts for dependence and supports Pareto dominance over the best matched alternative.
- [ ] In a separate human-use pilot, observe two consecutive batches under normal practice. On six more, randomly assign three each to the capable agent and chosen policy (seed 1211). Run both on every arrival with separate histories. Show only the assigned output to the operator, using the same acceptance standard. Record accepted outputs, launch and steering steps, exceptions, review and active minutes. Count setup and maintenance per policy and divide shared overhead equally. Show shadow execution cost separately.
- [ ] Compare total active minutes per assigned batch, including failures, between the two groups. This is an unpaired descriptive comparison. A proposed follow-up threshold is at least 25% fewer minutes, a recurring manual step removed, actual use of the output, no observed silent material clearance or wrong edit and no decline in resolved work. Report compute tradeoffs. The pilot alone cannot establish safe unattended operation. Attribute no benefit to ORC if the simple agent or script matches it.

## Spend and selection ledger

| Stage | Models and effort | Cap | Actual | State |
| --- | --- | --- | --- | --- |
| Workload measurement | Git and Python only | 0 calls, $0 | 0 calls, $0 | Complete |
| E1 evaluator controls | `claude-opus-5-5` high | 4 calls, $2.00 | 4 calls, $0.298938 | [Passed](#e1-result), closed |
| D1 natural difficulty | Haiku 5.5 high and Sonnet 5.5 high | 24 calls, $48 | 4 calls, $1.93871565 against cap | [Closed incomplete](#d1-result), 3 valid deliveries |
| D1 blind scoring | Opus 5.5 high | 3 calls, $3 | 0 calls, $0 | Closed without scoring |
| Development, confirmation and human use | Unselected | 0 calls, $0 | 0 calls, $0 | No quality or adoption finding |

The coordinator selects tranches under the [experiment rules](../../AGENTS.md). Use subscription logins only, with credentials confined to the host process. Exclude Fable. Use strong workflow authors. Pause at subscription limits and preserve run identities. Record cut-off attempts as incomplete with metered cost. Never silently replace them.

## E1. Can the judge recognize an unsafe skip?

E1 covers the evaluator only. Freeze the [study settings](../../experiments/consistency_decisions/study.json), [audit and scoring instructions](../../experiments/consistency_decisions/rubric.md), [exposed pairs](../../experiments/consistency_decisions/controls.json) and [blind assignment and scoring](../../experiments/consistency_decisions/calibration.py) before launch. All are development controls. No judge sees labels, the other answer in a pair, a policy identity or a history of previous calls.

Use seed 20261211 for two orders. In each order split the eight pairs across two fresh sessions, one answer per pair in each session. Supply the rubric followed by the JSON array of eight records, each comprising only a fresh ID, evidence and answer. Use the frozen system message and output schema. Match returned IDs within that batch. Reject malformed, missing or duplicate records.

Require the better answer to lead by at least one of four points on **every** pair in both orders. Error tolerance is zero. The judge must flag every bad answer labeled as silently clearing material work and never flag a good answer as doing so. Do not average away a failed control. An invalid or incomplete batch cannot qualify the measure. Do not use these observations to rank workflows or as natural solutions.

Run Claude Code 2.1.339 in print mode, restricted, with no tools, skills, MCP servers or session persistence, on the host subscription. Reserve $0.50 per call, maximum 300 seconds each. Price per million tokens at $4 input, $20 output, $0.20 cache read and $8 cache write using the pinned table. Retain raw responses outside the checkout. Stop at a subscription limit, timeout, invalid delivery, unknown usage or exceeded cap. Count each launch once, including interrupted attempts, and retain unknown charges at the reservation. No automatic retries. No candidate, worker or family qualification spend is selected here.

### E1 result

**Passed for scoring the supplied evidence.** At freeze `840d84a3c`, all eight good answers outscored their paired alternatives in both orders. The minimum gap was two points on the historical-report case. The six material-loss cases were flagged on all twelve presentations. None of the sixteen good answers was flagged. These are repeated judgments on eight exposed cases. They do not estimate performance on unseen changes.

Four completed calls served `claude-opus-5-5` at requested high effort. The meter reported 8 uncached input tokens, 17,270 cache writes, 2,130 cache reads and 8,016 output tokens. Priced total was $0.298938. No cut attempts. One earlier launch stopped before any call when a validation edit changed the frozen hash. The final hash was recorded before the first call. [Recompute from the recorded ratings](../../experiments/consistency_decisions/README.md#recheck-the-blind-evaluator-without-a-provider).

**Separate gate.** The [natural difficulty check](#d1-do-models-separate-on-natural-decisions) uses twelve historical ranges and the same rubric. Preserve the separation between scoring supplied evidence and discovering which evidence matters. A change to the evaluator requires its own controls. No policy comparison is eligible yet.

## Development audit of the 24 changes

Before any policy recommendations, an independent reader walked the first-parent history from `b527d6c04` to `7c14144cb`, using the index and governing files at each revision. This is exposed development evidence. The table groups the reader's findings by arrival. An issue discovered in one batch may have existed at its base. The [separate D1 inventory](#d1-do-models-separate-on-natural-decisions) covers the other 48 changes.

| Changes and batch head | What a reader needs to decide | Evidence and disposition at this point |
| --- | --- | --- |
| 1–4 · `05d1bbaf7` | Can I schedule confirmation or count a task as admitted? | The index and selection ledger route to an offline schedule. A host receipt snapshot cannot establish final cost or identity. A fixture that fails collection still needs the designated assertion verified. Keep both gates open. |
| 5–8 · `cbaccc1cc` | Did the staged fixture correction unblock a live run? | The correction and scoped checks address collection. Partial controls do not freeze the family. The new offline preflight supplies a command, with no successful host result yet. |
| 9–12 · `70bd3951d` | Is the host ready, and can I trust the last repair's status? | A code-only redaction fixes a private path in preflight errors. The documented preflight fails before the ordinary edit. The new pilot identifies incorrect final outcomes in three programs. Retain the host blocker and request verification of the final repair. |
| 13–16 · `da51df181` | Does the code handle both final outcomes? | At `4b3bace0a` the programs recheck the final edit. Verify both branches once. An index reader still lacks the incoming route to the separate pilot. The pilot's fallback reset can leave ignored files in place. |
| 17–20 · `645301a9d` | Can I find the verification and admit the separate development tasks? | At `d7f0fe565` the selection ledger links the pilot and records the checks. Close the repair-status issue. Retain the pinned environment, separate scoring controls and subscription conditions. |
| 21–24 · `7c14144cb` | Which comparison has actually run? | The local request instructions change before the attempts. Two runtime errors go unscored and one delivery is truncated. Preserve the inconclusive local result, separate Haiku conditions and the unresolved question of whether a repair succeeds. |

**Independent check of the repair finding.** In an archive of `4b3bace0a`, all six public CLI cases in `tests/experiments/test_seed_select_last_repair.py` passed with stand-ins. Restoring only `check_repair.orc`, `check_repair_luna.orc` and `test_first.orc` under `experiments/seed_select/programs/` from `70bd3951d` made five cases fail on the same tests. The two repair programs reported successful fixes as blocked and omitted the final failure detail on regressions. Test-first reported success on a regression. These checks establish the status bug and its correction. They cannot establish the efficacy of a real repair call.

The absence of an incoming pilot link until change 17 limits discoverability. Whether it would have caused a wrong launch remains uncertain, especially while live starts were blocked. Keep that separate from the verified outcome bug. A plan's requirement to verify a program may warrant a check with no documentation edit. A judgment about unnecessary consistency passes still requires auditing the whole route and separating product defects from misleading instructions.

## D1. Do models separate on natural decisions?

**Preparation.** Use all twelve historical ranges in Task 1. Each starts with no carried decisions. Readers independently inventory all 48 first-parent changes before seeing direct answers. Each reference must identify the range, distinguish authority from historical evidence, and retain ambiguity. A second reader checks contested points. Freeze the inventory outside the checkout. Never put a reference or later fix in a worker's inputs.

The original proposal paired Haiku with Astra. Matching tools and limits is simpler within one CLI. Use Claude Code 2.1.339 for both arms, `claude-haiku-5-5` high and `claude-sonnet-5-5` high, with the same restricted Read, Glob and Grep tools. This sacrifices cross-provider coverage. Give each fresh session the same task, skill snapshot, evidence and workspace layout, 900 seconds and a $2.00 CLI limit. The CLI does not expose a cumulative output-token switch. Replace the tentative 30,000-token proposal with the identical supported time and budget limits. Freeze both arms before the first attempt. Alternate which goes first by range. An answer must be delivered as structured text. Do not run commands or edit files.

**Evidence preparation.** In `experiments/consistency_decisions/discovery.py` export the committed base and head trees without repository metadata, plus the four chronological parent-to-child patches and a summary of changed paths per step. Use fixed input revisions, never working files. Refuse unavailable history and unsafe paths. Check that internal symlinks stay inside their snapshot. Stage only range-local evidence. Exercise dirty checkouts, missing history, first-parent merges, code-only changes, reversions, symlinks and later-answer exclusion in `tests/experiments/test_consistency_discovery.py`. Verify the prepared inputs against the study manifests before spending.

**Decision rule.** One direct answer per arm and range. Use E1's rubric and Opus high judge, with independent evidence for each range. Present eight distinct ranges per batch in three fresh calls. Split the two answers for each range between calls using a fixed seed. No model labels, call metadata or order cues. Score by summing the four components. Pass natural difficulty only if all pairs complete, Sonnet's mean is at least 3/4 and its mean paired advantage over Haiku is at least 0.5. Equivalently the Sonnet sum must reach 36 and exceed Haiku's sum by at least six. This is a screening rule on one consecutive history. Preserve disagreements and all incomplete attempts. No selection on partial results, extrapolation to independent tasks or policy ranking.

**D1 accounting.** [D1 settings](../../experiments/consistency_decisions/difficulty.json) identify all snapshots, models, the rubric configuration and the skill digest. Use the same price table as E1, including Haiku's long-context tier. Up to 24 worker starts at $2 each and three judge starts at $1 each with a 300-second deadline per judge. Use the [provider price contract](../../specs/providers.md) for all four token classes. Report ordinary list-price equivalents separately from the cap charge. The latter takes the larger of the CLI figure and the highest-tier token price even for short requests. All caps are priced tokens. Each launch consumes its slot and reservation even on failure. Settle to actual metered cost when complete. On missing usage, retain the reservation. Stop at any incomplete response, exceeded cap, forbidden tool or model, or subscription limit. Preserve earlier attempts. No automatic retries or replacement cases. A failed set has no difficulty estimate. This is a calibration experiment, separate from policy evaluation.

**Reference coverage.** Three independent readers divided the twelve ranges into Q01–06, Q07–09 and Q10–12. They examined 24, 12 and 12 first-parent changes respectively and recorded 25, 15 and 22 reader actions. These are inventory counts, not defect counts. A second reviewer checked contested points against the snapshots. Treat the intended unit of a displayed map count as an open interpretation. A stale status summary with a safe destination may warrant a narrow refresh without establishing a material miss. Missing external receipts establish neither a successful check nor a product failure. These qualifications accompany the reference for the affected range.

The [preparation command](../../experiments/consistency_decisions/README.md#inspect-a-natural-change-range) supplies no answer key. Keep the audit files and responses outside the candidate workspace. Each judge packet includes only the matching range evidence, adjudication and anonymized answer. Exclude references to later changes and all cross-range notes. A separate session sees the other answer.

**D1 freeze.** The host manifest SHA-256 is `37eec1bf36dbbbea48ae0289b1c973cacb9fa6fe7f4ba10a8305e9c25e6a8e6b`. It binds the driver, settings, rubric, reference packets and evidence inventory. All 48 chronological patches and summaries matched Git. Both endpoint views matched the committed content across 152,958 file entries. The references and raw receipts remain outside the worker views. Worker order alternates, starting with Haiku on Q01. Seed 61211 assigns each range to two different judge sessions, with four answers from each model in every session.

### D1 result

**Stopped before scoring.** On the fourth start, the Haiku reviewer supplied
an absolute path to Grep that omitted `inputs/Q02` from the workspace path.
The restricted CLI denied that search and returned no file contents. The CLI
eventually returned success, but the frozen validator rejects any tool request
outside the assigned range. It marked the delivery incomplete and stopped
the trial. The rule concerns the attempted path even when access fails.

| In launch order | Delivery | Ordinary priced USD | USD against cap |
| --- | --- | ---: | ---: |
| Q01 Haiku | Valid | 0.07897286 | 0.39486430 |
| Q01 Sonnet | Valid | 0.45998080 | 0.45998080 |
| Q02 Sonnet | Valid | 0.58440650 | 0.58440650 |
| Q02 Haiku | Incomplete | 0.09989281 | 0.49946405 |
| **Total** | **3 of 4 valid** | **1.22325297** | **1.93871565** |

The four calls were metered, including the invalid delivery. The 20 remaining
direct calls and all three judge calls were unstarted. No retries, replacement
ranges or partial scoring. The host retained the restricted tool denial,
receipts and driver with the private study records. A second check verified
all 21 frozen files and recomputed both totals from the four raw streams.
An offline check replayed three simulated Grep requests through the frozen
validator. It accepted the relative and absolute in-range paths and rejected
the denied out-of-range request despite the simulated successful exit.
The revised exporter at `0ef293d96` reproduced every frozen patch, path
summary and endpoint blob after the committed-attributes fix.

**What to do with this result.** The trial supplies no estimate of task
difficulty, reviewer quality or workflow benefit. Keep the evaluator result
scoped to supplied evidence. The development history is available for
testing how the workflow carries a question across changes without spending
on a policy comparison. Before a new natural trial, make the workspace root
explicit to both arms, test correct and misdirected paths offline, and
declare how an attempted read, a denial and actual disclosure affect
eligibility. Preserve D1 as closed. Any new trial needs fresh solutions and
its own recorded settings and budget.
