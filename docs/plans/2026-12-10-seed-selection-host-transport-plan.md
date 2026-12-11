# Seed Selection Host Transport Implementation Plan

> **For agentic workers:** Use `superpowers:subagent-driven-development` to implement the selected tasks, with a reviewer distinct from the author. This document selects a bounded feasibility check; its implementation tasks depend on that check.

**Goal:** Run the seed kit's provider calls with subscription credentials held only by a native host provider process, while its ordinary tools operate on one candidate and the kit retains its scoring and accounting evidence.

**Architecture:** Prefer one kit-owned native Codex process, using public permission profiles and a local client interface. Keep candidate files, per-unit evidence, and authentication storage separate; reuse the existing scoring and reservation functions through a kit-local preparation and capture adapter.

**Tech stack:** Python, Codex CLI **0.171.0**, Claude Code **2.1.339**, ordinary native tool permissions, existing seed-kit `.orc` programs and stand-in providers.

**Spec:** [Seed selection plan](2026-12-10-seed-selection-plan.md), especially §§4, 8–9 and 13; [credential rules](../../AGENTS.md); [provider metering contract](../../specs/providers.md#metered-templates-and-usage).

**Status and authority:** Proposed kit-local plan, **not a qualified transport or permission to start S1**. The main seed plan owns stage selection, caps, calibration and policy changes. Its existing stand-in rehearsal remains usable; live starts remain refused until the dependencies below are resolved. Commands below are investigation notes for this machine, not copy-safe deployment instructions. No changes to generic `run-ref`, the comparison harness, provider registry or scoring packages are selected.

## Global constraints

- Subscription login only; no API key, external-token injection, credential copying into a guest, or credential-bearing environment/argv/IPC. The native authentication process alone reads or refreshes the token. The controller receives non-secret status only.
- Owner home, existing owner sessions, other units, hidden tests, reference patches, ledgers and controller records are outside the tool-readable filesystem. Only the candidate, its unit scratch, explicitly enumerated dependencies and the exact output channel are granted. The approved visible fixture remains available solely to the existing check boundary.
- Preserve each program's model, effort, prompt, call counts and timeout; no delegated tools, web tools, plugins, MCP, account actions or background agents. No fallback model. Do not substitute a configuration echo for the answering-model audit.
- Preserve hidden scoring, task/package hashes, weights and frozen prices, stage reservations, physical-start accounting, cut-unit worst cases, 85% pauses, S2L's 60% condition, credit-balance stop and no-retry rules. Missing evidence is unknown/refused, never zero or a successful observation.
- This design work spends **zero provider calls, USD 0**. Implementation checks use stand-ins; an actual provider check belongs to an explicitly recorded stage tranche. Do not start Claude before the main plan's S3 window and approval.

## Findings and their limits

The [DAQ launcher](../../experiments/adversarial_daq/scripts/confined_trials.py), `provider_configuration`, is the relevant precedent: native Codex outside the trial container; `:root = deny`, `:minimal = read`, exact path grants, authentication directory denied to tools, tool networking off, approvals never, and discovery/delegation disabled. Its paths and authentication setup are DAQ-specific. Its code is not qualification evidence for seed selection.

The current [comparison preparation](../../experiments/compare/prepare.py), `run_arm`, calls `sandbox.prepare_unit`, which copies login material and mounts the resulting home into the guest. The new live path cannot call it and then erase credentials afterwards. The current [seed runner](../../experiments/seed_select/run.py) correctly refuses live mode. Pure clone, diff, collection, scoring and price helpers remain reusable.

On 2026-12-10, the following checks used an empty synthetic home, `env={}`, an outer Bubblewrap network namespace, and read-only mounts of installed executable packages. No actual login, session, provider turn or server was opened. Temporary generated files were removed afterwards.

| Check | Observed result | What it establishes |
| --- | --- | --- |
| Pinned native binary `--version` | `codex-cli 0.171.0`, exit 0 | The pin exists under `~/.local/codex-0.171.0`; the ambient npm installation is **0.174.0** and must not be selected by PATH. |
| `exec --help`, `sandbox --help` | Exit 0 | Public options include permission profiles, `--ignore-user-config`, `--ignore-rules`, `--json`, `--ephemeral`, and remote execution. Help explicitly says authentication still uses `CODEX_HOME` when user config is ignored. |
| `features list` with the DAQ-style profile | Exit 0; apps/plugins/shell snapshot/multi-agent disabled; host skill discovery skipped | These settings are recognized. `multi_agent` is deprecated; verify the effective v2 setting too. |
| `app-server --strict-config --print-startup-config` with that profile, `log_dir` and `sqlite_home` | Exit 0; `appServerVersion: 0.171.0` | Strict offline configuration validation succeeds without starting a server. This is stronger than merely parsing `--help`. |
| `sandbox -P seed -- /usr/bin/true` | Exit 1: nested namespace creation denied | Profile resolution reached the native sandbox launcher. **Tool confinement is not proven** by this result. Do not weaken its policy to obtain a pass. |
| `--strict-config features list` and `--strict-config sandbox …` | Both refused as unsupported | Use the app-server startup-config validator for this pin. |
| `app-server generate-json-schema --out <temporary-dir>`, without `--experimental` | Exit 0 | The generated public schemas are version-specific and can bound a client without starting an agent. |
| Claude 2.1.339 `--help` | Exit 0 | `--restricted`, `--safe-mode`, `--tools`, `--setting-sources`, `--strict-mcp-config` and stream JSON exist. `--bare` excludes subscription OAuth and is unsuitable. |

The current [Codex configuration reference](https://developers.openai.com/codex/config-reference) describes permission profiles and separate log/SQLite locations. Those settings do **not** establish relocation of all session records. The [authentication guide](https://developers.openai.com/codex/auth) documents file/keyring storage and native refresh. It does not establish that changing `CODEX_HOME` can reuse an existing keyring login, or supply the kit's required expiry receipt. Do not infer either.

### Candidate selected for the bounded proof: one native Codex server

The pin's `app-server --help` exposes stdio and Unix-socket transports. Prefer **stdio** for a kit client: no listening network port and no subscription credential crosses the client connection. The public [app-server protocol](https://developers.openai.com/codex/app-server) provides thread creation, turn events, usage and account-limit reads. Its TCP WebSocket mode is explicitly experimental/unsupported in the current guide and is not selected here.

The generated 0.171.0 schemas establish these particular surfaces:

- `ThreadStartParams`: `cwd`, `model`, `config`, `approvalPolicy`, `ephemeral`; `ThreadStartResponse`: model, reasoning effort, cwd and a new thread identity.
- `ThreadTokenUsageUpdatedNotification`: thread ID, turn ID and usage; `TurnCompletedNotification`: thread ID and completion/error state.
- `GetAccountResponse`: a `chatgpt` account variant without a token; `GetAccountRateLimitsResponse`: windows and credit state; limit notifications are account-scoped, **not thread-scoped**.
- `GetAccountParams.refreshToken`: a public native refresh request. Its response has no token-expiry field.
- `Thread.model` is explicitly configuration, **not per-turn execution telemetry**. `RawResponseCompletedNotification` is labelled internal-only. `chatgptAuthTokens` login is labelled internal-only in the pin. Neither internal route is admitted, even though the generator includes its definition.

This is a concrete candidate, not a claim that schema availability proves an operational server. One server can hold authentication while fresh threads represent provider calls; the proof must show that a thread receives only its own candidate permissions and that public evidence still supports the existing audits. Do not grant the server's tool profile the union of all active candidates.

### Adoption dependencies

| Dependency | Required evidence or decision before adoption |
| --- | --- |
| Authentication and ownership | Use a dedicated kit authentication store established by **normal subscription login**, if available. This is an optional operational prerequisite and may require the user's own login; neither access nor a new login is assumed. Existing owner homes/sessions stay private. No copied token, auth symlink or guessed credential-path override is a substitute. |
| Token-life rule | The old `units.require_login` decodes auth in the runner, creating a second credential reader. Public native refresh is not proof of the current **unit wall limit + 900 s** expiry condition. Find a supported non-secret native receipt satisfying it, or return this precise incompatibility to the coordinator for a main-plan decision. No automatic waiver and no raw-token reader. |
| Unit metadata and identity | Demonstrate complete per-call usage, effective model/effort, tool trace and exact thread/turn joins using public output or a documented isolated native metadata location. Neither `--ephemeral` nor log/SQLite relocation alone supplies this. Do not scan or copy owner session stores, invent native rollout rows, or weaken model-mismatch detection. |
| Native permissions | Validate the exact candidate profile on a prepared host where the normal native sandbox can run, using only a synthetic tree and ordinary allowed reads/edits/checks. The nested namespace failure above remains a host prerequisite, not a negative capability verdict. No exploit/escape investigation is selected. |
| Meter ownership | Persist public account-limit receipts separately, then reference their receipt IDs from each unit. They are account-wide meter evidence; never attribute them as per-unit usage. Preserve unknown, paid-credit, reset and cutoff distinctions. |

If the single-server interface cannot supply one of these facts, record the missing field/operation and stop that adoption step. This plan does not infer that host-native confinement is infeasible. A direct `codex exec` launcher remains an alternative **only** if a documented credential/metadata arrangement supplies the same evidence and one-process credential ownership without copying credentials; it is not an automatic fallback.

## Claude S3 alternatives

**Preferred candidate:** native Claude Code with `--restricted`, an explicit local tool list including Bash/Read/Edit/Write, immutable explicit settings, subscription login and a required Bash sandbox. The pinned help says restricted mode confines file tools and excludes user/project/local settings. The public [sandbox guide](https://code.claude.com/docs/en/sandboxing) confirms that Bash isolation alone does not cover file tools. Its strict settings include `enabled=true`, `failIfUnavailable=true`, `allowUnsandboxedCommands=false` and no excluded commands. Explicit filesystem read restrictions and an empty network allowlist must cover the owner store and other units; inherited credentials and sockets must be absent from tool subprocesses.

Before selecting it, prove on the pin that the explicit tool list does not reopen unconfined execution; the combined restricted/safe-mode settings retain subscription login and suppress hooks, plugins, MCP, skills, auto-memory, web and delegation; native session/stream evidence preserves answering-model identity, usage and rate limits; authentication and unit metadata meet the same ownership rule. Check managed policy interaction without altering the owner's settings. The [settings precedence guide](https://code.claude.com/docs/en/settings) matters here: loading an extra file is not by itself proof that other policy sources disappear. Ordinary print mode can ignore invalid settings, so validate the effective configuration rather than treating exit 0 as acceptance.

**Smaller supported alternative:** restricted file tools only, with Bash absent and visible checks executed by the existing credential-free command boundary. It still needs authentication and metadata proof. It changes workers' available tools, so it requires an explicit main-plan decision and consistent treatment of comparison arms before spend; it cannot silently replace the frozen S3 tool conditions.

Do not use `--bare`, bypass permissions, a full-process credential-bearing container, a new generic relay, or a guessed OAuth transport. S3 stays closed independently of successful Codex adoption.

## Review focus

An independent review of `09dc2cb2e` on December 10 ran the pinned binary directly from the host with a synthetic account directory. Strict configuration and public schema generation passed. The ordinary candidate read/write never started because Bubblewrap could not configure its loopback interface. A second run with only the candidate directory grant produced the same error. No account was opened and no turn was dispatched. The host evidence is in `/home/ollie/seed-select-results/s0/transport-review/`, including stdout, stderr and tool digests.

In the network-isolated synthetic account, `initialize` and `account/read` exchanged valid public responses over stdio. A subsequent `thread/start` for the candidate returned a native sandbox setup error before a thread ID was issued. The per-thread path and usage joins therefore still require a working native sandbox. The sanitized receipts are in `public-stdio/result.json` and `public-thread/result.json` under the review evidence directory. Neither check requested a turn.

The public schema supplies per-thread and per-turn usage joins and account-wide meter updates. An unknown ordinary-usage state remains unknown. The model-rerouting event supplies evidence when it occurs. Its absence does not identify which model answered. FT-1 used the native rollout's turn context for Codex model and effort. The equivalence to establish is a fresh, unit-bound native turn record at that level of evidence. Token lifetime and a working ordinary candidate edit remain open. The separate hosted Agents API executor requires an environment API key, outside this study's subscription-only authorization. [OpenAI executor authentication](https://developers.openai.com/api/docs/guides/agents-api/environments/self-hosted)

- A candidate or sibling unit must not gain the controller's paths, channel or credentials through a broad permission grant.
- A model/effort echo must not silently replace the existing effective-identity evidence.
- Interleaved unit events must not swap patches, tokens or meter receipts.
- A timeout, interrupted client or server death must not leave an uncounted provider turn or writable descendant.
- Missing native metadata, a paid-credit balance or an expired login must stop starts without a second credential reader or a free retry.

## Task 1: Resolve the finite interface proof before enabling live mode

**Files:** create `experiments/seed_select/host_transport.py` and `tests/experiments/test_seed_select_host_transport.py`; record the outcome in this plan. No generic provider changes.

**Interfaces:** `HostUnit` binds unit ID, one candidate path, private records path, exact result path and the program's model/effort/call limits. `HostReceipt` binds call ordinal, provider, thread/turn IDs, raw-evidence paths, observed identity, usage, status and meter-receipt IDs. Neither type contains a token or credential contents.

- [ ] Freeze the reviewed binary path/digest and public schema subset. Add stand-in fixtures for the supported messages actually consumed, including interrupted/missing evidence. Reject unrecognized identity or usage instead of filling it from the requested model.
- [ ] Implement only configuration/manifest construction and evidence joins first. Tests assert disjoint roots, exact per-thread grants, no inherited environment, no credential copying, no generic `prepare.run_arm`/sandbox credential calls and no native delegation.
- [ ] Reproduce strict startup-config validation with a synthetic home and the benign native sandbox operation on a capable isolated host. Use no real authentication, provider turn or owner records; do not add adversarial probes.
- [ ] Resolve each adoption dependency with a named public field/operation or an explicit coordinator decision. If any remains unresolved, commit the offline work and leave live mode refused; do not build a substitute auth protocol.

The offline parser accepts an explicitly nonsecret reservation manifest and a unit-scoped JSONL capture of the public `thread/start` request and reply, a single `turn/started` notification and associated events. Invoke it with `python -m experiments.seed_select.host_transport MANIFEST.json EVENTS.jsonl`. The receipt includes the input digests, cumulative usage snapshots, terminal status and separate account meter references. The completion event supplies no final usage total. The receipt therefore leaves complete call usage, answering model and effort unknown. Runtime configuration, authentication and live accounting still require the host checks above.

To check a Linux host offline, run `python -m experiments.seed_select.host_preflight --out preflight.json` from the repository root, using a new output filename. If the reviewed native executable is installed elsewhere, supply its path with `--binary`. The check verifies the pinned digest for Codex 0.171.0, creates an empty synthetic home and validates the strict startup configuration. It then asks the native sandbox to copy one fixed input to a file in the candidate directory. The receipt records which step ran, its exit status and whether the copied contents matched. The check requires no login. A successful edit settles only the ordinary candidate-edit part of Task 1.

## Task 2: Integrate the selected Codex capture boundary

**Files:** `experiments/seed_select/host_transport.py`, `run.py`, `run_seed_select.sh`, `rehearsal.py`; tests in `tests/experiments/test_seed_select_host_transport.py`, `test_seed_select_run.py`, `test_seed_select_rehearsal.py`. The generic harness and frozen programs remain unchanged.

**Interfaces:** `prepare_unit(task: Path, program: str, runtime: Path, root: Path, wide_nodes: list[str]) -> HostUnit` uses existing pure clone/seed/diff helpers and the runner's frozen program table. `run_call(unit: HostUnit, provider: str, argv: list[str], prompt: bytes) -> HostReceipt` accepts only the recorded provider invocation and runs one fresh thread per reserved provider call. `accounting_fields(receipt: HostReceipt) -> dict[str, object]` supplies the existing runner's accounting fields with raw evidence attached; pricing and scoring stay in the runner.

- [ ] Build the candidate and immutable launch manifest locally, without invoking the credential-copying preparation path. Keep native tools rooted at that same candidate for editing and patch capture; no managed extra worktree. Host-only collection captures the patch against the original compare seed.
- [ ] Bind the supported public client to the single native server. Strip the registry's permission-bypass flag at this boundary and reject extra model, sandbox, resume/fork, remote endpoint or configuration overrides. Keep normal public tools, disabled discovery and a non-login shell with a closed environment. Never expose the client channel to candidate commands.
- [ ] Capture raw output and metadata under the unit's private root. Keep normalization explicit and reversible; no fabricated rollout files. Preserve the exact output artifact channel without granting the whole orchestrator state directory. Controller-only ledger writes, hidden scoring and patch selection remain on their existing paths.
- [ ] Test two interleaved stand-in units; fresh-call joins; wrong model/effort; missing usage; weekly 85% and S2L 60%; credits; cap refusal before dispatch; disconnect/timeout/server death; exact settlement at worst case; and cleanup without touching the authentication store. Use the repository's closed provider PATH fixtures.
- [ ] Wire native mode only after Task 1 passes and an independent review accepts the change. A pre-reservation refusal records no start; after dispatch, interruptions consume the existing reservation. Stop/reap active turns before final patch capture; never resume a provider call without its reserved identity.

## Task 3: Verify the kit and make the adoption decision

- [ ] Collect the changed test modules, run their narrow selectors, then run `pytest -q -n 16 --dist=worksteal --sample 10` in tmux. Reuse valid prior evidence for untouched modules.
- [ ] Run the public orchestrator stand-in rehearsal through `run_seed_select.sh`, including direct Luna and the repair path; show identical program identity, call ceilings, visible/hidden scoring, prices and pause/settlement outcomes. This is the required integration check for the transport change.
- [ ] The coordinator inspects the diff, updates the main seed plan's transport/evidence descriptions and records any necessary explicit policy decision. Its approved S1 remains the first possible actual-provider observation; this plan adds no standalone spend or extra quality gate. Report live-specific uncertainties until that observation supplies evidence.
- [ ] Repeat the same bounded review and stand-in process for the selected Claude alternative before S3. Do not generalize Codex evidence to Claude.

**What this makes harder:** A private client and pinned native schemas add compatibility work at CLI upgrades; a single authenticated server makes failure handling across active units explicit. The kit-specific preparation duplicates a small amount of orchestration glue and does not make generic comparison runs usable with this transport. A dedicated normal login can require user participation. These costs are preferable here to changing the experiment's scoring, provider identity or credential rule implicitly.
