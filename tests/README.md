# End-to-End (E2E) Testing Guide

Purpose: Central place for how to run, scope, and reason about E2E tests in this repo. This document is informative; acceptance criteria remain in `specs/acceptance/index.md`.

## General Testing Practice
- Run commands from the repository root so imports, relative paths, and fixture layout stay stable.
- Treat fresh command output as mandatory evidence. Do not claim a change is verified unless you just ran the relevant check.
- Prefer the narrowest relevant `pytest` selector first. Expand to broader suites only when the changed surface justifies it.
- For the broad check after narrow selectors, run a random tenth of the suite: `pytest -q -n 16 --dist=worksteal --sample 10` (about two minutes). Run the whole suite, the same command without `--sample` (about 15 to 30 minutes at 16 workers, depending on load), once per finished line of work (a plan or design whose tasks are all merged), before a release or tag, and at roadmap phase gates; a single batch merges to `main` on its narrow modules and a sampled run (`AGENTS.md` owns the rule and what compiler changes add). Keep long runs in tmux. Install `.[dev]` for the required pytest-xdist plugin.
- If you add or rename tests, run `pytest --collect-only` on those modules before claiming coverage exists.
- Tests never reach a real provider CLI. The session puts blocking `claude`, `codex`, `omp`, `pi` and `agy` stubs first on `PATH` and fails the run if one is invoked (`tests/conftest.py`; the summary lists each hit with its test). Install a stand-in and pass `closed_path(...)` from `tests/agent_session_shims.py` to the subprocess; do not append the inherited `PATH`. The opt-in live smoke tests need `ORC_TEST_ALLOW_REAL_PROVIDERS=1`, which turns the guard off and spends provider calls.
- Do not edit a reduced memo row in place. The reducer continues from its last fold in the process, so a row changed in memory no longer matches the journal. A test that forges a journal edits a deep copy or rewrites the file; `tests/memo_fold_guard.py` (autouse in the evaluated, host-input, Python-frontend, run-ref, dashboard and report tests) compares each cached fold with a fresh reduction at teardown and fails the test otherwise.
- Do not weaken verification just to get green. If a test or smoke check is wrong, fix the test or the implementation and document the reason.
- Changes that affect workflow execution, provider prompting, artifact contracts, or demo trial mechanics should rerun at least one orchestrator/demo smoke check in addition to unit tests.

## Test Placement
- Default to flat test modules under `tests/`, named `test_<subject>.py`.
- Put end-to-end coverage under `tests/e2e/`.
- Introduce a subdirectory like `tests/<domain>/` only when a test surface is large enough to justify grouped fixtures, helpers, or selectors.
- Do not create new test subtrees preemptively; use them when the flat layout is no longer helping.

## Test Taxonomy
- Unit: Small, isolated modules with fast feedback.
- Integration: Cross-module behavior under the same process; no real providers.
- E2E: Full workflows and provider CLI integration, realistic filesystem effects, queue semantics.

## Pytest Markers
- `@pytest.mark.e2e` — selects end-to-end checks, including deterministic infrastructure checks and live provider cases. The marker itself neither enables nor skips tests.
- `@pytest.mark.requires_secrets` — tests that should be skipped when required environment secrets are absent.

Register markers in `pyproject.toml` under `[tool.pytest.ini_options]`.
There is no global marker exclusion: plain `pytest` collects marked cases.
Historical path-mode run-ref/trial E2E modules may be unmarked and run with
the ordinary suite, including `-m "not e2e"`. Real run-ref confinement modules
are marked `e2e` and use `ORCHESTRATE_E2E=1` plus their sandbox prerequisites;
provider-free command cases do not imply that the sandbox is optional.

## Environment & Secrets
- E2E tests should detect missing secrets and skip gracefully:
  - Prefer `pytest.skip("missing <SECRET_NAME>")` when `os.getenv("SECRET_NAME")` is empty.
  - Do not hardcode secret values in tests or fixtures.
