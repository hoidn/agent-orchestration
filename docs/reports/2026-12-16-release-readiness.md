# ORC release rehearsal, 16 December 2026

This is local evidence for the [maintainability and isolation plan](../plans/2026-12-16-maintainability-and-provider-isolation-roadmap.md#implementation-record).
Use the [release runbook](../release_runbook.md) to reproduce the checks.
None of these builds was published or qualified for isolated provider use.

## Compatibility and CI

| Check | Observed result |
| --- | --- |
| [Frontend contracts](../../tests/test_release_frontends.py) | Both the equivalent command workflow and the refusal passed. |
| [Prior run data](../../tests/fixtures/release_recovery/README.md) | The ten recovery checks passed on copies. They cover completed, interrupted and failed 2.40 runs, refusals without mutation, and read-only access to 2.35–2.39. |
| Local matrix at `f65a88cd4` | Python 3.11.18 and 3.15.3 each passed 454 release checks and 756 changed-module checks. Both built the same wheel bytes. |
| Clean installs at `666834551` | A wheel and a source distribution each installed into a fresh environment, passed `pip check` and compiled a workflow outside the checkout. |
| Failure handling | In a disposable repository a deliberately failing test at seed 2 failed twice, retained the seed and returned status 1. The public summary omitted the private assertion. |
| Review | Independent review found missing compiler dependencies. After `c572d1383` the differential and approval job share the expanded scopes. All eight [gate tests](../../tests/test_release_ci.py) and workflow lint passed. |

The clean install rehearsal recorded these SHA-256 values. A new candidate
must retain its own verified files, including its source archive.

| Artifact | SHA-256 |
| --- | --- |
| Full wheel | `89a0439a42d980d0f8332db24cbc5d766b640463f0821cbc33b47ad20b154e7f` |
| Source distribution | `c173a979e597457a56501395692364b0061ea915b877f4f56684f737541c58cd` |
| Prior wheel built from `v0.4.0` | `6bdb6a603a25243c2e4dafc9555cbabf5db40f7cf3b46b56e8843c81dd2f50a9` |

The prior wheel passed the same ten recovery checks in a clean environment.
The development wheel and the tag both use version 0.4.0. Match the
source revision and checksum when choosing between them.

The prior wheel also refused two **synthetic** 3.1 headers on interrupted
run copies, one per proposed access mode. Both returned 2 without changing
the run or dispatch count. Repeat with a real isolated attempt once the
[new writer](../../specs/state.md#evaluated-provider-access-and-recovery)
exists.

## Provider boundary

The [earlier backend experiment](provider-isolation-backend-feasibility/README.md)
reproduced its original environment digest with its original code. Of 1,320
manifest entries, only the runtime-supplied launch shim changed. The current
manifest digest is `sha256:0906b6012d5647554ab58655a08ab465ef3d410b66e14829b3bbee24cdefa956`.
With a credential-free stand-in on the shared host, real Bubblewrap projection
and timeout cleanup passed. The certified-check probe refused to launch when
the live listener inventory changed. No real provider was called.

The warning implementation at `416459bd1` passed independent review after
three fixes. The agy version probe now follows the warning, closed stderr
leaves successful quiet runs at exit 0, and tuning preserves mixed output
bytes and order. The warnings leave the default execution mode unchanged.

## Open gates

The hosted jobs and enforcement of branch and tag rules remain unverified.
The repository reported no rulesets and an unprotected `main` during this
rehearsal. The second-maintainer patch, disposable-host CLI recovery and a
live isolated provider remain open. See the [support table](../../specs/versioning.md#release-support-and-ownership)
for current commitments.
