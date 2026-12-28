# Release and rollback

This is the procedure for a maintainer shipping a reviewed ORC patch.
Use the [support table](../specs/versioning.md#release-support-and-ownership)
to choose a version. A successful local build is a rehearsal. The
[release record](plans/2026-12-16-maintainability-and-provider-isolation-roadmap.md#implementation-record)
tracks which public gates and independent releases have actually run.

## Assign authority

- The second maintainer receives an open defect, an affected tag and steps to
  reproduce it. Record the start time. The maintainer diagnoses it without a
  prepared fix, demonstrates a failing regression test on that tag, fixes it
  and submits the test with the change. Keep the failing command and result.
- A different maintainer reviews the patch, compatibility impact and any
  compiler differential. Review changes to CI and the tag gate independently.
- The repository administrator configures branch protection on `main`. Require
  an independent approval for the latest changes, the two `Release contracts`
  jobs, `Compiler differential` and `Compiler independent review`. Check the
  exact names in [CI](../.github/workflows/ci.yml) and the
  [review workflow](../.github/workflows/compiler-review.yml).
- Restrict creation of `v*` tags to the designated publisher under an active
  [tag ruleset](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
  Protect existing tags against updates and deletion. Check the effective
  rules with a non-publisher account before relying on them. The local
  [tag check](../scripts/ci/release_tag.py) cannot block a direct push.
  Stop publication if protection is missing or any required gate is unresolved.

Keep publication credentials on the publisher's machine. Test jobs require
read access only. Never send a PR to a persistent or privileged runner.

## Reproduce the checks

Use a clean Linux checkout, Git, Bash, tmux, Bubblewrap and a disposable
Python installation matching the CI matrix. Put `nvim` on `PATH` for the
headless editor tests. CI installs the checksum-verified Neovim 0.12.7 release.
Run from the repository root. Keep the resolved controller interpreter and its
installation outside `/tmp`, `/var/tmp` and `/dev/shm` because the Linux compare
harness masks those paths. The [sandbox](../experiments/compare/sandbox.py)
mounts the interpreter's own `bin` and `lib`. Use a self-contained Python
prefix so that both are available to child processes. The packaging test
also inherits the base interpreter's packages, including the LSP extra.
Use a build with `signal.pidfd_send_signal` so the
[process guard](../experiments/seed_set/reaper.py) can enforce timeouts.
Keep real-provider tests disabled. Upgrade the build tools in this
disposable installation so old preinstalled versions do not select a
different source archive name.

```sh
unset ORC_TEST_ALLOW_REAL_PROVIDERS ORCHESTRATE_E2E
export PYTHONNOUSERSITE=1
python -c 'from signal import pidfd_send_signal'
python -m pip install --upgrade -e '.[dev,lsp]' -r scripts/ci/requirements.txt
evidence=$(mktemp -d)
base=$(git merge-base HEAD origin/main)
python -m scripts.ci.checks commit --base "$base" --output "$evidence"
python -m scripts.ci.checks compiler --base "$base" --output "$evidence"
python -m scripts.ci.checks sample --output "$evidence"
```

On a merged checkout, use the previous release commit for `base`. A failed
sample stays failed even if its automatic replay passes. The sample and
full suite use four workers on GitHub Actions and 16 locally. Reproduce a
hosted sample with
`python -m pytest -q -n 4 --dist=worksteal --sample 10 --sample-seed SEED -p scripts.ci.public_pytest`.
Inspect skip reasons, fix the cause and rerun the
same selection. For an intentional compiler change, independently review the
changed outcomes and [identity rules](../specs/versioning.md#targets-and-identity)
before recording the exact `compiler-delta.json` fingerprints in
`scripts/ci/expected_compiler_delta.json`. Any other difference blocks release.

Run the unsampled suite at plan completion and phase gates
with `python -m scripts.ci.checks release --output "$evidence"` in tmux.
Request the corresponding public run on main with
`gh workflow run ci.yml --ref main -f gate=completed-plan` or `-f gate=phase-gate`.

## Check the isolation backend

Use a disposable Linux host with a delegated cgroup v2 scope, Bubblewrap
and a stable, reviewed listener inventory. Run as an ordinary user. Set
`sha` to the reviewed commit, `source_root` to an absolute, credential-free
[provider environment](../specs/cli.md) with the required CPython 3.12
bootstrap under `/opt/orchestrator-provider`, and `reviewed_digest` to the
independently approved manifest digest for this revision. The manifest
includes the launch shim, so a shim change requires a new review.

```sh
(
  set -eu
  export ORCHESTRATOR_I0_ENVIRONMENT_SOURCE="$source_root"
  export ORCHESTRATOR_I0_ENVIRONMENT_DIGEST="$reviewed_digest"
  ORCHESTRATOR_I0_ENVIRONMENT_RUN_ROOT=$(mktemp -d)
  export ORCHESTRATOR_I0_ENVIRONMENT_RUN_ROOT
  python - <<'PY'
from os import environ
from orchestrator.providers.isolation_environment import assemble_provider_environment_snapshot

assemble_provider_environment_snapshot(
    environ["ORCHESTRATOR_I0_ENVIRONMENT_SOURCE"], "/opt/orchestrator-provider",
    environ["ORCHESTRATOR_I0_ENVIRONMENT_RUN_ROOT"],
    expected_digest=environ["ORCHESTRATOR_I0_ENVIRONMENT_DIGEST"],
)
PY
  python -m scripts.ci.checks qualify --reviewed-commit "$sha" --output "$evidence"
)
```

Check actual [launch, timeout and denial evidence](../tests/test_provider_isolation_backend.py).
On runners without delegated cgroup v2, public CI reports skips for
[prompt-resume children](../tests/test_prompt_resume_child.py) that need the
real backend. Qualification runs these cases and requires positive evidence
for a successful child fork and [both CLI modes](../tests/test_executor_retirement_cutoff.py).
Keep the snapshot and inventory private. A skipped case leaves
qualification open. This backend check alone cannot qualify an isolated
CLI run or a live adapter. See the [access migration](../specs/cli.md#provider-access-migration).

## Verify one release candidate

Record changes, supported targets, read and resume exceptions, the last
compatible tag, support end, installation steps and provider limitations
in the release notes. Match the project and package versions to an unused
tag. Once the reviewed change lands, use a clean checkout of that commit.
Set `sha` to the full reviewed commit hash. Use GitHub CLI with Actions read
and workflow dispatch access.

```sh
git fetch origin main --tags
test "$(git rev-parse HEAD)" = "$sha" && test "$(git rev-parse origin/main)" = "$sha"
gh workflow run ci.yml --ref main -f gate=before-tag
gh run list --workflow ci.yml --commit "$sha" --event workflow_dispatch
```

Select the latest **before-tag** run for that SHA. Set `id` to its database
ID and `attempt` to its successful attempt number. Check the title, branch,
head, conclusion and uploaded hashes. Nightly results cannot replace this run.
Stop on any failure, missing artifact, changed head or checksum mismatch.

```sh
gh run watch "$id" --exit-status
gh run view "$id" --json displayTitle,headBranch,headSha,attempt,conclusion
candidate=$(mktemp -d)
gh run download "$id" -n "release-candidate-$sha-$attempt" -D "$candidate"
(cd "$candidate" && sha256sum -c SHA256SUMS)
```

## Verify the installed wheels and rehearse rollback

The [release builder](../scripts/ci/distributions.py) produces a wheel and
source archive for each of three distributions. Check all six hashes.
Keep the full `orchestrator` installation in its own environment. The
component installation uses `orchestrator-core` alone for command workflows
or adds `orchestrator-pi` of the same version for Pi. The full package and
components own overlapping paths, so switch layouts in a fresh environment.

Use separate environments and fresh copies of the [frozen command runs](../tests/fixtures/release_recovery/README.md).
This keeps the checkout off the import path and each saved original intact.
Use absolute wheel paths. Give `verify_wheel` the commit containing the
recovery tests for that wheel's target, followed by the wheels for one
layout. For a candidate use its exact commit. A later target's tests can
require refusal where the original build must continue the run.

For 2.40, set `prior_tests=archive/last-2.40-b014f8486` in a checkout
that has the local recovery tag. Set `prior_wheel` to the verified
[0.4.1 wheel](plans/2026-12-26-live-editing-plan.md#local-recovery-build)
from that commit. The old tests exercise continuation. The candidate tests
check read access and refusal of writes against the same frozen records.
Record both commits and wheel hashes. Keep an original matching compiler
for [runs affected by earlier corrections](../specs/versioning.md#compatibility-table).
Use `v0.2.1` separately for 2.35 through 2.39.

```sh
verify_wheel() (
  set -eu
  tests_ref=$1
  shift
  check=$(mktemp -d)
  git archive "$tests_ref" tests/__init__.py tests/conftest.py tests/sampling.py \
    tests/agent_session_shims.py tests/test_release_recovery.py \
    tests/fixtures/release_recovery | tar -x -C "$check"
  cd "$check"
  unset PYTHONPATH ORC_TEST_ALLOW_REAL_PROVIDERS
  python -m venv clean
  clean/bin/python -m pip install "$@"
  clean/bin/python -m pip check
  clean/bin/python -I -c 'import orchestrator; print(orchestrator.__file__)'
  clean/bin/python -m pip install pytest
  clean/bin/python -m pytest -q tests/test_release_recovery.py
)
verify_wheel "$sha" "$candidate"/orchestrator-*.whl
verify_wheel "$sha" "$candidate"/orchestrator_core-*.whl
verify_wheel "$sha" "$candidate"/orchestrator_core-*.whl "$candidate"/orchestrator_pi-*.whl
verify_wheel "$prior_tests" "$prior_wheel"
```

A failed compatibility check blocks the affected migration. Preserve the
original run, its environment and evidence. Never resume an isolated run with
an unrestricted binary. If an isolation boundary fails, disable the affected
profile, record the versions and retain the refusal until requalified.

## Publish and verify

Only the designated publisher performs these steps after approval. Run
`python -m scripts.ci.release_tag "$sha"` on the verified checkout. Confirm the
local annotated tag points to `sha`, then push only that tag. Publish the
verified distributions, checksum file and reviewed notes through the project's
release channel. Do not rebuild on the publisher's machine.

Download the published assets to a new directory, compare their hashes with
the retained CI manifest and repeat `verify_wheel` on the download. Record the
issue, regression result, reviewer, PR, exact SHA, tag, run URL, artifact URLs,
hashes, recovery and rollback results, elapsed time, blockers and any author
interventions. If a step required private knowledge, document it and have the
second maintainer repeat it unaided before claiming independent delivery.
