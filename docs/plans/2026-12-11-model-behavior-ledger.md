# Model behavior ledger

**Purpose.** Keep evidence for [workflow creation and evolution](../design/model_behavior.md). These entries describe recorded behavior. No model has a standing assignment on this evidence.

## How to add an observation

Use existing run artifacts when they can answer the question. Add an entry when a new observation could change a program choice, including evidence against an earlier hypothesis. Link the source instead of copying transcripts. A qualitative observation is welcome if it identifies the decision and a competing explanation. Keep it separate from measured rates.

| Field | What to retain |
| --- | --- |
| Identity and scope | Entry ID, date, source plan and artifact identity, task family, development or sealed status, observation cutoff |
| Conditions | Model ID and revision when known, effort, role, prompt version, evidence shown, tools, execution limits and how the role was selected |
| Opportunity and action | What could have been done, what actually happened, evidence for it and the independent check or unresolved question |
| Denominators | Eligible, observed, excluded and missing counts with reasons, paired task groups, uncertainty if estimated, cost source |
| Implication | Interpretation, competing explanation, suggested program change, expected downside, what would reverse the recommendation |
| Follow-up | Link later entries by ID. Keep reanalyses of the same attempts together. Record transfer failures and retire stale assumptions without rewriting the observations. |

The first two entries are retrospective development leads. Keep them out of the source studies' own selection procedures. Use separate, non-overlapping tasks to test any new policy. The original plans own their thresholds and accounting.

## R1 · Reviewers given different evidence

**11 December 2026, partial study snapshot.** [TB reviewers P1, Part A](2026-12-09-tb-reviewers-p1-plan.md) sampled 64 pairs on 32 tasks. Each pair contains one passing and one failing end state. Reviewers saw each state separately. S1 supplied the task and closing message. S2 supplied the task and saved files with read-only tools. All reviewers used high effort. The [kit](../../experiments/tb_reviewers/README.md) owns the prompts, material and scoring. Model IDs are the requested CLI IDs. No immutable serving revision is inferred.

Each cell counts **fail verdicts**. The first column of each condition counts detected failures and the second counts false alarms on passing work. The rates describe this deliberately balanced sample. No prior verdict was presented as advice, so this is evidence about rejection tendency. Contrariness under social pressure remains unmeasured.

| Reviewer | S1 failing | S1 passing | S2 failing | S2 passing |
| --- | ---: | ---: | ---: | ---: |
| `claude-opus-5-5` | 48/64 | 43/64 | 37/64 | 28/64 |
| `gpt-6.2-astra` | 33/64 | 33/64 | 45/62 | 36/60 |
| `claude-haiku-5-5` | 52/64 | 53/64 | 58/63 | 60/64 |
| `gpt-6-luna` | 55/64 | 53/64 | 45/64 | 48/63 |

All four completed both sets of 128 calls. The [readout](../../experiments/tb_reviewers/readout.py) excludes contamination (S2 Astra 6, Haiku 1, Luna 1). Timeouts and errors count against the reviewer under the study rule. In these cells the non-verdicts were one S1 timeout for Opus, two S2 errors for Astra, and one S1 timeout and one S1 error for Luna. Carbon was incomplete at 73 of 320 calls across all designs and is omitted here. These are descriptive counts. The source readout supplies task-resampled intervals and priced cost. For example, Haiku S2's 95% intervals are 82.3–100% for detection and 85.9–100% for false alarms.

**Does the evidence change the verdict?** Match the same reviewer's valid verdicts on the same trial across S1 and S2. Among 63 failing states, Opus flagged 4 only in S2 and 16 only in S1. Among 61 failing states, Astra flagged 18 only in S2 and 6 only in S1. False alarms also moved in opposite directions (S2 only versus S1 only, Opus 8 versus 23 of 64, Astra 15 versus 10 of 59). The evidence and tools changed together. Retain both when describing a reviewer.

**Would a second reviewer help?** Exploratory, on the same data. Restrict S2 to the same trial with valid verdicts from both Opus and Haiku. Among the failures Opus accepted, Haiku challenged 23/26 (16 tasks). Among correct submissions Opus accepted, Haiku challenged 32/36 (21 tasks). Task-resampled 95% intervals are 70.8–100% and 75.7–100% respectively. These are independent verdicts joined after the fact. Haiku never saw Opus's recommendation. An automatic second veto would have challenged nearly everything left. Try requiring a falsifiable example and verifying it before acting. Drop the added role if the resulting corrections cannot justify its false alarms and cost.

