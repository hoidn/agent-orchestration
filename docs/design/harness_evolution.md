# Harness specialisation by program evolution: design, plan and stage 0 results

**Role:** research design and stage 0 record of the harness-evolution track (owner's question, 2026-12-09: "is there enough emphasis or dedicated track on program evolution as method for harness specialization"). **Status:** `Designed`; accepted by the coordinating session on 2026-12-09 as the track's working design, not as a repository contract. The zero-spend kit is built and tested on stand-in agents (`experiments/harness_evolution/`); no paid experiment had run when this page was written. The [plan](../plans/2026-12-09-harness-evolution-plan.md) owns what is approved, the caps, the ledger and every result after stage 0; the [program-search boundaries](workflow_lisp_program_search_boundaries.md) and `AGENTS.md` (experiment rules) govern where this page differs from them.

No model or provider was called and no agent was started for anything on this page: every number is printed by a script of the kit (its [README](../../experiments/harness_evolution/README.md) says how to rerun each; records are untracked under `.tmp/pitch-2026-12-09/harness-evolution/results/`) or is quoted from a paper read on 2026-12-09 in full text by three reading sub-agents (notes with quotations, untracked, in `.tmp/pitch-2026-12-09/harness-evolution/literature/`). Code facts are from `main` at `88c17a7d2` and from commands run that day. Marks: **[M]** measured here; **[S]** simulated from public trials under a stated assumption; **[L]** read in a paper; **[A]** an assumption.

## Summary

**The question.** On a task family with executable verifiers, does a search that mutates a typed harness program produce a harness that beats its seed and the best hand-written harness on sealed held-out tasks, where random proposals and repeated sampling at the same spend do not; is the harness found for one family better on that family than the one found for another; and is the search cheaper on a typed program than on a script?

**Why the published nulls happened, and what this design does about each.** By this page's rule most of them are inconclusive rather than null: their intervals, where they have one, include the 5 to 10 points that matter (section 2.1).

| Cause, as the papers themselves show it | This design |
|---|---|
| Validation by one rollout per task on 11 to 34 tasks. From public per-trial variance that resolves 14 to 34 points; candidates differ by about 8. The same paper's fix, 16 rollouts, raised its final score | A race sized from measured variance; a first paid step that measures the family's variance before any search |
| "Best observed wins": the winner's curse (in-loop gains of 7 to 9 points re-measure to about zero) | A paired gate against the incumbent on the same units at a stated level; each search's final program confirmed by a fixed-size paired comparison on fresh tasks (section 4.5) |
| Scores reported on the tasks searched (four of five Terminal-Bench systems); where a held-out set existed, no gain or p = 0.45 | Tasks split before the search; a held-out set scored once, after which the ledger refuses search rows |
| Edits that memorise tasks; evaluators with shortcuts; model judges at chance | Mechanical operators cannot name a task; proposed text is checked for task identifiers; oracle check on both sides of every task; fitness is a verifier and a price, never a judgment |
| Gains that are several attempts, not a better harness | Best-of-k is inside the search space and an equal-cost control outside it |

A typed closed program removes the judge and makes neutral edits free. It does not remove trial noise, the winner's curse or overfitting: those are removed by protocol, which the substrate can enforce. The positive held-out results of 2026 (AutoSaddler +9 to +10, HarnessFlow +11, Scale and Selection +16, OO-Harness +16) share exactly that protocol.

**Built today, at zero spend** (kit `experiments/harness_evolution/`, 76 tests, no model called).

- Three seed harness programs (one agent; plan, change, check, repair; two candidates across vendors, selected by the check, repaired), compiling and run end to end on stand-in agents.
- Nine semantic operators and a crossover over program source. **116 mutants: all compile, all are distinct programs, all run to the end.** The repository's textual structure operators compile 20 times in 446.
- Reuse, measured with the planner on `main` and the fork design's soundness rule: **a sound fork keeps 27 to 52% of a mutant's provider calls**; on a trial whose first check passed, **a third of the mutants are neutral and cost nothing**; 23% of plans cut at a command step, where no snapshot exists today. Half to three quarters of a whole run per mutant, not an order of magnitude.
- The search loop (race, paired gate, ledger, caps, stop rules, sealed held-out scoring) with a pluggable fitness function, run on the public-data simulator and on stand-in agents with scripted pass rates, where it found the family's own edit.

**Stage 0 on public Terminal-Bench 4.1 trials: compositions of leaderboard entries evolved on half the tasks, scored on the other half; 20 seeds; a random-proposal control at equal evaluations.**

| | Held-out against the seed | Against the random control | Promotions truly better on held-out tasks |
|---|---|---|---|
| A selector of accuracy 0.8 exists; evolution with the gate | **+8.0 points (+3.8 to +12.5)**; 73.5 against 65.5 | +1.1 (−0.0 to +2.4) at 160 evaluations; **+4.2 (+3.1 to +5.5) at 20**; +2.7 (+1.2 to +4.3) under trial noise | **86% of 96** |
| The same, "best observed wins" | +5.4 (+0.1 to +10.8), falling as the budget grows | **−2.2 (−4.5 to −0.0)** | **46% of 604** |
| Only the selectors that exist today; evolution with the gate | −0.2 (−2.5 to +1.7) | +0.3 (−0.7 to +1.1) | 57% of 30 |
| The same, "best observed wins" | −1.9 (−6.7 to +3.0), with **+10.7 on the search half** | +0.1 (−1.8 to +2.0) | 40% of 373 |

Read together: the audits' pattern (a gain on the searched tasks that is not seen on held-out tasks) reproduces on public data when the greedy rule is used, and a held-out gain appears under a paired gate once a selector at 0.8 is granted. With today's selectors the gated loop stays at the seed (−0.2, −2.5 to +1.7: a gain above 1.7 points is excluded; a smaller one is not, and there the comparison is inconclusive). Evolution's edge over random proposals is resolved at the budgets a paid search can afford (+4.2 at 20 evaluations) and inconclusive at the largest (+1.1, −0.0 to +2.4). **Against the leader the comparison is inconclusive, which is insufficient statistics and not a null:** +2.3 points (−2.2 to +7.1) at 0.8, with a standard error of 2.4 points, so the design could detect only 6.7 points or more and cannot tell a gain of 2 to 3 points from none (section 10.6 says what would). With today's selectors the evolved policy is 6 to 7 points below the leader (−6.0, −12.1 to +0.2, exact fitness; −7.3, −13.2 to −1.6, sampled). The 8 points between the two worlds are the harness study's finding again: the reviewer's accuracy decides.

Two more free tests. **Tiers:** named by role (strongest drafts, second takes over), structures rank alike with cheap and strong entries (rank correlation 0.76, 0.06 to 0.93; the same best structure at every tier); named by vendor the correlation is 0.57 (−0.07 to 0.89), and the paired difference between the two namings is +0.19 (−0.45 to +0.76): the direction favours roles, and the comparison is inconclusive: 66 tasks do not tell the two namings apart. **Families:** on public task categories the specialisation contrast is inconclusive: +0.8 points with a standard error of 2.5 (−4.2 to +5.8) when the tasks are the sample, so only a contrast of 7 points or more was detectable (the standard error of 0.6 reported first was over splits that re-use the same 52 tasks, and understated it). Resolved: specialists trained on half as many tasks are 4.2 points below a generalist (−7.3 to −1.2).

**Power.** Telling a harness from its mutant takes about 120 paired task-trials for 10 points and 490 for 5 (tasks fixed); a claim about unseen tasks needs 29 to 127 tasks for 10 points. At the Haiku tier on repository edits that is USD 37 and USD 146 a finalist; on Terminal-Bench with strong models USD 500 to 6,800. Under trial noise stage 0's gain took 4,000 task-trials to appear. **Whole-harness evolution on Terminal-Bench with strong agents under test is therefore not affordable, and the plan does not do it.**

**Allocation** (section 4.5, simulator, held-out tasks). Picking the best of 3 to 6 candidates, top-two Thompson sampling and successive elimination need as many trials as equal paired allocation (384 to 1,536 to name the search tasks' best within 2 points 90% of the time), successive halving up to twice as many; on held-out tasks no rule and no number of trials does better than the task sample allows (more than 2 points worse 16 to 52% of the time at 6,144 trials). Frozen for stage 1: equal paired allocation, at the planned 192 units a generation; a promotion is confirmed by a fixed-size paired comparison on fresh tasks, which in stage 1 is the held-out scoring already planned. Stage 1b and the benchmark pilot keep their trial counts.

**The plan.** Programs are written and mutated by strong models (the owner's correction of 2026-12-09) or by the mechanical operators; cheap models are workers inside the programs. The Sonnet ceiling is opened for the mutator in every stage, and for agents under test in stages T and 3.

| Stage | What | Priced | Decision |
|---|---|---|---|
| 0 | this document | 0 | done |
| 1 | Proposer smoke (do strong models write admissible, new programs?); variance and effect pilot on repository edits; then evolution against the random control, best-of-k and the hand-written pipeline on 20 held-out tasks, with a script arm for the cost claim | USD 80; 180; 1,550 | a held-out gain above the control → stage 2; matched by the control → the proposer is the lever, not the loop |
| T | Three structural contrasts at a cheap and a strong worker tier | USD 1,000 | signs and sizes agree → search cheap, confirm strong (path A); else strong workers in the last rung (path B) |
| 2 | Specialisation: small against large repository edits; the interaction contrast on held-out tasks | USD 1,550 | contrast excludes zero → specialisation; else a general improvement, said so |
| 3 | Terminal-Bench, strong models: evolve the **reviewer** on recorded end states, where one evaluation costs USD 0.02 to 0.60 and the label is the public verifier's; screen whole programs in the simulator with measured rates; race five programs live on 15 tasks; one scored run | path A about USD 7,000; path B 10,000 to 13,000 | 75.7 observed differs from the leader's 71.2 |

**First three paid experiments:** (1) proposer smoke, 150 calls, cap USD 80; (2) variance and effect pilot, 288 units, cap USD 180; (3) reviewer search on recorded end states after the harness study's reviewer test, cap USD 800. Together at most USD 1,060.

**What the language needs.** Nothing to start. To cut cost: fork under an edited program (today one changed setting only), and snapshots before command steps. For stage 3: the harness study's list (a failed or timed-out call as a value first), and price rows for the strong models. The 250-line loop stays outside the package.

**The claim about the typed language** is stated as a number: the same search reaches the same held-out pass rate at no more than 75% of a script-based search's priced cost, the saving split into four ledger terms; tested by a script arm for USD 300; refuted under 10%.

## 1. The question

**On a task family whose every task has an executable verifier the agent cannot alter, does a search that mutates a typed harness program, at a stated priced budget, produce a harness whose pass rate on sealed held-out tasks of that family exceeds its seed's and the best hand-written harness's by a margin declared before the run, when random proposals and plain repeated sampling at the same budget do not; and does the harness found for family X beat the one found for family Y on held-out X while losing to it on held-out Y?**

It is refuted, part by part, by: a held-out difference from the seed whose interval excludes the declared margin; a difference from the random-proposal control, or from best-of-k sampling, at equal spend whose interval excludes the declared margin; an interaction contrast between families whose interval excludes the declared margin (then the result is a general improvement, not specialisation). An interval that includes both zero and the declared margin refutes nothing and supports nothing: it is reported as inconclusive, with the estimate, the interval and the smallest effect the design could have detected, and the word null is kept for an interval that excludes the margin. A third, separate claim concerns cost: that the typed substrate makes the same search cheaper than a script-based one. It has its own test (section 9) and can fail while the first two hold.

## 2. What the literature searched, what it found, and why

### 2.1 The audits and the nulls

Four papers were cited against this line of work. Only two of them report the nulls; all four were read in full (`.tmp/pitch-2026-12-09/harness-evolution/literature/audits.md`).

| Paper | Searched over; who proposes | Fitness; tasks × trials | Held-out protocol; seeds | Result | Why, and how firmly the paper shows it |
|---|---|---|---|---|---|
| Rethinking the Evaluation of Harness Evolution, [2607.12227](https://arxiv.org/abs/2607.12227) | A whole harness (prompts, tools, middleware, skills, memory) from a bash-only start; the meta-agent is the policy's own model; 5 rounds in a chain | Terminal-Bench 2.1 verifier, or the agent's own judgment; 89 tasks, **1 rollout per task per harness** | 45 / 10 / 34 tasks; 2 runs; no variance reported | Held-out, three models: +1.2 / +0.0 / −1.4 points, mean +0.0. At equal rollouts it loses to plain parallel sampling (pass@1 69.7 against 82.0 with unit tests) | **Shown:** the in-sample gains are several attempts, not a better harness (pass@1 flat, pass@5 up). **Shown without an interval:** the held-out result reported as a null, on 34 tasks × 2 runs (inconclusive by this page's rule: it resolves about 14 points). **By inspection:** edits "memorize fixes rather than distilling strategies". **Suggested only:** noisy self-feedback, a model ceiling |
| The Resolution Hypothesis, [2611.23068](https://arxiv.org/abs/2611.23068) | Seven methods (prompts, skills, memories, three harness methods); 1,030 evolution runs, 2.1 million test trajectories | Verifier pass or model judge; **validation is one rollout per task** | Train / validation / test, all scores on test; 8 runs per configuration | Evaluation noise 1.0 to 4.5 points and run-to-run spread up to 12.3; 23 runs to separate a 3.4-point margin on Terminal-Bench. On a frozen pool of 100 candidates, one execution picks the better of two 49.7% of the time (rank correlation with true quality 0.054); model judges 45.4 to 49.0%. In-loop gains of 6.9 to 9.0 points re-evaluate to +0.4 to −3.2 | **Shown:** noise exceeds the differences; the winner's curse; large published gains are evaluator shortcuts (one appended sentence recovers a median 90% of them; repaired evaluation: 17.6 → 0.8 points). **Also shown:** better candidates exist (the pool's best is 8.3 points above its mean), and **averaging 16 validation rollouts raises the final test score from 61.4% to 64.4%**. It states that program evolution with deterministic scoring is outside its experiments |
| Do Agent Optimizers Compound?, [2607.14004](https://arxiv.org/abs/2607.14004) (a vendor's report; one of three methods is the vendor's) | A prompt (GEPA), harness code (Meta-Harness), several artifact kinds (the vendor's) | Terminal-Bench 2.0; 12 then 22 hard tasks, 2 trials each; 200 rollouts a phase | "Transfer" includes the 12 searched tasks; one run per method | GEPA 70.8 in sample, 54.5 on the union (baseline 56.8); Meta-Harness 68.2 then 59.1; the vendor's 72.7 then 77.3 | **By inspection:** GEPA's prompt grew from 5 to 195 lines of lessons tagged with task ids. No variance; one trial is 4.2 points of a 12-task score |
| Evolution or Illusion?, [2609.19799](https://arxiv.org/abs/2609.19799) | Programs scored by deterministic evaluators (not harnesses) | Exact evaluators; 40 seeds × 200 iterations | No held-out set | Which search method ranks first flips with the budget and the seed count; one evaluator is exploitable (a scheduler that runs 3 of 300 transactions scores 4 times higher) | **Shown:** single-seed, single-budget comparison; an incomplete evaluator |

**The "selection at chance" result is arithmetic, not a law.** The frozen-pool test selected among candidates whose true quality spans about ±8 points, on 11 tasks with one rollout each. By the power arithmetic of section 4, computed from the public Terminal-Bench 4.1 trials, 11 single-rollout tasks resolve a difference of about 34 points; nothing smaller. The held-out null of the first paper has 34 tasks × 2 runs behind each number, which resolves about 14 points. Neither excludes real differences of 5 to 10 points, so both are inconclusive at that size, not nulls; both show that the budgets those methods spend on evaluation cannot see them. The same paper's remedy worked when tried: 16 rollouts per candidate instead of one.

### 2.2 The systems

Read in full (`.tmp/pitch-2026-12-09/harness-evolution/literature/systems-2026.md`, `.tmp/pitch-2026-12-09/harness-evolution/literature/foundations-positives-tools.md`). "Same tasks" means the reported score is on tasks the search optimised on.

| System | Candidate; any check before running | Proposer; search | Fitness; trials | Held-out evidence | What the search changed | Budget |
|---|---|---|---|---|---|---|
| Meta-Harness, 2603.28052 | One Python file; a small interface test | A coding agent that reads every earlier candidate's code, scores and traces from a file system | Verifier pass; trials per task not stated | Terminal-Bench 2: **same 89 tasks** (76.4 against a hand-written 74.7). Text classification: 9 unseen datasets, 73.1 against 70.2. Maths: 200 unseen problems on 5 other models, +4.7 | An environment snapshot taken before the agent loop starts, about 80 lines; prompt edits made things worse. Removing raw traces from the proposer's view drops the median search score from 50.0 to 34.6 | Hours a run; dollars not given |
| AHE, 2604.25850 | A workspace of seven component kinds; a syntax check | One lineage, each edit with a prediction and a rollback | Verifier pass, 2 trials | **Same 89 tasks**; the 77.0 headline is the best score seen during the search. Unchanged on SWE-bench Verified: +0.4 | A guard against deleting finished outputs, a check before finishing, memory. The system prompt alone scored below the seed | 32 hours, one campaign |
| DarwinX, 2608.07545 | Skill and code layers, additive edits | A population; a child is kept if it solves something new and loses little | Verifier average over 3 to 5 trials | Terminal-Bench 2.1: **same 89 tasks** (75.5 → 83.2). TerminalWorld: 41 disjoint tasks, 25 → 28 solved, **p = 0.45 by the authors' own test**; the training score reached 1.000 while held-out stayed at 68.3% | Seven skills of the kind "check the result against the task's acceptance contract" | Not given |
| MILO, 2609.38349 | One Python file | Coding-agent mutators on three islands, an orchestrator agent | Hidden tests, 3 trials | Re-evaluated on the full benchmark, **search tasks included** (74.1 → 86.1) | A minimal deliverable first, a deadline governor, an independent verifier sub-agent that must sign off | 72 hours a search |
| AEvo, 2605.13821 | The search procedure itself | A meta-agent edits the procedure | A protected evaluator | **No split described**; the best score reached in a run | Pass@K sampling scored locally, a fresh-exploration prompt, a validate-or-submit controller. **16 of 100 candidates invalid** on one task: the only system that reports this | Three runs a setting |
| FloWright, 2610.01026 | Per-task workflow graphs | Not a search: small models trained by reinforcement learning to write workflows | Rule-based metrics | Clean splits; gains shrink with distance (+7.3 in distribution, +4.2 out of domain); one seed | Model weights | Not given |
| Darwin Gödel Machine, 2505.22954 | The agent's own Python | An archive of agents | SWE-bench and Polyglot subsets | Cross-benchmark: 14.2 → 28.9 | Tools and workflow of the coding agent. **Only 51.3% of children keep basic code-editing ability** | About USD 22,000 a run |
| AFlow, 2410.10762; MermaidFlow, 2505.22967 | Python workflows; typed Mermaid graphs with a checker | Tree search; constrained operators | Validation accuracy, 5 runs | Test split: MermaidFlow 80.8 against AFlow 78.7 | **About 50% of AFlow's generated code runs; over 90% of MermaidFlow's is valid.** No paper measures what that saves | Short tasks |

### 2.3 Positive results with held-out evidence, and what they share

| Work | Held-out protocol | Held-out gain | The authors' account of why |
|---|---|---|---|
| AutoSaddler, 2608.23041 | Train, development and test sets from different task groups (other repositories) | +9.0 (GAIA2), +9.6 (SWE-Bench Pro), +10.0 (Terminal-Bench 2.0), mean of 3 test runs of one search | Deep failure diagnosis, targeted patches, **selection by a development set**: without that rule 62.0 → 50.6 |
| HarnessFlow, 2611.06254 | Disjoint validation and test sets | 58.6 → 69.5 over six benchmarks (Meta-Harness 65.5) | **Each harness run 5 times** per evaluation; tree search; a library of parts |
| Scale and Selection, 2609.39304 | Held-out robot tasks | 51% → 67% | **Large rollout batches** (small ones overfit) and **promotion only when a revision beats the incumbent on the same fixed cases**; unconditional acceptance drifts down |
| HarnessCompass, 2608.01918 | 50 search tasks, 450 unseen | 60.4% against 54.7% for AHE | **Only task-agnostic edits allowed**; one component at a time |
| OO-Harness, 2610.28380 | Frozen harnesses on disjoint tasks, 3 runs | 61.6 → 77.4; single global harnesses from Meta-Harness and AHE reach 63.9 and 64.2 | **Specialised harnesses and a router** beat one global harness on heterogeneous tasks |
| Huxley–Gödel Machine, 2510.21614 | Unseen SWE-bench Lite tasks | 34.8 → 40.1 | Evaluation one agent–task pair at a time with early stopping; 2.4 times fewer CPU hours |
| Better Harnesses, Smaller Models, 2607.08938 | 20 / 20 / 60 splits | Significant on 16 of 21 task–model pairs | Adaptation works on **less diverse** task sets (rank correlation with diversity −0.96) |
| The paper of 2.1's second row | 16 validation rollouts per candidate | 61.4% → 64.4% mean final test score | Resolution |

What the successes share: a split by task that the search never crosses; several trials or large batches per decision; a paired gate against the incumbent on the same cases; edits that cannot name a task; and, on mixed task sets, specialisation with a router. None reports the cost of invalid candidates, reuses work between candidates, or bounds a candidate's cost before it runs.

### 2.4 Which causes a typed closed program with exact verifiers removes, and what the design does about the rest

| Cause of a null | Removed by the substrate? | What this design does |
|---|---|---|
| Too few task-trials to see the differences selection must see | **No.** A trial of a stochastic agent is as noisy here as anywhere | The race and its gate are sized from measured variance (section 4); the first paid step measures that variance for the family before any search (experiment 2); differences under the resolvable size are reported as inconclusive, not as nulls |
| Fitness judged by a model | **Yes.** Fitness is a verifier's pass and a priced cost; no model judges anything | This repository's own two judge calibrations failed where hidden tests saw a 9.7-point gap; no judge appears in any stage |
| Selection on the search set; the winner's curse | **No**, but the protocol is enforceable | Tasks split before the search; a paired gate on the same units at a stated level; the held-out set scored once by a function that then refuses further search rows (`Ledger.holdout`); each search's final program confirmed against the seed on the held-out tasks by a paired comparison of a size frozen beforehand (section 4.5) |
| Edits that change nothing | **Partly, and for free.** Two edits that compile to one program share one identity, so nothing is evaluated twice; an edit that cannot affect a given trial is detected by planning it against the parent's journal, and costs nothing on that trial | Measured in the census: all 116 mutants compile to distinct programs; on runs where the first check passes, a third of the mutants are neutral on the trial (section 3.4) |
| Overfitting to named tasks; evaluator shortcuts | **Partly.** A mechanical operator cannot write task-specific text; a model-proposed prompt can | Model-proposed text passes a check that it holds no task identifier or string from a task statement; the oracle check runs both sides of every task (reference passes, untouched base fails); the check a harness runs is frozen (`specs/io.md`, "Frozen closures") and the scoring verifier is outside every run |
| Cost | **Partly.** Refusal before spend, reuse of what an edit did not touch, a call bound per program | Counted in the ledger as four separate terms and tested against a script-based arm (section 9). Stated plainly: reuse saves a quarter to a half of a mutant's calls, not an order of magnitude |
| A model ceiling, or a family where structure does not matter | **No** | A family qualifies only if the seed's pass rate leaves headroom (20% to 80%) and at least one structural edit moves it by a resolvable amount in the pilot (experiment 2) |
| Gains that are just more attempts | **No** | Best-of-k sampling is an operator inside the search space and an equal-cost control outside it; the claim is on cost-matched held-out pass rate |
| One seed, one budget | **No** | At least three search seeds an arm; results reported along the budget, not at one point |

## 3. The representation and the operators

### 3.1 What a harness program is

A harness is one `.orc` module in the repository's one-file style, in a **stage style** that the operators rely on (the kit's README):

- the entry `run ((task String) (repo String)) -> Outcome` has one `let*` whose bindings are the stages, then one tail expression;
- every agent call is a `provider-result` with a role `providers.<vendor>`, a prompt with three fills (`task`, `repo`, and `notes`, the one slot through which an earlier result reaches a later call), and its model, effort and time limit as literals at the call;
- every role returns its own record type (`Plan`, `Change`, `Fix`, `Review`), and every check is a command step with a typed result (`CheckReport`, `Signal`);
- the stage that makes the change is the binding `draft`, alone or closing a block of candidates.

Three seeds, all compiling and run end to end against stand-in agents on a closed `PATH` [M]:

| Seed | Structure | Effect sites | Stand-in run |
|---|---|---|---|
| `experiments/harness_evolution/seeds/single.orc` | one agent | 1 | 1 call |
| `experiments/harness_evolution/seeds/plan_check_repair.orc` | plan; change given the plan; up to two rounds of the visible check and a repair given its output | 4 | 2 to 4 calls |
| `experiments/harness_evolution/seeds/candidates_select.orc` | two candidates from two vendors, one after another in one repository (the tree saved and put back between them by command steps, so the program stays serial and forkable); the visible check selects; the selected tree is put back; one round of check and repair | 11 | 2 to 3 calls |

Their inputs and command names are those of FT-1's kit (`task`, `repo`; `dev-check` with the same `CheckReport`), so they run in its launcher unchanged; the third needs two more command boundaries (`save`, `restore`), supplied by `experiments/harness_evolution/standin/task/ws.py`.

A program outside the stage style is not an error: an operator that does not find its pattern yields nothing [M: `experiments/ft1/programs/direct.orc`].

**Who writes programs** (the owner's correction of 2026-12-09: "why are you making cheap models write .orc workflows. that doesnt make sense"). Programs are written and mutated by strong models, or by the mechanical operators below, which are deterministic edits and involve no model. Cheap models appear inside the evolved programs, as workers under checks. A cheap model as mutator appears once, as a breadth arm of the proposer smoke beside the strong ones, because what it costs to let a cheap model propose is itself a number worth having; it is never the default.

### 3.2 The operators

| What the brief asks to vary | Operator (`experiments/harness_evolution/operators.py`) | Mechanical or proposed | The edit |
|---|---|---|---|
| Model, effort or vendor at a role; time allocation | `setting` | mechanical | at one call: another model of the same vendor, another effort, another time limit, or another vendor's role with one of its models (closed tables) |
| A repair loop's bound | `rounds` | mechanical | the literal after `:max`, 1 to 4 |
| What a prompt is given | `context` | mechanical | the `notes` slot of one call set to nothing or to a text field of any earlier result in scope |
| Add or remove a role | `plan`, `review` | mechanical | a planning call before the draft, feeding it; a reviewer (any vendor and model) after the draft and a revision when it objects; each with its inverse |
| A check before the end; a bounded repair loop | `check_repair` | mechanical | the tail replaced by the check-and-repair loop, or back |
| Fan out candidates; their number | `candidates` | mechanical | the candidate block regenerated for one more candidate (any vendor and model) or one fewer, 1 to 3 |
| The selector | `selector` | mechanical | first passing candidate, or last passing |
| A per-task branch on a typed signal | `route` | mechanical | a command returns a typed signal before any agent runs; one stage becomes `(if (> signal.files K) Y X)`, Y being X with a stronger setting |
| Crossover at a role boundary | `crossover` | mechanical | one program's stages up to its `draft`, the other's after it, declarations merged |
| Prompt wording; a new role, check or signal no operator has; a selector that reads and tests | a **mutator agent**, always a strong model (`claude-opus-5-5`, `gpt-6.2-astra`, the strongest Gemini model; never a Fable model): one typed call given the parent's source, its failing trials with their check output, and the journal's typed results; returns a whole new source | proposed by a model | whatever it writes; it is data until the ordinary compiler admits it |

**What the language must gain for either class: nothing.** Every mechanical edit above is written with forms that compile today (a stage whose value is an `if` over two agent calls, a routing test on a command's typed result, candidates in sequence with the tree saved and restored by commands); 116 of 116 mutants are the evidence. The mutator is an ordinary typed call, run as a one-step program through public `run` so that it is metered, capped and journaled like any other, whose result is a record holding a string; the string is compiled, never executed. Section 7 lists what would make the search cheaper or stage 3 possible; none of it is needed to mutate.

`experiments/mutants/` **reused:** the `Mutation` record and `apply`, the reader helpers, the compile check (`check.compiled`), and the journal reading of its reuse measurement. **Replaced:** its `model` and `effort` operators, which change every call of a role at once and are closed to two Claude models (here: one call at a time, with `gpt-6-luna` under the Codex role, per the owner's rule of 2026-11-23); its `rounds`, which refuses any source that names `gpt-6-luna` (the same eight lines, reading the kit's table); its `drop_step` and `graft`, which do no rewiring and compile 20 times in 446. **Kept for the proposer:** its `replace_prompt` primitive. When the kit moves into the repository the closed model tables should live in one place, per tier.

### 3.3 Census: what the operators yield on the seeds [M]

Every mutation of every operator, no sampling (`experiments/harness_evolution/census.py`; `.tmp/pitch-2026-12-09/harness-evolution/results/census.txt`):

| Operator | `single`: mutants / compile / distinct programs / run to the end | `plan_check_repair`: mutants / compile / distinct programs / run to the end | `candidates_select`: mutants / compile / distinct programs / run to the end |
|---|---|---|---|
| `setting` | 6 / 6 / 6 / 6 | 18 / 18 / 18 / 18 | 18 / 18 / 18 / 18 |
| `rounds` | none applies | 3 / 3 / 3 / 3 | 3 / 3 / 3 / 3 |
| `context` | none applies | 7 / 7 / 7 / 7 | 10 / 10 / 10 / 10 |
| `plan` | 1 / 1 / 1 / 1 | 1 / 1 / 1 / 1 | 1 / 1 / 1 / 1 |
| `review` | 3 / 3 / 3 / 3 | 3 / 3 / 3 / 3 | 3 / 3 / 3 / 3 |
| `check_repair` | 1 / 1 / 1 / 1 | 1 / 1 / 1 / 1 | 1 / 1 / 1 / 1 |
| `candidates` | 3 / 3 / 3 / 3 | 3 / 3 / 3 / 3 | 5 / 5 / 5 / 5 |
| `selector` | none applies | none applies | 1 / 1 / 1 / 1 |
| `route` | 4 / 4 / 4 / 4 | 8 / 8 / 8 / 8 | 6 / 6 / 6 / 6 |
| `crossover` | 2 / 2 / 2 / 2 | 2 / 2 / 2 / 2 | 2 / 2 / 2 / 2 |
| **all** | **20 / 20 / 20 / 20** | **46 / 46 / 46 / 46** | **50 / 50 / 50 / 50** |

All seeds: 116 mutants, 116 compile, refused 0, equal to their seed 0. The compiler refused none, and none compiles to its seed's program.

### 3.4 How much of a finished run a mutant can reuse [M]

For each seed, two finished stand-in runs were recorded (the trial with most provider calls and the one with fewest), and every mutant was planned against each with the read-only planner on `main` (`rebase.plan_resume`). "Kept by the plan" is the share of the run's provider calls that edit-and-continue would reuse. "Kept by a sound fork" applies the fork design's rule (`docs/design/run_fork_and_tune.md` on `pivot/fork-tune`: the workspace must be restored to a snapshot, and snapshots are taken before provider steps only): where the plan cuts at a command step there is no snapshot, and the fork must go back one provider step.

| Seed, recorded run | Provider calls in the run | Mutants planned | Kept by the plan, mean share of calls | Kept by a sound fork | Plan cuts at: a provider step / a command step / nothing (the run's end) | Neutral on this trial | Planner refuses |
|---|---|---|---|---|---|---|---|
| `single`, the run with the most calls | 1 | 10 of 20 | 30% | 30% | 7 / 0 / 3 | 0 | 10 `resume_program_changed` |
| `single`, the run with the fewest calls | 1 | 10 of 20 | 30% | 30% | 7 / 0 / 3 | 0 | 10 `resume_program_changed` |
| `plan_check_repair`, the run with the most calls | 4 | 46 of 46 | 31% | 27% | 37 / 7 / 2 | 0 | 0 |
| `plan_check_repair`, the run with the fewest calls | 2 | 46 of 46 | 55% | 50% | 26 / 5 / 15 | 15 | 0 |
| `candidates_select`, the run with the most calls | 3 | 50 of 50 | 43% | 37% | 28 / 18 / 4 | 0 | 0 |
| `candidates_select`, the run with the fewest calls | 2 | 50 of 50 | 61% | 52% | 15 / 18 / 17 | 17 | 0 |

Over all 212 plans the first cancelled step is a provider step in 120, a command step in 48 (23%), and nothing is cancelled in 44.

What this says, without decoration:

- **A mutant's evaluation by sound fork costs half to three quarters of a whole run**, in provider calls, on these seeds. An edit near the start of a program (a plan added, a routing signal, the first candidate's vendor) keeps nothing; an edit near the end keeps almost everything. This agrees with the fork design's own estimate and is not an order of magnitude.
- **Neutral trials are free.** When the seed's run passed its first check, a third of the mutants (15 of 46 and 17 of 50: edits inside the repair loop, bounds, the repair's context) would repeat the parent's effects exactly on that trial; the planner shows it and no run is needed. On runs that used every repair, none is neutral.
- **Cuts at a command step are common for structural edits** (48 of 212 plans, 23%): a reviewer added after the draft cuts at the check that follows. Snapshots before command steps as well would recover that step (4 to 9 points of kept share here).
- **A seed without any command cannot be continued under an edit that adds one**: the run never recorded which interpreter `python` is, and the planner refuses (`resume_program_changed`), 10 of the 20 mutants of `single`. Those children are run whole.
- **Compile-time rejection found nothing to reject**: all 116 mechanical mutants compile, to distinct programs, and all run to the end on stand-ins. The compiler's free refusal therefore matters for the proposed mutants only, and how often a model's proposal is refused is not known until the first paid smoke (experiment 1). The literature's range for free-form candidates is 16% to 50% invalid [L].

## 4. Fitness, and the arithmetic of seeing a difference

### 4.1 Fitness

A candidate's outcome on one unit (one trial of one task) is `y`, 1 when the family's verifier passes on the run's final state and 0 otherwise, and `cost`, the run's metered tokens times the frozen price table. The verifier is run by the evaluator after the run, outside every tree the run could reach; the check a harness itself runs (its visible check) is a different, weaker object and only routes the harness. Nothing is judged by a model. Inside a search, candidates race on the pass rate under a static cost cap. A price on a pass (`y − cost / V`) is available to steer a search toward cheaper programs; it is a search heuristic, and no result is stated in it. **"Better" is claimed only by the repository's rule**: Pareto dominance over held-out pass rate and priced cost with the driver design's two tolerances, computed over every program scored on the held-out set and never collapsed into one number (`experiments/orc_structural_search/pareto.py::dominates`, reused unchanged). A run that times out or fails is an outcome, and what it spent counts.

### 4.2 Power, from public per-trial variance [M]

`experiments/harness_evolution/power.py` on the 70 entries × 66 tasks × 5 trials of the public Terminal-Bench 4.1 record. For two harnesses run on the same tasks, the variance of their difference has a trial part and a task part. Two thirds of (entry, task) cells are all-pass or all-fail, so the within-task variance of one strong entry is 0.077, far below a coin's 0.25.

| Kind of pair (the public record has no "harness and its mutant"; these stand in) | Trial variance of one paired task-trial | Variance of the difference across tasks |
|---|---|---|
| One agent and model at two adjacent effort levels (12 pairs): the nearest thing to one edit | 0.197 | 0.008 |
| Two models under one agent, top 16 (29 pairs) | 0.161 | 0.049 |
| Two agents, top 16 (87 pairs) | 0.155 | 0.103 |

To detect a true difference with 80% power at 5% one-sided:

| True difference | Tasks fixed (a claim about these tasks): paired task-trials per arm | New tasks, like-for-like pair: tasks at 1 / 3 / 5 trials each | New tasks, cross-agent pair: tasks at 1 / 3 / 5 trials |
|---|---|---|---|
| 5 points | 487 | 506 / 181 / 117 | 636 / 381 / 330 |
| 10 points | 122 | 127 / 45 / 29 | 159 / 95 / 83 |
| 15 points | 54 | 56 / 20 / 13 | 71 / 42 / 37 |

Read the other way: a held-out half of the benchmark (33 tasks, 5 trials) sees 9.4 points between like harnesses and 15.8 between unlike ones; FT-1's 8 tasks see 17.5 points at 5 trials and 8.7 at 20, on those tasks only.

**What a candidate's evaluation costs at that resolution.** Priced, cheap tier: a unit of a three-call harness on a repository-edit task is about USD 0.30 (FT-1's plan: USD 0.10 a Haiku or Luna call, 0.80 a Sonnet call); a Terminal-Bench trial is USD 1 to 3 on the cheap entries and 4 to 14 on the strong ones (the board's figures).

| To tell a candidate from its parent by | Repository edits, Haiku tier | Terminal-Bench, cheap entries | Terminal-Bench, strong entries |
|---|---|---|---|
| 10 points (122 paired task-trials) | USD 37 | USD 120 to 370 | USD 490 to 1,700 |
| 5 points (487) | USD 146 | USD 490 to 1,460 | USD 1,950 to 6,800 |

These are per candidate that reaches the last rung. The race exists so that most candidates do not.

### 4.3 The selection rule

`experiments/harness_evolution/search.py`, a (1+λ) loop:

1. λ children of the incumbent are proposed; each is compiled; a refused child costs nothing and its code is logged.
2. **Race** (equal paired allocation, frozen for stage 1 by section 4.5; it replaces the successive halving first planned): every child runs the same units, each a search task drawn at random and one trial of it, `n_max` units each (`search._race` with `n0 = n_max`). Units are the same for every candidate, in the same order, so every comparison is paired.
3. **Gate**: the finalist replaces the incumbent only if a one-sided paired sign-flip test on the common units rejects "not better" at level α. With no true difference a generation promotes with probability at most α (tested: `tests/experiments/test_harness_evolution_search.py`). "Best observed wins" is α = 1 and is run beside it in stage 0 to show what the gate buys.
4. Every evaluation is one ledger row; nothing is evaluated twice on a unit; an outcome taken over from a parent's run guides the race only and is replaced by a whole run before a gate. The loop stops at a cap of units or dollars, after a stated number of idle generations, or when it has nothing new to propose, and says which.
5. The held-out units are not known to the loop. They are scored once, by whole runs, after it has stopped; the ledger then refuses any further search row.

Controls, at the same caps, race and gate: **random proposals** (candidates drawn by the same operators but not from the incumbent); **best-of-k sampling** of the seed at the cost per task of the evolved harness; the **best hand-written harness** for the family, scored on the same held-out units. At least three search seeds per arm.

### 4.4 The smallest believable experiment, and the next size

| | Smallest believable | Next size |
|---|---|---|
| Family | repository edits: 20 search tasks, 20 held-out, the rest in reserve | the same with 40 more tasks minted by the existing builder |
| Search | 2 generations, 6 children, race of 32 paired units each (192 a generation, the 180 of the halving race it replaces), α 0.1; evolution and the random control, 3 seeds each | 4 generations, race to 80 units, 5 seeds |
| Held-out | each final program, the seed, the hand-written harness and best-of-2: 20 tasks × 5 trials | 60 tasks × 5 trials |
| Units; priced at the Haiku tier | about 3,300; about USD 1,000 | about 11,000; about USD 3,300 |
| What it can show | a held-out gain of the pooled evolved programs over the seed of about 6 points or more on those 20 tasks (11 points for any single program); whether evolution beats the random control by a margin of that size | 5-point gains on tasks never seen; whether gains compound over generations; the Pareto frontier with a Sonnet tier |
| What it cannot | anything about tasks outside the 20 at better than 12 points | a claim beyond one repository |

Unsound reuse would bias this: a check that passes on a file a cancelled step left behind (the fork design's probe P3 shows exactly that with acceptance in place). The loop therefore uses only the memo by program identity, the neutral-trial rule and, when it exists, the fork under a restored snapshot; and no outcome that was not a whole run enters a gate or a held-out score.

### 4.5 Allocating trials among candidates, and confirming a promotion [S]

The owner's direction of 2026-12-09: consider a data-efficient allocation such as Thompson sampling. Tested at no spend on the stage 0 simulator (`experiments/harness_evolution/allocation.py`; `.tmp/pitch-2026-12-09/harness-evolution/results/allocation.txt` and `allocation_t15.txt`). For each of the 40 halves of stage 0's 20 split seeds, K admitted candidates are drawn: six one-edit children of the seed (one generation of stage 1) or three or four independent random policies (the benchmark pilot's few hand-chosen arms). A rule spends N trials on the search half; a trial runs one candidate on a task drawn at random (tasks are sampled as well as arms) and is a Bernoulli draw of its recorded pass probability there. The rule names one candidate; the truly best is the one with the highest pass rate on the held-out half. 20 repetitions a half, in both worlds (selectors at 0.8, and as measured), on all 33 search tasks and on 15 of them. Rules: **equal** paired allocation; **successive halving** (the race first planned); **top-two Thompson sampling** (Russo 2016; Beta-Bernoulli per candidate; paired: leader and challenger both run on the drawn task); **successive elimination** at δ 0.1.

| Six children, selectors at 0.8, 33 tasks | P(truly best named), N = 192 / 768 / 3,072 trials | P(named > 2 points worse on held-out tasks) | P(> 2 points worse on the search tasks themselves) | Trials until that is at most 0.1 | Winner's optimism against held-out, points |
|---|---|---|---|---|---|
| equal | 0.37 / 0.44 / 0.51 | 0.49 / 0.39 / 0.33 | 0.33 / 0.17 / 0.03 | 1,536 | +6.6 / +3.2 / +1.9 |
| successive halving | 0.33 / 0.44 / 0.47 | 0.52 / 0.39 / 0.35 | 0.34 / 0.16 / 0.04 | 3,072 | +3.0 / +1.9 / +1.6 |
| top-two Thompson | 0.34 / 0.44 / 0.49 | 0.50 / 0.41 / 0.35 | 0.35 / 0.14 / 0.03 | 1,536 | +5.1 / +2.6 / +1.7 |
| successive elimination | 0.34 / 0.45 / 0.49 | 0.50 / 0.39 / 0.34 | 0.34 / 0.13 / 0.02 | 1,536 | +6.7 / +3.4 / +1.9 |

What the twelve configurations show (the table above is one; all are in the records):

1. **No adaptive rule saves trials at K = 3 to 6.** To name the search half's best (more than 2 points worse at most 10% of the time) equal allocation needs 384 to 1,536 trials; successive elimination needs the same in all twelve configurations; Thompson sampling the same in ten, half as many in one and twice as many in one; successive halving as many in seven and twice as many in five. With so few candidates, often within 1 to 3 points of each other, and tasks that vary far more than candidates do, pairing on the same tasks is worth more than steering trials to the leaders, and Thompson's posteriors, one per candidate, do not use the pairing. A larger K (a screen of tens of programs) was not tested and could behave differently.
2. **On held-out tasks no rule and no number of trials gets there.** P(truly best) stays at 0.19 to 0.74 and P(more than 2 points worse) at 0.16 to 0.52 at 6,144 trials, close to the ceiling a rule with unlimited trials reaches (the search half's best is the held-out best in 23 to 75% of halves). What limits the choice is the sample of tasks, not the allocation of trials: with 15 search tasks instead of 33 that ceiling falls from 0.57 to 0.40 for six children at 0.8. Differences between rules at this level are 0.01 to 0.03 and inconclusive.
3. **The winner is optimistic under every rule**, by 1 to 6 points against held-out tasks at the largest budget, of which at most 0.4 is selection among trials (against the search tasks themselves); the rest is the task sample. Halving is least optimistic at small budgets (it scores its finalist on more units), equal and elimination most.

**A screen of 20 to 50 candidates is a different regime** (`allocation.py --screen`; `results/allocation_screen.txt`; 40 halves × 10 repetitions, both worlds, 33 tasks, budgets 200 to 12,800 trials). To name the search tasks' best within 2 points 90% of the time, successive halving is the fastest rule in all eight configurations (3,200 to 12,800 trials, about half of equal allocation's 6,400 to more than 12,800, which it never reaches at K = 50); top-two Thompson sampling needs half of equal allocation's trials in five of eight and as many in three, and never fewer than halving; elimination is slowest. Halving's winner is also the least optimistic (+3 to +7 points against held-out tasks, against +16 to +30 for equal allocation at small budgets). On held-out tasks none of this helps much: with candidates a median 0.0 to 1.4 points apart, the named one is more than 2 points worse on new tasks 51 to 90% of the time at every budget, and the search half's best is the held-out best in 0 to 33% of halves. So a screen of tens of candidates uses **successive halving** (the kit's race, `search._race`) to shortlist, and a shortlist of three to six is then compared by equal paired allocation and confirmed on fresh tasks as below; a screen does not claim its winner is the best on new tasks.

**Frozen for stage 1: equal paired allocation** (step 2 of 4.3), K = 6 children, 32 units each a generation: 192 units, as many as the halving race it replaces; no rule bought more at that budget (P(more than 2 points worse on held-out) 0.49 to 0.52 for all four), and equal allocation is the simplest, is paired exactly for the gate, and reaches the search half's best with up to half the trials of halving when the budget grows. Thompson sampling is not adopted: on this evidence it ties with equal allocation, and an adaptive rule biases the estimate it reports. Each unit draws a fresh search task; spreading units over more tasks, rather than more trials of a few, is what moves the held-out ceiling.

**Confirmation of a promotion: a fixed-sample, non-adaptive paired comparison on fresh tasks, its size frozen beforehand, scored by the kit's exact sign-flip test at one-sided 0.1.** Measured on the truly best child against the seed (39 and 25 halves): a size frozen for a 10-point effect at 80% power is 84 to 91 paired task-trials; at the children's actual effects (+4 to +7 points) it confirms 40 to 58% of the time. A betting confidence sequence (Waudby-Smith and Ramdas 2023, predictable plug-in), valid at any stopping time, confirms 18 to 32% by that size and 33 to 58% by three times it (median stop 164 to 247), and holds its level more tightly (false promotions 0.04, against 0.09 to 0.13 for a normal-approximation test at the frozen size; the exact sign-flip test holds 0.1 by construction). The sequence costs about three times the trials for the same power on effects of this size, and its advantage, stopping early on a large effect, is not where these effects are; the confirmation runs once, after the search, so nothing needs to stop early. It is on fresh **tasks** because the optimism is mostly the task sample (finding 3): fresh trials of the search tasks would leave most of it in place. In stage 1 the held-out scoring of each search's final program (20 tasks × 5 trials against the seed, 100 paired task-trials) is that confirmation, frozen before the search and at no added cost; promotions inside a search are not confirmed separately.

**Repriced.** Stage 1b keeps its units and price (about 3,300 units, USD 1,250): the frozen race spends what the planned one did, and the confirmation is the held-out scoring already counted. Buying a search-half choice that is wrong by more than 2 points at most 10% of the time would take 1,536 units a generation, eight times as many, and would move the held-out error only from about 0.5 to about 0.35; the plan does not buy it. The benchmark pilot's arm choice (P4 of the harness study: 15 tasks × 3 trials, 45 trials an arm, K = 3 to 4) keeps its trial count: at that size (about 190 trials in all), on 15 tasks, equal allocation names an arm more than 2 points worse on new tasks 28% (three arms) to 35% (four arms) of the time with selectors at 0.8, and 40 to 47% as measured; four times the trials lower that by at most 7 points, and no rule does better by more than 3. Its confirmation is the scored run (66 tasks × 5 trials), fixed in size beforehand, which is what this section asks.

## 5. Specialisation

### 5.1 Families, from what exists

| Family | Tasks | Verifier | Qualification | Unit cost, cheap tier |
|---|---|---|---|---|
| **R-small**: repository edits of one or two files (the seed-set packages of tiers T1 and T2, check-withheld form) | 24 | the package's hidden test set, applied to the final tree in a fresh clone | FT-1's oracle check, extended to each task used: the reference fix passes every hidden node and the untouched base fails the expected ones, twice | about USD 0.10 to 0.40 |
| **R-large**: repository edits of many files (tiers T3 and T4) | 27 | the same | the same (FT-1's eight are of these) | about USD 0.30 to 1.50 |
| **T-review**: judge a recorded Terminal-Bench end state (the harness study's 4.3: the task text, the saved artifacts, optionally a shell in the task image) | 57 tasks have discordant pairs among ten entries; 39 among three | the public verifier's recorded result for that end state: a table lookup | the labels are the benchmark's own; the study's free step F6 checks that saved artifacts restore a gradable state | USD 0.02 (Haiku, reading) to 0.60 (Opus, testing in a container) |
| **T-task**: Terminal-Bench tasks by public category (Software 18, Science 14, ML 11, Operations 9, three smaller) | 66; 15 oracle-checked in the kit | the task's own verifier in its container | the kit's oracle check (15 pass today) | USD 1 to 3 a trial |
| **K**: numerical kernels of the transfer kit (a preconditioner file per instance family) | 3 instance families | the kit's sealed numerical verifier | its control check on known baselines | GPU seconds; a proposal call |

Stage 2 uses **R-small against R-large**: one repository, one verifier, two kinds of work (a located fix against a change that must be planned across files), no new task building. T-review by category and K are the second pair, for a claim that crosses domains.

### 5.2 The test

Each family is split once into search and held-out tasks. Three searches from the same seed, at the same budget: on X's search tasks (giving H_X), on Y's (H_Y), and on both (the generalist G, with half the units from each). Then five programs are scored on both held-out sets, by whole runs: H_X, H_Y, G, the seed, and the hand-written leader's approach for the family (for repository edits: FT-1's plan–change–check–repair pipeline and the single stronger agent; for Terminal-Bench: the leader's route-then-single structure, `tb_study/orc/tb_route_single.orc`).

| Reading | Statistic | Shows |
|---|---|---|
| **Specialisation** | the interaction contrast ½[(H_X on X + H_Y on Y) − (H_X on Y + H_Y on X)], with an interval that excludes zero; and H_X above G on X, H_Y above G on Y | harnesses differ in what they are good for, and the search finds it |
| **General improvement only** | G, H_X and H_Y all above the seed on both families, and a contrast whose interval excludes the declared margin | the search found a better harness, not a fitted one; one program serves both |
| **A router suffices** | G with a `route` branch matches H_X on X and H_Y on Y | specialisation is real and can live inside one program, decided per task by a typed signal |
| **Inconclusive** | an interval that includes zero and the declared margin | nothing about the effect: the report gives the estimate, the interval and the smallest detectable effect, and the stage is extended or its claim withheld |
| **Null** | nothing above the seed, intervals excluding the declared margin | at this model tier and budget these families have no structural headroom the operators reach. What is tried instead: the proposer (experiment 1's mutator), a weaker model tier where structure matters more, and T-review, where one evaluation costs a fiftieth |

With 12 held-out tasks a family and 8 trials a cell, the contrast resolves about 8 points on those tasks (5% one-sided, 80% power; 9 two-sided): the size of the published effects, not 2 to 3 points, which would take about ten times the trials. OO-Harness and the small-model study are the published reasons to expect a contrast on heterogeneous families [L]; stage 0 looked for one on public Terminal-Bench categories and could not resolve one (section 10.4: +0.8 points, where only 7 or more were detectable).

## 6. The stages

Prices are metered tokens times the frozen table, on subscription logins: caps, not bills. Every paid stage follows `AGENTS.md`: caps in the plan's ledger before the first call, a smoke before a full run, an oracle check qualifying each family, no Fable model in any experiment call, a cheap-tier arm beside a strong one where the comparison says something. "Sonnet ceiling" says whether the stage needs the ceiling opened.

### 6.1 Where strong models are needed, and where cheap ones suffice

A search spends on three things. **Proposals** are one call per child, tens to hundreds of calls a search. The mutator is a strong model in every stage (the owner's correction, section 3.1): at about USD 0.50 a proposal [A: the harness study prices an Opus 5.5 session that reads artifacts at USD 0.35] that is USD 20 to 70 a search, a few percent of its bill; the mechanical operators cost nothing. **Agents under test** are every unit of every race and are nearly the whole bill. **Confirmation** of finalists and the public run are fixed in size. So the question that decides most of the cost is whether a ranking of harnesses made with cheap agents under test holds when the roles are filled by strong ones. Stage 0 tested this on public data and the answer has two halves [S] (section 10.3): named by **role** ("the strongest entry drafts, the second takes over"), structures rank the same way across tiers; named by **vendor**, they do not. The plan therefore searches **structure** with cheap agents, and re-decides **placement** (which vendor's model fills which role) at the strong tier, where it is a small finite choice. The paid test of the same question on real harness programs is experiment 4 (stage T), run early.

### 6.2 Stage 0, free: done

The simulator evolution on public trials with held-out tasks, a random control and 20 seeds; the tier and family tests; the power arithmetic; the operator census and reuse measurement; the whole loop on stand-in agents with scripted pass rates. Results in section 10.

### 6.3 Stage 1: one family, cheap workers, a strong mutator

| Step | What | Models | Calls; priced cap; wall time | Learned | Decision |
|---|---|---|---|---|---|
| 1p. Proposer smoke (experiment 1) | 30 proposals a model: the mutator is given a seed, three failing stand-in trials and their check output, and returns a new source; each is compiled, nothing is run | mutators: `claude-opus-5-5`, `gpt-6.2-astra`, `gemini-4-carbon`, each under its vendor's CLI; breadth arm: `claude-haiku-5-5` and `gpt-6-luna`, 30 each | 150 calls (90 strong, 60 cheap); USD 80; 3 hours | per mutator: the share of proposals the compiler refuses, by code; how many are distinct programs; how many lie outside what the mechanical operators reach; cost per admitted proposal; and what the cheap arm loses on each count | the strong mutator with the lowest cost per admitted, distinct proposal proposes in 1b. If every strong mutator is refused more than half the time: it proposes through `replace_prompt` and the operators' parameters, not whole sources |
| 1a. Variance and effect pilot (experiment 2) | 8 programs (the three seeds and five single edits expected to matter: a check-and-repair tail on `single`, Sonnet at the draft, a Luna reviewer, the plan removed, a third candidate) × 12 tasks × 3 trials | Haiku by default; Luna and Sonnet where the program names them | 288 units, about 800 calls (at most 100 Sonnet); USD 180; 1 to 2 days at 4 units in flight. Smoke: 6 units | this family's trial and task variances, replacing the Terminal-Bench proxies in 4.2; the size of five structural effects with intervals; unit cost and time; timeouts; kept share by fork on real runs | some edit's contrast has an interval above zero: stage 1b sized for that effect. None resolved: inconclusive below what 36 paired task-trials a contrast detect (about 18 points), and not evidence that the family has no structural headroom; the read-out prices the trials that would resolve each contrast, and the choice between extending the pilot, stage 1b at the size its cap affords, and T-review (experiment 3) with R-large and Luna as the only author is made on that price |
| 1b. The search (experiment 5) | section 4.4, smallest believable size: evolution in which each generation's children come half from the strong mutator and half from the mechanical operators, and the random control, 3 seeds each; held-out scoring of finals, seed, hand-written harness, best-of-2 | mutator: the strong model chosen in 1p, about 40 calls. Workers under test: Haiku, Luna; Sonnet only where a `setting` mutation or the hand-written control names it | about 3,300 units, 9,000 worker calls and 40 mutator calls; USD 1,250; 9 days at 4 units in flight | whether evolved programs beat the seed and the hand-written harness on held-out tasks; whether the random control does as well; what was promoted and whether each final program holds against the seed on held-out tasks; the four cost terms of section 9 | held-out gain with an interval above zero and above the control: stage 2. A difference from the control whose interval excludes the declared margin: the operators' neighbourhood is small enough to sample; drop the loop's inheritance, keep the race, and put the effort into the proposer. A difference from the seed whose interval excludes the declared margin: a null at this tier and budget; go to T-review. An interval that includes zero and the margin: inconclusive, reported with its detectable effect; the finalists get more held-out trials before any reading |

Sonnet ceiling: **opened for the mutator role only**, under the rule for the harness and Terminal-Bench line; every agent under test stays at or below it. Without a strong mutator, stage 1 would search the mechanical operators' neighbourhood only (116 programs one edit from the seeds), which a random sample can cover in full (in stage 0 evolution's edge over random proposals shrinks as the budget nears the size of the space, and is unresolved at the largest budget).

### 6.4 Stage T: do rankings carry across tiers? (experiment 4)

Three structural contrasts, each a program with and without one edit (the check-and-repair tail; a cross-vendor reviewer; a second candidate), each pair run at the cheap tier and at the strong tier on the same 12 repository-edit tasks, 3 trials: 432 units. Cheap half about USD 70; strong half about USD 900 at an assumed USD 4 a unit [A] (no strong-model unit has been priced on these tasks; the smoke measures it). Reading: for each contrast, the effect at each tier with its interval. If the signs agree and the strong-tier effect is at least half the cheap-tier one for two of three, structure is searched cheap and confirmed strong (path A below). If not, the race's last rung runs at the strong tier (path B). **This needs the Sonnet ceiling opened**, under the owner's rule for the harness and Terminal-Bench line; without it the question is answered only on public compositions [S], and stage 3 must assume the answer.

The same question for reviewers is nearly free once the harness study's paid step P1 has run: P1 already judges the same end states with cheap and strong reviewers; adding two reviewer designs gives a rank comparison of six designs across tiers for about USD 150 more.

### 6.5 Stage 2: specialisation across two families (experiment 6)

Section 5.2 on R-small and R-large: three searches at stage 1b's size per search seed, two seeds; five programs × 24 held-out tasks × 8 trials. About 4,800 units, USD 1,550 (workers at the Haiku tier; about 80 strong mutator calls), two weeks at 4 units in flight. Sonnet ceiling: opened for the mutator only. Redirects: on "general improvement only", the claim is restated as such and stage 3 carries one program; on "a router suffices", the `route` operator's signal set becomes the object of search; on a null, T-review by category replaces the pair.

### 6.6 Stage 3: the public demonstration, strong models primary

The target is the harness study's: Terminal-Bench 4.1, leader 71.2%, an observed 75.7 needed to differ. Its design (a cross-vendor chain: one author, a reviewer from another vendor that tests the end state against the task text, one repair, takeovers) is predicted at 71.5 / 78.3 / 83.4 for a reviewer catching 30% / 58% / 86% of failures [S]: **the reviewer decides the result**, and a whole trial costs USD 8.5 to 28. Evolution is therefore pointed where one evaluation is cheap and exact, and whole trials are kept for finalists.

| Step | What | Agents under test | Priced | Learned; decision |
|---|---|---|---|---|
| 3a. Evolve the reviewer on recorded end states (experiment 3) | The reviewer is a harness program of its own (who reads what, who writes tests, whether two candidates are judged side by side, how two reviewers' verdicts combine, model and effort per role). Fitness: pair accuracy on the public discordant pairs, labels from the public verifier; the 42 tasks that have such pairs among the four entries with full archives, cut by stage 3's one split (below), about 21 each side. Seeds: the study's four reviewer designs, measured by its step P1. Mutator: strong | cheap tier in the race (Haiku, Luna; USD 0.02 to 0.11 a unit); the strong tier (Opus 5.5, GPT-6.2 Astra, Gemini 4 Carbon) for finalists and, if stage T says so, for the last rung | path A: USD 300 search + 500 confirmation; path B: USD 1,500 to 2,500 | the reviewer's catch and false-alarm rates on held-out tasks, which the simulator turns into a predicted score with an interval. Held-out pair accuracy 0.74 or more: go on. Under 0.65 for every design: weight moves from review to takeover, which the public trials already price |
| 3b. Screen whole programs in the simulator | With the measured reviewer and repair numbers (the study's P1 and P2) in place of assumptions, the stage 0 loop evolves the chain's structure on 33 search tasks; the top three, the study's V1 and its single-vendor control go on | none | 0 | which structures to run live; the predicted range per structure |
| 3c. Live race | 5 programs × 15 oracle-checked tasks × 1 trial, then the best 2 × 2 more trials | strong tier, each vendor under its own CLI | USD 2,000 (the study's pilot, P4, is this step with hand-chosen arms) | paired counts against the single-vendor control and the author alone. The cheap chain (GPT-6.2 Sol, Gemini 4 Hydrogen; USD 2 a trial, predicted 66.9 / 73.0 / 78.4) runs beside it: USD 90 |
| 3d. The scored run | 66 tasks × 5 trials of the finalist; the 33 held-out tasks are reported separately | strong tier | USD 3,200 to 4,000 | observed against 75.7; between 71 and 75.7 a second run halves the margin |

**One split for all of stage 3.** The 66 tasks are cut once: 33 search tasks, which contain the kit's 15 oracle-checked tasks, and 33 held-out tasks. Every search step uses search tasks only: the reviewer search sees end states of search tasks, the simulator screen sees their recorded outcomes, the live race runs on the 15. The held-out 33 are touched once, by the scored run. The leaderboard's score is over all 66; the claim of this track is the held-out 33.

**Path A** (structure searched with cheap agents, confirmed strong): about USD 6,500 to 7,000 in all. **Path B** (strong agents in the last rungs of 3a and one live generation of six children in 3c): about USD 10,000 to 13,000. What path A loses if rankings do not carry: a reviewer design tuned to a cheap model's weaknesses; stage T and the reviewer-tier comparison measure exactly that regret before 3a's confirmation is spent. Both paths need the ceiling opened, the three vendors' relays the study lists (its free steps F2 and F7), the adapter (F3) and the language items of section 7 marked "stage 3". Whether a leaderboard row can exist at all is the study's open question to the maintainers; an unofficial run on the same tasks and settings is the fallback, and nothing in this track depends on which.

**What redirects stage 3.** If 3a finds no reviewer above 0.65 on held-out tasks at either tier, the public demonstration becomes the cost result instead: the cheap chain at USD 2 a trial against the leader's 6, which the public rows already support at 66.9 to 78.4, with the search used to find the cheapest structure that ties.

## 7. What the language and the tools need, exactly

Nothing is needed to start: stages 0, 1p, 1a and 1b run on `main` as it is. Each item below buys a stated thing.

| # | Addition | Smallest form | Why; what is lost without it | Needed by |
|---|---|---|---|---|
| 1 | Fork under an edited program | `fork RUN --program FILE` on `pivot/fork-tune`: today's fork with the one-literal edit replaced by a given source, refused unless the plan's first effect to run is at a snapshot or at the run's end | today `fork` accepts one changed setting at one provider site; 74 of the 116 census mutants are something else. Without it the loop reuses by program identity and neutral trials only, and pays whole runs elsewhere: 27 to 52% of calls on these seeds | cost of 1b onwards; not correctness |
| 2 | Snapshots before command steps | a value of the existing `--snapshots` flag | 23% of plans cut at a command; 4 to 9 points of kept share. Ask only if 1a's real runs confirm the share | cost |
| 3 | An interpreter recorded for a run that binds no command | pin interpreters named by the commands manifest at run start, or name the interpreter by path in the seeds' command rows | a command-less seed's first check-adding child cannot be planned (`resume_program_changed`) | cost, first generation only |
| 4 | A failed or timed-out agent call as a value | the harness study's `(attempt EXPR)` returning `OK value` or `FAILED code detail` | today a timeout ends the run, so a harness with more calls fails more often for a reason that is not its structure: the race is biased against candidates, reviewers and takeovers | stage 3; desirable from 1b |
| 5 | A worst-case call count per program before it runs | `compile` printing, per provider and model, sites times loop and map bounds | admission by budget: a mutant whose bound passes the cap is refused before spend, as `over_cost_cap` is in the simulator. FT-1 writes this number by hand per arm | 1b (the kit can compute it from the checked program if the bounds are there: not verified) |
| 6 | A clock and the run's own usage | the study's `clock/now` and `run/usage` | operators that move time or tokens between roles during a run; static time limits are covered by `setting` | stage 3 |
| 7 | Price rows for `gpt-6.2-astra`, `gpt-6.2-sol`, `gemini-4-carbon` (`claude-opus-5-5` has one) | rows in `price_table.json` | caps refuse an unpriced model | experiment 1, stages T and 3 |

Not asked for: list sorting or indexing, procedures as values, a search controller written in the language. The loop is a 250-line Python module outside the package and should stay there (section 8).

**The dormant structural search driver** (`experiments/orc_structural_search/`, about 11,000 lines of code), judged from its code and from commands a scout ran today: **gut it and reuse four functions.**

- *What it is.* A candidate is a directory snapshot. Candidates are hand-listed seeds and children written by a model run as `--agent-cmd` in a working copy (`driver.run_episode`); nothing mutates mechanically. An evaluation is one public `orchestrator run` in a task clone behind the comparison harness's shims (`evaluation.evaluate`). **Fitness is a blind model judge** (`scoring.primary_value`; hidden tests are a secondary value), every evaluation requires a criterion file, and the generation loop calls `evaluate_and_judge` directly (`adaptive.py`). About 5,200 lines are judging, qualification of judges and the study machinery built on judge pools; about 3,850 are the mutator episodes and admission; about 2,000 are bookkeeping.
- *Its state.* Its entry points run. By default 60 of its 974 tests run and pass; the other 914 are skipped unless `ORCHESTRATE_CAMPAIGN_TESTS=1` ("campaign code is kept but not selected"). With the flag, the 11 test files the scout ran alone pass (295 tests); the rest were not reached on a loaded machine.
- *Reuse unchanged:* `pareto.dominates`, `pareto.frontier`, `pareto.bounded_frontier` (the repository's rule for "better", section 4.1) and `selection.final_choice`. *Copy the pattern:* the mutator episode (a model edits a working copy of the parent under the shims; compiled admission before any reservation; every diff archived), which is what the strong mutator of experiment 1 needs. *Do not reuse:* its ledger and metering, which the runtime has since taken over (per-call `usage.json`, `orchestrator/providers/pricing.py`, `--max-cost-usd`, `report`); its judging, qualification and campaign modes.
- *What it lacks for this track*, all of which the kit has: mechanical candidate generation, repeated trials with a race, a verifier as fitness, a random-proposal control, a held-out split that is not tied to judge pools.

The toy genetic search (`experiments/orc_gp_example/`) runs in two minutes and has the kit's shape (stages rendered to source, a (μ+λ) loop, one trial per individual, no noise handling); the kit supersedes it, and edits source directly so that a model's proposal and a mechanical edit act on the same object. The controller written in the language (`experiments/mlevolve_pair/search_compact.orc`) runs and stays a specimen: the language has no list filter, sort or fold and its command adapters take scalars only, so it compares two incumbents and nothing more. That is the reason the loop is in Python.

## 8. The boundary invariants

`docs/design/workflow_lisp_program_search_boundaries.md`, one by one.

| Invariant | This design |
|---|---|
| 1. Immutable generation boundaries | **Met for whole runs:** a candidate is a new source, admitted by the ordinary compiler (`prepare_closed_program_bundle`, then again inside `run`), executed as a new registered run through public `run`; a promotion is a source file and a ledger, never an edit of canonical source. **Needs the amendment the checkpoint design already proposes** when item 1 of section 7 is used: a fork continues a copy of a run root under another program. The coordinating session's ruling of 2026-12-09: no fork in the first experiments; whether a search may continue a copy is settled separately as an explicit amendment to this invariant. The loop does not fork, and reports its costs without reuse by fork |
| 2. Provider output is untrusted data | The mutator returns a string. It becomes behaviour only by compiling |
| 3. Neutral substrate, replaceable feature | Candidates, races, gates and ledgers live in the kit (`experiments/harness_evolution/`), and reach the runtime through `compile`, `run`, the run's files and the read-only `plan_resume`. Nothing under `orchestrator/` learns a word of this. `tune`'s place is the fork design's open decision; this design does not use `tune` |
| 4. Whole-program evidence is deployment authority | An outcome taken over from a parent's run by a neutral plan, and any fork, is a contextual observation: it steers the race. Before a gate the loop replaces such outcomes by whole runs, and held-out scores are whole runs only (`Ledger.confirm`, `Ledger.holdout`; tested) |
| 5. Evidence separation | Search tasks, and a sealed held-out set scored once after the search has stopped. The primary analysis averages over search seeds, so nothing is chosen after the search. Where one program must be chosen (stage 3's finalist), it is chosen on tasks of the search half that the earlier steps did not score live (the 15 oracle-checked tasks), and the held-out half stays sealed until the scored run |
| 6. Honest security boundary | Paid units run through the comparison harness's shims and sandbox, as FT-1's do, with the scoring verifier outside. Stand-in runs prove mechanics only |
| 7. No kind erasure | `crossover` joins two binding lists by name and lets the compiler decide; no operator treats a command and a provider call as interchangeable |
| 8. Prompt identity is role-separated | Relied on and observed: adding and removing a stage restores the seed's digest exactly, because unused declarations are not in it (`tests/experiments/test_harness_evolution_operators.py`) |

## 9. Why not an existing evolutionary coding tool, and why a typed language: a claim with a test

Read from their documentation [L]: OpenEvolve, ShinkaEvolve and GEPA offer archives, islands, novelty filters and proposer ensembles, which this kit lacks and does not need at these budgets. For a harness whose evaluation costs dollars per task-trial they offer no rejection of a malformed candidate before it spends (a user-written first stage at most), no reuse of the unchanged part of an evaluation after an edit, no bound on what one candidate's evaluation will spend, no race between candidates on paired trials, and no held-out discipline. No paper measures what a typed candidate language saves in search cost.

**Claim.** For the same seed, proposer, units, race and gate, the search over typed programs reaches the script-based search's held-out pass rate at **no more than 75% of its priced provider cost**, the saving being the sum of four terms each visible in the ledger: (1) proposals refused before any call, against script candidates that fail after spending; (2) evaluations not repeated because two edits are one program; (3) trials taken over because the edit is neutral on them; (4) calls kept by sound fork.

**Test.** Inside experiment 5: a third arm in which the seed is a Python script driving the same CLIs with the same prompts, the same strong mutator proposes edits to the script, every evaluation is a whole run, and a candidate that crashes is discovered by running it. Measured: the invalid share of each arm's proposals and the dollars spent on candidates that turn out invalid; the four terms; cost to the same held-out pass rate. Added cost: one more search arm, about USD 300. **Free preview [M]:** term 1 is zero for mechanical operators (nothing is refused: every mutant compiles) and unknown for a proposer until experiment 1; term 3 is a third of mutants on a trial where the first check passes and none where every repair was used; term 4 is 27 to 52% of calls. **Refuted if** the saving's interval includes zero or its point value is under 10%: then the typed language's part in this track is safety (a bounded call count, a frozen check, a refusal instead of a crash), not economy, and the pitch must say so.

## 10. What was built, and what stage 0 showed

### 10.1 Built [M]

In `experiments/harness_evolution/` (its README reruns every number; records stay untracked): three seed programs, compiling and run end to end on stand-in agents; nine semantic operators and a crossover (56 tests; 5 more run the seeds on stand-ins) with the census of section 3; the search loop with its ledger, caps, race, gate, stop rules and sealed held-out scoring (15 tests, in `tests/experiments/test_harness_evolution_search.py`, among them that the gate promotes a no-better child at most at its stated level, that a cap stops the search exactly, and that the ledger refuses a search row once the held-out set has been opened); a fitness function over the harness study's simulator; the stage 0 runs below; a stand-in world with scripted pass rates and the loop over real `.orc` programs in it; the power arithmetic. No model or provider was called. Nothing is left running.

### 10.2 Evolution of composition policies, scored on held-out tasks [S]

The cheapest test of the "selection at chance" objection on real data. A candidate is a policy that composes leaderboard entries: one attempt, best of two or three behind a selector, a cascade behind a failure detector, a router on the task's public category. Its fitness on a task comes from the harness study's simulator, from each entry's five recorded trials (`tb_study/simulator.py`, imported in place; hashes in the report). The 66 tasks are cut in two halves, stratified by category; the loop of section 4.3 runs on one half from a single-entry seed, and its final policy is scored exactly on the other half. Twenty split seeds, both halves each way, so every task is held out once per seed: 40 searches per row. Every difference carries a 95% interval from resampling the 66 tasks.

Two worlds, because the study found that the selectors that exist do not work: **measured** uses only the two model-free selectors and the detector as measured on the public trials (pair accuracy 56 to 62%); **0.8** grants a selector and detector that are right 80% of the time, which does not exist yet and is what the reviewer test on `pivot/tb-p1` will measure. Two fitness functions: **exact** (a task's pass probability from the recorded trials: no trial noise, only the fitting of 33 tasks) and **sampled** (one drawn trial per unit, as a paid run would see, with the race and the gate deciding). Two pools: **open** (eleven entries this project could run, no Fable model, without the leader's product; seed Opus 5.5 under Claude Code, 65.5) and **with the leader** as one more arm (seed the leader, 71.2). A policy over USD 30 a task, or with more than three attempts on a path, or with a measured selector over an entry that has no measured scores, is refused before any evaluation, as a compile would refuse it.

At the largest budgets (160 candidate evaluations; 8,000 task-trials) (`.tmp/pitch-2026-12-09/harness-evolution/results/stage0_report.txt`, headline):

| World, pool | Fitness | Loop | Search half | Held-out | Held-out against the seed | Against the leader | Against the random-proposal control, same gate | Promotions that are truly better on held-out tasks |
|---|---|---|---|---|---|---|---|---|
| 0.8, open | exact | **evolution, gate 0.1** | 76.8 | **73.5** | **+8.0 (+3.8 to +12.5)** | +2.3 (−2.2 to +7.1) | +1.1 (−0.0 to +2.4) | **86% of 96** |
| 0.8, open | exact | evolution, best observed wins | 81.0 | 70.8 | +5.4 (+0.1 to +10.8) | −0.4 (−5.1 to +4.5) | **−2.2 (−4.5 to −0.0)** | **46% of 604** |
| 0.8, open | sampled | **evolution, gate 0.2** | 76.0 | **73.5** | **+8.0 (+3.9 to +12.3)** | +2.3 (−2.2 to +7.0) | **+2.7 (+1.2 to +4.3)** | 79% of 101 |
| 0.8, open | sampled | evolution, best observed wins | 76.4 | 72.9 | +7.5 (+3.4 to +12.1) | +1.7 (−2.6 to +6.6) | +1.5 (−0.1 to +3.2) | 68% of 161 |
| 0.8, with the leader | exact | **evolution, gate 0.1** | 79.0 | **76.2** | **+5.0 (+2.4 to +7.8)** | the same | **+2.2 (+1.2 to +3.1)** | 83% of 99 |
| 0.8, with the leader | exact | evolution, best observed wins | 81.9 | 72.2 | +1.0 (−2.9 to +5.0) | the same | −2.3 (−4.1 to −0.7) | 47% of 647 |
| 0.8, with the leader | sampled | evolution, gate 0.2 | 77.9 | 74.9 | +3.7 (+1.0 to +6.6) | the same | +2.1 (+0.9 to +3.5) | 81% of 85 |
| measured, open | exact | evolution, gate 0.1 | 68.7 | 65.2 | −0.2 (−2.5 to +1.7) | −6.0 (−12.1 to +0.2) | +0.3 (−0.7 to +1.1) | 57% of 30 |
| measured, open | exact | evolution, best observed wins | **76.2** | **63.5** | −1.9 (−6.7 to +3.0) | −7.7 (−13.6 to −2.0) | +0.1 (−1.8 to +2.0) | 40% of 373 |
| measured, open | sampled | evolution, gate 0.2 | 69.9 | 63.9 | −1.5 (−5.4 to +2.3) | −7.3 (−13.2 to −1.6) | +1.6 (+0.0 to +3.0) | 41% of 70 |
| measured, with the leader | exact | evolution, gate 0.1 | 71.6 | 70.9 | −0.3 (−0.6 to −0.0) | the same | −0.1 (−0.3 to +0.2) | 0% of 8 |
| measured, with the leader | exact | evolution, best observed wins | 77.3 | 66.0 | **−5.2 (−8.8 to −1.9)** | the same | −2.5 (−4.7 to −0.5) | 22% of 379 |

What it shows:

1. **Where something real is there to find, evolution with a paired gate finds it and it holds on unseen tasks.** With a selector at 0.8, the evolved policy scores 73.5 on held-out tasks against the seed's 65.5: +8.0 points, interval +3.8 to +12.5, positive in 98% of the 40 halves; +5.0 (+2.4 to +7.8) over the leader when the leader may be an arm. Under trial noise the same gain needs about 4,000 task-trials (+4.2 at 1,000, +6.0 at 2,000, +7.6 at 4,000, +8.0 at 8,000).
2. **With the selectors as measured, the gate stays at the seed, and the rule most published systems use overfits.** "Best observed wins" climbs from 65.5 to 76.2 on its search half and scores 63.5 on held-out tasks: 12.6 points of optimism, the audits' pattern reproduced on public data without a single model call. The gate promotes 30 times in 40 searches where the greedy rule promotes 373 times, and ends at −0.2 points from the seed (−2.5 to +1.7): a held-out gain above 1.7 points is excluded, a smaller one is not, so below 1.7 points it is inconclusive. Whether this space holds a better policy that neither loop reached is not tested here.
3. **"Selection at chance" is a property of the acceptance rule.** Under "best observed wins", a promoted candidate is truly better on held-out tasks 46 to 47% of the time where an effect exists and 22 to 40% where none does, with no trial noise at all: the audit's 49.7%, obtained here from fitting 33 tasks. Under the gate, where an effect exists, 83 to 86%; under trial noise, 79 to 81% at level 0.2 and 89 to 94% at 0.05, at which level the gate also turns away a quarter to two fifths of the finalists that are 5 points or more better (full report).
4. **Greedy evolution gets worse with budget; gated evolution does not.** In the 0.8 world the greedy loop's held-out score falls from 73.9 at 20 candidate evaluations to 70.8 at 160 while its search score rises from 75.7 to 81.0, and it ends 2.2 points below random proposals. The gated loop holds 73.2 to 73.6 throughout.
5. **Against random proposals at equal evaluations, evolution's edge is resolved at small budgets and shrinks as the budget grows**: +4.2 (+3.1 to +5.5) at 20 candidate evaluations, +3.3 at 40, +1.8 at 80; at 160 it is +1.1 (−0.0 to +2.4), inconclusive, where the comparison detects 1.7 points or more; under trial noise +2.7 (+1.2 to +4.3) at 8,000 task-trials. The space here is a few thousand policies and a random sample covers it in time. A paid search affords tens of candidates, which is where the edge is; and a space this small is the argument for a strong proposer.
6. **Against the leader the comparison is inconclusive: insufficient statistics, not a null.** Without the leader's product as an arm, the evolved policy is +2.3 points (−2.2 to +7.1) against it at 0.8. The standard error is 2.4 points, so this design detects 6.7 points or more (5% two-sided, 80% power) and can neither show nor exclude a gain of 2 to 3 points; section 10.6 gives what would. With the selectors that exist today the evolved policy is below the leader: −6.0 (−12.1 to +0.2) with exact fitness, itself just short of resolved, and −7.3 (−13.2 to −1.6) with sampled fitness. The 8 points between the two worlds are the study's conclusion again: the reviewer's accuracy decides.
7. **Free refusal does work here**: 43 to 75% of proposals were refused before any evaluation (58 to 75% in the measured world, nearly all for a measured selector over an entry without measured scores).
8. **Choosing the best single entry on 33 tasks is itself noise-fitting**: it scores 60.7 on the other half, 4.7 points below the seed it replaced (−8.8 to −0.6).

The study's own check holds out trials, not tasks, and finds 1.0 to 2.6 points of optimism for a searched winner. Holding out tasks, with exact fitness, the gated loop's optimism is 0.7 to 3.4 points and the greedy loop's 9.7 to 12.6; under sampled fitness both lie between 2.3 and 6.0. Limits: the simulator's own (a composed system makes new trajectories; 0.8 is an assumption, equal on every task); the mechanical scores were fitted leaving out one task at a time over all 66, so the measured world is slightly flattered on held-out halves; Kimi K3.1 Pro is in the pool as a recorded entry and is not a vendor any rule has opened.

### 10.3 Do rankings carry across model tiers? [S]

`.tmp/pitch-2026-12-09/harness-evolution/results/stage0_extra.txt`. Fifty-five structures over three vendor slots (one attempt, best of two or three, a cascade of two or three), each scored with the slot filled by that vendor's cheap entry (Haiku 5.5, GPT-6 Luna, Gemini 4 Hydrogen: 40.0, 15.2, 56.4 alone), its middle one (Sonnet 5.5, GPT-6.2 Sol, Gemini 4 Neon: 63.9, 61.5, 58.5) and its strong one (Opus 5.5, GPT-6.2 Astra, Gemini 4 Carbon: 65.5, 62.1, 64.5), with a selector of 0.8 at every tier [A].

| Searched at → used at | Named by vendor: rank correlation | Regret at the upper tier, points | Named by role: rank correlation | Regret | Pairs ordered the same way |
|---|---|---|---|---|---|
| cheap → strong | 0.57 (−0.07 to 0.89) | 0.2 (0.0 to 7.4) | **0.76 (0.06 to 0.93)** | **0.0 (0.0 to 4.9)** | 84% (54 to 95) |
| middle → strong | 0.79 (0.01 to 0.97) | 1.2 (0.0 to 6.0) | **0.93 (0.39 to 0.98)** | 0.0 (0.0 to 3.7) | 100% (75 to 100) |
| cheap → middle | 0.04 (−0.50 to 0.66) | 2.3 (0.4 to 11.3) | 0.69 (0.18 to 0.93) | 0.0 (0.0 to 4.1) | 79% (59 to 94) |

"Named by role" renames each slot by its strength at the tier (1 the tier's strongest single entry, 3 its weakest). The same structure is best at all three tiers: the strongest entry first, the second taking over on a rejection, the strongest again. Named by vendor the correlations are lower and their intervals include zero (0.57, −0.07 to 0.89; cheap → middle 0.04, −0.50 to 0.66). The paired difference between the two namings, on the same resampled tasks, is +0.19 (−0.45 to +0.76) cheap → strong, +0.14 (−0.33 to +0.81) middle → strong and +0.65 (−0.12 to +1.33) cheap → middle: every direction favours roles and none is resolved: inconclusive, since these 66 tasks do not establish that one naming carries better than the other, nor that they carry alike. The direction has a reason: which vendor is strongest changes with the tier (at the cheap tier Codex's entry is by far the weakest; at the strong tier the three are within 3.4 points). The working choice, to be tested and not yet shown: **search structure in terms of roles with cheap workers; decide which vendor's model fills each role at the tier that will be deployed.** The intervals are wide (66 tasks) and the equal-selector assumption is exactly what the reviewer test's cheap and strong arms will check; experiment 4 is the paid test on real programs.

### 10.4 Is specialisation visible on public categories? [S]

Two families from the board's categories, X = Software and Operations (27 tasks), Y = Science and ML (25); each cut in halves; a search on X's half, on Y's, and on both (the generalist); every result scored on both held-out halves; 40 splits.

| Selectors 0.8 | Held-out X | Held-out Y |
|---|---|---|
| Evolved on X | 62.6 | 74.7 |
| Evolved on Y | 59.0 | 72.6 |
| Generalist | 65.9 | 77.7 |
| Generalist allowed a category router | 65.8 | 77.0 |
| Seed | 52.6 | 72.2 |

The specialisation contrast is +0.8 points, and it is inconclusive. With the tasks as the sample its standard error is 2.5 points (−4.2 to +5.8; with the measured selectors +1.1, standard error 2.2): the test could detect a contrast of 7 points or more, and can neither show nor exclude one of 2 to 3. (The standard error of 0.6 reported first was taken over the 40 splits, which re-use the same 52 tasks; it measures how much the answer moves with the split, not how well 52 tasks pin it down.) The simplest specialist, the single entry that is best on a family's search half, is as inconclusive (+0.4, standard error 3.2). Three comparisons are resolved. The generalist is 9.4 points above the seed (+4.6 to +14.4). The specialists are 4.2 points **below** the generalist on their own family (−7.3 to −1.2): each had half as many tasks to learn from, so on these tasks, at these counts, pooling beats specialising. And a category router changes the generalist by −0.4 (−1.4 to +0.7), which excludes a gain of 2 points from routing on the public category. Two readings follow for stage 2. First, the public categories are not families in the sense that matters (what kind of work a task is); R-small against R-large is chosen because the kind of work differs by construction. Second, a specialist must gain more from fit than it loses from having fewer tasks, so stage 2 gives each specialist as many search tasks as the generalist sees of that family, and reports the task counts beside every contrast.

### 10.5 The whole loop on stand-in agents [M]

`experiments/harness_evolution/standin_loop.py`: the same loop over real `.orc` programs, each child one semantic mutation of its parent or a crossover, admitted by the ordinary compiler, each unit a run of `python -m orchestrator run` against scripted stand-in `claude` and `codex` on a closed `PATH`, scored by a hidden verifier and priced from the run's recorded usage. The stand-in world has two families by construction: in one a visible check and repairs pay and planning does not; in the other the reverse. The pass rates are stated numbers; this proves the machinery and that the loop can find a family-specific harness where one exists, nothing about real agents.

Two searches from `single.orc` (one Haiku agent), each capped at 160 units and USD 25, 6 children a generation, race 6 → 24 units, gate 0.2, then both held-out sets scored by whole runs, 24 trials a cell (`.tmp/pitch-2026-12-09/harness-evolution/results/standin_check_evolve/`, `.tmp/pitch-2026-12-09/harness-evolution/results/standin_plan_evolve/`):

| | Promoted | Held-out, own family | Held-out, other family | Search spend (stand-in prices) | Stopped |
|---|---|---|---|---|---|
| Seed | | 17% (check family); 21% (plan family) | | | |
| Searched on the check family | `check_repair/add`: the check-and-repair tail, in generation 1 (25% → 83% on 24 search units) | **67%** | 38% | 160 units, USD 19.02 | unit cap, in generation 3 |
| Searched on the plan family | `plan/add`: a planning call feeding the draft, in generation 1 (17% → 79%) | **50%** | 21% | 160 units, USD 15.76 | unit cap, in generation 3 |

The interaction contrast of section 5.2 on this built world is +29 points: each search found its own family's edit, as the world was made to allow. Both stopped exactly at their unit cap, with the ledger complete. Second-generation finalists were not promoted (83% against 83%; 88% against 79%, p = 0.26). Reuse: 7 child units were taken over from the parent's run as neutral, at no cost, in the check search and none in the plan search; on the 133 other child units whose parent had run the same unit, a sound fork would have kept 55 of 298 provider calls (18%): children of a one-call seed are mostly edits at or before that call, and half of them cannot be planned at all (section 3.4).

### 10.6 What each stage 0 comparison could resolve [S]

`experiments/harness_evolution/stage0_power.py` (`.tmp/pitch-2026-12-09/harness-evolution/results/stage0_power.txt`). A comparison is called a null here only when its interval excludes an effect of 2 points either way; an interval that merely includes zero is inconclusive. "Detectable" is the smallest true effect found with 80% power at 5% two-sided, 2.8 standard errors; the standard error is over tasks, each task carrying its difference averaged over the split seeds.

| Comparison (0.8 world unless said) | Estimate | Standard error | Detectable | Reading | New tasks needed for 3 points; for 2 |
|---|---|---|---|---|---|
| Evolved policy against the seed | +8.0 | 2.3 | 6.5 | resolved | |
| **Evolved policy against the leader** | +2.3 | 2.4 | **6.7** | **inconclusive** | 332; 746, at five trials a task (the board has 66) |
| Evolved against random proposals, 160 evaluations | +1.1 | 0.6 | 1.7 | inconclusive (a difference above about 2.4 is excluded) | 22; 50 |
| Measured selectors: evolved against the seed | −0.2 | 1.1 | 3.1 | inconclusive (a gain above about 2 is excluded) | 71; 160 |
| Measured selectors: evolved against random proposals | +0.3 | 0.5 | 1.3 | null at 2 points | |
| **Family specialisation contrast** | +0.8 | 2.5 | **7.1** | **inconclusive** | 145 a family; 327 (the board has 27 and 25) |
| Specialist against generalist, own family | −4.2 | 1.5 | 4.3 | resolved, below | |
| Category router against the generalist | −0.4 | 0.5 | 1.5 | null at 2 points | |
| Rank correlation across tiers, by role less by vendor | +0.19 | | | inconclusive (−0.45 to +0.76) | |

Three ways to reach 2 to 3 points against the leader, and what each gives:

1. **All 66 tasks by cross-fitting.** Stage 0 already uses them all: each seed cuts the tasks in two halves and searches on each, so every task is held out once a seed and the interval above is over all 66. More folds would give each search 53 or 59 tasks instead of 33, which can move the estimate; the held-out sample stays the same 66 tasks, and the spread of the per-task differences (19.5 points) sets the standard error whatever the fold count. Free, about an hour of one core, not run: it could resolve 2 to 3 points only if that spread fell to a third or a half.
2. **More trials a task.** The public record holds five trials an entry and task; more are paid runs. Of the variance of the per-task differences against the leader, at least 37% is the noise of the leader's own five trials, and the composition's entries add theirs; the rest is real variation between tasks, which no number of trials removes. On the leaderboard's own convention (the 66 tasks fixed) a difference of 3 points between two systems needs about 1,350 to 1,700 paired task-trials, 20 to 26 a task, and one of 2 points 3,000 to 3,900, 46 to 59 a task; at five trials a task that convention detects 6 to 7 points. The leader's product costs USD 6.02 a task-trial and a composed system USD 8.5 to 28, so a paired test at 3 points is about USD 20,000 to 58,000 and at 2 points USD 44,000 to 130,000.
3. **Real trials of real programs.** A claim about new tasks at 2 to 3 points needs 330 to 750 tasks at five trials each, which no public benchmark of this kind holds.

What the paid experiments provide. Experiment 1 runs no task. Experiment 2 gives real trials of real harness programs on 12 repository-edit tasks at the cheap tier: 36 paired task-trials a contrast, which detect about 18 points on those tasks one-sided and 21 two-sided, if the trial variance is what the public trials suggest. Its use is the trial and task variances that price a race, and it says nothing about the leader or about public categories. The harness study's reviewer test on `pivot/tb-p1` measures the one quantity that moves the leader comparison by more than its detectable size: the selector's accuracy, worth about 8 points between the measured world and the 0.8 world. Stage 2 as sized detects a specialisation contrast of 8 to 9 points on its own tasks, and stage 3 scores finalists on Terminal-Bench at the study's rule (an observed 75.7 against the leader's 71.2). **No approved or planned experiment resolves 2 to 3 points on either comparison;** both stay inconclusive at that size, and the plan is sized for effects of the size the published positive results report (9 to 16 points).

### 10.7 What stage 0 does not show

That a real harness program improves when evolved; that a strong model proposes useful programs; that a selector at 0.8 can be built; what any of it costs on real tasks. Those are the paid experiments.

## 11. The five strongest objections, and the test for each

| Objection | Test | State |
|---|---|---|
| **"Selection among harness candidates is at chance; the audits proved it."** | Whether gate decisions pick the truly better candidate, at the trial counts the design spends. Free: stage 0's sampled-fitness runs on real per-trial variance (section 10.2). Paid: each final program of experiment 5 confirmed on held-out tasks by a fixed-size paired comparison (section 4.5) | Free part done: under the gate a promotion is truly better on held-out tasks 79 to 94% of the time where an effect exists; under "best observed wins" 46 to 47% (section 10.2) |
| **"The gain is more attempts, not a better harness."** | Best-of-k sampling of the seed at the evolved harness's cost per task, on the same held-out units | Designed; in experiment 5 |
| **"It will not hold on unseen tasks."** | A sealed held-out set; the gap between search-set and held-out scores reported for every arm | Free part done: with exact fitness the gated loop's search-set score flatters it by 0.7 to 3.4 points, the greedy loop's by 9.7 to 12.6; with an effect present the held-out gain is +8.0 (+3.8 to +12.5) |
| **"Stronger models erase harness gains, and what you find with cheap models will not carry."** | Rank agreement of structures across tiers. Free on public compositions (section 10.3). Paid: stage T's three contrasts at two tiers | Free part done: named by role, structures rank alike across tiers (correlation 0.69 to 0.93, the same best structure at every tier); named by vendor the correlations are 0.04 to 0.79 with intervals that include zero, and the difference between the two namings is inconclusive (section 10.3) |
| **"A Python script and an open evolution tool would do the same; the language is the founder's hammer."** | The claim and the script arm of section 9 | Free preview done; the paid arm is USD 300 inside experiment 5 |

A sixth, for completeness: "specialisation is overfitting by another name". The interaction contrast on held-out tasks of both families (section 5.2) is the test; stage 0's version on public categories is in section 10.4 and is inconclusive (it could detect 7 points or more).

## 12. What could not be determined

1. **How often a strong model's proposed program is refused, and what its proposals add** beyond the 116 programs one mechanical edit from the seeds. Nothing here called a model. Experiment 1.
2. **The repository-edit family's variances at any tier.** Section 4.2 uses Terminal-Bench pairs as proxies; the family's own figures come from experiment 2, and stage 1b's race is sized from them, not from the proxies.
3. **Whether any structural edit moves a real pass rate by an amount a race can see.** The stand-in world's effects are stated numbers (30 to 50 points). FT-1's stage A (starting today) gives the first real pipeline-against-single figure on eight tasks.
4. **Two prices.** A strong-model unit on a repository-edit task (taken as USD 4) and a strong mutator call (taken as USD 0.50) have not been metered; `gpt-6.2-astra`, `gpt-6.2-sol` and `gemini-4-carbon` have no row in the price table. The smokes of experiments 1 and 4 measure both.
5. **How good a reviewer is.** Every "stated accuracy 0.8" result of stage 0 is a scenario until the harness study's reviewer test (being frozen on `pivot/tb-p1`) reports catch and false-alarm rates. This track takes three things from it: its designs' results on the search-half tasks as generation zero of experiment 3; its cheap-against-strong reviewers as the first tier comparison of reviewer designs; and its measured rates in place of 0.8, after which stage 0 is rerun at no cost.
6. **Whether rankings carry across tiers for real programs.** Section 10.3 shows it for recorded compositions, under the assumption that the selector is equally good at every tier, with intervals from 66 tasks.
7. **Reuse on real runs.** The kept shares are from stand-in runs of one to four calls. No real CLI has run a fork (the fork design's own list).
8. **Whether `compile` exposes what a static call bound needs** (loop and map bounds per site). Not checked.
9. **What a subscription allows.** Every cap here is priced tokens. Whether a week's allowance carries stage 1b's 9,000 worker calls, or stage 3's hundreds of hour-long strong sessions, is not something this track could measure; each tranche has to state how it pauses at a limit.
10. **Whether Terminal-Bench 4.1 lists an outside multi-vendor entry.** The harness study's question to the maintainers.
11. **Which oracle rule qualifies a family.** Ruled by the coordinating session on 2026-12-09: FT-1's rule (each task's reference passes its hidden set and the untouched base fails it, checked on this machine) qualifies an oracle-scored family for search. The plan records it.
12. **Task-level uncertainty in stage 0.** Twenty split seeds share 66 tasks; intervals come from resampling tasks and are about ±5 points on a difference. The standard errors "over splits" in section 10.4 treat overlapping splits as independent and are too small.

## 13. The first paid experiments, in order

Each is one ledger row's worth. Caps are priced tokens on subscription logins. Wall times assume four units in flight and no pause at a usage limit; a unit cut off by a limit is void, listed, and rerun once.

**1. Proposer smoke.** *Question:* how often does a strong model's proposed harness program compile, how many proposals are distinct programs and lie outside what the mechanical operators reach, what does an admitted proposal cost, and what does a cheap mutator lose on each count? *Family and qualification:* none; no task is run and no quality is claimed (compile outcomes, digests and cost are measure-free figures). *Arms:* mutators `claude-opus-5-5` (Claude Code), `gpt-6.2-astra` (Codex), `gemini-4-carbon` (Antigravity CLI, if its login runs headless on the host; otherwise two mutators), effort high; breadth arm `claude-haiku-5-5` and `gpt-6-luna`, effort medium. Each makes 30 proposals, 10 per seed, from the seed's source, three failing stand-in trials with their check output, and the stage-style rules. *Calls:* 150 (90 strong, 60 cheap), after a smoke of 2 proposals a model. *Cap:* USD 80 priced (needs price rows for `gpt-6.2-astra` and `gemini-4-carbon`; `claude-opus-5-5` has one). *Wall time:* 3 hours. *Reading:* per mutator, the admitted share with its interval, refusals by code, distinct digests, the share not in the census, dollars per admitted distinct proposal. The strong mutator with the lowest such cost proposes from then on; if every strong mutator is refused more than half the time, proposals are restricted to prompt bodies and operator parameters.

**2. Variance and effect pilot on repository edits.** *Question:* what are this family's trial and task variances at the cheap worker tier, and does any single structural edit move the pass rate by an amount a race of affordable length can see? *Family and qualification:* 12 check-withheld packages of seed-set study 2 by FT-1's task rule (its eight and the next four in the rule's order), each qualified by FT-1's oracle check, both sides twice, at no spend, before the first call. *Arms:* 8 programs (the three seeds; `single` with the check-and-repair tail; `single` with Sonnet at the draft; `single` with a Luna reviewer; `plan_check_repair` without its plan; `candidates_select` with a third candidate) × 12 tasks × 3 trials = 288 units, through FT-1's launcher. *Models and efforts:* workers `claude-haiku-5-5` medium by default, `gpt-6-luna` medium where the program names Codex, `claude-sonnet-5-5` medium at one site of one program. No mutator. *Calls:* at most 900 (of which 110 Sonnet, 200 Luna); smoke 6 units. *Cap:* USD 180. *Wall time:* 1 to 2 days at 4 units in flight. *Reading:* the two variances with intervals; each edit's paired effect with its interval; unit cost, time, timeouts. Stage 1b's race length is the number of paired units that detects the largest measured effect with 80% power at the gate's level; if that is above 500 units for every edit, every contrast is inconclusive at what a race can afford, which is not evidence that the family lacks structural headroom, and the choice of section 6.3's row 1a (extend the pilot, stage 1b at the size its cap affords, or T-review) is made on the price of resolving them.

**3. Reviewer search on recorded Terminal-Bench end states.** Runs after the harness study's reviewer test has reported, and does not repeat it. *Question:* does a search over reviewer programs reach a held-out pair accuracy above the best hand-written reviewer design of that test, where random proposals at the same spend do not? *Family and qualification:* T-review on the four entries with full archives (42 tasks with discordant pairs), cut by stage 3's one split of the 66 tasks (section 6.6), about 21 each side; labels are the public verifier's results, so no judge is used; the study's free step F6 (saved artifacts restore a gradable state) is the oracle check. Tasks whose results chose a design in the study's test are search tasks here. *Arms:* evolution and the random control, 3 seeds each, 3 generations of 6 children, race 40 → 160 end states, gate 0.1; seeds are the study's reviewer designs written as programs. *Models:* mutator, the strong model chosen in experiment 1 (about 60 calls); reviewers under test in the race `claude-haiku-5-5` and `gpt-6-luna`; finalists, the study's best design and the seed are then scored on the held-out tasks' end states with `claude-opus-5-5`, `gpt-6.2-astra` and `gemini-4-carbon` as the reviewers. *Calls:* about 10,000 cheap reviewer sessions; about 2,400 strong ones. *Cap:* USD 300 for the search, USD 500 for the strong confirmation. *Wall time:* 2 days. *Reading:* held-out pair accuracy, catch and false-alarm rates of each final program against the hand-written design and against the control's finals, paired by end state, intervals from resampling tasks (about ±14 points at 21 tasks, so only gains of 15 points or more can be claimed); the rank agreement of all designs between cheap and strong reviewers; the simulator's predicted score at the measured rates. 0.74 or more at the strong tier: stage 3b and 3c. No design above 0.65: the chain's weight moves from review to takeover.

**4. Tier transfer of structural effects (stage T).** *Question:* is a structural edit's effect at the cheap worker tier a guide to its effect at the strong tier? *Family:* the 12 tasks of experiment 2. *Arms:* three contrasts (check-and-repair tail, cross-vendor reviewer, second candidate), each with and without the edit, at two tiers: workers Haiku and Luna, against workers `claude-opus-5-5` and `gpt-6.2-astra`; 3 trials; 432 units. *Cap:* USD 1,000 (strong half about 900 at an assumed USD 4 a unit; smoke of 4 strong units first). *Wall time:* 2 days. *Reading:* section 6.4's rule chooses path A or path B for stage 3.

**5. The search on repository edits (stage 1b), with the script arm.** *Question:* the question of section 1, first half, and the cost claim of section 9. *Family:* repository edits, 20 search and 20 held-out tasks, each oracle-checked. *Arms:* evolution (children half from the strong mutator, half mechanical), the random control, the script arm; 3 seeds each; best-of-2 and the hand-written pipeline scored on the held-out set. *Models:* mutator strong (about 60 calls); workers Haiku and Luna, Sonnet where a program names it. *Cap:* USD 1,550 (1,250 and 300). *Wall time:* 9 to 12 days. *Reading:* section 6.3's row 1b; each final program confirmed on held-out tasks by a fixed-size paired comparison (section 4.5).

**6. Specialisation (stage 2)** and **7. the live race and the scored run (stage 3c and 3d)** follow as in sections 6.5 and 6.6, at USD 1,550, 2,000 and 4,000.

Through experiment 3 the track spends at most USD 1,060 and knows: whether strong mutators produce admissible, novel programs; what a race on repository edits can see; and whether evolution with exact labels improves, on held-out tasks, the one component that decides the benchmark result.
