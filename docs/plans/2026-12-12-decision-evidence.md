# Check what changes the decision

[Research direction](../superpowers/specs/2026-12-11-orc-research-direction-design.md) · [Prior result](2026-12-12-intervention.md)

A positive workflow result requires a quality and cost improvement on real work or completion of a recurring human step in batch with its acceptance standard intact. Report the script's contribution separately. A scientific discovery alone would leave that question open.

## E104 transfer check

A real reader needs to decide what the new five-repeat diagnosis says about the planned three-trial check. The diagnostic refits each canvas. The consumer uses one fixed shift, checks every trial against the untimed A_stage value within 0.0005 rad and looks up the first dense pass at or below the median. The separate comparison with the stored score still stands. Keep the timed block on hold for the owner's decision.

1. Use the original CPU scorer on all available diagnostic repeats (IC1, NCM1 with failed registration, microLFP double, batches 16 and 128, five each). First reproduce the recorded per-canvas fit within 1e-6 rad. Rescore at the frozen shift. Leave source data and scripts in place. Preserve digest evidence.
2. For each scan and batch evaluate all ten distinct three-repeat subsets. Retain individual trial failures, the median, first hit and censoring at 100, and the same crossings at ±0.0005. Compare decisions with reusing per-canvas scores. These subsets overlap. They measure sensitivity and cannot estimate a future pass probability. Batch 16 is a stress test against the same batch-128 anchor.
3. Independently replay the original stops function on privately staged triples and require exact agreement on every central decision. If assumptions change a gate or a selected stop, send the affected cases together for one scoped consistency review. Report stable and incomplete cases. No timing or inference, no permission to change the scientific policy. No experiment provider spend authorized for this check.

**Follow-up after seeing the original replay.** NCM1 fails for nine of ten batch-128 subsets. Could adjusting only the comparison value accommodate all five scores? Intersect the five ±0.0005 rad intervals at the fixed alignment. An empty intersection supplies a counterexample to that remedy. Identify the two conflicting repeats and preserve the original gate. This is an exposed diagnosis. It changes neither the reference nor the protocol.

### What the batch settled

At the planned inference batch of 128, **NCM1 selects pass 42 in every subset and fails the reproduction check in nine**. Repeats 2 and 4 differ by 0.00129735 rad. A single anchor covering both within ±0.0005 could span at most 0.001 rad. This rules out repairing all five by moving the scalar anchor alone at that alignment. Reference registration failed on NCM1. Preserve the timing hold and take that discrepancy to the owner before spending GPU time.

| Scan | Batch | Three-trial passes out of ten | Repeats outside tolerance | First LSQ-ML pass |
| --- | ---: | ---: | --- | --- |
| IC1 | 128 | 10 | None | 31 |
| NCM1, registration failed | 128 | 1 | 2, 4 | 42 |
| microLFP double | 128 | 10 | None | 21 or 22 |
| IC1 | 16 | 10 | None | 31 |
| NCM1, registration failed | 16 | 0 | All five | 42 |
| microLFP double | 16 | 4 | 1 | 21 |

One grouped review covered both NCM1 batches, the repeat failure on microLFP double at 16 and its varying pass at 128. Both IC1 groups were stable. Batch 16 used the batch-128 anchor. Its NCM1 five-repeat median agrees with the stored value to within tolerance while every individual repeat is outside tolerance against the untimed anchor. The two checks answer different questions. All results here are untimed and cover three of nine scans.

**Validation and cost.** Source was the E104 timed-curves folder under the PtychoPINN presubmission artifacts of December 11. All 30 independent refits reproduced the diagnosis exactly. Swapping in the original diagnosis scores changed zero gates or crossings, including the two sensitivity thresholds. Each of 30 frozen-shift scores supplied six triples. The independent replay invoked the original `score_e104.stops` on 60 privately staged triples, scoring 180 trial inputs. The batch matched all 180 scores and gaps, all 60 targets, gates, first passes and censoring flags exactly. A separate calculation checked 120 sensitivity crossings. Both routes verified input hashes. These counts exclude validation refits and describe scoring work, not elapsed speedup.

The [existing workflow](../../experiments/consistency_decisions/discovery.orc) ran through the CLI in `ptycho311` on the scored table with a private adapter. Plain Python produced byte-identical decisions and review. The study used zero experiment model calls. No GPU work ran. The coordinator selected and inspected this batch. Human time for the previous manual decision is unknown. The reusable improvement is the check on the comparison itself. The research workflow still needs a real operator trial.

