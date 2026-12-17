# Technical roadmap for ORC maintainability and provider isolation

**Active implementation plan · 16 December 2026 · [Reviewed baseline](https://github.com/hoidn/agent-orchestration/commit/c19ec147259a57534e4c0550fae243d150cb6536)**

Two outcomes define success. A second maintainer can diagnose a real defect,
ship the fix and demonstrate recovery without the author's help. An operator
can run a supported provider in isolation and resume it without ever silently
granting host access.

The [selected roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#dispositions)
reopens only ordinary provider execution in evaluated
`run` and `resume`. Keep confined provider children
and the rest of the archived work out of scope. The [capability matrix](../capability_status_matrix.md)
records current support. Use the [CLI contract](../../specs/cli.md) and
[provider contract](../../specs/providers.md) today. The proposed host-access
flag below is a design sketch and cannot be used in the current release.

## Implementation record

Work starts from `430af599c` on the 0.4.0 development line. The
[support table](../../specs/versioning.md#release-support-and-ownership)
distinguishes this checkout from the earlier tag. The [threat model](../../specs/security.md#provider-access-threat-model)
and [access migration](../../specs/cli.md#provider-access-migration) describe the
warning and enforcement releases. Neither release has shipped.

| Gate | Evidence and remaining work |
| --- | --- |
| M1 | [Local checks and rollback evidence](../reports/2026-12-16-release-readiness.md) include an unsampled pass. Follow [PR #3](https://github.com/hoidn/agent-orchestration/pull/3) for [public CI](../../.github/workflows/ci.yml) and [compiler review](../../.github/workflows/compiler-review.yml). Both must pass before merging. |
| M2 | The [Pi pilot](../reports/2026-12-16-release-readiness.md#combined-packaging-pilot) passed installed-package checks in all three layouts and the local full suite. Keep the split gated on M1. |
| M3 | The prior-wheel rehearsal passed on copies. An independent maintainer still needs to take the [open input-file defect](../reports/2026-12-16-release-readiness.md#open-defect-for-the-second-maintainer) through the [release runbook](../release_runbook.md). |
| I1 | Independent review accepted the access design and [host warnings](../../specs/cli.md#provider-access-migration). The checkout warns before dispatch. Publication and enforcement remain separate steps. |
| I2 | The [separate enforcement prototype](../reports/2026-12-16-release-readiness.md#separate-enforcement-prototype) exercises explicit host consent, the [3.1 header](../../specs/state.md#evaluated-provider-access-and-recovery), launch evidence and [result publication](../../specs/io.md#evaluated-isolated-result-delivery). Installed CLI dispatch and interrupted-run recovery remain open. |
| I3 | No isolated provider is qualified. Keep the public profiles closed pending independent review and a live qualification. |

## Delivery sequence

Start with a public, reproducible release check. Use it to protect both the
package split and the change in execution authority. The two tracks can then
proceed independently. Each row should yield a separately reviewable change
and a link to the evidence that closes it.

| Order | Lead | Deliverable | Prerequisite and evidence to advance |
| --- | --- | --- | --- |
| M1 | Release maintainer | Compatibility table, frozen runs and public CI | Baseline captured before changing imports or state. A clean runner reproduces success and a deliberate test failure. |
| M2 | Core and adapter maintainers | Enforced package boundaries | After M1, the installed core works alone and the full install preserves supported workflows. |
| M3 | Second maintainer | Independent maintenance release | After M2, a second maintainer ships a fix and verifies rollback. |
| I1 | Runtime maintainer and security reviewer | Threat model, access rules and migration plan | Start alongside M1. Record the decision to reopen this scope and review the proposed default. |
| I2 | Runtime maintainer | Isolated execution and durable recovery | After M1 and I1, pass public CLI tests with a stand-in provider on a qualified Linux host. |
| I3 | Independent reviewer and release maintainer | Per-provider qualification and rollout | After I2, publish the evidence and limits of each supported configuration. Keep unqualified configurations closed. |

**First changes.** Capture the release fixtures and add public checks in one
pull request. In parallel, review the threat model and operator decision
in a second. Announce the change in a warning release. Enforce explicit host
consent at the next declared minor release, even if no live provider has
qualified yet. Public builds must refuse unqualified profiles. Run the
qualification tests on the exact release candidate in a controlled
environment. Keep test overrides out of the public CLI.

## M1. Make compatibility and release checks reproducible

Extend [versioning and migration](../../specs/versioning.md#targets-and-identity)
with a support table. Name the responsible maintainer, supported releases,
deprecation path and blocking test for each row. Use the current package
`0.4.0` and target `2.40` as the starting point. For each release, publish
what changed, which saved runs can continue and when support ends.

| Surface | Proposed support commitment | Release evidence |
| --- | --- | --- |
| Workflow source, Python authoring and CLI | Preserve documented inputs, output contracts, exit codes and diagnostics within a patch line. Follow the one-target rule for language changes. | Compile the same examples through both frontends. Compare their checked contracts and exercise a known refusal. |
| Run data and recovery | Document read, resume and refusal separately. Keep targets 2.35–2.39 read-only here and identify `v0.2.1` for continuation. | Capture three prior-build runs, one completed, one interrupted and one failed. Test copies. Check refused migrations leave the copies unchanged. |
| Providers | Document each adapter's supported transport, session modes, host access and tested CLI versions. Treat internal Python modules as private unless explicitly exported. | Run the adapter contract suite with stand-ins and publish live qualification separately. |

For an identity change, prove resumption with a fixture recorded **before**
the change. If that fails, follow the existing minor-version, last-resumable
tag and [compatibility table](../../specs/versioning.md#compatibility-table)
rules. Never regenerate fixtures with the candidate build. Once I2 lands,
test the other direction too. The prior release must refuse a new isolated
run without writing to it or dispatching a provider.

### Public GitHub Actions

Add `.github/workflows/ci.yml` and a release verification job. The baseline
has no checked-in Actions workflows. Automate the [existing test practice](../../tests/README.md)
and publish job results for the exact commit.

| Trigger | Required checks |
| --- | --- |
| Pull request and push to main | On Python 3.11 and the newest supported Python, check changed documentation links, build the package and run deterministic packaging, CLI, recovery and policy tests. Run focused tests for changed modules and `pytest --sample 10` on one Linux job. Save and replay a failing seed with `--sample-seed`. |
| Compiler change | Add the generated differential against the base revision and independent review. Use [identity checks](../../scripts/invariants/README.md) when behavior should be unchanged. |
| Nightly, completed plan, phase gate and before tagging | Run the unsampled suite. Verify clean installs, the frozen runs and the release artifact hashes. Block the tag on an unresolved failure. Record skips and their reasons. |
| Isolation release candidate | On a disposable, qualified Linux host, run the real backend tests against a reviewed commit with a stand-in provider. Require positive evidence of execution. A skip leaves the configuration unqualified. |

Give test jobs read-only access, pin actions to reviewed full commit SHAs
and keep release credentials out of test jobs. Never route public PR code
to a privileged or persistent runner. Follow [GitHub's Actions security guidance](https://docs.github.com/en/actions/reference/security/secure-use).
Keep the repository's provider blockers enabled, use `closed_path(...)` for test
doubles and leave `ORC_TEST_ALLOW_REAL_PROVIDERS` unset. Publish sanitized
test summaries, seed, versions and hashes. Keep raw runs, prompts, private
inventories and credentials out of public logs and artifacts.

## M2. Separate what ships from what is researched

[Package discovery](../../pyproject.toml) already selects `orchestrator*`
and excludes the demo. Start by inspecting actual wheel and source archive
contents. Preserve historical paths and evidence in Git.

1. **Define the core.** Keep compilation, typed validation, the CLI, durable
   execution, recovery, policy enforcement and result publication together.
   Put an import check around them. Compilation and command-only workflows
   must work without vendor CLIs or vendor integrations installed. Reject
   dependencies from core code into experiments, demos and historical tools.
2. **Extract one adapter first.** Start at the [package imports](../../orchestrator/providers/__init__.py)
   and [registry](../../orchestrator/providers/registry.py). Move one vendor's
   argument construction, event decoding and session handling behind a small
   interface. Preserve existing provider names in manifests. The core
   chooses the launcher, grants access and commits results.
   Reject an absent adapter before starting work and name the package to install.
3. **Test the distribution boundary.** Extend the [wheel tests](../../tests/test_packaging_contract.py)
   to inspect both archives and install outside the checkout. Exclude experiments,
   historical reports and demo weights from release payloads. Retain the standard
   library, schemas and required runtime assets. Verify vendor assets with their
   adapter. Run the [first pipeline](../tutorial_first_pipeline.md) through failure
   and recovery on the minimal install.
4. **Migrate incrementally.** Preserve the current full install as a compatibility
   package while moving adapters into separately built distributions. An extra
   can select dependencies but cannot remove files from a wheel. Keep one
   release train initially. Repeat the split only after the pilot passes the
   full-install suite and the minimal install has no import of that adapter.

If an adapter split changes program identity or drops a packaged resource,
hold that split, retain the working full install and fix the failing contract
before moving the next adapter.

## M3. Prove a second maintainer can release

Write a release runbook with prerequisites, commands, access roles, artifact
checks, tagging, release notes and rollback. Give a second authorized maintainer
an open, reproducible defect without a prepared fix. Have them reproduce it on
the last tag, diagnose the cause, add a failing regression test, implement
the fix, obtain ordinary review, run M1 and publish a patch through the
normal release process.

Verify the published artifact in a fresh environment. Rehearse rollback with
the prior wheel on **copies** of compatible runs. Record time spent, blockers,
author interventions, the reviewed change, tag and artifact hashes. Normal
peer review is expected. If the original author has to explain an undocumented
step or perform a private build, update the runbook and repeat that step with
the second maintainer unaided. A rehearsal alone leaves M3 open.

## I1. Define what the runtime may launch

Publish a short threat model in [the security specification](../../specs/security.md),
linked from the README and CLI help. Carry forward the [existing design's threat model](../superpowers/specs/2026-07-23-provider-phase-information-isolation-design.md#threat-model)
and review its assumptions against the evaluated runtime.

| Boundary | Proposed guarantee or limit |
| --- | --- |
| Trusted components | The operator, controller, host kernel, verified launcher and sealed bootstrap enforce the policy. Treat provider processes, descendants and returned files as untrusted. |
| Allowed access | A fresh invocation can edit the candidate product, read the active prompt and declared inputs, and write to its own private result channel. |
| Denied access | Keep controller state, inactive prompt assets, raw previous results, peers, evaluators, parent checkout, host home, ambient secrets and unrelated file descriptors outside the grant. Mask `.orchestrate`. |
| Residual risk | The candidate carries information across steps. File edits and outside actions can survive a crash. V1 shares the host network. Review listener inventory and check denied endpoints on every launch. Never advertise network isolation or guaranteed prevention of disclosure. |

### Change the default explicitly

Today an omitted policy selects the trusted host path. The built-in Codex
template can bypass its own protections. Update [providers](../../specs/providers.md),
[CLI](../../specs/cli.md), security and versioning together. Preserve the
meaning of `provider_phase_isolation.v1` and introduce a separate, versioned
**operator decision** before selecting a launcher.

| Requested execution after the change | Required behavior |
| --- | --- |
| New provider run, no choice | Resolve an operator-configured required policy outside the workspace. If unavailable, refuse before the first effect and explain both choices. |
| Explicit isolation policy | Validate the complete policy and supported surface. Refuse on any mismatch, unavailable capability or conflicting host flag. Never retry on the host. |
| Explicit host access | A proposed `--allow-unrestricted-providers` grants host execution for this invocation only. Warn before dispatch, identify affected providers and record the mode. A mandatory isolation policy forbids this choice. |
| Resume of an isolated run | Revalidate the recorded policy and environment before replay. Missing or changed evidence or a switch to host execution stops the run. |
| Resume of a host or legacy provider run | Require fresh host consent before any new dispatch. Preserve the original trust history. Start a new run to change modes. |
| Inspection and command-only workflows | Preserve read-only inspection. Ordinary shell commands retain their existing host permissions. Describe them separately in help and dry-run output. |

Enforce the decision centrally for retries and indirect entry points too.
A workflow, provider alias, checked-in config, saved command line, accepted
source edit or dashboard request cannot authorize host access. Reject any
dispatch path that cannot carry the decision. Remove bypass options from
ordinary defaults and examples. Keep any necessary unrestricted templates
behind explicit consent. List affected automation and show the resolved mode
in dry runs without starting a provider. Add regression checks for the
built-in Codex template and all its aliases so ordinary defaults cannot
silently restore approval or sandbox bypass.

## I2. Connect launch, validation and recovery

The [backend](../../orchestrator/providers/isolation_backend.py) and
[bundle broker](../../orchestrator/providers/isolation_bundle_broker.py)
exist. The [standalone feasibility report](../reports/provider-isolation-backend-feasibility/README.md)
does not establish CLI safety. Implement the following in order.

1. **Preflight the entire program.** Route [evaluated CLI execution](../../orchestrator/cli/commands/evaluated.py)
   through one policy check shared by run and resume. For the **isolated
   profile only**, start with serial, fresh, single-turn providers returning
   typed bundles. Require `mode: required`, `bubblewrap.v1` and `fresh_only`.
   Reject reachable command steps, nested workflows, interactive or
   persistent sessions, unsupported wrappers and parallel calls before any
   effect. Repeat the check at dispatch.
2. **Bind authority before launch.** Extend the [run header](../../orchestrator/workflow/evaluated/run_header.py)
   through a reviewed schema change from `3.0`. Bind mode and policy, backend,
   environment and network-review identities to the run. Keep policy and
   control files outside the candidate. Allocate a durable attempt under the
   existing effect identity before creating scratch space. Extend the state
   and I/O specifications for isolated attempts. Use `run.json` and `memo.jsonl`
   for evaluated recovery. Treat `state.json` as a derived view.
3. **Use the production launcher.** Pass the resolved decision through
   [provider preparation](../../orchestrator/workflow/evaluated/providers.py)
   to [ProviderExecutor](../../orchestrator/providers/executor.py). Pin the
   verified read-only root filesystem, check grants and network inventory,
   and require child identity and readiness evidence before release. Start
   with a credential-free stand-in. The evaluated call currently supplies
   `secrets=None`. Before admitting any direct credential, require a checked
   step declaration and a matching policy grant. Never infer access from the
   host environment.
4. **Publish one typed result.** First confirm that all provider processes have exited.
   Follow the [broker contract](../../specs/io.md#provider-phase-isolated-bundle-brokerage)
   and [transfer journal](../../specs/state.md#provider-isolation-bundle-transfer-journal).
   Reconcile `prepared` and `published`, validate against the declared type,
   and record the disposition. Rotate invalid results before retry. Only a
   valid result with complete attempt evidence may become a committed effect.
5. **Recover before redispatch.** Reconcile launch, cleanup and transfer
   evidence for each outstanding attempt. Resume a provable transfer without
   rerunning the provider. Stop on ambiguous process ownership, inconsistent
   evidence or policy drift. Never replay committed effects. A retried
   uncommitted attempt can repeat external actions. Tell the operator when
   reconciliation is needed.

Attach a durable, versioned attestation to each allocated attempt, including
refusals and timeouts. Bind the effect and attempt IDs to the policy and
environment digests, launch outcome, network check, cleanup, result
disposition and validation evidence. Expose a redacted summary. Keep
credentials, private paths and raw listener data out of it.

### Blocking acceptance tests

Extend the [policy](../../tests/test_provider_isolation_policy.py),
[backend](../../tests/test_provider_isolation_backend.py) and
[broker](../../tests/test_provider_isolation_bundle_broker.py) suites.
Add end-to-end cases under `tests/e2e/` using the installed CLI and real
backend. Check actual dispatch counts and durable files as in the
[parallel recovery tests](../../tests/test_workflow_evaluated_parallel_kill_resume.py).

| Case | Observable pass condition |
| --- | --- |
| Two fresh calls, interrupted between them | The second receives the declared typed value and sees the product edit. It cannot read the first raw result or any forbidden fixture. Resume launches the second only. |
| No policy, conflicting flags, absent backend, changed snapshot, unreviewed network or unsupported effect | Without a valid request, no provider or command starts. A specific refusal names the unmet condition. The host launcher count stays zero. |
| Network inventory drift, reachable denied test service or missing required grant | Stop before provider launch. On a valid launch, an undeclared synthetic secret stays absent from the child and public evidence. |
| Explicit host run and subsequent resume | Only the invocation with explicit consent may dispatch. Replaying stored arguments cannot renew consent. An isolated run cannot be downgraded. |
| Missing, oversized or mistyped result | No workflow value commits. Invalid published data follows the journal's rotation rules. Consumers never receive it. |
| Forced termination at each launch, transfer, validation and commit boundary | No orphan survives a successful recovery. No committed call repeats. Unknown ownership blocks further execution. Repeated completed resumes leave identical durable bytes. |
| Prior wheel, edited policy or forged evidence | No change to the saved run and no new dispatch. A failed recovery retains enough evidence for investigation. |

## I3. Qualify each provider and roll out

1. Publish an independent review of the two-call test, denial cases and
   recovery evidence. Record the OS, backend, adapter, CLI version, environment
   digest and supported modes. Mark stand-in results separately from live runs.
2. Qualify one live adapter at a time. Review credential transport first.
   Respect the [repository's credential rules](../../AGENTS.md). Subscription
   tokens stay in the host process. If a provider requires a host home mount,
   a copied login or broader access, stop qualification and review a separate
   transport design. Keep the sandbox grant fixed. Run a live check outside
   public CI with an approved environment and budget. Require an edit confined
   to the candidate, a typed result, a successful resume and intact denial
   checks under the same recorded profile.
3. Enable only qualified profiles. Ship the migration guide, updated
   capability matrix, examples, help and release notes together. Show a
   supported isolated run, an unavailable profile, and an explicit host run.
   A failed isolation request always stops. A separately authorized new
   host run may proceed only where policy permits.
4. If a boundary test fails after release, disable the affected isolated
   profile, preserve evidence and publish the affected versions. Keep the
   refusal in place. Never roll an isolated run back to an unrestricted binary.

**Close the roadmap** when the second-maintainer release is independently
verified, public checks are reproducible, and at least one live provider
passes isolated run and resume on a documented host. Link the release,
compatibility results, threat model, qualification report and recovery tests
from the [documentation hub](../index.md). Until then, list the open
milestones alongside the evidence.