- Network access: CI/local runs without network should skip E2E that require it. Keep default test runs network-free.
- Live provider tests under `tests/e2e/` require `ORCHESTRATE_E2E=1` through `tests/e2e/conftest.py::skip_if_no_e2e`; the deterministic presence checks use the same opt-in. Selecting `-m e2e` alone does not enable them.
- Other live suites have their own prerequisites; see the [OMP upgrade runbook](../docs/omp_upgrade_runbook.md) for OMP acceptance checks.

## Running E2E Tests
```bash
# Run one live provider module with its CLI and authentication available
ORCHESTRATE_E2E=1 pytest -q -m e2e tests/e2e/test_e2e_codex_provider_session_control.py

# Run a public deterministic lifecycle smoke (command and provider shim; no real providers)
pytest -q tests/test_workflow_evaluated_invalidate_smoke.py
```

## Target 2.39 Phased Provider Checks

These checks cover the accepted [phased contract](../docs/design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration),
not paid-provider qualification. Use the [drafting recipe](../docs/lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239)
for the fixture's exact public compile command and prerequisites. The public
cases require tmux and install a temporary Codex shim; no provider credentials
or external CLI are needed. Run the multi-module commands below in tmux.

```bash
# Narrow deterministic public CLI lifecycle: normal, correction, exhaustion and recovery
pytest -q -n 16 --dist=worksteal tests/test_workflow_evaluated_phased.py tests/test_workflow_evaluated_phased_recovery.py -k public_phased

# Source/closed-artifact admission and tampering controls
pytest -q tests/test_workflow_lisp_phased_239.py

# Full evaluated phased binding/recovery owner checks
pytest -q -n 16 --dist=worksteal tests/test_workflow_evaluated_phased.py tests/test_workflow_evaluated_phased_recovery.py
```

The [migration plan](../docs/plans/2026-10-16-phased-execution-239-plan.md)
owns completion evidence and broader regression selectors. A passing compile
or deterministic smoke does not qualify live authentication, paid-provider
behavior, public confinement or parallel phased execution. Historical Q5
fixtures and results do not supply current executable acceptance.

## Artifact-Contract Selectors

Use these selectors for shared output validation and prompt rendering; their
retained contract coverage does not admit a historical workflow executor:

```bash
pytest tests/test_output_contract.py -v
pytest tests/test_workflow_output_contract_integration.py -v
pytest tests/test_prompt_contract_injection.py -v
```

Runtime-focused smoke selector:

```bash
pytest -q tests/test_workflow_evaluated_invalidate_smoke.py
```

Closed structural-search campaign tests (`tests/experiments/test_orc_structural_search_*`)
are skipped by default, except the fast `pricing`, `metering`, `records` and `pareto` modules,
whose code live studies still import; set `ORCHESTRATE_CAMPAIGN_TESTS=1` to run them all.

E2E infrastructure selector:

```bash
pytest --collect-only -q tests/e2e
```

## Recommended Workflow
1) Local development: start with narrow owner tests. For the routine broad check, run a random tenth of the suite: `pytest -q -n 16 --dist=worksteal --sample 10` (a failed run keeps its seed, so the next `--sample` run repeats the same tests; a passing run draws a new seed). Run the whole suite, without `--sample`, once the line of work is finished, before a release or tag, and at phase gates (see above).
2) Before merging a feature that touches orchestration flow or provider integration, run the relevant E2E checks locally, enabling live cases with their required opt-in, CLI, and authentication.
3) CI: keep E2E in a separate job or schedule (nightly). Skip when secrets/network are unavailable.

## Workflow And Demo Smoke Checks

Use these when the change touches workflow semantics, prompts, demo provisioning, or trial execution:

```bash
pytest tests/test_demo_provisioning.py -q
pytest tests/test_demo_linear_classifier_evaluator.py -q
```

The informal YAML-only trial runner was retired in Stage 6 Task 7. For changes
to retained demo workspace staging, run the provisioning coverage:

