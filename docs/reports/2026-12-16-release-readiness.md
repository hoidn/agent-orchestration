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

Independent review caught three issues. An incomplete adapter could fail
only after work had started, literal JSON could select an adapter, and
core advertised unavailable exports. The reviewer verified the corrections
through `932cfbb25`.

At `2106ca818`, all six archives installed outside the checkout, passed
dependency and import checks and compiled a workflow. The Pi component
was installed with the matching core. These are the SHA-256 values of the
Python 3.11.18 builds.

| Distribution | Wheel | Source archive |
| --- | --- | --- |
| Full | `b223042554edf6e38917254baa3854abb34d22e7d26b5a755bf6d7ab15cafe38` | `df62b0c990f7f0820313c8a63dd6f5ff654b728315ee9de7cd8193b964cbc396` |
| Core | `286168b8580fbf5fbe318fb7699b06fb2b2deba266f9fc449b839acba0efeb27` | `4a7dfc34816b7a31e7556ce92d8d9e8ba636daa10278e2002592d28de6321907` |
| Pi | `df5397fe7f27b0b664d7a45b6ead8d7cf97c22a3885def52b127e4b37c4ae5a2` | `5dfe4f9397f2011eb63dc71b9b7a049a1ee636b46232a5184be319df7c0f6dbb` |

Python 3.15.3 produced byte-identical wheels. Its source archives had
different hashes, with identical file names and contents in each pair.
Each of the three installed Python 3.11 wheel layouts passed the ten
saved-run checks on fresh copies. Retain the exact archives tested by
the release job.

The comparison of `2106ca818` against `430af599c` found no changes in
generated cases, compilation outcomes or digests. Python 3.15.3 passed
470 release checks and 4,160 tests across 87 affected modules, with five
skips. The Python 3.11.18 sample at `29ec96eb3` passed 2,977 tests at
seed `87043`, with 111 skips.

The first Python 3.15 run exposed two portability defects. A warning from
the packed Landlock structure reached the version probe's stderr, and the
decoder could accept a 20,000-level OMP message. The corrected probe
preserves the packed layout. The OMP check now rejects excessive nesting
without copying an entire level of a wide message onto its stack.

The full run also exposed a listener that continued polling after its
attempt expired. The new deadline regression failed on the old listener.
All 82 [protocol](../../tests/test_provider_materialization_protocol.py)
and [ownership](../../tests/test_provider_phased_endpoint_ownership.py)
cases then passed together on both Python versions.

The Neovim fixture started a second language server when the plugin
started its own. With one client in that fixture, the editor and plugin
suites passed all 11 checks on the pinned Neovim 0.12.7. The separate
plugin tests still exercise automatic startup.

The unsampled run at `29ec96eb3` passed 29,902 tests with two failures,
1,023 skips and two expected failures. Both failures involved AGY stand-ins.
The background test now observes the index change that marks outstanding
work. A forced third interrupt can leave a revoked directory after the
terminal and its server exit. The test checks their absence and the
successful retry before cleaning up the fixture.

Review also identified an interrupted deletion that lost its retry on
the first interrupt. The fix in `787aa2c13` retains the process-exit proof
until deletion finishes. Nine interruption and background tests passed
together at `31ba9a7f9`. The unsampled Python 3.11.18 rerun at that revision
passed 29,905 tests with 1,023 skips and two expected failures. At
`ab5660e67` only this report had changed. All six rebuilt archives passed
clean installation, dependency, import and CLI compilation checks. Each
wheel layout passed the ten recovery checks again.

