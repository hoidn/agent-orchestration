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

The prior wheel refused two synthetic 3.1 headers on interrupted run copies,
one per proposed access mode. A separate enforcement prototype then wrote a
real 3.1 unrestricted run after a stand-in failed. The prior wheel refused
its copy as well. All three probes returned 2 without changing the saved
bytes or dispatch count. A real isolated attempt remains outstanding.

## Combined packaging pilot

Replaying seed `87043` on Python 3.11.18 at `151362603` passed 2,977 tests
with 111 skips. This followed fixes to the stand-in environments and test
fixtures. In particular, tests now inject descriptor failures only in the
module under test. The release checkout needs full history for the historical
scoring tasks. A depth-one clone could not resolve their base revision.

At `25491a548` the compiler differential against `430af599c` reported zero
changed generated cases, compilation outcomes or digests. All six archives
installed outside the checkout, passed
dependency and import checks and compiled a workflow. The Pi component was
installed with the matching core. These are local SHA-256 values.

| Distribution | Wheel | Source archive |
| --- | --- | --- |
| Full | `20a787c328e71a666f2c609e8afe180423bf22d029ebf4c8e606a1794df228ff` | `1ec3da6ceee93ceed7cdd7e598bb7f2495b3c778704a727f023ef16c66f9e34c` |
| Core | `880615f7567bd03d3b11649e485c9950eaac6a8190f0d5dd0c91234974ad8453` | `9210abc1734fa261e0b1e797c0a016dd80faf2b0478fe9458d89ec8f6d5662c7` |
| Pi | `a8a960a41455fb94be7f0ae17eba07070cae7f2da064c0005f3627ac28f2ec72` | `965bff041e3761d4efacafe35a64b18d3ed06583071041daed256ced9db5940e` |

Each of the three wheel layouts at `25491a548` passed all ten saved-run
checks outside the checkout. Independent review of the split caught three issues. An incomplete
adapter could fail only after work had started, literal JSON could select
an adapter, and core advertised unavailable exports. The reviewer verified
the corrections through `932cfbb25`.

At `33dbf65c1` Python 3.11.18 and 3.15.3 each passed 470 release checks.
All three pairs of wheels were byte-identical. Source archives had different
hashes, with identical file names and contents in each pair. Retain the
exact archives tested by the release job.

## Open defect for the second maintainer

On the wheel built from `v0.4.0`, a dry run given a directory as its input
file prints a Python traceback. The three pilot wheel layouts at `25491a548`
also reproduce the failure. No patch has been prepared. Use the
[release procedure](../release_runbook.md#assign-authority) for the independent
diagnosis, regression test, review, release and rollback.

With the affected wheel installed, run these commands in an empty directory.
The workflow has no effects and needs no provider.

```sh
cat >example.orc <<'ORC'
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule example)
  (export run)
  (defworkflow run ((name String)) -> String name))
ORC
printf '%s\n' '{"name":"control"}' >input.json
mkdir input-directory
python -I -m orchestrator run example.orc --dry-run --input-file input.json
python -I -m orchestrator run example.orc --dry-run --input-file missing.json
python -I -m orchestrator run example.orc --dry-run --input-file input-directory
```

The first command exits 0. The missing file exits 1 with a path diagnostic.
The directory exits 1 with an `IsADirectoryError` traceback. All three leave
the runs directory absent. The directory should produce a concise diagnostic
identifying the invalid argument and path. Preserve the valid and missing-file
behaviors and the dry run's lack of execution.

## Provider boundary

The [earlier backend experiment](provider-isolation-backend-feasibility/README.md)
reproduced its original environment digest with its original code. Of 1,320
manifest entries, only the runtime-supplied launch shim changed. The current
manifest digest is `sha256:0906b6012d5647554ab58655a08ab465ef3d410b66e14829b3bbee24cdefa956`.
With a credential-free stand-in on the shared host, real Bubblewrap projection
and timeout cleanup passed. The certified-check probe refused to launch when
the live listener inventory changed. In a separate serial run the certified
check passed, but inventory changes blocked the other two cases. Neither
run passed all three checks. No real provider was called.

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
