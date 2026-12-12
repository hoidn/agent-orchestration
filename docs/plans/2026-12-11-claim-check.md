# Would the same headline survive a change of comparison?

**Decision.** Before transferring a claim to a different comparator, show the
scientist exactly which cases change sides and what remains safe to write.
The first customer is the person revising a results paragraph after a batch
of scans finishes. Use existing E103 score files read-only. No edits to the
study, new inference, provider calls or external delivery. This is exposed
development evidence. The original presubmission plan owns its scientific
questions. Comparing with the starting image here is an exploratory check.

**Tradeoff.** Accept explicit, paired comparisons in a narrow data format.
A human still identifies the important alternative. This keeps the numerical
check reproducible and leaves discovery of arbitrary manuscript claims open.

1. Export the nine measured cases from the two stages of E103. Cross-check
   the trajectory tables against each per-case score file. Pin the source
   digests. Check both the full group and the six without failed registration.
   Include the matched solver control after its recorded gate passes.
   Include an offline packet with no private paths or raw scan data.
2. Compute two strict win sets per group. Return counts, membership changes,
   joint wins and counterexamples with full precision. Reject missing, duplicate
   or invalid evidence. Apply the same check to a second genuine comparison.
3. Give the operator a standalone interactive report and a plain script path.
   Queue a review only on a new discrepancy. Leave publication and any
   change of scientific interpretation to the operator.
4. Compare what an aggregate report, a paired script and the workflow actually
   do. Record outcomes and limits. Run focused tests, the sampled suite and
   link checks. Keep the product if it prevents a concrete misreading or
   removes recurring work on real inputs. Test future operator use before
   claiming time savings or crediting orchestration for numerical analysis.

The [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
owns selection. This pilot leaves the full campaign exit test open.

### Recurring consistency check

The operator should not have to request a consistency pass after each batch.
Use an explicit dependency between an active text and the claim it makes.
Compare the scoped assertion to the evidence, remember open work across
runs, withhold clearance on missing evidence and emit a focused skill request
only when warranted. Check quiet, newly contradicted, still pending and
resolved cases. A change of interpretation remains a scientific decision.

## Pilot result

[Run the example](../../experiments/claim_check/README.md). A scientist
revising a results paragraph has a concrete reason to check the pairing.
Three comparisons all say **7 of 9**. Only five measured scans support
all three. Among the six without failed reference registration, the
corresponding counts are five, four and four with three shared wins.

| Comparison with the filtered smooth field at step 16 | Scans where the smooth field did not beat the comparator |
| --- | --- |
| Both per-pixel fits at step 16 | Catalyst, NCM1 |
| The network canvas before refinement | IC2, microLFP double |
| Matched LSQ-ML at pass 16 | Catalyst, microLFP double |

In IC2 the phase MAE is 0.046110 rad before refinement and 0.049685
afterwards, still below the better per-pixel fit at 0.083003. The distinction
survives excluding failed registrations. This is a counterexample to inferring
an improvement over the starting image from beating both per-pixel fits.
The actual finding avoids that inference.

**Source.** PtychoPINN revision `fc0cde8c4`,
`docs/plans/2026-12-11-presubmission-experiments.md` §§4.1–4.2 and status.
The [snapshot](../../experiments/claim_check/e103.json) identifies 22 local
files under `.artifacts/presubmission-2026-12-11/same-start/out` by digest.
The importer checks measured phase MAE against the per-case JSON and the
recorded matched gate. Independent extraction reproduced the selected values.
These are descriptive comparisons of saved scores, with trajectory-specific
registration. The matched arm is a control. No inference about compute,
physical truth or the optimizer alone follows. The step-one and unrefined
comparisons here are exploratory.

**What ran.** The E103 count in the maintained row
`REFINEMENT-RESTRICTION-001` of `docs/findings.md` agreed with the first
comparison. No review was requested. In a separate control, a draft asserted
seven joint wins against the per-pixel fits and the start. The check issued
one brief, suppressed a duplicate, withheld clearance with missing evidence,
closed on correction to five, then stayed quiet. Only this draft was
constructed. No agent edited the study. No real provider calls, GPU work
or priced spend.

**What ORC added.** The in-process function and six separate ORC launches
returned the same six actions. One local observation took about 0.004 seconds
in the function and 6.22 seconds through the CLI, including Python startup,
workspace copies, logging and workflow execution. These paths share the
same arithmetic and have different recovery costs. This is a setup observation,
not a speed benchmark. The workflow retains event evidence and stages a brief
before advancing shared state. A failed preparation leaves the previous
checkpoint intact. No observed advantage in judgment or operator time.

**Decision.** Keep the calculation in the producing job. Use the small
[workflow](../../experiments/claim_check/batch/batch.orc) when the job needs
a durable request. A separate approval prompt was removed because it would
reintroduce the interruption. No hook was installed. Before expanding this
pattern, observe a fresh result change, whether the operator would have
requested a pass, what work the brief saved, and any missed obligation outside
the registered count. Include the cost of maintaining the binding.

### Verification

All 34 focused tests passed. The sample passed 2,937 tests on seed
`150854`. The full run at `d58b745d8` failed with 29,473 passed, 1,021
skipped, two expected failures and three failures. The late thread rollout,
parallel spend cap and interactive read-write client tests all passed
in isolation. Running them alongside the 34 pilot tests with 16 workers
reproduced only the interactive client's tmux cleanup failure. That same
failure also reproduced running just the three selectors with 16 workers
on the pre-pilot commit `a311d4842`. No runtime or test settings were changed.