Private receipts under `2026-12-12/transfer` in the local consistency results folder include `rescore.json` (SHA-256 `b83b4cca227d04cf8e99159ec2a4824130257ae9f63d70f6abb7f86c91337e15`), `decision/decisions.json`, `decision/review.md`, `oracle/original-stops-records.json` and `verified.json`. The oracle wrapper needed two startup fixes for environment activation and a write guard on `/dev/null` before scoring.

## A consistency fix we can finish in batch

The status matrix directs a reader to examples. Some paths in its sixth column disappeared during retirements. An ordinary Markdown link check cannot follow paths in backticks. Can we turn a broken checkout instruction into a retrievable historical reference without guessing replacement coverage?

Use the whole committed matrix and Git history. Count every literal Python test module in the example column. Separate intentionally retired rows and explicit absence notices. Only repair a bare list on an active row when the historical revision actually contains that row, those references and all the named files together. Label it historical and give the reader a working `git show` command. Leave other unresolved cases for one review. Run through the ordinary CLI on a revision with usable paths, a retirement and today's checkout, with the same inspector available as a plain command. Use the current repair if a second audit verifies its retrieval commands, its scope and idempotence. Report the discovered examples as exposed development data. A future retirement is a fresh test. No provider experiment calls.

### Result on the working repository

The existing link checker returned `ok` on the matrix at `91ae0c5db`.
The [example check](../../experiments/consistency_decisions/README.md#check-the-example-column)
found 22 module mentions covering 14 paths. Nine mentions resolved in that
checkout. Of the 13 absent mentions, two were in a retired row and one
already explained the absence. The ten remaining mentions were two files
repeated in five Partial rows. The coordinator used the generated patch
as written in `c2dabc67e`. All ten commands retrieved the expected files
from `08cdd59b3e03`. Only those five example cells changed. The next run
recognized all five as historical and prepared no patch.

| Revision | What the operator receives | Script seconds | ORC seconds |
| --- | --- | ---: | ---: |
| `08cdd59b3` before retirement | QUIET | 0.07 | 1.37 |
| `026f2fa47` retirement | WAIT with one mixed prose question and a five-row patch | 0.15 | 1.61 |
| `2eaf80c55` after a coverage correction | REVIEW for five rows, prose resolved | 0.16 | 1.62 |
| `91ae0c5db` before this repair | REVIEW for the same group | 0.23 | 1.64 |
| `c2dabc67e` after this repair | QUIET | 0.13 | 1.50 |

One local execution of each command per revision, script first within each
pair. Pairs ran concurrently. Times include process startup and staging.
The script and ORC used the same inspector and produced byte-identical
audits and patches where applicable. Prefer the script for this job.
The ORC version exercises the same two-command branch as the shadow
reader. Both need a caller and an operator to accept the patch. This
check automates lookup and patch preparation for the group. The initial
inspection, implementation, testing and batch acceptance took coordinator
work. No user supplied a file list, a revision to restore from or per-row
instructions. Human time savings and additional benefit over a capable
agent remain unmeasured. The task and answer were visible during design.
There were zero experiment model calls.

**How often should it ask?** An independent traversal enumerated absent
backtick paths in the example column at every first-parent snapshot from
`08cdd59b3` through `91ae0c5db` inclusive. The inspector matched its
absent paths and feature names on all 1,181 snapshots. The full inspector
also recognizes module paths in selectors and links. In a private replay,
comparing the sets of open (feature, disposition, example) tuples exposed
one group of new questions at `026f2fa47`. It persisted for 427 snapshots.
The prompt identity row promised an E2E fixture against a deleted file.
The first-parent merge `2eaf80c55` brought in the correction, citing unit
coverage and explaining the missing module. The other five rows persisted
for the remaining 753 snapshots. This is one retirement incident. The
history comparison ran offline, while the public command processes a
single revision on each invocation.

To reproduce the transition count, run from the repository root with
local history. The two changes add six questions and close one respectively.

```python
from pathlib import Path
from subprocess import check_output
from experiments.consistency_decisions.references import inspect

revisions = check_output([
    'git', 'rev-list', '--first-parent', '--reverse', '08cdd59b3^..91ae0c5db'
], text=True).splitlines()
previous = set()
for revision in revisions:
    audit, _ = inspect(Path.cwd(), revision)
    current = {
        (row['feature'], row['disposition'], row['examples'])
        for row in audit['rows'] if row['disposition'] in ('eligible', 'unresolved')
    }
    if current != previous:
        print(revision, len(current - previous), len(previous - current))
    previous = current
```

### Verification

Both new tests collected. The focused run passed all 144 tests after the
mixed-evidence fixture recorded the separate prose correction before
expecting `QUIET`. The 10% suite sample with seed `231642` passed 2,942
tests with 104 skips and 14 warnings. An independent review checked both
entry points and the historical retrieval commands. The Python lint and
documentation link checks passed.
