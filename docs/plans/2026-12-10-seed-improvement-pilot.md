# Seed improvement on development tasks

**Current priority.** Follow the [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#phase-5-seed-set-calibration-then-seed-selection)
for work selection. [Consistency discovery](2026-12-11-consistency-discovery-plan.md)
comes first. The four-call Haiku comparison below retains its separate
conditional approval. Its December window establishes eligibility within
this pilot only. The local model results are a different experiment.

The seed-selection pilot paid for a planning call on every task. It produced the same eight pass/fail outcomes as direct Sonnet. This development pilot tests two changes in the timing of information and model spend. The existing [selection study](2026-12-10-seed-selection-plan.md) owns its eight registered arms, task split, approvals and confirmation. These prototypes use its workflow interface and existing check boundaries.

## Candidates

- **Fresh fallback.** Run direct Haiku medium. Run the agent-visible wide check on its patch. Keep a passing patch. On an ordinary failed check, reset the candidate to the seeded commit and make one independent direct Sonnet medium attempt with the original task. Keep the second patch, as direct Sonnet would, even if it ultimately fails the scorer. The fallback receives no first patch or diagnostics. This choice makes the policy replayable from paired direct observations and gives up the possibility of building on a useful partial fix.
- **Diagnostic first.** Run the same agent-visible wide check once on the untouched checkout and pass its bounded failure excerpt to one Haiku medium implementer. When the check passes, give Haiku the original task with empty notes. Always request the implementation. The original task, output contract and 2,400-second call limit match direct Haiku. The extra check costs wall time and its text can increase tokens or focus attention too narrowly on the first symptom.

## Evidence and decision

Use only the recorded FT-1 direct calls, check booleans and metered cost for the historical routing calculation. Route using the wide outcome alone, then look up the hidden result of the selected final. Charge both attempts when fallback runs. Report direct Haiku and direct Sonnet on the same tasks and isolate ordinary language changes when interpreting the result. FT-1 supplied the idea and the inputs. A replay can estimate historical routing cost and identify a possible rescue. It supplies no fresh attempt, equality of token costs across deployments or independent seed qualification.

Exercise both prototypes through the public orchestrator using ordinary local fixtures and scripted providers. For diagnostic first, test that the first call actually receives the failure from that checkout and still implements the task after a green check. A stand-in cannot establish what a real Haiku does with the excerpt.

Prioritize diagnostic first for the next independent development comparison against direct Haiku, alongside fresh fallback only where a direct Sonnet reference and budget are available. Use ordinary development tasks disjoint from FT-1 and from the search and confirmation families. Bind tasks and scoring before any attempts, pair fresh calls under the same tools and limits, and report solved tasks, regressions, completions, per-task priced cost and wall time. The pilot’s decision is whether either change merits prospective selection study entry. The existing study’s calibration and confirmation govern any seed-quality claim.

This offline work uses zero provider calls. A live comparison needs its own task list, checked oracle, evidence and spend row under the repository’s usual rules.

## Last repair in the registered programs

A read-through of the existing programs found that a successful last repair is reported as blocked by both placements of `check_repair`, while `test_first` reports success even when its last repair leaves the visible check red. Before any live seed run, make all three check their final repair and return its observed status. Verify green and red finals at the three-call limit through the public CLI. This changes the terminal report and adds at most one deterministic check. The final patch still needs independent scoring.

## Historical routing and diagnostic availability

All eight FT-1 tasks had one recorded attempt per direct model. The wide replay binds the metered readout by SHA-256. Using the first patch’s public check to route, then scoring the chosen final, gives these retrospective figures. Each row includes the cost of a failed first attempt. The five compiler and typing changes form a descriptive subset based on task subject.

| Policy | All eight, passed | Mean priced USD/task | Five language tasks, passed | Mean priced USD/task |
| --- | ---: | ---: | ---: | ---: |
| Direct Haiku | 6/8 | 0.0380 | 4/5 | 0.0362 |
| Direct Sonnet | 7/8 | 0.4169 | 4/5 | 0.4157 |
| Haiku, then fresh Sonnet on red | 7/8 | 0.1861 | 4/5 | 0.1658 |
| Direct Luna | 6/8 | 0.0269 | 4/5 | 0.0316 |
| Luna, then fresh Sonnet on red | 7/8 | 0.1750 | 4/5 | 0.1613 |
| Luna, then fresh Haiku on red | 6/8 | 0.0391 | 4/5 | 0.0409 |

The Sonnet fallback would have fired twice and recovered one historical failure. On the language subset it would have fired once and recovered none. This makes fresh fallback a candidate for reducing the cost of an all-Sonnet deployment. The direct-Haiku comparison favors testing diagnostic first. On each of the five untouched language checkouts, the bounded visible excerpt named a failing test and contained an exception, assertion difference or validation diagnostic. The five checks took 5.24 to 13.70 seconds, with median 7.05 seconds. A provider has yet to attempt a task with that excerpt supplied as the first input. [Wide replay](../../experiments/seed_select/ft1_wide_replay.json) · [Metered source on this machine](/home/ollie/ft1-work/results/readout.json) · [Joined rows and diagnostic timing](/home/ollie/seed-select-results/development/ft1-fallback/result.json) · [Reproduction script](/home/ollie/seed-select-results/development/ft1-fallback/replay.py)

## Next paired development run

Use two numerical changes in tinygrad, outside the agent-orchestration history mined for selection. The proposed tasks are the clipping-boundary gradients in commit `ee3cd409` and constant division in `5a906101`. For admission, require a genuine visible failure and a separate hidden regression on the parent, with both passing on the upstream fix under the same CPU environment. Before provider spend, exercise the binary scorer on a clean base and the reference patch through the candidate-scoring route. The predeclared evaluator check requires a one-point gap on the binary pass score for each task, zero false awards and zero missed reference fixes. Collection errors, timeouts, skips and dependency failures yield no verdict.

Compare one fresh direct Haiku medium call with one fresh diagnostic-first Haiku medium call per admitted task. Both get the same base tree, task statement, editable files, tools and 2,400-second limit; only the diagnostic-first call receives the visible failure excerpt up front. Run diagnostic first on the gradient task and direct first on the division task. Charge the diagnostic check’s time and every call’s metered price. A rescue with no regressions and mean cost at most 110% of direct, or identical pass outcomes at mean cost at most 90% of direct, earns a larger independent comparison. An unscored or cut attempt makes the paired pilot inconclusive; its cost stays in the report. Two tasks support a development decision only. Fresh fallback would cost several times as much as Haiku on the historical language subset and produced the same passes there; the first paired run spends its budget on diagnostic first.

| Date | Decision | Models and limits |
| --- | --- | --- |
| 2026-12-10 | Approved the paired development run on the two named tasks once the task and scorer checks above pass and a host-only subscription worker is available in the Claude window opening December 16 at 09:00 PST. | Four `claude-haiku-5-5` medium calls maximum, USD 0.50 reserved per call and USD 2.00 total priced, no judge or automatic retry. Apply the selection study's 85% stop and pause at a subscription limit. Count any cut attempt at its reservation when metering is unavailable. Actual provider starts and spend to date are zero. |

The fallback prototype resets tracked and untracked changes using the existing seed reset command. Git-ignored files survive that reset, so a real deployment can retain cached products from its first attempt. The historical calculation pairs calls from separate checkouts.

Both tinygrad tasks passed the upstream control check on the LLVM CPU renderer and the pinned PyTorch 2.9.1. Across the two tasks, all five designated cases failed on the parents and passed on the references. The default CPU renderer needed an unavailable clang binary, and PyTorch 2.7.1 gave a different hard-swish boundary gradient even on the reference. Those environments were excluded from the comparison. In a public CLI check, both workflows received a stand-in that wrote the known upstream ReLU6 fix. Only diagnostic first supplied the failing visible test to the stand-in. In both cases the original test file was present during the call and the separate hidden hard-swish test then passed. [Upstream controls on this machine](/home/ollie/seed-select-results/development/tinygrad-upstream-controls/verified.json) · [Workflow check on the real fixture](/home/ollie/seed-select-results/development/tinygrad-wiring/verified.json)

To prepare either arm, run `python -m experiments.seed_select.development.tinygrad_candidate prepare --task TASK --out NEW_DIR`. Its JSON output supplies the seeded checkout, task statement and visible-check settings. The candidate checkout has no upstream remote and contains only the parent and its seed commit. The external visible overlay updates one natural test method. The hidden methods and solution commit stay in the evaluator. Run the chosen program with the [provider manifest](../../experiments/seed_select/programs/providers.json) and the command manifest beside its source. Capture the final patch against the returned seed commit with `experiments.compare.repos.isolated_patch`. Inside the credential-free evaluator, run `python -m experiments.seed_select.development.tinygrad_candidate score --task TASK --patch PATCH`. It returns a binary outcome and a result for each case, or an unscored result when the cases could not be assessed. [Task manifest](../../experiments/seed_select/development/tinygrad_tasks.json) · [Preparation and scoring CLI](../../experiments/seed_select/development/tinygrad_candidate.py)

| Date | Evaluator result | Evidence |
| --- | --- | --- |
| 2026-12-10 | The candidate scorer gave each empty patch 0 and each upstream production-only patch 1. All four controls used the same CPU and PyTorch settings. The predeclared gap was met on both tasks, with zero errors. Through the public workflow CLI the two gradient control runs exposed an identical patch hash and both scored 1. These were known-control and input-delivery checks. No candidate quality comparison has run. | [Four separate scorer receipts](/home/ollie/seed-select-results/development/tinygrad-candidate-46apmfq5/controls.json) · [Preparation through final patch and score](/home/ollie/seed-select-results/development/tinygrad-cli-chain/verified.json) |

The independent review accepted the fixture pack and scorer at `645301a9d`. Eleven targeted tests passed. The repository’s 10% sample passed with seed 113497 (2,926 passed, 104 skipped). The four-call paired run remains unstarted within this pilot, with USD 0 spent.

## Local model comparison, December 10

The coordinator authorized four CPU-only, tool-free generations to test the diagnostic-first idea before the Claude window. This tests one change to the worker input. Using a fixed excerpt gives the direct worker the same file localization as the diagnostic worker. It leaves open how an agent that can run its own tests will respond. Use the two qualified tinygrad tasks and the separately checked binary scorer above. Use fresh contexts in this order: gradient diagnostic, gradient direct, division direct, division diagnostic. No judge, retries, manual repair, candidate filesystem tools or reference patches in the input.

Use the official Qwen2.5-Coder-7B-Instruct Q4_K_M GGUF, repository revision `13fb94bfda8c8cf22497dc57b78f391a9acb426a` and weight SHA-256 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`. Use llama.cpp build 10433 on four CPU threads, context 8,192, greedy decoding, seed 42, maximum 2,048 output tokens and 900 seconds per attempt. The model has no separate reasoning-effort setting. All requests use the same JSON schema for exact old/new text replacements in the one production file. Reject edits with missing, ambiguous, overlapping or out-of-scope source text. Give both arms the manifest task statement and the unmodified parent source. For gradients supply the complete methods maximum, minimum, clip, relu, relu6 and hardswish in original order. For division supply the complete 137-line decomposition module. Place the saved visible pytest excerpt in the diagnostic arm’s failure field before the source. The direct arm’s field says “(not supplied)”. Share no conversation state or generated output across arms.

The endpoint is a private Unix socket and only local weights run. Preserve exact requests, completions, timings, tokens, delivery, patch and score by attempt. The diagnostic arm also incurs the time for the visible check. Charge every attempt. Invalid delivery is a failure to produce a patch. Keep genuinely inconclusive scorer outcomes unscored. Report a lead for another development comparison if diagnostic first solves at least one additional task with no regression and both pairs are scorable. Identical solve patterns give no evidence of a quality gain on these tasks. Report costs separately. This local experiment has no frozen deployment price for CPU compute. The four generations use zero external provider calls and zero priced-provider dollars. The four-call Haiku pilot remains separately authorized.

### Local result and seed decision

All four attempts ran. Neither arm produced a verified fix. Diagnostic first produced an applicable division patch and finished sooner, but the edit only changed spaces around an assertion and all three tests still failed. Direct reached the output cap while writing its edits. Both gradient patches passed a floating-point tensor where tinygrad requires a Boolean condition and raised the same runtime error on both the visible and held-out cases. Under the frozen scorer both gradient attempts are unscored. The paired quality comparison is inconclusive.

| Task and arm | Input / output tokens | Generation wall time | Observed outcome |
| --- | ---: | ---: | --- |
| Gradient, diagnostic | 1,532 / 104 | 64.9 s | Two runtime errors, unscored |
| Gradient, direct | 1,040 / 113 | 50.2 s | Two runtime errors, unscored |
| Division, direct | 3,385 / 2,048 | 543.1 s | Truncated JSON, no patch delivered |
| Division, diagnostic | 4,131 / 61 | 147.2 s | Applicable whitespace edit, score 0 |

The two diagnostic attempts used 5,828 total tokens and 217.6 seconds including standalone measurements of the visible checks (4.19 and 1.38 seconds). The two direct attempts used 6,586 tokens and 593.3 seconds. The truncated division answer accounts for the apparent compute saving. All prompt tokens were uncached. Four CPU generations used zero external provider calls and zero priced-provider dollars. A launcher error before the first model request was corrected and its record retained. The isolated scorer independently reproduced both parent scores of 0 and both reference scores of 1. [Attempt readout](/home/ollie/seed-select-results/development/local-qwen-probe/readout.json) · [Exact input comparison](/home/ollie/seed-select-results/development/local-qwen-probe/input-check.json) · [Control receipts](/home/ollie/seed-select-results/development/local-qwen-probe/evaluator/evidence/run_manifest.json)

Keep the raw-diagnostic seed out of expanded selection on this evidence. Each delivered patch still failed the public test, so a check after the edit could have identified every bad patch without needing the hidden tests. Prioritize that existing check-and-repair seed for further development. Whether a repair call actually fixes these errors remains open. Keep the separately registered, tool-enabled Haiku comparison distinct.
