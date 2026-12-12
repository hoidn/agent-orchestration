# Two operator jobs implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal.** Replace two recurring manual decisions with independently checkable batches. Use the [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md) operator criterion. Both jobs must finish on real data without a person choosing each next step. A successful launch or recovery alone earns no credit.

**Design.** Use two small target 2.40 workflows in `experiments/` with typed command results. ORC owns the choice of the next action and recovery. Python runs one tool or checks one fact. Deliver a receipt a second reader can check. Allow one setup and final review per batch. Count exceptions and follow-up interventions. Use existing tools as controls. These exposed cases can show useful work. They cannot establish superiority over a new script implementing the same policy. No provider experiment calls or GPU jobs.

## Failed test follow-up

- [x] Build `failure_triage/triage.orc`, its commands and an acceptance test in `tests/experiments/test_failure_triage.py`. Consume a real pytest summary, a candidate checkout and a baseline. Reject malformed input and incomplete reruns. Preserve the original failure even on a green retry.
- [x] Replay the [claim check](2026-12-11-claim-check.md#verification) three failures and the [intervention](2026-12-12-intervention.md#verification) permission sample on today's code. Compare with plain rerunning the selectors. Isolate each failure, conditionally check the environment or grouped execution and compare with base when useful. Require every selector accounted for and a verified disposition beyond a plain rerun on at least one batch. Check fresh logs independently against the earlier operator decisions. Report differences.
- [x] Use the same workflow for new local suite failures when applicable. A passing retry supplies evidence about that run only.

## Paper figure handoff

- [x] Build `figure_recovery/recover.orc`, its commands and `tests/experiments/test_figure_recovery.py`. From the active paper's included cross-model split figures, compare a normal CPU render with the accepted visual evidence, retry a documented alternative on mismatch, and withhold unresolved items. Stage outputs outside both scientific repositories. Use `ptycho311`.
- [x] On the active paper, require matching decoded PNG pixels, PDF appearance, captions and scientific input digests for all three exports. Require at least one real automatic recovery beyond the ordinary generator. Check the assembled files independently against the accepted paper and the prior handoff. A stale source, caption or dataset must never pass on looks alone.

## Verification

- [x] Collect and run focused tests, dry-run and run each public workflow, check recovery after interruption and audit receipts. Review the diff independently and run the repository 10% sample. Keep all observed failures in the record.

## Operator evidence

For current usage, follow the [failure triage guide](../../experiments/failure_triage/README.md)
or [figure recovery guide](../../experiments/figure_recovery/README.md).
These two command workflows were evaluated against the recurring work described
above. The coordinator supplied once per job the environment, trusted local
roots and available records, then reviewed the batch output. Neither required
per-item directions. The jobs were designed against known examples. Setup,
implementation and final review took coordinator work. Human minutes saved
and the incremental effect of the language over a purpose-built script are
unmeasured. Provider experiment calls and GPU jobs were both zero.

### Which failures deserve investigation?

The original logs supplied the selectors. The coordinator supplied the known
umasks, candidate `e4fa067cb`, baseline `a311d4842` and 16 workers. The
workflow did the follow-up on those checkouts, so the outcomes are fresh
measurements of previously reported failures. The control ran all selectors
of each batch together under 0002 in one serial pytest process.

| Original report | Simple retry | What the workflow established |
| --- | --- | --- |
| Eight failures from sample 244015 | All eight passed in 11 s | All eight passed individually on the candidate with 0002 and failed with 0077. All eight also failed with 0077 on the baseline. |
| Three failures from the claim check suite | All three passed in 23 s | All passed individually on both revisions. The 16-worker group reproduced the read-write client's `interactive_cleanup_incomplete` failure. The late rollout and spend-cap failures stayed open. |

The first unattended runs took 35 s for the 24 permission probes and 119 s
for the eight serial and grouped probes. The extra work buys diagnostic
evidence. The operator can reproduce the permission group by changing one
setting and can investigate the tmux cleanup issue separately. A normal
serial retry would leave all eleven unexplained.

After adding digest checks at publication we reran both jobs. All eight
mask contrasts repeated. The tmux failure appeared on the candidate in both
grouped runs, and on the baseline only in the first. The baseline hit and
the earlier [independent reproduction](2026-12-11-claim-check.md#verification)
rule out treating the later green baseline alone as evidence of a new
regression. The original failures stay recorded. The checks do not establish
root cause or grant permission to merge.

### Which figure exports can be handed off?

The active paper at `a2d567865` includes three figures from the split
generator. A pre-run comparison pinned the twelve paper files to Git.
PtychoPINN was at `193afe5bd`. All paths used the s2 data in ptycho311.
The ordinary generator took 31 s. The existing Liberation Sans wrapper
took 48 s. Each used one process for three figures. ORC ran a separate
ordinary render per figure, then retried each mismatch, verified it and
staged the accepted package in 79 s overall. These are individual observations
under varying load.

| Figure | Pixels changed by ordinary render | Existing font wrapper | Verified recovery |
| --- | ---: | --- | --- |
| Main 2, measured | 238,332 | Matched | Current source matched its recorded digest |
| Main 6, known truth | 169,911 | Matched visually, generator digest changed | Retrieved generator from `82513d882` |
| Supplement, measured by scan | 108,355 | Matched visually, generator digest changed | Retrieved generator from `82513d882` |

The wrapper solved the font problem. The extra job was identifying which
generator to use, checking the recorded inputs and deciding which exports
to hand off. The newer generator changed the lower SSIM axis limit on Main 2
from 0.75 to 0.7. Its bytes matched the paper evidence even though the
export's recorded Git commit alone would have given the older file.

All three accepted PNGs matched exactly across 39,787,185 pixels. All
generated caption sidecars matched byte for byte. The workflow compared
PDF pages with Poppler at 150 dpi. A separate check using MuPDF at 240 dpi
also found identical page images. We recomputed each of 78 listed input
digests across the three exports, including the generators and sidecars.
The earlier paper snapshot `9400649` also reproduced all three, including
the prior Main 2. Two figures are shared across the snapshots. The checks
cover generated captions and listed inputs. Manuscript prose, unlisted
helper dependencies and scientific validity require separate review.

### Recovery and scope

In separate replays an external driver sent SIGINT during the fifth step,
checked exit 130, and issued ordinary resume on the same run. Both completed.
The first four committed effects kept their journal entries and were never
dispatched again. The interrupted step ran again. The permission job reused
the first selector's complete comparison, and the earlier paper handoff
reused the first figure's two renders and acceptance.

Private run records are under `~/consistency-decisions-results/2026-12-12/two-orcs`.
Each named directory contains the staged implementation and local run state.

| Directory | Run ID | Use |
| --- | --- | --- |
| permission | `20261212T202219Z-zmlfsn` | Initial permission batch |
| parallel | `20261212T202259Z-yk00t6` | Initial three failures |
| mask-final | `20261212T202515Z-1ze8tw` | Digest-checked reports, interrupted and resumed |
| group-final | `20261212T202543Z-p2rffk` | Digest-checked parallel replay |
| figures | `20261212T202228Z-mnplwx` | Current figure package |
| figure-prior | `20261212T202515Z-i2oqvh` | Prior paper, interrupted and resumed |

### Additional refusal check

After the current package passed, select the preceding distinct two-figure
layout at paper commit `00ea5d1`. Both recorded generator commits have
different bytes from the expected source digests. Test the release decision
on this natural mismatch. A verified match or an explicit withheld result
for each item is required. Check that no unsupported item is released.

Run `20261212T203107Z-t5u21l` in `figure-older` withheld both figures and
published no package. The ordinary render differed and neither source blob at
the recorded commit matched the expected digest. An independent search of
the generator's file history found Main 2's bytes at `54108d1da`. Main 6's
digest had no match there. This workflow only tries current and recorded
source, so an operator still owns a wider search for historical versions.

### Verification ledger

Fourteen tests collected and passed. Python lint, both workflow dry runs,
the public runs above and independent review passed. Sample 983666 passed
2,945 tests with 104 skips and 14 warnings. Before the first paper dry run
the launch script's unset-variable check conflicted with a conda deactivation
hook. Removing that shell setting let the environment activate normally.

**Fresh dispatch.** The full suite ran from the same staged workflow and
test files committed as `6dc5f3703`. It ended with 29,533 passed, 1,021
skipped, two expected failures, 225 warnings and one failure after 1,020 s.
The read-write client's `interactive_cleanup_incomplete` failure recurred
with `cleanup_backend_error`, as in the pre-existing reports above.

Before completion, a one-run shell listener was set to pass the original log
to triage on pytest exit 1. It launched `20261212T204552Z-n3wnnb` in `fresh`.
The operator supplied the checkout pair and settings once, with zero
selector or retry instructions after the failure. In 52 s the workflow
extracted the test, ran it alone on `6dc5f3703` and `e4fa067cb`, ran the
selector with 16 workers on the candidate, then skipped the conditional
baseline group because the candidate group passed. All three retries passed.
The receiver used the receipt to keep the full-suite failure open as
unconfirmed on retry. The new comparison required no manual scheduling.
One issue still needs investigation. No persistent watcher was installed.