On the [first hosted run](https://github.com/hoidn/agent-orchestration/actions/runs/49939420013)
the compiler comparison found zero changed outcomes. Python 3.15.2 passed
all 470 release checks and reported 96 failures in affected modules. The
summary lacked test names. Use the [draft PR](https://github.com/hoidn/agent-orchestration/pull/3)
for current results and the separate independent approval check.

The [second hosted run](https://github.com/hoidn/agent-orchestration/actions/runs/49944315834)
identified failing tests by their committed source names. The prompt
fixture now restores the journal permissions covered by its saved digest.
The local check with a file creation mask of `022` went from 79 failures
to 469 passes on each Python version. Of those, 57 cases require a
delegated cgroup. All 57 passed on the local delegated host. On runners
without delegation, the public job reports those skips and the separate
[host check](../release_runbook.md#check-the-isolation-backend) requires
them to run. A local replay as UID 1001 reproduced 11 other failures
caused by fixtures overriding their owner with UID 1000. All 11 passed
after the overrides were removed.

On the first hosted Python 3.11 job, a tenth of the suite took about
15 minutes and its automatic replay took another 14. The PR job allows
75 minutes for the contracts and both passes. The 210-minute limit for
the unsampled release job is an estimate pending a run on main.

At `55fbff7f5` the [hosted compiler comparison and contract checks](https://github.com/hoidn/agent-orchestration/actions/runs/49950770252)
passed on the first attempt. Python 3.15 passed 473 release checks and
4,344 affected tests. The separate [approval check](https://github.com/hoidn/agent-orchestration/actions/runs/49950770035)
still requires independent review of the compiler change.

On that revision all six archives passed local installation checks and
each wheel layout passed all ten recovery cases. An unsampled run with
an empty home directory had 29,880 passes, 1,046 skips, two expected
failures and three failures. The sandbox fixture now supplies its own
tmux skill files. AGY now discards an unreadable process descriptor
listing, including a partial observation during child exit. The proposer
timeout test reported a surviving child in a separate session in both
the full run and a subsequent sample. All three cases passed together on
five focused retries. A traced repeat of the failing selection showed
both process groups receiving SIGKILL and the child disappearing within
7 ms. The original cause remains unknown. The deadline and assertion
are unchanged.

The local sample also exposed a seed mismatch. The controller reported
`949426`, but workers used an unset seed. Explicitly specifying that seed
selected a different set of tests. The public job already supplies an
explicit seed. The local [pytest configuration](../../tests/conftest.py)
now passes the controller's choice to every worker. At seed `839487`
the 16-worker run passed 2,942 cases with 96 skips. Serial collection
using that explicit seed reproduced all 3,038 test IDs exactly.

The [Python 3.11 sample at `55fbff7f5`](https://github.com/hoidn/agent-orchestration/actions/runs/49950770252/job/153961831828)
failed twice on an observation test. With 16 workers on two local CPUs
the stand-in timed out before writing its first bytes. Both observation
fixtures now give the process two seconds to start and write before
timing out its five-second sleep. All four variants passed under that
load with their output and timeout assertions unchanged.

At `4635db4a8` [public CI passed](https://github.com/hoidn/agent-orchestration/actions/runs/49955917941).
Python 3.11 and 3.15 each passed 473 release checks and 4,346 affected
tests with 116 skips. Seed `538259` passed 2,925 tests with 137 skips.
The compiler comparison found no changed outcomes. The separate
[approval check](https://github.com/hoidn/agent-orchestration/actions/runs/49955917952)
remained open.

All six archives passed local clean installation and checksum checks
at that revision. All three wheel layouts passed the ten recovery cases. The
unsampled clean-home run passed 29,884 cases with 1,046 skips and two
expected failures. One Ctrl+C test timed out. The CLI still held its
workspace lock after the command had exited. Interrupting Python 3.11
after it acquired its subprocess wait lock reproduced the hang. The
child was a zombie and a second timed wait expired. Waiting for that
exact PID with `waitpid` reaped it immediately. With the [cleanup change](../../orchestrator/exec/step_executor.py),
the same injected Ctrl+C propagated in 0.1 seconds and left no child.
A child that ignored SIGTERM was reaped after SIGKILL. Normal waits
still use `Popen.wait`.

At `c441951ec` the clean-home full run passed 29,886 tests with 1,046
skips and two expected failures. The [first hosted Python 3.11 job](https://github.com/hoidn/agent-orchestration/actions/runs/49960749601/job/153995125458)
failed a terminal-helper deadline. The [retry](https://github.com/hoidn/agent-orchestration/actions/runs/49960749601/job/154008580224)
passed that stage but failed both live observer CLI variants at seed
`804744`. The automatic replay passed. On two local CPUs, 16 workers
reproduced all three failures and one more observer failure in 84 cases
(84 seconds). Four workers passed all 84 in 67 seconds. The hosted
sample and unsampled suite now use four workers, matching the release
contract job. The command-line tests keep their deadlines.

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

## Separate enforcement prototype

The local branch `feat/provider-enforcement` contains the work for the
[enforcement release](../../specs/cli.md#provider-access-migration).
Keep it separate until after the warning release. Ordinary clients and
older tests still rely on implicit host access. They need migration before
enforcement can ship.

At `fac8e9cac`, 455 focused tests passed. Three sealed-environment cases
were skipped and one fixture needed permission to create a device node.
The tests cover invocation-scoped host consent, preflight, the proposed
3.1 header, isolated replay refusals, and launch and publication checks.
In the separate kernel run at `34ce95e18`, projection passed. The certified
check and timeout cleanup refused on listener drift. No credentials entered
the sandbox.

Seven additional CLI checks passed outside the checkout with the prototype
wheel at `74496752d`. A counting stand-in verified that unfinished host work
requires fresh consent, completed replay launches nothing, and an unavailable
isolated profile refuses before either creating a run or launching a provider.

Independent review reproduced a way to use one invocation's launch
record with another invocation. The controller now launches only the
request bound to the checked record. Changing the record stopped the
launch. A test with simulated process operations and real files verified
that exit evidence was durable before the sole attempt to remove the
containment slot. A nonzero exit blocked result publication. Missing proof
of exit or a failed checkpoint left the slot available for inspection.

Public isolated dispatch remains closed. The next test must go through
the installed CLI, bind the checked effect and inputs to that launch,
interrupt it and recover on a disposable host. Reconcile scratch cleanup,
the transfer journal and typed validation before permitting another call.
The [acceptance cases](../plans/2026-12-16-maintainability-and-provider-isolation-roadmap.md#blocking-acceptance-tests)
also require a real isolated run that the prior wheel refuses unchanged.

## Open gates

The hosted jobs and enforcement of branch and tag rules remain unverified.
The repository reported no rulesets and an unprotected `main` during this
rehearsal. The second-maintainer patch, disposable-host CLI recovery and a
live isolated provider remain open. See the [support table](../../specs/versioning.md#release-support-and-ownership)
for current commitments.
