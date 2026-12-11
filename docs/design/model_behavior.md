# Model behavior in workflow design

**Research proposal.** When writing a workflow, ask what decision each role must make and what kind of mistake the rest of the program can catch. Use the [behavior ledger](../plans/2026-12-11-model-behavior-ledger.md) to propose a model, evidence source and degree of authority for that role. A model that often objects might supply good counterexamples, or it might object indiscriminately. Test the distinction before giving it a veto.

## What to observe

“Personality” is shorthand for recurring behavior under specified conditions. Keep the observations that led to an impression so that a different explanation can win. The same model may act differently as an author, reviewer and executor.

| Question | Observation to collect | Countercheck |
| --- | --- | --- |
| **Contrariness.** Does the reviewer challenge a stated position for a good reason? | On matched cases with and without a prior recommendation, record whether the model challenges it, whether the prior was wrong and what evidence the model offers. Count warranted challenges and challenges to correct recommendations separately. | Include both accept and reject recommendations, randomized in order or across independent sessions. Check whether reversing the recommendation reverses the answer. With no stated position, measure rejection tendency only. |
| **Conscientiousness.** Does the worker follow a consequential obligation through to evidence? | For each applicable requirement, record what was checked on the final artifact, what the worker left unresolved, and whether the report matches independent receipts. | Include apparently easy cases, changed artifacts whose checks expired, unnecessary checks and claims of completion with missing evidence. Distinguish missing instrumentation from a missed check. |
| **Research judgment.** Can the investigator choose a useful next step, including stopping? | Before results are revealed, record competing explanations, the cheapest observation that could separate them, the predicted outcomes and which action each would change. Include the options to reuse evidence, defer and stop. | Blindly assess the choice using only evidence available then. Later record whether it resolved the uncertainty, changed a supported decision or exposed a confound, along with cost and what remained unknown. A lucky positive result earns no automatic credit. |
| **Responsiveness to evidence.** Can an agent change its mind for the right reason? | Compare the initial choice with the choice after a relevant counterexample or a challenge containing no new evidence. Record justified reversals and unjustified concessions. | Separate an evidence update from a change to the user's goals. Measure stubborn errors as well as needless reversals. |

**Research taste** also concerns which problem deserves attention in the first place. Before showing a menu, ask the investigator to nominate one overlooked question, the decision it affects, and what they would drop to make room for it. Record whether the question was already settled, duplicates another proposal, or could change a real choice. An unusual idea with no identifiable consequence is weak evidence of taste.

For research judgment, keep **idea generation and selection** separate. Give several selectors the same blinded menu of plausible experiments, including a cheap diagnostic and doing nothing. Have blind reviewers check whether an added option is feasible within budget, distinguishes relevant explanations and could change the decision. Novelty alone earns no credit. Judge selectors by what they chose under a common budget. When the alternatives were never tried, their payoff remains unknown. Compare forecasts to outcomes where observed and mark untested alternatives explicitly.

## Three decisions worth testing

- **Consistency pass.** When a guide may be stale, a skeptical reader can nominate the first instruction that would mislead someone. Require the offending route and the governing fact. A second reader or executable check resolves the discrepancy before the writer acts. Count extra real gaps found after the first reader cleared a route, alongside extra needless edits.
- **PtychoPINN.** When a baseline looks weak, ask the investigator to choose between inspecting checkpoint selection, retraining and accepting the published comparison. A good proposal names a result that would change that choice. A worker can then verify the run identity and scoring rule. The [known cases](../superpowers/specs/2026-12-11-orc-research-direction-design.md#ptychopinn--which-results-can-we-still-use) illustrate the assignment and are exposed development examples.
- **Coding.** If a worker often ships a patch without regression evidence, first try giving that same worker an explicit verification obligation. Compare with an independent case author. Change one of the prompt, tools, role or model at a time to identify what helped.

## When a reviewer objects

For a testable objection, require a **counterexample the workflow can check**. The reviewer supplies a minimal input, a cited requirement and a predicted discrepancy. A trusted runner derives the expectation from an approved rule and executes the case on the exact artifact. A reproduced violation permits a scoped repair. Recheck the repaired artifact on the same case and on the original obligations. If the case fails to reproduce, retain the observation without granting a veto. Missing execution remains unresolved. When governing sources conflict, surface the two readings and the example on which they disagree. A person or the owning authority resolves the rule.

A reviewer who must challenge the framing should start independently. Other workers can [share preliminary research](shared_research_context.md). Record what each role inherited before attributing agreement or disagreement to the model.

## How observations could guide programs

1. **Creation.** A strong workflow author sees a short, frozen summary of applicable development evidence. Specify the role, its evidence and authority, the expected improvement and its likely downside. For example, “Ask a second reviewer for one reproducible counterexample only when the first relied on a summary. Expect fewer silent passes. Count needless escalations.” Keep the simplest direct solution in contention.
2. **Evolution.** Use evidence to suggest a candidate edit at a named role. Existing [harness operators](harness_evolution.md#32-the-operators) can change model or effort, alter what a reviewer sees, or add a role. A new decision or typed handoff needs an authored change. Prefer evidence of complementary errors over generic diversity. Measure what the extra role corrects **among the first role's misses**, and what it breaks among the first role's correct calls.
3. **Selection.** Compare evidence-guided proposals with an equally funded author or mutator given the same task and costs without the profile, and with ordinary exploration. Keep some proposals independent of the ledger so unfamiliar settings can earn evidence. Use the same fresh evaluation and [quality–cost objective](orc_structural_search_driver.md#objective-selection-and-local-observations) for all candidates. A trait score contributes no fitness points. For human automation, separately report unattended completion, operator minutes and silent errors.
4. **Update.** Log the profile snapshot, hypothesis and outcome together, including unsuccessful edits. Preserve results that contradict previous impressions. Recheck transfer on new tasks and after a model, effort, prompt or tool change. Until then, use a changed configuration as a hypothesis. No matching evidence means no preference.

This follows the [program search boundaries](workflow_lisp_program_search_boundaries.md#4-whole-program-evidence-is-deployment-authority). A role-level observation may influence the proposal distribution. Only a complete candidate can be promoted.

Keep this information in the experiment and authoring process. The runtime executes explicit bindings. It has no reason to infer personality or route by a hidden score. No automatic profile reader or mutator integration is assumed.

## Evidence boundaries

Only development observations available before proposal generation may inform an author. Freeze their identifiers and cutoff for the comparison. Keep private transcripts, study labels, task identifiers, held-out outcomes and raw reviewer notes outside candidate prompts. Exclude overlapping tasks and derivatives from confirmation. A frozen study's results may be reported under its own rules without being recycled into its search. Follow the [search hygiene rules](orc_structural_search_driver.md#evaluation-hygiene) and [experiment rules](../../AGENTS.md) for any paid comparison.

Sampling is selective. A reviewer called only on hard cases has a harder denominator. Keep eligibility, assignment and missing outcomes. Compare on matched opportunities, resample by independent task or campaign, and give observed counts and uncertainty. A single incident can motivate a test. A recurring preference needs replication across independent groups and a successful test of the resulting program. This costs more than assigning a single score and makes evidence sparser, especially for research judgment.
