# Which decisions should an ORC workflow make?

**Research direction approved by the owner on 11 December 2026.**
The [roadmap](../../plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md) owns priorities.
Use the [scripted replay](../../../experiments/consistency_decisions/README.md) to inspect how a known question is handled.
The [discovery plan](../../plans/2026-12-11-consistency-discovery-plan.md) covers finding those questions in ordinary changes.
The [deferred coding study](../../plans/2026-12-10-seed-selection-plan.md) owns its own arms, task split, approvals and decision rules.
The examples below are design sketches. For runnable programs use the [catalog](../../../workflows/README.md)
and [drafting guide](../../lisp_workflow_drafting_guide.md).

## Recommendation

**Teach ORC to decide when a consistency pass is needed.** After a change, which previously sound instruction might now lead a reader astray? What is the least work that can settle that question? The workflow should notice a new risk, recognize when the author already handled it and remember what remains unresolved. The existing `consistency-quality-pass` skill is one action it can take.

Use two real jobs to shape the design. Start with [documentation drift](#when-does-this-need-a-pass), where a missed prerequisite can be seen cheaply. Test the same idea against [PtychoPINN comparison decisions](#ptychopinn--which-results-can-we-still-use), where the wrong call risks wasting GPU time or overstating a finding. Use the [coding seed audit](#why-the-present-programs-are-weak-designs) to decide which experiments to defer.

Two results justify adopting a workflow on a real job. Either is useful on its own.

- **Move the quality–cost frontier.** Deliver more correct work at the same deployed model cost, or equivalent work for less. Compare with the best available alternatives at that budget, including ordinary scripts. Report the quality and priced cost of each policy separately.
- **Remove a recurring human step.** Finish a defined class of work in batches without someone starting, steering or individually checking each item. Hold the acceptance standard fixed. Measure how much human time remains, including exception handling and final review. If this uses more compute, show the tradeoff.

The [research charter](../../plans/2026-09-08-orc-research-charter.md) also asks whether the tool helps. Give a capable agent and a small script the same opportunity to make that decision. Attribute only the difference over those baselines to orchestration.

## The first job — keep a reader's instructions usable after a change

**Evidence of repeated requests.** In the local Claude CLI input history for this project, 27 entries begin with `/consistency-quality-pass` between 1 November and 10 December 2026. They span 12 Pacific dates and 23 distinct minutes. Several are seconds apart. These are requests, not verified runs. Between successive occupied minutes, 20 of 22 gaps contain a first-parent commit on the history of `7c14144cb`, and 19 contain a merge (using committer times, excluding both endpoint minutes). This suggests batching accumulated changes. It does not establish that a particular merge triggered a request. Logs informed this design only. A deployed pass needs the repository and its decisions, never personal session history.

**Where the easy check runs out.** At `7c14144cb`, take the non-merge commits matching `git log -i --grep=consistency` from 17 November through 10 December 2026. Nineteen commits on four dates modified 44 distinct Markdown files. On each parent snapshot I ran the [link checker](../../../scripts/check_doc_links.py) on the Markdown files that commit modified (`--diff-filter=M`). **All 99 file checks passed before the edits.** Nine of the commits touched the capability matrix. These counts include repeat visits, and the commits include editorial changes. They measure the workload that a broken-link trigger would miss. They give no estimate of the number of actual defects or minutes saved.

**One replay.** At `488cf658d`, start from “Inspect or monitor a run” in [the index](../../index.md). Can I intervene while a call is working? The [monitoring guide](../../workflow_monitoring.md) described every surface as read-only. The [CLI contract](../../../specs/cli.md) already allowed `orchestrator message` for an eligible call under `--chat`. Elsewhere the guide explained messaging. A link walk succeeds. A reader gets conflicting answers.

The useful correction distinguishes observing a run from acting on a live call, gives the launch prerequisite and routes the operator to the command. It preserves the warning about steering panes directly. Commit `55a62b9c6` also reconciles the index, capability matrix and drafting guide. Use the parent as input and the later correction as one source of test cases. Accept a different, accurate edit. An unresolved difference between implementation and contract needs a decision, even if editing one sentence would make the pages agree.

### When does this need a pass?

The unit of work is a **reader question whose answer may have changed**. For instance, “Can I send a message to this running call?” has an answer in the CLI contract, preconditions in the launch recipe and a summary in the monitoring guide. A commit is evidence about that answer. A hundred commits need not mean a hundred reviews.

The policy below uses ordinary project events. A merged change, a finished work item, a revised decision or a failed example can supply new evidence. A direct request can name a range. Recover missed events from Git. No clock decides when to review. No private history is an input.

| Evidence at the current revision | What ORC should do | When to reconsider |
| --- | --- | --- |
| Internal change with no affected public promise, or an already checked answer with unchanged evidence | Skip the pass. Record the basis cheaply. | A relevant fact, route or check changes. |
| A changed requirement, default, capability, example or result has a known consumer | Compare the old and new answer with the consumer, including prerequisites. If the current route already works, close the question without editing. | A mismatch or incomplete check remains. |
| Impact is uncertain, including a new feature with no known reader route | Ask one reader to trace the specific action from the index. Use the changed implementation and tests when the contract diff is empty. | A concrete gap justifies an edit. Missing authority needs a decision. |
| A supported answer conflicts with maintained guidance | Run the skill for that question and its dependents. Combine overlapping questions into one patch. | Verify the reader can now complete the task. A consequential wrong instruction can be addressed immediately. |
| Changes are in flight and a named follow-up owns the same gap | Keep one pending item and the expected resolving change. Avoid duplicating the writer's work. | Recheck when that work lands, closes or loses its owner. Never defer a material risk silently. |
| Several gaps share a changed rule, or the reader finds consumers outside the initial set | Broaden along that dependency until every affected route is accounted for. | A wider pass needs evidence of wider impact. |
| Governing sources conflict, or a check fails to execute | Ask once for the missing decision, or keep the execution pending for recovery. | A decision or successful retry changes the evidence. |

**How to make the call cheaply.** Start with the net change, the owning plan or spec, existing checks and references to changed behavior. Derive the previous and current answer, the reader action it changes, the source and the affected route. A rename can leave the answer intact. A one-line default change can invalidate several guides. Use commands for facts they can establish. For a status change, follow the ledger to the index, current roadmap and any live selector. A line marked closed in the ledger while the roadmap still offers it as the next experiment is a reason to act. New attempts that leave the decision unchanged need no roadmap pass. When the implication is unclear, spend one bounded read to resolve it. An unknown dependency never proves there is no work. Avoid a hand-maintained graph of the entire repository. Remember only the questions actually investigated, their supporting sections, check results and unresolved dependencies.

**What persists.** Key an open question by the action and governing choice, independent of wording or commit. A duplicate event joins it. Reuse evidence while the relevant inputs agree. A changed example invalidates its prior execution. A new contract can invalidate multiple answers. Recheck pending work when the promised follow-up resolves, even if no file in the original patch changed. A reverted change can discharge the concern without a patch. Advance the accounted revision only with durable dispositions, including outstanding work. A scoped manual run cannot clear other ranges. Reconstruct the range if history diverges.

### Replay the decision before writing the workflow

I checked two historical cases directly in Git. These probes use known wording and later fixes. They illustrate which decisions an ORC must make. They cannot estimate how often it will make them correctly.

| Pinned tree | Observation | Expected action |
| --- | --- | --- |
| `067f1258f` | The CLI contract has no operator message command. | Leave this particular question inactive. |
| `10ccbb8af` | The command and launch example appear together. The guide's introduction still calls every surface read-only. | Open one targeted correction, even though the author edited the guide. |
| `488cf658d` | A subagent policy change leaves the same messaging evidence as its parent. | Preserve the open question. Do no new messaging review. Evaluate the policy change separately. |
| `55a62b9c6` | The introduction names the actions and the example remains. | Close this gap after checking the route. Avoid triggering a second pass on the corrective edit. |
| Parent of `745a75f22` → `745a75f22` | Both versions mention directory trust. Only the latter explains it before the first launch example in “Type Into A Live Call.” | Open a prerequisite-order issue on the first version and clear it on the second. A search for the topic alone misses this. |

For the first case, inspect the command declaration in `specs/cli.md`, the opening paragraph under “Watch A Running Run” and its command example in `docs/workflow_monitoring.md`. For the second, compare the [security contract](../../../specs/security.md) with the position of the first trust warning in that guide. These are two different checks on the same document. Rechecking one does not settle the other.

### The part worth writing in ORC

Put the choice to skip, investigate, correct, broaden or wait in the program. The skill supplies the method for a justified correction. An independent reader tests a specific uncertainty. A single writer handles overlapping edits. A model never certifies that a command ran.

```text
for each affected reader question in the accumulated changes and pending decisions
    if evidence still holds or the same dependency is pending, continue
    compare the governing fact with how a reader would act
    if unclear, ask a reader to resolve that question from the entry point
    if covered, retain the evidence and stop here
    if a decision or execution is missing, retain the reason and wake-up condition
    if contradicted, join the correction to other uses of the same fact

for each group ready for correction
    apply the consistency skill in an isolated checkout
    check the reader's path, examples and selectors against the staged patch
    follow any newly implicated uses within budget, keeping unfinished ones open
    deliver a single checked patch or explain what still prevents it
```

A reader needs a concrete question before seeing a proposed fix.

> A call is running. I want to send it a clarification. Starting from the docs index, show what I had to do at launch and what I can do now. Find the rule that decides whether it will work. Where would a reader following the guide get a different answer? Preserve any limits the rule leaves in place.

The writer receives the resulting evidence.

> Make the shortest path from the index to a correct action usable. Put the prerequisite before the action. Name any route you left unresolved and why. If two governing sources disagree, show the difference on this task and leave the decision open.

This Workflow Lisp fragment describes what the reader returns for one question. Each variant gives the caller a different next action.

```lisp
(defunion Finding
  (AGREES (route String) (evidence String))
  (DRIFT (route String) (authority String) (consequence String))
  (CONFLICT (first String) (second String) (question String))
  (UNCHECKED (route String) (reason String)))
```

`AGREES` requires verifiable evidence. `DRIFT` permits a scoped correction. `CONFLICT` withholds affected edits for a decision. `UNCHECKED` and missing results preserve incomplete coverage. Resume an interrupted run on the same inputs. Recheck affected work if the base changes. A rejected or pending patch cannot be silently reissued. Preserve historical records and the operator's working tree. Leave merging to the operator. Suppress routine notifications when no action is needed.

## How to decide whether to keep it

**First test the decision to intervene.** Take consecutive historical change ranges without filtering for later fixes. Before showing any recommendations, independently reconstruct which reader actions needed attention and when. Include ordinary no-op changes, self-contained updates, reversions, missing prerequisites, cumulative drift and unresolved decisions. Keep the worked cases above for development. Hide later fixes from the candidate. Use them as leads for adjudication, since many missed obligations never get fixed.

| Comparison | What it isolates |
| --- | --- |
| Observe the operator's normal practice on the next work items | Which decisions currently need prompting, supervision or cleanup? How long does an issue go unnoticed? |
| Compare a file-change rule, one capable agent deciding whether to invoke the skill, and ORC with remembered evidence | Does the proposed decision process miss fewer consequential changes at the same cost, or avoid work while preserving coverage? Give each the same input history and skill. |
| Hold the selected questions fixed. Compare the ordinary skill with an independent reader before editing. | Does the extra reader find a real omission that survives the single session? Remove that role if it adds no value. |
| Confirm the whole policy on consecutive fresh ranges. Give a native script the same rules and recovery opportunities. | Does the operator use the resulting patches with less steering? Which improvement requires ORC? |

**Count the cost of silence.** Audit a blinded sample of skipped and deferred groups, including changes that touch no documentation. Independently enumerate obligations on a sample of whole ranges to catch questions nobody proposed. Count missed material changes, time to detection, unnecessary passes, repeated prompts and cost of deciding to skip. Report the sampling fractions and weight estimates accordingly. A policy that never runs has zero false alarms and can still fail every useful task. A silent material clearance fails the proposed unattended criterion.

**Score the full incoming workload.** Measure correctly resolved obligations, wrong edits, incomplete work, the fraction completed without individual intervention, active human minutes, elapsed time and priced compute including retries. Include authoring, maintenance, final review and false alarms. Separate research adjudication from ordinary review. Use a change range as the paired unit. Compare cumulative savings with setup cost. Adopt only if the operator uses the output and at least one of the two goals is met. A simpler agent with the same decision rule may be enough.

**Before a paid comparison**, follow the [experiment rules](../../../AGENTS.md). Freeze the task family, qualification, evaluator controls, minimum useful differences, uncertainty analysis, models, prices and caps in its own plan. Qualify natural task difficulty and the blind evaluator separately for this review family. Historical fixes and deliberately clean controls can test the evaluator. They cannot establish agent separation or serve as fresh confirmation. Keep recovery rehearsals separate from naturally occurring interruptions.

### Where else the decision matters

**Research updates.** The sampled Codex threads also contain repeated questions about progress and effectiveness. Those questions differ. A run finishing changes progress. A valid comparison, a newly identified confound or a failed qualification can change the conclusion. Track the last supported answer and the evidence behind it. If an experiment becomes blocked, explain which action can unblock it. If a result changes the decision, give the comparator, quality difference, cost and remaining uncertainty. Collapse duplicate requests for the same investigation. Always answer direct status questions. Use the trial ledgers as sources. Keep personal history out of the workflow.

For example, the Haiku-to-Sonnet replay below would justify investigating cost-sensitive routing. It would not justify claiming that the selector produced higher-quality patches. A new proposal count alone would leave that decision unchanged.

## PtychoPINN — which results can we still use?

A second job for the same design is deciding what to do after a comparison changes. **Given the claim we intend to make, which results still support it, which work must be repeated, and what should we leave alone?** Deliver a justified list of runs to reuse, rescore, regenerate or withhold, plus any change required to the claim. Today the operator can have every run in hand and still need to reconstruct those dependencies.

**Where the idea came from.** Two scouts and I sampled local Codex activity in the PtychoPINN checkout. We focused on interactive CLI and editor threads, checked user turns separately from tool output and discounted repeated context. These are leads for design. Session dates identify threads, which can span multiple days. They cannot establish how often the operator had to intervene or what caused a particular fix.

| Thread or period in 2026 | What the operator was trying to learn | Decision worth automating |
| --- | --- | --- |
| August 24–25 and October 1 | Why a particular scaling value appeared, or which loss a study actually used | Trace effective settings from a result to its saved configuration and transformations. Stop with the evidence when it explains the value. Run a small diagnostic only if the records disagree. |
| August 31 and September 29 | How to pick up benchmark work and which old artifacts might be dispensable | Identify completed outputs, missing inputs and active consumers. A checkpoint needed to reproduce a live claim stays in use. Return a list for review without deleting anything. |
| September 8 and October 1 | Whether baselines, references and plotted comparisons agree | Trace each panel to its scored rows. Distinguish a rendering problem from a scoring error before asking for another reconstruction. |
| October 26 and November 17 | How to match training between methods and compare conditions visually | Determine what must stay fixed. Reuse valid results and generate only the missing comparison. |

The distinction between rendering and scoring shows up in the repository itself. The September 29 changes included matched reconstruction rows (`3d8304269`), shared color scale labels (`3d9aa8fb5`) and scoring diffraction on native grids (`7cd40af1c`). A missing scale label needs a figure change. A wrong scoring grid needs a new score and dependent outputs. Neither alone implies new training.

The examples below use project records to establish what happened. Paths in this section are relative to the separate `PtychoPINN` checkout unless indicated.

### Which work does a changed question invalidate?

| What changed | Evidence to inspect | Useful decision |
| --- | --- | --- |
| A request to see uncorrected outputs | Do the scorer and renderer silently fit phase or scale? Which decoding steps define the model? | Retain training. Verify the exact transformations and regenerate only reconstructions without adequate evidence. |
| A synthetic data assumption | Which training inputs, controls and evaluation sets depend on it? | Reuse measured training, regenerate affected synthetic work and reject mixed comparisons. |
| A baseline appears unusually weak | Did the checkpoint rule select a representative result under the declared protocol? | Check selection across the affected family before crediting a model advantage. Hold claims with unknown provenance. |
| An inference optimization lands | Which reported timings include the faster step? Is that number still in the active manuscript? | Promote a timing run only for an affected claim or a separately justified performance question. |

**A change in what to display.** For the September uncorrected comparison, the user retained the model's built-in amplitude decoding and excluded phase alignment and truth-based correction. Some standard scoring and rendering helpers still fitted phase. Six old records lacked explicit evidence about decoding. The project reused checkpoints and generated all 60 reconstructions with the agreed settings. The workflow should first test whether a known phase offset survives scoring and display. That makes a consequential interpretation of “uncorrected” testable before processing a batch. See `docs/plans/2026-09-16-broad-uncorrected-comparison.md`.

**The Fly001 ablation.** In the phase-only v6 study, changing synthetic absorption while matching mean training dose required three new synthetic fits and ten new LSQ-ML100 controls. The experiment reused measured-training models. An evaluation with different correction settings may need recomputing even when its weights remain valid. The comparison is documented in `docs/studies/ptychovit_comparison.md` and `docs/plans/2026-10-26-ptychovit-v6-phase-only.md`.

The primary outcome matters. I checked `.artifacts/ptychovit-v6-2026-10-26/v4_vs_v6_summary.json`. PtychoViT's diffraction deviance improved from 1.3822 to 0.8145, while mean final phase error on ten complete objects worsened from 0.12134 to 0.13348 rad. A decision keyed to the better fit would promote the wrong result for image quality. Keep both observations and the fixed-budget scope in the answer.

**A reproducible result that still needed investigation.** In the December E70 check, the harness reproduced the epoch and score on two of eight tested scans. Six failed the frozen reproducibility check. A ninth, Fly001, lacked matching provenance. The critical case, NCM1, was **one of the two passes**. The harness repeatedly selected epoch 1 of 40. The printed phase error was 0.6532 rad. The last epoch, used for testing by upstream, gave 0.1831 rad. On the other seven tested scans the change was under 0.012 rad. I checked the recorded gates and differences in `.artifacts/referee-runs-2026-11-29/e70-replicates/partc/results.json` against `docs/findings-detail.md`, entry `BASELINE-EPOCH-SELECTOR-001`.

A useful trigger here is a mismatch between the claimed baseline and the harness's evaluation rule. Inspect checkpoint history and retained weights before dispatching training. Apply the same diagnostic across the protocol group. Preserve failures and missing rows. Never choose the better epoch after looking at test scores. The operator owns a change in the reporting rule. This question is different from whether a retry reproduces the old number.

**The run that lost its urgency.** An inference fix prompted a 19-job timing block. The supposed 13.1-second S200 claim had already been commented out and the printed stage sums excluded the affected work. The team moved the block to the back of the queue. It still had independent timing value. A dependency on a live claim would have changed the priority. See `docs/plans/2026-11-30-inference-runtime.md`, section 12.5, and the correction in `docs/plans/2026-12-01-session-record-1115-1330.md`, section 10.

### The first comparison to run on this job

Start with read-only **decisions about reuse**. Give the candidate the requested comparison, both protocol versions, active consumers and evidence available before the historical action. Hide later decisions. Have it explain the smallest sufficient batch. The incumbent includes `scripts/studies/ptychovit_comparison.py`, which already checks model, data and solver identities. Use its validators. ORC's proposed contribution is deciding which comparisons those checks cover, recognizing when the question has changed, and carrying unresolved cases forward.

> For each reported comparison, name the assumption that changed and the first stage that depends on it. Which saved inputs or results remain valid? Which specific observation would settle any doubt? If you propose another run, name the conclusion that could change.

Return one row per comparison with the claim, changed assumption, affected stage, evidence, next action and condition for reopening. Combine rows needing the same computation. A policy choice goes to the scientist once. An unknown input stays unresolved. A new hypothesis stays separate from a repair to a published comparison.

On fresh campaigns compare with the same scripts and an experienced agent. Count wrongly reused results, missing controls, redundant fits, human decisions, GPU hours and delay to a defensible result. Include every requested comparison. Report model cost separately. The historical cases are exposed controls. Any later launches need the campaign's ordinary authority. The design pass ran no training or rescoring.

### Applying the same decision to a paper revision

A downstream consumer is the batch of hand-written legends and claims. Rendering leaves the LaTeX legends untouched (`ptycho-2026/FIGURES-HANDOFF.md`). The historical rescore (`.artifacts/paper-metric-v4-2026-11-17/paper-diff.md`) changed 26 of 357 relevant rows and three plotted items. No printed conclusion changed, yet three statements were already stale. In the separate Fly001 four-mode revision a reported range moved from 2–19% to 2–57%. Check all claims that rely on the changed rule, including unchanged rows. Stage verified numeric corrections. Respect the checkpoint in `docs/plans/2026-11-17-paper-metric-v4-update.md` for changes of direction, count or rank. The [consumer selection](../../plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#consumer-thread-starts-after-phase-1) still governs the next live campaign.

## Which experiments to defer

**Decision.** Prioritize the decision to invoke the skill over screening eight coding workflows. Defer S2, optional S2L and S3–S7. Keep the S1 host proof only where required for a selected comparison. Preserve the registered arms, task inventories and split for reproducibility. Resume that study only for its original structural question under its [stage ledger](../../plans/2026-12-10-seed-selection-plan.md#13-ledger).

The tradeoff is slower exploration of coding strategies. Reopen coding work on a real maintenance queue when there is a plausible frontier move. The cheap-first route could reduce the cost of strong performance. A targeted compatibility check could raise quality on patches every ordinary worker misses. The two require different samples and controls.

## What the existing runs actually let us decide

The [FT-1 results](../../plans/2026-12-09-ft1-stage-a-plan.md) and the [32-patch replay](../../../experiments/seed_select/ft1_wide_replay.json)
let us put a ceiling on **selection among the recorded patches**. Count a task once if either member of a pair passed the hidden checks.
Even a perfect selector could have achieved only the last column.

| Pair | Left passes | Right passes | Tasks on which pass/fail differs | Best possible selection |
| --- | ---: | ---: | ---: | ---: |
| Haiku and Luna | 6/8 | 6/8 | 0 | 6/8 |
| Direct Sonnet and planned Sonnet | 7/8 | 7/8 | 0 | 7/8 |
| Haiku and direct Sonnet | 6/8 | 7/8 | 1 | 7/8 |

Three consequences follow.

1. On these draws, replacing the Haiku/Luna selector with an oracle buys **zero additional solves**. More samples might disagree. Measure that opportunity before paying for a selector.
2. The narrow and wide checks agree on **all 32 patches**. Both catch four of six hidden failures. The Sonnet pipeline paid for eight plans, entered repair zero times and matched direct Sonnet at 61% higher priced cost. This tests that planner. It tells us little about the quality of a repair.
3. The [Haiku to Sonnet replay](../../plans/2026-12-10-seed-improvement-pilot.md) buys one extra solve over direct Haiku at about 4.9 times its mean cost. Its 55% saving is relative to direct Sonnet. Its one rescue, `b18207f951`, also appears in the [published L3 list](../../../experiments/plan_apply_check/l3/tasks.json). Treat that case as exposed when developing a new policy. The five language edits supplied no rescue.

There is a real positive clue. After [E-B3](../../reports/2026-10-16-eb3-orc-versus-single-call-rung1.md), a separate audit reproduced five selected failing cases that passed after revision across two pairs. One pair preserved ordinary maps whose key was `ref` through a `match`. The checks came from the revisions themselves. Discovering those cases **before** seeing a fix is the untested part. The original comparison lacked enough valid runs for either primary claim. The local audit is in `agent-orchestration-compare-evidence/eb3/posthoc-coordinator-review-20261016/assessment.json`.

The [local diagnostic trial](../../plans/2026-12-10-seed-improvement-pilot.md) usefully exposes failure modes of short, tool-free editing. Two runtime errors went unscored, one response exhausted its output budget and one edit changed whitespace. It gives little reason to rank agentic workflows. Three visible failures establish an opportunity to intervene. They say nothing about the fraction a repair would recover.

## Why the present programs are weak designs

The study holds the implementer's words fixed to compare structures. That is a defensible control. It becomes a limitation when the experiment doubles as a search for the best way to do a job. A file list is a poor substitute for a decision about compatibility. An extra model can agree with the author for exactly the same wrong reason.

| Program | What the program actually enforces | Design consequence |
| --- | --- | --- |
| [Plan and implement](../../../experiments/seed_select/programs/plan_implement.orc) | A file-by-file plan arrives as free text. The implementer can make the same inventory. | Spend a planning call only on a real fork in the design. Ask which observable behavior would distinguish two plausible solutions, then run the deciding check. |
| [Check and repair](../../../experiments/seed_select/programs/check_repair.orc) and [retry](../../../experiments/seed_select/programs/retry.orc) | Both stop on the same green signal. One retains the patch and excerpt, the other resets. | Keep as controls on red checks. Compare repair with a fresh attempt from the same starting point. Neither branch reaches a green-but-wrong patch. |
| [Test first](../../../experiments/seed_select/programs/test_first.orc) | The author returns a command. The implementer sees it as prose. The [actual check](../../../experiments/seed_select/programs/wide_check.py) runs a preselected list. | Put the added cases under the runner's control. Prove they executed and keep the same inputs and expectations across edits. |
| [Review and fix](../../../experiments/seed_select/programs/review_fix.orc) | The reviewer sees the author's account, returns a Boolean and prose, and a revision goes straight to `DONE`. | Let the reviewer reach an independent expectation first. Require a reproducer or a specific ambiguity. Recheck the revised patch and allow a reasoned objection. |
| [Best of two](../../../experiments/seed_select/programs/best_of_2.orc) and [fresh fallback](../../../experiments/seed_select/development/fresh_fallback.orc) | The former selects even when both fail. The latter returns the second attempt without checking it. | Returning a patch for scoring is legitimate. Tell the operator whether that patch passed, failed or still needs verification. |
| [Long-horizon milestones](../../../experiments/long_horizon_seed/milestones.orc) | Establishes a documentation system before work begins. A milestone can be accepted by a reviewer despite a red check. The final check still gates the round. | Pick milestones from dependencies that change the next action. Make mandatory failures decisive at the relevant boundary. Write down only what a later worker needs. |

A useful precedent is the [verified iteration drain](../../../workflows/library/verified_iteration_drain/drain.orc).
It asks separately whether the check passed, whether the last change is acceptable and whether the job is finished.
For a small seed, borrow that distinction. The whole drain would be an expensive default.

## What to carry forward

Keep the direct calls, controls, metering, sealed evaluation and paired analysis. Keep routing to a stronger worker as a separate cost hypothesis.
A difficulty screen that discards tasks all direct workers fail is suited to finding substitutes for a more expensive model. It can remove the very cases where an independent investigation could raise the ceiling. For that question sample by public properties before observing outcomes, retain hard cases and show the results on the whole sample.

Use the [reviewer study](../../plans/2026-12-09-tb-reviewers-p1-plan.md) to learn how accurately reviewers discriminate when alternatives differ. Its discordant pairs cannot estimate how often useful alternatives arise. The [harness study](../../design/harness_evolution.md) already shows in simulation how sensitive search is to selector quality. The [proposer runs](../../plans/2026-12-09-harness-evolution-plan.md) produced 103 distinct novel programs. The next useful count is how often two programs make different decisions on the same evidence and which decision helps. Evolve that choice against a fixed hand-written policy and equal-budget random proposals, with a fresh confirmation set. Delay generalizing the infrastructure until a second real caller needs the same operation.

## Alternative seed for a real compatibility backlog

**Job.** A maintainer changes a compiler or data format. A representative example works. A valid composition or old input may still break.
The deliverable is a patch with a reproducible account of what was checked, including unresolved behavior.

**Anchor.** On FT-1 task `4618696441`, both Sonnet patches passed the visible and expanded checks and each missed a hidden case.
The direct worker (`ft1-work/records/sonnet/run-3/run.log`) explicitly left a generated-name collision untested.
The pipeline worker (`ft1-work/records/pipeline/run-4/run.log`) reported 16 passing tests of its own.
Both discussed changing how a nested example was expressed. The stored [scorer](../../../experiments/ft1/stage_a.py) retains a failure count and the visible result.
The logs establish a coverage question. They do not identify the failed assertion or its cause.

**Start with a strong direct prompt.** Use the same public task, contract, checkout, tools and ordinary checks for every worker.
The following text describes the judgment each worker owns. The launch envelope supplies paths, time, model and output schema.

> Implement the requested change. Find a valid existing use that a straightforward implementation could break.
> Write down the observable result the contract requires, then exercise that use through the public entry point.
> Preserve a failing example if you think the contract is ambiguous. Return the patch and the exact requirement you were least able to verify.

An independent author gets the original task, relevant contract and clean base. The author sees neither the implementation nor its rationale.
The first version covers one public promise, that a map crossing a tagged result and a match round-trips exactly.
The maintainer approves this relation, the admissible map schema and the fixture before trials. The runner computes the expectation from the input.
The author chooses the data. Only a failure of the approved relation can trigger this repair. The price of that safeguard is a narrower range of tasks.

> Find two valid maps that differ in one meaningful way. Choose a boundary where a decoder might mistake ordinary data for an instruction.
> Return the smallest pair and the clause that makes both maps valid. If you need an interpretation the clause leaves open, give the disputed input and the two readings.

For example, pass an ordinary map through a tagged return value and a match. Change only the string stored under `ref` from
`plain-data` to `root.steps.missing.artifacts.x`. Each output should equal its own input. A decoder treating a user string as an artifact reference can fail the second case.
Both examples failed on the first E-B3 patch. Use a third, ordinary map such as `{"label":"plain-data"}` as the runner control after verifying it on the baseline.
These public examples test the runner. Keep them out of discovery and confirmation. For a different family such as binding scope, first specify the transformation and the observables it must preserve. Consistently renaming a local binder could preserve the returned value and ordered command log while changing internal names.

**How the handoff should read.** Replace the catch-all `Review(ok, findings)` with a choice that the next step can act on.
This illustrative Workflow Lisp fragment shows the proposed author result. The public fixture defines the permitted keys, sizes and values.

```lisp
(defunion Challenge
  (PAIR (left Map[String, String]) (right Map[String, String]) (clause String))
  (DISPUTE (input Map[String, String]) (clause String) (question String)))
```

**Proposed control flow.** This is pseudocode for a target 2.40 workflow. The case runner and separate views still need implementation.
The action belonging to each branch is visible without reading the prompts.

```text
draft = implement(task, base)
ordinary = check(draft)
if ordinary is unavailable: return INCOMPLETE(draft, ordinary)
if ordinary failed: return repair_once(draft, ordinary)

pair = challenge(task, contract, clean_base)
if pair disputes the contract: return NEEDS_DECISION(draft, pair)
cases = validate_and_seal(pair)
if cases are invalid: return INCOMPLETE(draft, cases)
first = run_cases(cases, draft)
if first is unavailable: return INCOMPLETE(draft, first)
if first passed: return CHECKED(draft, ordinary, first)
return repair_once(draft, first, cases)
```

The challenge follows a green result to concentrate work on false passes. The challenger operates on a separate base view with no draft, previous conversation, test output or shared scratch. A fixed command validates a bounded data format and stores the case bytes outside the editable tree. It runs a known working control on the clean base first. A broken fixture or missing observation reported by the runner yields `INCOMPLETE`. A provider or command that fails to deliver a typed result follows normal runtime failure and recovery. Count such an unresolved run as incomplete in the study.

Once the runner is healthy, a reproducible candidate failure on a valid case counts as evidence for repair. A dispute raised by either worker yields `NEEDS_DECISION` for the maintainer. A run uses two calls on a clean pass and at most three with repair. The independent reader in the discovery study audits the results offline.

> Reproduce this discrepancy on the supplied patch. If the expectation follows from the cited requirement, correct the shared cause and keep the neighboring case working.
> If the expectation conflicts with the contract, give the conflicting clause and an input that distinguishes the two readings. Leave the supplied examples intact.

`repair_once` accepts either a revision or a dispute. A dispute preserves the original patch for a decision. Re-run the ordinary checks and every sealed case on the revision. A remaining behavioral failure returns `BLOCKED`, and a failed execution returns `INCOMPLETE`. A repair triggered by an ordinary failure gets the ordinary checks only. Label such a success `ORDINARY_ONLY`.

Every result identifies the returned patch, check set, per-case observations and outstanding issue. A changed patch invalidates its old receipt. The hidden scorer independently evaluates the final submitted patch, including blocked attempts. The public check status alone can never earn a solve.

**What belongs in the file.** Use a tagged result for a case pair versus a disputed requirement. Keep branching, the one-repair limit and the final check in the workflow. Keep the command adapter responsible for input validation, materialization and observations. Keep role prompts about the task. Use descriptive bindings such as `original`, `counterexample` and `rechecked`. Drop summaries nobody reads. Count helper code, prompt assets and calls when discussing simplicity. The registered study's 50-line bound applies there. The longest line in `test_first` is a 338-character prompt declaration. Use the guide’s file-backed prompt option when a role needs more room. [Current authoring guidance](../../lisp_workflow_drafting_guide.md) · [Capability boundaries](../../capability_status_matrix.md)

### What evidence would justify the extra call?

On the eight direct Sonnet patches the challenger would run eight times to reach one missed defect.

1. Reproduce the two historical E-B3 cases on the first and final patches. Use those outcomes to validate the runner. For a cheap baseline generate pairs by changing one key or value at a time from the public schema.
2. On fresh maintenance tasks with a public compatibility promise, compare that generator and an independent author against the same apparently successful drafts. Seal examples before observing results. Give the direct worker the same case tool. A blind reader resolves whether each new failure follows from the contract. Count true discoveries, false alarms and missing executions.
3. Test correction separately. On matched drafts compare a same-budget self-review with repair given the concrete counterexample. Score the original and both final patches independently. Count rescues and regressions.
4. For the deployment decision include all tasks, wasted calls and failed attempts. Compare the full policy with strong and cheap direct workers, an equal-budget fresh retry and the simplest native script on fresh tasks under the same experiment rules.

The [registered readout](../../../experiments/seed_select/selection_readout.py) tests improvement against Haiku and checks that no arm dominates the finalist. A selected finalist can still cost much more than Haiku. Reserve a claim of dominance for the actual pair that meets both margins.