```bash
pytest tests/test_demo_provisioning.py -q
```

The nanoBragg demo seeds (`examples/demo_task_nanobragg_*`), their evaluators
(`orchestrator/demo/evaluators/nanobragg_*.py`), their scripts and reference
harnesses (`scripts/demo/*nanobragg*`) have no tests in this suite. A change to
them is unverified unless you check it by hand.

## Conventions
- Keep E2E fixtures explicit about filesystem layout (e.g., `inbox/`, `processed/`, `failed/`, `artifacts/`).
- Prefer real provider CLI invocations only when necessary; otherwise, simulate via test doubles that honor `specs/providers.md` contracts.
- Assert evaluated authority via `run.json`, the checked artifact, `memo.jsonl`
  and typed results; inspect `state.json` as a derived view. Historical formats
  use their explicit retained reader contracts. Do not parse agent prose.

## Examples
- Current workflow E2E examples use admitted `.orc`, or bounded native Python
  emitting retained `.orc` into the same checked compiler/runtime. Start new workflow fixtures from the
  [Workflow Lisp drafting guide](../docs/lisp_workflow_drafting_guide.md) and
  registry-approved `.orc` examples rather than historical YAML flows.

## Target 2.41 Result Modes And Recovery

Use the [delivery examples](../docs/lisp_workflow_drafting_guide.md#plain-text-and-checked-results)
and [migration guide](../docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target).
The current selectors use closed-path stand-ins and copies of frozen histories.
Check the committed value and delivery mode, the presence of a result file
for checked calls, and zero new launches on replay. Run the multi-module
checks in tmux.

```bash
pytest -q -n 16 --dist=worksteal tests/test_workflow_evaluated_prompt_values.py tests/test_one_target_admission.py tests/test_release_recovery.py
```

For continuation checks use the matching release with its own tests.
Use `v0.2.1` for 2.35–2.39 and `archive/last-2.40-b014f8486` (local
package 0.4.1) for 2.40. Keep the original fixtures frozen.

## Target 2.40 Host Input And Native Python

The [delivery plan](../docs/plans/2026-10-22-durable-host-input-plan.md) owns
completion evidence and the final affected-suite command. These deterministic
selectors use scripted providers/commands and recording notification delivery;
they require no paid provider calls or live mail. Follow the [approval example](../workflows/examples/durable_host_input/README.md)
for isolated public CLI execution and its local provider-shim prerequisites.

Start narrowly with the changed owner, then run the broader modules in tmux:

```bash
pytest -q tests/test_workflow_lisp_host_input.py
pytest -q tests/test_workflow_python_host_input.py
pytest -q -n 16 --dist=worksteal tests/test_workflow_evaluated_host_input.py tests/test_workflow_evaluated_host_input_recovery.py tests/test_workflow_evaluated_host_input_hosts.py tests/test_workflow_python_declarations.py tests/test_workflow_python_control.py tests/test_workflow_python_procedures.py tests/test_workflow_python_imports.py tests/test_workflow_python_build.py tests/test_workflow_python_cli.py tests/test_workflow_python_host_input.py
```

The compiler owner covers full typed contracts, effects and transitive
parallel/child refusals. Runtime/recovery owners cover request identity,
start/suspend/commit/view fault boundaries, deadline races, strict settlement,
evidence override, invalidation, source/input preflight and idempotency. Host
checks cover CLI, report/dashboard and request-keyed monitor notifications.
Python owners cover declarations, supported operators, lazy branches and serial
loops, imports, symbolic coercion refusals, immutable snapshots/frozen capture,
2.41 host asks, mapped diagnostics and resume without the
original module/template. Assert typed outcomes, lineage, call counts and
unchanged evidence on refusals; do not assert literal question or guide wording.
Public Lisp/Python approval smoke is additionally required for integration;
unit checks and compile-only evidence do not establish its qualification.
