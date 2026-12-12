# Which scans support the claim?

A results table can change its meaning while the headline stays at **7 of 9**.
After a scoring batch, check the specific statement a reader will rely on.
Send one focused request for a consistency pass when the statement no longer
holds. Leave correct text alone.

## See the result

From the repository root with the [usual setup](../../README.md#try-it),
use the [saved measurements](e103.json). No model, GPU or other checkout is needed.

```sh
work=$(mktemp -d)
python -m experiments.claim_check.report --output "$work/review"
```

Open `$work/review/index.html`. Choose a scan to see its values. Exclude
registration failures to repeat the comparison on six scans. Each number below
counts scans with **strictly lower phase MAE** for the smooth field at step 16.

| Compared with | All nine | Six without registration failure |
| --- | ---: | ---: |
| Both per-pixel fits at step 16 | 7 | 5 |
| The starting network image | 7 | 4 |
| Matched LSQ-ML at pass 16 | 7 | 4 |
| All three conditions on the same scan | **5** | **3** |

IC2 and microLFP double beat both per-pixel fits while worsening phase error
from the starting image. That distinction matters if someone proposes always
refining a scan. These scores alone cannot select a stopping rule for an unseen
scan. Passes and steps have different costs.

## Decide whether a pass is needed

Use the same shell. This example deliberately combines two statements into
one overclaim. The real finding names only the first comparison.

```sh
echo 'F1. We beat both pixel fits and improved on the start on 7 of 9 scans.' > "$work/result.md"
check_result() {
  python -m experiments.claim_check.batch --document "$work/result.md" --anchor F1. \
    --claim both --evidence "$work/review/evidence/all-start.json" --queue "$work/queue"
}
check_result || test "$?" = 2
check_result || test "$?" = 2
echo 'F1. We beat both pixel fits and improved on the start on 5 of 9 scans.' > "$work/result.md"
check_result
check_result
```

The first call returns `REVIEW` with a `request` path to one skill brief.
The next returns `PENDING` without another brief. The correction produces
`CLOSED`, then `QUIET`. Only the last two clear the count and exit zero.
A missing input or ambiguous count returns `INCOMPLETE` without clearing
prior work. These three unresolved states exit 2. Require a JSON result.
A failed launch or command with no result leaves the batch unchecked.

**Where to connect it.** Run the check from the job that refreshes the
results. Keep a private queue outside the source tree and reuse it across
batches. Each event retains copies of the document, measurements and run.
Read the new result's `request` field, since old briefs remain in that
history. Only `REVIEW` should reach the agent doing the consistency pass.
The [workflow](batch/batch.orc) prepares its request. It never launches an
agent, edits the document or installs a hook.

For a Python job, the [same check](consistency.py) is enough if the job already
records results and handles delivery. Call `check_consistency(evidence, document,
anchor, state, claim)` serially with a dedicated state file. Keep the returned
brief when action is `REVIEW`. The ORC wrapper additionally stages each event
and advances its shared state only after the requested brief is written.

**What must be specified.** Bind one unique literal anchor to one count
written as “X of Y scans” or “X/Y scans” on its line. Select `left` for the
first comparison, `right` for the second or `both` for their intersection.
In `all-start.json`, left is the better per-pixel fit and right is the
starting image. Use `all-solver.json` for the matched solver instead.
Use the `registered-` files for the six-scan subset. Revisit that binding if
the wording or intended population changes. This checks the bound count only.
It cannot discover other claims or certify that the prose names the right
comparator. A change in winners alone warrants checking claims about
individual scans, even if the count still holds.

## Refresh from the local study

In the PtychoPINN environment, point the importer at a finished batch.
It verifies source tables against score files, requires the recorded matched
gate to pass and records 22 SHA-256 digests. It does not rerun that gate.

```sh
source /home/ollie/miniconda3/etc/profile.d/conda.sh
conda activate ptycho311
study=/home/ollie/Documents/PtychoPINN
python -m experiments.claim_check.e103 \
  --source "$study/.artifacts/presubmission-2026-12-11/same-start/out" --output "$work/fresh.json"
python -m experiments.claim_check.report --snapshot "$work/fresh.json" --output "$work/fresh"
python -m experiments.claim_check.batch --document "$study/docs/findings.md" \
  --anchor REFINEMENT-RESTRICTION-001 --claim left \
  --evidence "$work/fresh/evidence/all-start.json" --queue "$work/findings-queue"
```

For other studies, supply a paired JSON file in the shape of
`evidence/all-start.json`. Each row has a unique ID and label, the measured
error (`value`) and two comparator errors (`left`, `right`). The caller owns
coverage. [Check the pairing](inspect_claim.py) with
`python -m experiments.claim_check.inspect_claim PATH`. See the
[pilot record](../../docs/plans/2026-12-11-claim-check.md) for provenance and limits.

## Should we always continue refining?

Use the same saved measurements to compare two checkpoints of the filtered
smooth field. Run from the repository root.

```sh
python -m experiments.claim_check.step_choice
```

Supply `--snapshot "$work/fresh.json"` to use the refreshed file. Negative
deltas favor step 16. The output lists the exceptions to strict improvement
and checks the direction of the majority again after excluding failed
registrations. More than half the scans in a group must favor one checkpoint.
Ties count in the denominator. A lost majority does not establish reversal.

Step 16 beats step 1 on six of nine scans, or four of six after exclusions.
IC2 and microLFP double get worse even in the smaller group. The
[paired investigation](../../docs/plans/2026-12-12-intervention.md#two-questions-from-one-brief)
explains how to check a proposed rule before using it. These are retrospective
comparisons with the reference. Choosing when to stop on an unseen scan
would require evidence available at that time.