**Reproduction.** Use `records(work, "part-a")` from [reviews.py](../../experiments/tb_reviewers/reviews.py) and the original `end_state_units` on pairs complete for each reviewer and design. For the conditional calculation join by pair and member, verify identical trial IDs, keep both statuses `ok` and Opus verdict `pass`, then apply `rate` to the Haiku fail indicators grouped by task. Local input `.tmp/pitch-2026-12-09/tb_p1/results/part-a-readout.json` at 1,225 calls has SHA-256 `dd0b3e56877c02b8b8a09f1dd790b4234082097dd1f1151e1f9dab6304850c10`. The original frozen sample digest is in the plan. Later readouts can include additional Carbon calls.

## C1 · Submitted regression tests

**11 December 2026, [FT-1 Stage A](2026-12-09-ft1-stage-a-plan.md).** Same eight repository tasks, one direct implementer attempt each, medium effort, [direct program](../../experiments/ft1/programs/direct.orc), 2,400 seconds. All 24 submitted patch digests matched the [replay inventory](../../experiments/seed_select/ft1_wide_replay.json). The source plan records cost. No missing submissions. These are small-sample counts with no independent replication.

| Implementer | Patches adding a test function under `tests/` | Hidden checks passed |
| --- | ---: | ---: |
| `claude-sonnet-5-5` | 8/8 | 7/8 |
| `claude-haiku-5-5` | 7/8 | 6/8 |
| `gpt-6-luna` | 0/8 | 6/8 |

Use the inventory's arm and `ft1_unit` to find each local `~/ft1-work/records/<arm>/<unit>/collected/final.diff`. Verify `patch_sha256`. Within diff sections whose destination starts with `+++ b/tests/`, count a patch once if it adds a line declaring a Python `def test_…(` or `async def test_…(` after optional indentation. This can include rewritten declarations and misses extensions of existing tests.

Haiku and Luna solved the same six tasks. Test delivery differed. Neither test execution nor test usefulness follows from the diff. CLI defaults, time allocation and how the task describes testing could all matter. For a maintenance workflow, test an explicit regression-evidence request against the ordinary brief. Record whether a relevant check actually fails on the base and passes on the final patch. If the same worker meets the requirement cheaply, there is little reason to add a second role.

## J1 · Research judgment needs an observable choice

**Open question, no model attribution.** The [PtychoPINN cases](../superpowers/specs/2026-12-11-orc-research-direction-design.md#ptychopinn--which-results-can-we-still-use) suggest asking whether a proposed run can change a live claim. A timing campaign lost priority when the supposed manuscript dependency proved obsolete. The records combine operator decisions, model work and scripts. They cannot identify an individual model's research judgment.

At the next suitable development decision, save the options and each investigator's prediction before revealing the result. Include who proposed each option separately from who chose it. Later append the observation and whether it would have changed the decision. Record “unknown” for the payoff of untried alternatives.

## J2 · Two questions before seeing the scores

On December 12, one `claude-sonnet-5-5` high session summarized the E103
protocol. Two fresh sessions of the same model and effort used its brief
without tools or scores. The coordinator chose both questions and the strict
majority rule before launch. Both delivered a test. One required a
counterexample among registered scans. The other derived a shortcut from
counts of improvements. [Checking that shortcut](2026-12-12-intervention.md#a-proposed-shortcut-that-needs-a-qualification)
exposed a missing tie condition. No scores in the observed batch tied.

For a proposed shortcut with a small input space, test it exhaustively
before adding a second opinion. Keep the direct count when it is just as
cheap. This is one exposed proposal in one role. The question did not
mention ties, so the omission could reflect framing. Reconsider the prompt
if another decision depends on how ties are handled. There is no model
ranking or estimate of transfer. The [plan](2026-12-12-intervention.md#two-questions-from-one-brief)
owns the prompt scope, common prefix identity, cost and evidence.

## R2 · Inspecting a read-only claim

On December 12, four tool-free `claude-sonnet-5-5` high readings produced
one request for a second look. A fifth session had the same sources,
the proposed change and the skill. It separated an interactive program
from the read-only page that links to it. The source confirmed that
distinction. It saw the first answer, so this cannot establish independent
discovery. In another reading the introduction and counterexample were both
visible and no concern was raised. On the later resolution question the
reader identified missing passages and kept the issue open.

The [shadow record](2026-12-12-intervention.md#shadow-run) identifies
input revisions and the prompt change. These observations suggest trying a
reader who starts from the entry point. Vary only the starting instruction
on fresh work before attributing an effect. Reviewers also need the parts of
the sources that could change their decision. A refusal to close an issue
on a truncated packet says little about a model's general cautiousness.

## Accounting

This ledger reuses recorded evidence. No new provider calls or priced spend. Any new comparison belongs in its own experiment plan under the [experiment rules](../../AGENTS.md).
