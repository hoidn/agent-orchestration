# Providers and Prompt Delivery (Normative)

Fresh authored workflows reach this contract through compiled `.orc` source
only, within the [CLI execution support boundary](cli.md#executable-support-boundary)
and [evaluated IO admission](io.md#evaluated-command-and-provider-io-target-235).
The retirement candidate retains shared provider services and typed contracts;
old session/supervision/peer/target-2.23 phased/adjudicated workflow execution and recovery
descriptions below are historical, not an evaluated port. Native
`prompt resume [--in-place]` remains a separate compiler-free session continuation.
The mapping snippets describe validated Core/provider shapes; YAML fences are
schema notation, not authored workflow files.

## Provider access decision

**Current behavior.** Ordinary evaluated provider calls inherit host access
and warn on stderr before launching each template for the first time in an
invocation. See the [CLI migration](cli.md#provider-access-migration).
The low-level launch helpers issue this warning for prepared provider templates.
Raw invocations preserve their existing diagnostic streams.
The built-in `codex` and `codex_gpt55` templates and their plain and metered
aliases bypass Codex's approval and sandbox checks. The `agy` defaults also
skip permission checks. Use trusted inputs and workspaces only. See the
[threat model](security.md#provider-access-threat-model).

**Designed change for evaluated run and resume.** Before choosing a launcher,
resolve [operator authority](cli.md#provider-access-migration) into
`provider_access.v1` for programs that can invoke a provider. Its modes are
`isolated` and `unrestricted`. The closed `provider_phase_isolation.v1`
policy and the workflow's model, effort and delivery settings remain separate.

- Check the entire program including untaken branches before any effect.
  On resume check the original program, all accepted revisions and the
  proposed program against the recorded mode before accepting a plan or
  repairing the journal. A command-only run has no provider mode and cannot
  add its first provider. Any provider-capable program in a legacy run's
  lineage counts as host history, even after removal of the last provider
  site. A mandatory policy may block continuation. Changing modes requires
  a new run. Record mode in a new [run header](state.md#run-header-runjson)
  version that older binaries reject before writing.
- Carry the decision through preparation to every dispatch and retry.
  Check the resolved template and actual launch, including direct,
  interactive and fork helpers. Reject missing or conflicting authority.
  At enforcement remove approval and sandbox bypasses from ordinary defaults
  and all aliases, including plain, metered, fresh, resume and interactive
  variants. Retained bypass templates require explicit host consent.

**Initial isolated profile.** Admit only qualified combinations of host,
backend, sealed environment, adapter, CLI and transport. Allow only serial,
fresh, single-turn provider effects with closed input and a typed scalar
bundle under the [product and input rules](security.md#isolated-product-and-inputs).
Reject commands, nested workflows, parallel calls, observers, agent or
persistent sessions, phased or two-turn delivery and unsupported wrappers.
Begin with a credential-free stand-in. Evaluated preparation supplies no step
secrets. A policy list alone grants none. Subscription tokens stay on the host.

- Bind backend, environment, product, deployment, policy and network review
  identities to the header. Allocate the attempt durably before scratch
  creation.
- For the evaluated attempt's `result_path` (`effects/<hash>/attempt-<n>/result.json`),
  use `<product>/.orchestrate/<result_path>` in the digested and delivered
  prompt, `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` and replay. Mount fresh scratch
  at its parent in the child. After proving process quiescence,
  the [broker](io.md#provider-phase-isolated-bundle-brokerage) publishes to
  `result_path` relative to the held product runtime descriptor. Validate
  those bytes. Bind the [transfer journal](state.md#provider-isolation-bundle-transfer-journal),
  target identity, digest and disposition to that effect and ordinal in the
  controller's attempt evidence. Never read a second host result by name.
- Refuse program edits, plan acceptance, invalidation, snapshots, forks and
  tuning of isolated runs. Reject `invalidated` and `rebased` records
  during journal reduction before they can retire any attempt. Reconcile
  launch, quiescence and transfer evidence for every original ordinal
  before redispatch. Finish a provable transfer without relaunch,
  rotate invalid results before retry and stop on ambiguity. Only
  complete evidence and a valid typed result permit a commit in
  `memo.jsonl`. Reuse active commits without dispatch and leave a completed
  replay unchanged. The derived `state.json` cannot authorize recovery.

## Ordinary text delivery

The [prompt declaration](dsl.md#ordinary-provider-and-agent-results) selects
text. The adapter must identify one successful terminal assistant response
for the dispatched turn. The Codex exec JSONL route requires a started turn,
one completed assistant item in `final_answer` phase and a successful turn
completion. Preserve the decoded string exactly, including an explicit empty
string, Unicode, spaces, CRLF, quotes and fences. The five characters `"yes"`
remain five. A checked JSON string with that encoding yields three. Activity,
reasoning, tool output, terminal rendering and later turns cannot substitute
for that response. Missing, malformed, truncated, conflicting, failed or
foreign completion evidence cannot publish.

Launch preflight checks the built-in identity, selected command, metadata and
mode. Eligible routes require `codex_exec_jsonl_stdout` metadata on an
unmodified built-in Codex template. Plain calls use the selected metered
Codex exec JSONL transport.
An observed source can use the same Codex stdout stream under the
[observation rules](#scoped-observation-adapter). A separate observation
transport has no text admission. Workflow overrides, plain unmetered stdout,
open input, forks, session append, managed work and shared managed Agent
allocations lack this route. The observer reviewer and managed decisions
require checked contracts. The adapter must treat a quoted slash as data.
A bare native command or periodic skill checker uses its own proof.

Text Agent turns require both fresh and continuation routes. After the
metadata check, the executor substitutes the Codex app-server RPC bridge
for the session command. The ordinary bridge uses `danger-full-access`.
It verifies the effective thread model, provider, working directory,
approval policy and sandbox. The writer persists the native locator before
releasing the prompt. The bridge matches the completed user item to the
request key and checks any supplied text against the authorized input.
An optional user start must precede that completion, agree with the input
and identify the same item. This rule also applies to the periodic skill
checker. The bridge verifies the terminal turn before emitting the normalized
JSONL final reply and completion. See [native correlation](state.md#text-results-and-agent-recovery).

A missing capability refuses with `provider_final_text_unsupported` before
dispatch, naming the provider, adapter, invocation mode and missing capability.
A failed terminal check after dispatch supplies no value. The executor can
report `provider_final_text_missing` for absent verified text. The ordinary
writer records a transport failure as `provider_exit_nonzero` with the
underlying error. Checked bundle failures retain their own diagnostics.
Neither mode falls back to the other.

The [installed checks](../docs/plans/2026-12-26-live-provider-compatibility.md#ordinary-terminal-extraction)
cover one modified read-only, ephemeral Codex 0.180.0 launch with tools and
user configuration disabled and [keyed read-only fresh and resumed turns](../docs/plans/2026-12-26-live-provider-compatibility.md#keyed-codex-session-after-correcting-resume).
These demonstrate extraction and correlation on those routes. Stand-ins cover
the CLI, observation and crash recovery. Installed evidence does not qualify
other workspace settings, isolation, unrestricted launches, crash recovery,
other adapters or every wrapper.

## Provider execution

- Provider attempt lifecycle
  - At-least-once recovery applies to a validated interrupted in-flight
    ordinary, session, or phased provider visit.
    Ordinary dispatch uses the next unused attempt ordinal and never reuses
    partial attempt content. Compatible completed-result reuse remains
    invocation-free.
  - Recovery is runtime control, not provider guidance. It emits
    `provider_attempt_interrupted_rerun` to the operator and does not add an
    instruction to the prompt.
  - Managed-job recovery, provider
    isolation transfer reconciliation, root/callee checksum guards, checkpoint
    validation, and atomic structured-result publication remain governed by
    their existing contracts.

- Provider templates
  - Define CLI command and input mode:
    - `command: string[]` may reference `${PROMPT}` in argv mode.
    - `input_mode: 'argv' | 'stdin'` (default: 'argv').
  - `defaults`: map of provider parameters (e.g., `model`).
  - v2.10 session-capable templates may also declare `session_support`:
    - `metadata_mode`, one of `codex_exec_jsonl_stdout`, `omp_json_stdout`,
      `claude_stream_json_stdout`, `agy_stream_json_stdout` or `pi_json_stdout`.
      `claude_stream_json_stdout` decodes
      `claude -p --output-format stream-json --verbose` stdout: it binds
      `session_id` from the `system/init` and later events, assistant text
      from `assistant` events, and completion from the terminal `result`
      event (finalize metadata adds `result_subtype` and `is_error`).
      `agy_stream_json_stdout` decodes `agy --output-format stream-json`
      stdout (one JSON object per line, keyed by `event`): `session_id` is
      every non-empty `conversation_id` (top level, in `step_update`, in
      `result`; two different ids are a conflict), assistant text is the
      `text_delta` strings of `agent_response` steps joined, tool activity is
      `→ <name> <summary>` on a `tool` step's first `ACTIVE` line and nothing
      on its `DONE` line, and completion is the
      `result` line (`result_subtype` is its `status`; `is_error` is true for
      any status but `SUCCESS`). `pi_json_stdout` decodes print JSON or RPC, with
      session identity from the v3 header or `get_state`, assistant text from
      `message_end`, and completion from `agent_settled` ([Pi](#pi-transport-and-sessions)).
      These transports have no resume-boundary observation, so
      `turn_boundary_resume` stays `false`.
    - `fresh_command`
    - optional `resume_command`
    - optional boolean `turn_boundary_resume` (default `false`)
  - v2.17 peer-group-capable templates may also declare the closed
    `interactive_session_support` object:
    - `schema_version: "interactive_terminal_turn_queue.v1"`
    - `turn_boundary_messages: true`
    - `command`: non-empty ordered tokens containing exactly one unescaped
      `${PROMPT}` and no unescaped `${SESSION_ID}`
    - `message_submit_keys`: non-empty ordered tokens from the adapter's
      closed, non-forcing key vocabulary (v1 tokens are exactly `ENTER` and
      `TAB`)
    - `graceful_close_text`: non-empty ordinary provider-client command
    - `graceful_close_submit_keys`: non-empty ordered tokens from the same
      closed, non-forcing key vocabulary
  - `interactive_session_support` is an explicit structural capability. It is
    never inferred from provider name, argv/stdin mode, TTY behavior,
    observation support, `session_support`, or
    `session_support.turn_boundary_resume`. Its command, graceful-close
    command, and submit sequences are separate from the v2.16 resume/steering
    surface. Unknown capability fields, unsupported schema versions, malformed
    placeholders, and forcing key/action tokens reject the template.
  - `${SESSION_ID}` is legal only inside `session_support.resume_command`, which must contain exactly one placeholder when present.
  - `turn_boundary_resume: true` is a structural capability declaration. It
    is valid only when `fresh_command` and `resume_command` are non-empty
    string lists, the resume command contains exactly one unescaped
    `${SESSION_ID}`, neither command contains an exact `--ephemeral` argument,
    and the selected metadata codec can report one stable session identity and
    a validated preterminal resume boundary. Provider name, input mode, TTY
    behavior, or session support without that declaration never implies the
    capability.
  - Native session stores (target 2.38 agent sessions). The Codex store is
    `$CODEX_HOME` (default `~/.codex`) `sessions/**/rollout-*<thread id>.jsonl`
    whose first row is `session_meta`; the Claude store is
    `$CLAUDE_CONFIG_DIR` (default `~/.claude`) `projects/**/<session id>.jsonl`.
    The orchestrator reads them (`orchestrator/providers/native_store.py`,
    selected by `session_support.metadata_mode`) to establish the head position
    (last completed turn id and its terminal line) and to bind one completed
    turn to one attempt (the user message carrying the attempt's result path);
    it never writes them, never selects a per-run home and never provisions
    credentials. A turn binds only when it is the store's head, follows the
    expected predecessor position and is the only user message carrying the
    marker. For Claude, the submitted prompt's parent must reach the expected
    predecessor final (or its admitted resume padding), or the root for a first
    turn, directly or through a chain of strictly earlier same-session,
    non-sidechain `attachment` rows with an absent `promptId`; every ancestor
    hop, including the expected predecessor, must precede its child. The
    first-turn hook-attachment chain was observed in the
    [bounded runtime smoke](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md#real-provider-smokes-tasks-1920);
    its passing resumed prompt linked directly to the previous final, so that
    evidence does not establish a resumed attachment chain. Codex completion
    is the turn's `task_complete` after exactly one `final_answer` agent
    message; Claude completion is exactly one logical final in the turn's
    lineage (every row descends from the submitted user row, same session and
    prompt, no sidechain): a `StructuredOutput` `toolEndsTurn` row with its
    matching `structured_output` attachment (observed live) or an assistant
    `stop_reason: end_turn` message, observed in the plain `stream-json`
    [mini-probe](../docs/reports/2026-10-14-claude-plain-form-mini-probe.md#adapter-follow-up).
    Split assistant rows sharing a `message.id` must form a consistent parent
    chain with the same stop reason and prompt; they collapse to their last
    row as one logical final (`02a0067b`: all three retained probe turns bind
    offline, without another paid run). Anything else, including a second
    logical final or a trailing row other than
    the synthetic resume padding, is incomplete, never guessed. A locator
    matching zero or more than one file (any `*<id>.jsonl` under the store
    counts unless its header names another session) is
    `agent_session_unavailable` at the runtime (Plan B); an open (incomplete)
    head refuses a new append. Operator limit (D1): the check-then-append
    window against a concurrent external writer (an operator resuming the
    same native session from a shell) is not closed; external advancement
    inside the window is detected at the next turn. Retention: native history
    stays in the provider default home under the provider's own retention;
    the orchestrator neither deletes nor garbage-collects it and promises no
    remote durability; the run retains only receipts and proofs. These facts
    are evidence for the memo, not authority.

  - The code-owned OMP registry family consists of public `omp`,
    `omp_unrestricted_workspace`, `omp_no_tools`, and `omp_conf`, plus internal
    `omp_conf_inference`. All five use stdin, default to
    `openai-codex/gpt-5.6-sol`, declare `omp_json_stdout` metadata for transient
    and fresh commands, and invoke OMP only through
    `python -m orchestrator.providers.omp_launch`; workflows cannot override
    the executable path, lane, approval mode, or launch environment.
  - `omp` and `omp_unrestricted_workspace` are ambient lanes for trusted
    workspaces and operator configuration. They run in the workflow workspace
    with inherited ambient profile state and have null confinement;
    `omp` selects write approval and `omp_unrestricted_workspace` selects
    `--yolo`. They are not hermetic or closed capability inventories.
  - `omp_no_tools`, `omp_conf`, and internal `omp_conf_inference` are
    profile-isolated lanes. Every attempt gets fresh HOME/XDG/temp/process-cwd
    roots, a positive child environment, descriptor-safe admitted conf bytes,
    and a code-owned Landlock ABI-3-or-newer write policy. `omp_no_tools` binds
    the packaged neutral conf and exposes no workspace context or tools;
    `omp_conf` requires the admitted `${omp_conf_root}` and exposes the
    workflow workspace as repository context; `omp_conf_inference` is reserved
    for prompt output-contract inference and is not a public author choice.
  - Profile-isolated launches require nonempty caller `HOME`, `XDG_DATA_HOME`,
    `XDG_STATE_HOME`, `XDG_CACHE_HOME`, `TMPDIR`, and an admitted `PATH`.
    These are caller roots; the adapter generates the child's fresh attempt
    roots. Credentials enter only through `OMP_AUTH_BROKER_URL` and
    `OMP_AUTH_BROKER_TOKEN`. The URL must use HTTP, a loopback IP literal
    (`127.0.0.1` or `[::1]`) and an explicit port in `1..65535`, with no
    userinfo, query or fragment; `localhost` is not admitted.
    The adapter does not start the broker. Operator setup is in the
    [OMP run prerequisites](../docs/omp_upgrade_runbook.md#run-prerequisites).
  - `omp_conf` is a trusted, credential-bearing tool lane, not a secret
    sandbox. It retains same-UID read, network, and process access;
    model-facing tools can observe the current `OMP_AUTH_BROKER_TOKEN` through
    the process environment or procfs, and assistant, tool, or session output
    may persist it. Use `omp_conf` only with trusted repository, conf, and
    model inputs. `omp_no_tools` and internal inference disable this
    model-to-tool path but are not general OS sandboxes.
  - The family is admitted only on Linux `x86_64` with AVX2 and Landlock ABI 3
    or newer, using the exact version and executable digest in
    `OmpBinaryPin`. The adapter resolves a current-user/root-owned regular
    non-symlink from `PATH`, validates version and digest, copies it by
    descriptor into a private execution root, and fails closed on any drift.
  - Ordinary calls use native `--no-session`. A call requests fresh
    publication only through the existing `provider_session` contract or the
    target-2.27 Workflow Lisp `:session-artifact` lowering. OMP journal trees
    and launch frames are bounded observations; structured result bundles and
    workflow state remain semantic authority.
  - OMP normalized output joins validated text blocks and consecutive assistant
    messages only within one response epoch. A closed non-assistant lifecycle
    arms a boundary that replaces prior output when the next assistant message
    closes; if no next assistant closes, the prior output remains. Observation
    callbacks still receive every validated assistant text fragment.
- Step usage
  - `provider: <name>` uses the template; merge `defaults` overlaid by `provider_params` (step wins).
  - `provider` may contain `${run|context|inputs|steps.*}` substitutions. The resolved provider name is validated immediately before provider template lookup and execution.
  - Provider aliases resolve in the active workflow provider namespace. Imported workflows do not inherit or merge caller provider templates; pass role choices through declared inputs and define supported aliases inside the callee.
  - v2.10 top-level provider steps may also declare `provider_session` to select either `session_support.fresh_command` or `session_support.resume_command`.
  - In this tranche, `provider_session` steps require a static provider alias because frontend-build-time session-support validation must inspect the provider template.
  - Except for `omp_json_stdout`, provider steps with `output_bundle.path` or
    `variant_output.path` receive the runtime-owned
    `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` binding for the resolved
    workspace-relative bundle target. Provider-session command selection
    preserves that binding. OMP JSON-transport children never receive the
    binding. They emit one validated final assistant JSON value, and the parent
    materializes it only into an absent leaf using descriptor-relative
    no-follow traversal and exclusive creation; an existing or
    provider-planted leaf fails closed. The [OMP decoder](../orchestrator/providers/omp_protocol.py)
    rejects JSON with more than 1,000 nested arrays and objects, including
    inside unknown events. The Python decoder can reject shallower input
    when it reaches its own recursion limit.
  - For evaluated provider calls that use file delivery (rule R2 of the
    [evaluated-execution design](../docs/design/workflow_lisp_evaluated_execution.md#94-the-request-contract))
    a provider receives `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` as the absolute,
    lexically normalized path of its attempt's `result.json`
    (`<run root>/effects/<identity digest>/attempt-N/result.json`), so the
    value names that file whatever directory the provider writes from. The
    prompt's `- path:` line is workspace-relative in the prompt the run digests
    and journals; for a call launched outside the workspace root (`:workspace`)
    the prompt sent (and `prompt.txt`) carries that same absolute path on the
    line, so no CLI resolves it against its working directory (`agy` 1.5.27
    resolved a relative one against a `:workspace` launch directory in the
    review panel's first live check); the memo `result_path`
    (run-root-relative) and the committed result locator
    `<result_root>/<result_path>` are unchanged
    ([State](state.md#memo-records)); commands, and every target through
    2.34, keep the workspace-relative spelling above. See
    [Step IO](io.md#evaluated-command-and-provider-io-target-235).
  - <a id="result-repair"></a>When evaluated provider validation reads a result file, each `\uXXXX` escape of an
    unpaired UTF-16 surrogate in it is replaced by the escape of U+FFFD, and the attempt's
    `result-repair.json` counts the replacements (`lone_surrogates_replaced`); `result.json` keeps what
    the provider wrote, and the memo's `result_digest` is that of the repaired bytes
    ([State](state.md#memo-records)).
  - For ordinary checked delivery the output-contract block states the delivery the
    runtime selected. A provider that receives `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`
    gets the file action first, pointing at the `- path:` line that names its
    attempt's result file (rendering `file/2`), followed by a nested JSON-shaped
    type notation using the result's actual keys. Compiler field aliases and
    generated JSON pointers are not displayed. Complete tagged-union
    alternatives include their shared fields; nullable values and omittable
    fields remain distinct. Constraints and JSON-encoded authored guidance
    appear at the corresponding node, with relpath guidance only at path
    nodes. The notation is explicitly a type shape, not an example result;
    it invents no field values. A provider
    bound to an `omp` template keeps the earlier rendering (`legacy`), whose text
    includes the final-assistant-text branch that transport materializes. The
    rendering an attempt used is recorded as the provider input part `delivery`
    and replayed as recorded ([State](state.md#memo-records)); historical
    `legacy` and `file/1` prompt bytes remain unchanged. Text records `text/1`
    without a result suffix. Authored prompts
    carry no delivery instructions; a `provider_result_missing` failure names
    the head of the provider's stdout in its error text
    ([design](../docs/design/provider_result_delivery.md)).
  - For v2.15 contracts, provider prompt composition renders validated
    effect-boundary `guidance`, field guidance, ordered `guidance_context`, and
    discriminant-ordered `guidance_by_variant` as data in the output-contract
    suffix. It does not render top-level workflow `result_guidance`, and no
    guidance container changes the value schema or bundle authority.
  - For a target-2.19 `Value` result, the generated contract describes one
    opaque JSON document at the direct root. It may include authored
    description and format hint, but never a `Value` example, invented fields,
    the compiler-owned `__result__` name, or a `{"value": ...}` envelope.
  - `provider_session` command selection changes only the provider command template. It preserves the applicable runtime-owned `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` binding on the prepared invocation; OMP JSON transport uses the parent-materialization exception above.
  - The v2.13 `managed_jobs` step modifier and its guard were removed on 2026-11-12 (local git tag `archive/old-ir-stack-2026-11-12`).
  - In argv mode, `${PROMPT}` is replaced by the composed prompt (see below).
  - An argv-mode call's stdin is the null device, with or without `--quiet`: it never inherits the
    orchestrator's stdin, so a launch whose stdin is an open pipe or a terminal cannot hold the call.
    With `--quiet` the call runs exactly as it streams, minus the console copy: the bytes stored in
    `stdout.txt` and `stderr.txt` and the result are the same.
  - In stdin mode, the composed prompt is piped to the child stdin; provider templates MUST NOT include `${PROMPT}`.
  - Provider prompt sources are distinct from workflow-boundary `inputs` / `outputs`, runtime dependencies (`depends_on`, `consumes`), and artifact storage / lineage (`artifacts`, `expected_outputs`, `output_bundle`, `publishes`).
  - Reusable-workflow prompt assets:
    - `input_file` stays workspace-relative and is for workspace-owned or runtime-generated prompt material.
    - `asset_file` is the workflow-source-relative prompt/template surface for bundled reusable-workflow assets.

- Workflow Lisp call-local provider policy
  - Ordinary Workflow Lisp `provider-result` may author the closed canonical
    options `model` and `effort`, plus a timeout: a positive literal, or an `Int` name or field. Target 2.23
    introduced explicit `delivery` and bounded literal
    `materialization_attempts`. Only eligible checked calls can use phased,
    two-turn or materialization options. The closed internal `provider_call_policy`
    mapping orders present keys as `model`, `effort`, `delivery`, then
    `materialization_attempts`; timeout remains the existing common
    `timeout_sec` field.
  - The timeout operand of a composed call or an agent turn is an `Int`
    literal of at least 1, or an effect-free `Int` name or field (a workflow
    input, a `let*` name, a record field, a procedure or `bind-proc`
    parameter); a phased call takes a literal only, since its deadline is read
    before its inputs. A name or field is resolved with the step's input: a
    value below 1 refuses the step before its `started` record with
    `provider_timeout_nonpositive`, launches nothing and is never clamped. The
    resolved value is part of the step's `policy` input, so a timeout that
    differs between a run and its resume diverges the step as a changed model
    does.
  - Model and effort are provider-bound. Delivery and materialization attempts
    are runtime-only call policy: they are not legal
    `call_policy_bindings`, are never merged into provider parameters, and
    never alter provider argv. Complete absence emits no policy mapping and
    preserves the provider template's existing defaults and argv behavior.
  - `ProviderTemplate.call_policy_bindings` is declarative provider data. Its
    keys are exactly `model` and `effort`, and each value must be a public
    `CallPolicyBinding(target_param: str, argv_fragment: Sequence[str] | None)`
    imported from `orchestrator.providers`. Programmatic custom templates must
    construct that dataclass; arbitrary dictionaries are invalid. Both built-in
    registry initialization and public registration run the same validation.
    The public construction contract is:
    ```python
    from orchestrator.providers import CallPolicyBinding, ProviderTemplate

    custom = ProviderTemplate(
        name="custom",
        command=["custom", "--model", "${model}"],
        call_policy_bindings={
            "model": CallPolicyBinding(target_param="model"),
        },
    )
    ```
  - `target_param` is one non-reserved bare provider-parameter identifier, not a
    `${...}` token. General command placeholder extraction continues to accept
    dotted runtime/context placeholders such as `${inputs.model}` and
    `${steps.Prepare.output}`; only `target_param` uses the separate bare-name
    validator. Targets are unique across one declaration and need not have a
    provider default.
  - Declaration validation counts unescaped placeholders after the ordinary
    command-token escape processing. A direct binding requires exactly one
    `${<target_param>}` in every applicable base, fresh-session, and
    resume-session command. A fragment binding requires zero such placeholders
    in those commands and exactly one dynamic placeholder—the matching target—in
    its ordered `argv_fragment`. Missing, duplicate, mismatched, extra, reserved,
    or non-string fragment placeholders reject registration.
  - Preparation translates provider-bound canonical values without
    substitution, then performs exactly one merge with precedence `provider
    defaults < provider_params < translated canonical overrides`. It applies
    the existing parameter substitution exactly once to that merged mapping,
    appends present fragments in canonical `model`, then `effort` order, and
    invokes the existing command builder. Runtime-only delivery values are
    consumed by the executor/coordinator before this translation and are
    excluded from it. The existing substitution owner retains
    `substitution_error`.
  - A present canonical option without a declared binding fails before process or
    session creation with exit `2` and
    `error.type: provider_call_policy_unsupported`. Its bounded context contains
    only the resolved provider identifier and canonical option; enclosing
    provider-result provenance may be retained, but policy values, prompts,
    secrets, and invented field spans may not be exposed.
  - Authored `.orc` cannot directly populate the internal step key
    `provider_call_policy` or provider-template key `call_policy_bindings`.
    Compiler lowering and validated provider externs own those surfaces.
    Lower-level Core `provider_params` behavior is unchanged.

- Shared unrestricted invocation profiles
  - `codex_unrestricted_workspace` has no defaults, uses stdin, binds
    `model -> model` and `effort -> reasoning_effort`, and has exact command
    `["codex", "exec", "--dangerously-bypass-approvals-and-sandbox",
    "--skip-git-repo-check", "--model", "${model}", "--config",
    "model_reasoning_effort=${reasoning_effort}"]`.
  - `codex_gpt55_unrestricted_workspace` uses the same stdin command and
    call-policy bindings as `codex_unrestricted_workspace`, with defaults
    `model: gpt-5.5` and `reasoning_effort: high`. Call-policy values retain
    ordinary override precedence.
  - Both declare `session_support` built from their own flags: metadata mode
    `codex_exec_jsonl_stdout`, `turn_boundary_resume: false`, fresh command
    `["codex", "exec", "--json", <the flags after "exec">]` and resume command
    `["codex", "exec", "resume", "${SESSION_ID}", "-", "--json", <the same flags>]`,
    where `-` is the prompt argument that reads stdin. Two-turn calls use them
    ([Two-turn contract delivery](#two-turn-contract-delivery)); so can agent
    turns, which have not run on these two templates against the real CLI.
  - `claude_unrestricted_workspace` has no defaults, uses stdin, binds
    `model -> model` and `effort -> effort`, and has exact command
    `["claude", "-p", "--model", "${model}", "--effort", "${effort}",
    "--permission-mode", "bypassPermissions"]`.
    It additionally declares `session_support` with metadata mode
    `claude_stream_json_stdout`, `turn_boundary_resume: false`, fresh command
    `["claude", "-p", "--output-format", "stream-json", "--verbose",
    "--model", "${model}", "--effort", "${effort}", "--permission-mode",
    "bypassPermissions"]`, and resume command `["claude", "-p", "--resume",
    "${SESSION_ID}", "--output-format", "stream-json", "--verbose", "--model",
    "${model}", "--effort", "${effort}", "--permission-mode",
    "bypassPermissions"]`. Ordinary (non-session) calls keep `command`.
  - `agy` (Google Antigravity's command-line agent) uses argv, defaults
    `model: gemini-3.8-flash` and `effort: low`, binds `model -> model` and
    `effort -> effort`, and has exact command `["agy", "--model", "${model}",
    "--effort", "${effort}", "--dangerously-skip-permissions", "-p",
    "${PROMPT}"]`. `-p` consumes the next argument as the prompt, so the
    built-in commands put every other flag before it and `-p ${PROMPT}` last
    in every variant; an `agy` error message suggests `-p=<prompt>` as an
    alternative form, which the templates do not use. The prompt cannot come
    from stdin. The model is
    the base model and the effort a separate flag: a model id with an effort
    suffix (`gemini-3.8-flash-low`) conflicts with `--effort`. It declares
    `session_support` with metadata mode `agy_stream_json_stdout`,
    `turn_boundary_resume: false`, fresh command `command` with
    `"--output-format", "stream-json"` before `-p`, and resume command the
    fresh command with `"--conversation", "${SESSION_ID}"` before `-p`. The
    bypass flag sets `agy`'s permission mode to `always-proceed`; as with the
    built-in `codex` template, use it only for trusted workflow workspaces.
    Agent turns cannot use it: there is no native-store adapter for `agy`
    conversations, and no `interactive_session_support`.
  - Built-in `agy` calls remove `GEMINI_API_KEY`, `GOOGLE_API_KEY`,
    `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE`,
    `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_CLOUD_PROJECT` and
    `GOOGLE_CLOUD_LOCATION` from the child environment, after the parent
    environment, step `env` and secrets are composed, on the plain, metered,
    session fresh and session resume launches alike, so that an API key or
    cloud credential in the parent environment is not handed to `agy`. This
    does not decide which credential `agy` then uses: file-based credentials
    (an `application_default_credentials.json`, `.env` files in the
    workspace) and whatever `agy`'s own settings select are not controlled.
    The command's first token stays `agy`. A workflow that wants key-based
    access declares its own template, which passes its environment
    unchanged.
  - These profiles are generic provider data. Their presence does not prove
    workflow-family parity or promotion eligibility.

- Provider-phase isolation policy (versioned contract; runtime integration pending)
  - `provider_phase_isolation.v1` is an external runtime-owned JSON policy,
    not provider-template data or authored workflow data. Its closed top-level
    fields are `schema_version`, `mode`, `backend`, `session_mode`,
    `workspace`, `provider_environment`, `process_environment`,
    `result_bundle`, `shared_network_review`, and `history_retrieval`; unknown
    fields and versions are rejected recursively.
  - V1 accepts only `mode: required`, `backend: bubblewrap.v1`, and
    `session_mode: fresh_only`. Candidate access is `read_write` while the
    runtime-owned `.orchestrate` subtree is masked. The selected provider
    environment is a sealed, digest-verified rootfs snapshot with a distinct
    absolute provider-visible build prefix; ambient host roots and mutable
    controller toolchains are not substitutes.
  - `provider_environment_manifest.v1` is the closed identity of that rootfs.
    It records the provider prefix, the root row, and every descendant in
    canonical UTF-8 path order. Rows bind kind, normalized read-only mode,
    provider-visible `uid: 0`/`gid: 0`, fixed zero timestamps, and either file
    size/content digest or original safe symlink text. Its canonical SHA-256 is
    the `provider_environment.digest`; it is distinct from the whole isolation
    policy digest.
  - Runtime snapshots are fresh, run-owned publications at exactly
    `provider_environment_snapshots/<provider_environment.digest>/rootfs`.
    Assembly copies from a descriptor-pinned admitted source into private
    staging, normalizes and durably verifies every inode, publishes
    atomically, and launches only from the pinned published root descriptor.
    Source mutation after publication cannot change the snapshot identity;
    mutation, metadata drift, an existing digest authority, or inability to
    preserve the fixed timestamp contract fails closed.
  - `bubblewrap.v1` launches directly as the unprivileged controller user; it
    must not depend on per-run `sudo`, `pkexec`, privileged `setpriv`, a
    set-id group-clearing helper, or a capability-bearing broker. Retained
    supplementary groups are not assumed harmless merely because the child
    renders them as the overflow GID: host-relative observation must bind the
    final child's underlying group multiset to the controller's prelaunch
    multiset, while the inner shim validates one-row maps,
    `setgroups: deny`, all-zero real/effective/saved/filesystem UID/GID
    columns, and primary/overflow-only normalized counts before reading
    credentials. The live overflow GID must be nonzero and distinct from
    provider primary GID `0`; otherwise the backend is unavailable. The
    positive mount allowlist, controller ownership
    of writable host-backed projections, and final `{0,1,2}` descriptor set
    are the actual no-additional-object-authority proof. Any mismatch or
    unsupported proc/user-namespace behavior fails closed.
  - Bubblewrap's reported child PID is identity input, not proof that the shim
    reached its final boundary. The shim emits one fixed readiness byte on a
    setup-only descriptor after inner validation and before reading credential
    fd 3. The controller releases no credential byte until it has both that
    signal and a pidfd/proc-start-bound host observation that passes the exact
    map, `setgroups`, and group-multiset checks. The readiness descriptor is
    then closed and cannot survive provider exec; any race, mismatch, malformed
    signal, or changed child identity fails closed.
  - The snapshot assembler reserves
    `<provider_prefix>/libexec/provider-launch-shim-v1.py` for the
    runtime-packaged shim. Its source bytes must match an independently pinned
    reviewed digest. Strict launch admission additionally requires the reviewed
    fixed `<provider_prefix>/bin/python -I -S` bootstrap and its manifest-backed
    interpreter, ELF loader/library, Python import, and startup configuration
    closure. Provider entrypoints receive the same non-executing shebang/ELF
    closure validation before launch; discovery never runs `ldd` or executes
    the target in the controller namespace.
  - This policy has no optional or unrestricted mode. Today, omitting it
    preserves the host launcher's environment inheritance. Under the staged
    [access decision](#provider-access-decision), omission cannot authorize
    that launcher. A required policy whose environment, backend or requested
    capability cannot be enforced must stop execution before launch.
  - Direct provider credentials are exactly the intersection of
    `process_environment.credential_env` and the provider step's declared
    `secrets`. A policy-listed name that the step did not declare is not
    granted. A declared name outside the policy or absent from the controller
    environment fails before launch. Authored provider `env` is unsupported in
    v1 apart from runtime-owned bindings.
  - `history_retrieval` represents provider API transport separately from
    remote Git, browser, source-search, and repository-fetch retrieval. V1
    allows provider transport and requests denial of all four retrieval
    channels; `eligibility_requirement` is `classify` or `require_causal`.
    `shared_network_review` binds an absolute controller-private inventory
    path, its canonical SHA-256 identity, and the sole v1 decision
    `accept_unlisted_reachability`.
  - Built-in provider bypass flags do not establish this boundary. A copied
    workspace likewise remains only an orchestrator-managed validation and
    promotion boundary, not an OS sandbox.
  - This section defines the staged policy contract only. The policy loader and
    schema do not make provider execution isolated; the feature must not be
    described as available until the launcher, state, CLI, resume, and
    attestation integration gates land.

- Run-ref confined provider transport (target 2.38; public admission closed)
  - The following is the qualification and admission contract for confined
    providers. Private ledger/core/per-leaf Holder transport implementation
    does not authorize public provider dispatch or qualify real authentication
    and upstream TLS. Command-only confinement is separately admitted. Authority:
    [run-ref confined child environments](../docs/design/workflow_lisp_run_ref_expression_environments.md#isolation-credentials-and-resource-contract)
    (D7, F4 gate); the outer boundary is
    [`run_ref_confinement.v1`](security.md).
  - When separately qualified and admitted, a confined child permits only
    portable provider calls; sessions, context capture and Agent allocation/turns
    refuse at compile time. An interrupted tool-enabled
    attempt takes the evaluated at-least-once rerun in the same clone; no
    agent-session authority applies.
  - Provider processes run as leaves inside the child's holder sandbox, from
    profile-specific template variants over image executable pins with
    base-URL and configuration injection. Host templates, host binaries and
    an authenticated host SDK process are not alternatives, and CLI approval
    bypass flags are not isolation.
  - The provider environment is a per-attempt overlay, not a copy of the
    controller environment, with telemetry and non-model traffic disabled.
    The capability-bearing overlay/script is ephemeral and injected only after
    retained configuration/prompt inputs have been constructed and the binding
    acknowledged. Never persist the prepared request, capability/hash, injected
    env/argv or private channel transcript as configuration/control/evidence.
    Runtime diagnostics use closed categories before persistence, including
    errors triggered by arbitrary guest names/targets. Guest content can retain
    literal or encoded copies only as inert data after revocation, under
    [Security](security.md#confined-capability-retention-and-transport-teardown)
    and ordinary IO; this is no general secret-removal promise or relaxation for
    upstream bearers, authfiles, permanent credentials or native RPC.
    `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` takes the guest spelling of
    [IO](io.md#run-ref-confined-child-io-target-238). Each provider
    timeout is clamped at dispatch to the remaining child wall budget.
  - `:model-only` traffic reaches the model only through the qualified inference
    gateway and per-leaf relay of the security profile. The selected Codex
    managed ChatGPT route uses the private per-leaf native auth owner of D7;
    every acquisition checks the visit's initial account/origin/routing binding.
    First inference 401, invalid native acquisition and partial-stream failure
    terminate without replay. The gateway exposes no app-server RPC to the
    guest, and native authentication does not permit host provider execution.
    Enforce request/byte/wall controls and refuse installation-required token
    or cost ceilings without endpoint enforcement evidence; incomplete usage
    or cost stays UNKNOWN. Qualification is transport-specific and does not
    qualify Claude or an API-key route by analogy.
  - The private native auth owner persists across requests of one provider leaf.
    It is closed and reaped, with its gateway, before post-leaf quiescence,
    result import, checkpoint or publication of guest output. Every public
    caller must irreversibly revoke the capability, close/reap owned transport,
    prove quiescence and verify private-script retirement before those boundaries
    or successful leaf return; no active guest-output tee may persist it early.
    A teardown failure blocks publication. A later leaf or recovered owner
    revalidates the visit's original account/origin/routing binding and consumes a new durable
    request reservation before native startup. Startup and normal native refresh
    consume the existing child allowance. No owner is created per request.
    The gateway and owner execute in the existing `host` containment slot;
    result import/checkpoint requires both host and leaf slots empty. The
    [parent ledger](state.md#confined-provider-capacity-and-binding), not the
    gateway, owns effective request/byte policy, conservative reservations and
    initial binding. Exact durable acknowledgement precedes startup and binding
    acknowledgement precedes capability/release; no old permit is reused across
    recovery or K4. The leaf's single BOOTTIME deadline includes these waits,
    startup and native preflight. Independent cancellation remains active while
    the lifecycle waits for persistence/ack; a late ack cannot revive the leaf.
    A revoked private script may remain pending validated retirement during a
    blocked ACK or controller loss; recovery retires it before further effects.
    A capability copied from retained guest data never authorizes this leaf or
    supplies its new grant; recovery requires a fresh capability/incarnation.
  - Until transport qualification and public admission, a confined provider
    site refuses with `run_ref_provider_transport_unavailable` before run-state
    creation or holder launch. The selected native Codex route reuses managed
    ChatGPT login (`authMethod=chatgpt`); it requires no API key. Native managed
    policy must satisfy D7's preventive effective-configuration checks; accepted
    local overrides or successful synthetic fixtures alone do not establish that.
    The [plan](../docs/plans/2026-10-14-run-ref-expression-environments-plan.md#task-10-provider-transport)
    owns the remaining qualification evidence and blocking disposition.

- Managed provider job policy JSON (v2.13): removed on 2026-11-12 with `orchestrator/managed_jobs/`,
  which read it; no `.orc` form or provider template reaches it. The local git tag
  `archive/old-ir-stack-2026-11-12` holds the code.

- Prompt composition
  - For evaluated inline prompts, render the template and its declared fills.
    Text retains ordinary inputs, documents, authorized context and policy
    without any result suffix or correction turn. The following file and
    bundle rules apply where the call uses those channels.
  - Read exactly one base prompt source:
    - `input_file` literally from WORKSPACE for workspace-owned or runtime-generated prompt material, or
    - `asset_file` literally from the directory containing the authored workflow file for bundled reusable-workflow assets.
    - A declared source that is missing or cannot be read (a directory, no permission) fails the step before `started` with `input_file_read_failed` or `asset_file_read_failed`, naming the path; no provider is launched. An empty file is a valid, empty prompt source. A plain `run` refuses an `asset_file` that a provider site uses and that is missing or not a file at launch, before any call, with `prompt_asset_missing` ([CLI, "Extern targets"](cli.md#evaluated-execution-target-235)); `asset_file_read_failed` applies to an asset that becomes unreadable after the launch (and on `resume`, which does not repeat the launch check).
    - A step committed while its prompt file was absent (possible only in runs recorded before this rule) is refused by `resume` with `effect_input_diverged` whether or not the file exists now; `invalidate` that step, create the file (an empty file is a valid prompt), then `resume`.
  - `asset_depends_on` source assets are injected in-memory as deterministic content blocks in declared order.
  - Apply workspace dependency injection in-memory if `depends_on.inject` is enabled (see `dependencies.md`).
  - For `version: "1.2"` provider steps with `consumes`, inject a deterministic `Consumed Artifacts` block by default using resolved consume values from preflight (not prompt-authored paths).
    - Disable with `inject_consumes: false`.
    - Position with `consumes_injection_position: prepend|append` (default `prepend`).
    - Limit scope with `prompt_consumes: [artifact_name, ...]` to inject only selected consumed artifacts.
    - `prompt_consumes: []` suppresses the consumed-artifacts block entirely.
    - Each selected `consumes[*]` row may also declare `prompt.mode: content|reference|none` plus additive prompt guidance (`label`, `description`, `format_hint`, `example`, `role`).
    - Omitted `prompt.mode` defaults to `content`. Nested `prompt.*` guidance overrides row-level `description`, `format_hint`, and `example` when both are present.
    - `content` preserves ordinary consumed-artifact prompt rendering for the selected resolved value.
    - `reference` renders deterministic metadata only (`mode: reference`, artifact identity, optional label/role/guidance, and the resolved value/path). It must not read or embed relpath target body content in the candidate prompt.
    - `none` suppresses only candidate-prompt text for that consume row. It does not change consume selection, lineage, freshness, resolved values, or `consume_bundle`.
    - If every selected consume row resolves to `mode: none`, omit the consumed-artifacts block entirely.
    - Footer text depends on the rendered row mix:
      - content-only rows: use the consumed artifacts as prompt context
      - reference-only rows: open referenced artifacts only when needed
      - mixed content/reference rows: use embedded content as context and open references only when needed
    - Scalar values render directly; list/map consume values render as deterministic JSON text. Prompt rendering is a view over resolved consume values, not semantic authority.
    - These annotations and render modes are prompt guidance only and do not change runtime consume enforcement semantics.
    - v2.10 resume steps reserve the `session_id_from` consume for runtime `${SESSION_ID}` binding; that consume is excluded from prompt injection and `consume_bundle`.
  - If the step defines `expected_outputs`, `output_bundle`, or
    `variant_output` and `inject_output_contract` is not `false`, append the
    deterministic contract suffixes describing required artifacts (`name`,
    `path`, `type`, optional constraints) and/or the required JSON bundle
    (`path`, field types and optional constraints). Historical `legacy` and
    `file/1` renderings display `fields[*].json_pointer`; ordinary evaluated
    `file/2` uses those pointers internally to show actual nested keys and
    their annotations. An admitted target-2.21 pair renders exactly two blocks in
    fixed `expected_outputs`-then-structured-contract order; a single contract
    continues to render one block.
    - An `output_bundle` whose sole field uses `json_pointer: ""` (a direct
      root value) renders a "write one JSON value" suffix describing the root
      type and its resolved path, not an object/`fields:` list — the prompt
      never claims a JSON object for a scalar/enum/relpath/optional/list/map
      root result, and never names or requests the compiler-owned `__result__`
      field key.
    - Nested record and union structure renders whether or not the step
      captures provider context. A record or union inside a `list`,
      `optional` or `map`, at any depth, in bundle fields, a direct root value
      or variant fields, shows its `fields`, or its `discriminant` and
      `variants` with their fields. The nominal `record_name` and `union_name`
      render only with `provider_context.capture: portable`. Such schemas
      exist only from target 2.25.
    - At v2.19, the same direct-root rendering applies to `type: value`
      regardless of whether the attempt returns `null`, a scalar, a list, or
      an object. The renderer does not infer or advertise a narrower schema
      from an example payload.
    - `expected_outputs.path`, `output_bundle.path`, and `variant_output.path` entries in this suffix are rendered after applying the same runtime variable substitution used for output-contract validation, so provider prompts show workspace-relative concrete paths rather than unresolved `${...}` templates.
    - Optional `expected_outputs` guidance annotations (`description`, `format_hint`, `example`) are included in this suffix when present.
    - These annotations and rendered concrete paths are prompt guidance only. Prompt text does not replace the applicable runtime-owned `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` binding, or the OMP parent-materialization exception above, and does not change runtime contract validation semantics.
  - Do not modify files on disk; only the composed prompt is delivered to the provider.

- Workflow Lisp typed provider inputs
  - Every supported scalar, record, relpath, target-2.19 exact `Value`, or
    recursively renderer-admitted `List[T]` binding declared in
    `provider-result :inputs` lowers to one typed prompt-input row, including
    calls with no census, family-profile, or route metadata.
  - Static structural type/kind selects exactly one registered default
    renderer: canonical JSON for supported scalars, records, opaque `Value`,
    and recursively renderer-admitted `List[T]`; POSIX path-line rendering for
    relpaths. Rendering a `Value` preserves its JSON shape without granting
    field or collection semantics. Missing, unknown, shape-incompatible, or
    ambiguous selection fails before provider launch.
  - Ordinary calls lower each binding with a registered implicit default.
    Unsupported bindings do not acquire a renderer or prompt visibility merely
    because a supported binding is adjacent; they require a separately
    implemented checked route.
  - A phase lowering that owns a whole-input materialization fallback selects
    that fallback atomically when any binding lacks an implicit default. It
    never lets a supported typed subset suppress materialization of the
    unsupported remainder. A phase-derived lowering that has lost that fallback
    fails before provider launch instead of emitting a partial set.
  - Runtime resolves each lowered binding once and requires a one-to-one
    correspondence among lowered rows, resolved values, rendered blocks, and
    structured evidence. Missing values or evidence mismatches fail before
    invocation preparation.
  - Rendering is ephemeral and allocates no bridge or view file. Typed state
    remains semantic authority; rendered bytes and evidence never become
    provider-result, routing, checkpoint, or resume authority.
  - Root and nested provider calls use the same prompt-composition owner.
    `:prompt-dependencies` remains the separate mechanism for injecting a
    relpath target's contents.

- Workflow Lisp portable provider context (target 2.31)
  - An ordinary
    `provider-result` may take `:context <Context expression>` and may select
    `:capture-context :portable`. `Context` is the fixed closed
    `portable-context.v1` record, and `Contextual[T]` is its ordinary record
    wrapper `{result: T, context: Context}`. Without capture a call returns
    its model result `T`; capture changes its expression result to
    `Contextual[T]`. The model return declaration still describes `T`, never
    the wrapper.
  - The compiler owns the closed `provider_context` configuration:
    `input?: {ref: String}`, `capture?: "portable"`, and
    `result_descriptor?: <normalized descriptor for T>`. At least one of
    input or capture is required; capture requires exactly the descriptor for
    its model result. The runtime resolves the scoped input reference and
    validates the complete fixed Context value before preparation. Computed
    Context values use the existing typed pure projection; no ambient context,
    source carrier, or context-specific reference syntax exists.
  - Context input starts a fresh ordinary provider call. It is quoted history
    data inserted by the ordinary prompt-composition owner before identity is
    sealed; the current task, tools, and output contract remain authoritative.
    Recorded commands are evidence, never requests to run them. Binding is not
    native session resume, mutable-session sharing, or a claim to reproduce
    hidden provider state. Reusing a Context creates fresh independent calls.
  - Capture/input are rejected for native representation selection and for
    phased, peer, supervised, adjudicated, or unsupported-adapter calls.
    Capture also rejects simultaneous `:session-artifact` publication. Omitted
    context fields preserve the existing call shape and behavior.
  - The first supported codec is the settled `codex exec --json` transport for
    Codex 0.155.1. It exposes only the supplied TASK, completed ASSISTANT text,
    completed COMMAND exchanges (start/completion positions, command, final
    output, and exit code), and terminal FILE_CHANGE metadata (completion
    position, item ID, `completed`/`failed` status, and ordered `add`/
    `delete`/`update` path rows). A FILE_CHANGE start or update must be
    `in_progress` and is lifecycle-validated then collapsed; a completion-only
    terminal item remains valid. Patch bytes, file contents, and filesystem
    state are not captured.
  - Coverage explicitly omits reasoning. A context containing FILE_CHANGE
    records `codex-file-change-metadata-only`: terminal metadata is retained
    while start/update transport and unavailable patch data are not. Unknown
    envelopes or item kinds, malformed/conflicting/incomplete lifecycles, and
    every other transport or adapter fail closed; no opaque payload fallback or
    general provider portability is implied.

- Workflow Lisp provider prompt dependencies
  - `provider-result :prompt-dependencies (:required ... :optional ...)` contributes typed required and optional exact workspace `relpath` operands to the ordinary workspace-dependency composition stage. Position defaults to `prepend`; `append` is the only alternative; an optional instruction is literal text and never provider-parameter substitution.
  - The composition pipeline first builds the base prompt plus source-relative `asset_depends_on`, applies the per-attempt dependency block at its declared position, then applies typed prompt inputs, consumed-artifact injection under its own position policy, and the output-contract suffix. Pipeline order does not override a stage's explicit prepend/append policy.
  - Ordinary provider execution uses one snapshot/render owner (the adjudicated executor that shared it was removed on 2026-11-12). Each relevant attempt receives exactly one immutable dependency snapshot shared by rendering and prompt finalization; no stage reopens a dependency. Each retry takes a fresh snapshot before provider preparation.
  - The completed provider result and its lexical checkpoint include the compiled dependency contract. Compatible completed-result reuse returns the committed structured result without reopening current dependency files. A pending or failed provider boundary takes a new snapshot for its new attempt.
  - The exact UTF-8 dependency block is limited to `262144` bytes as specified by `dependencies.md`; truncation is deterministic and explicit.
  - Prompt-dependency evidence is narrower than snapshot/render reuse: only an ordinary typed Workflow Lisp attempt carrying the validated compiler contract derives Workflow Lisp prompt-dependency evidence. Adjudicated paths without that ordinary typed carrier emit no such evidence; their existing debug/state output is separate. Historical YAML content-injection behavior remains comparison evidence only and is not reachable through fresh workflow execution.

- Workflow Lisp prompt fragments (target 2.20)
  - `defprompt` is a compile-time module declaration, not a runtime value,
    `ProcRef`, provider, or general callable. It may be used only as one direct,
    fully applied named application or through a specialized prompt parameter.
  - The declaration owns one closed set of `doc`, `text`, `value`, and `path`
    fills and chooses [result delivery](dsl.md#ordinary-provider-and-agent-results).
    A fragment-backed call must not
    also declare `:inputs`, `:prompt-dependencies`, or `:returns`. Existing
    extern-backed provider calls are unchanged.
  - The runtime renders `text` as raw UTF-8, selects the unique registered
    canonical-JSON renderer for supported `value` slots, and selects the
    existing POSIX path-line renderer for `path` slots. Target 2.20 admits
    recursive `List[T]` canonical JSON only when `T` is already in the closed
    supported fragment renderer set. Missing, incompatible, unsupported, or
    ambiguous renderer selection fails before provider launch.
  - `doc` fills lower to one required, fixed-`prepend` dependency contract with
    origin `workflow_lisp_prompt_fragment`; they do not render through template
    placeholders. The fragment base then reuses the ordinary dependency,
    consumed-artifact, output-contract, and provider-transport composition
    owners. Checked file delivery appends the contract exactly once and
    validates the bundle. Text adds no contract. The memo owns the result.
  - On the historical flat route the compiler carried one closed `CompilerPromptFragmentContract` and one
    `compiled_prompt_fragment_identity.v1` SHA-256 identity through Semantic
    and Executable IR (the flat route's carriers; their code was removed on
    2026-11-12, local git tag `archive/old-ir-stack-2026-11-12`). The attempt publishes
    `workflow_prompt_fragment_snapshot.functional.v1` as
    `record_kind: prompt_snapshot` through the schema-2.1 attempt allocator.
    The fragment-contract, Semantic, Executable, and attempt identities must be
    present, well formed, and byte-equal before provider preparation.
  - Prompt snapshot records and indexes are non-authoritative evidence.
    Compatible completed-result reuse follows the existing program,
    checkpoint, bound-input, and completed-boundary guards and does not read
    evidence or execute the provider again. A changed fragment identity is
    ordinary program drift.

- Workflow Lisp prompt output positions (target 2.21)
  - `(slot-name :path :out [PathType])` retains ordinary POSIX path-line
    rendering and additionally projects one compiler-owned required UTF-8
    `expected_outputs` row from the same normalized slot and fill. The
    rendered path and resolved validation destination must be equal.
  - Before provider launch, the runtime resolves every output-position and
    structured-bundle destination, rejects duplicate artifact names,
    pairwise output-position aliases, and output-position/bundle aliases, and
    ensures no authored or provider environment can replace the runtime-owned
    bundle destination.
  - Prompt composition appends exactly one output-position block followed by
    exactly one structured-result block. The declared file and bundle paths
    remain semantic authority; provider prose and stdout do not.
  - Successful provider execution validates in the same
    output-position-then-structured-result order. Neither artifact mapping is
    published unless both contracts validate, after which their disjoint maps
    merge once into ordinary step artifacts.
  - Q2 applications carry `compiled_prompt_fragment_identity.v2` and
    `compiler_prompt_fragment_contract.v2`; every ordered
    `output_positions[*].expected_output` object must equal the corresponding
    executable provider-configuration `expected_outputs` row.
    Q1-only applications retain exact v1 bytes and behavior at targets 2.20
    and 2.21.

- Workflow Lisp prompt-attempt identity and diagnostics (target 2.22)
  - The surface is limited to a direct fragment-backed `provider-result`.
    It adds no authored prompt syntax, coordinated-provider support, or
    identity for arbitrary provider calls.
  - The unchanged compiled fragment identity is the `fragment_program` role.
    Four additional closed roles identify declaration-ordered resolved
    bindings (`resolved_bindings`), exact shown dependency material
    (`injected_dependencies`), exact runtime contribution segments
    (`runtime_contributions`), and the effective prepared provider policy
    (`provider_policy`). The record also seals the exact prepared final-prompt
    bytes and the five-role composition.
  - Provider policy is projected from the exact prepared invocation as
    provider name, canonical model/effort, timeout, and input mode. It is
    never parsed from argv and contains no command or environment values.
  - Target 2.22 renders fragment and contribution owners once, successfully
    prepares the invocation, validates/seals
    `workflow_prompt_fragment_snapshot.functional.v2`, publishes it through
    the ordinary attempt allocator, and only then launches the provider.
    Preparation or publication failure launches no provider.
  - The fixed drift order is `instruction_drift`, `input_drift`,
    `dependency_content_drift`, `runtime_prelude_drift`, then
    `provider_policy_drift`; equality emits
    `prompt_context_unchanged`. Equal role digests with unequal final-prompt
    digests fail closed as `prompt_identity_composition_mismatch`.
  - Records and comparisons are content-free provenance only. They do not
    select providers, settle attempts, validate business results, or
    participate in checkpoint/resume compatibility. Targets 2.20 and 2.21
    preserve their existing invocation and functional-v1 evidence bytes.

- Workflow Lisp ordinary identity-v1 judgment association
  - A provider call is eligible for the generic attempt/result association if
    and only if all of these structural conditions hold:
    - it is a direct fragment-backed provider call with a compiled fragment
      contract;
    - its effective delivery is ordinary composed delivery: omitted on the
      pre-2.23 surface or exact `:delivery :composed`, never phased;
    - its compiled carrier is exact
      `workflow_prompt_attempt_identity.v1`;
    - its published evidence is exact
      `workflow_prompt_fragment_snapshot.functional.v2` and embeds that same
      identity-v1 schema;
    - it has one root-owned provider-attempt scope and one unique immutable Q3
      evidence record at that scope and ordinal's deterministic path; and
    - it has one validated committed provider result after the unchanged Q2
      output-position and structured-result validation in `io.md`.
    Target version, workflow/module/provider/step/family names, result type,
    and field spelling never establish eligibility. Unknown delivery,
    identity, or evidence versions are ineligible rather than inferred.
  - One eligible committed result receives one association with the exact
    successful attempt ordinal and that ordinal's exact validated Q3 record.
    Every attempted launch retains its ordinary Q3 evidence, but a
    failed-then-successful retry binds only the successful attempt ordinal.
    The runtime never selects the newest, last allocated, or
    successful-looking attempt by proximity.
  - A target-2.23 phased call carries
    `workflow_prompt_attempt_identity.v2` and
    `workflow_prompt_fragment_snapshot.functional.v3`; it is Q4-ineligible
    before locator construction, receives no association, and does not later
    appear as a missing-binding judgment row. A target-2.23 explicit composed
    call remains eligible only when it satisfies the complete identity-v1 and
    functional-v2 predicate above.

- Workflow Lisp phased contract delivery (target 2.23)
  - Omitted delivery and explicit composed delivery use the ordinary composed
    provider path and never construct the phased coordinator. Explicit phased
    delivery requires the exact structural
    `interactive_terminal_turn_queue.v1` capability; capability absence,
    malformed capability, or runtime drift fails closed with no composed
    fallback.
  - One `timeout_sec` owns the whole attempt deadline. The coordinator shortens
    each adapter or local operation to the remaining budget and does not
    authorize a later action or commit after an operation crosses that
    deadline.
  - The compiler/runtime composes canonical `C` once. It delivers exact prefix
    `T1` as task ordinal zero, then the separator-inclusive suffix `T2` as
    materialization ordinal/submission one, with `T1 || T2 == C`. A retry keeps
    `T2` byte-identical, adds separately accounted diagnostic framing, and uses
    submission two or three. Protocol, submit, and diagnostic frames are
    outside `C`. One provider-attempt ordinal, one provider process, and one
    task delivery own the complete sequence.
  - Before launch, every bound candidate path must be distinct and absent. The
    provider receives an opaque attempt-bound submit binding and a content-free,
    argument-free submit signal. Binding and endpoint-locator derivation is
    inert; actual endpoint allocation/bind begins only after successful
    provider start.
  - On each accepted submit the runtime snapshots candidate bytes, validates
    output-position files first and the structured result second, and publishes
    neither surface. An invalid candidate records a complete content-free
    manifest and resets every bound path to exact absence before a permitted
    retry. A valid candidate is frozen; no further submit can replace it.
  - Success first durably records close intent, then resolves and flushes the
    active submit request's exact `accepted_closing` receipt before offering
    any close bytes. Receipt-flush failure terminalizes without calling
    `offer_close`. Only after a successful flush does the runtime offer and
    durably record natural close, disable and drain ingress, close and join the
    endpoint, validate natural zero-exit provider shutdown, publish terminal
    evidence, restore and verify the frozen candidate, and perform one guarded
    atomic state commit. Only validated output files and the structured bundle
    become workflow authority. Provider stdout, submit receipts, protocol
    frames, phase ledgers, reports, and provisional files are
    non-authoritative.
  - Failed start uses the closed `InteractiveTerminalStartOutcome` and
    handle-free `NoBackendAllocationProof|PhasedFailedCleanupEvidence`
    projection. A later abort still returns the unchanged target-2.17
    handle-bound proof; exact active-handle identity is validated before its
    content-free projection. Missing or mismatched proof identity fails closed.
  - Every failure follows the closed T0–T4 terminal grammar. An allocated
    endpoint has at most one ingress start and one finished-or-failed outcome;
    every pre-natural-proof path has exactly one cleanup outcome overall.
    Receipt of a validated natural proof moves the attempt to
    `JOINED_PENDING_COMMIT`; later evidence, restoration, verification, or
    state-commit failure never aborts the now-terminal provider.

- Workflow Lisp live-provider supervision (v2.16)
  - `with-live-providers` is a `.orc`-only form with exactly two bindings and
    exactly one `:observes` edge. The observer is the supervisor and its peer
    is the worker.
  - Each member is either a direct `provider-result` expression or a direct
    call to a recursively inline-normalizable `defproc :lowering inline`.
    After specialization and inline expansion, each member must contain
    exactly one unconditional provider perform followed by a pure result
    projection. Branches, loops, residual calls, private workflow boundaries,
    additional effects, and multiple provider performs are rejected.
  - The worker may return any transportable type. The supervisor returns the
    reserved compiler-owned `ProviderSteeringDirective`, whose only accepted
    wire objects are exactly `{"variant":"CONTINUE"}` and
    `{"variant":"STEER","guidance":<non-empty string>}`. Unknown fields,
    missing or cross-variant fields, and empty guidance are rejected.
  - The settlement body is pure over the two validated member values, and the
    form returns that body's type.
  - **Executor removed 2026-11-11.** The runtime that executed this form
    (the `provider_supervision.v1` executable node, its coordinator, state and
    observation injection) was deleted; its packages are kept at git tag
    `archive/dead-executors-2026-11-11`, and the last tree with the whole runtime,
    including the step-executor bindings that hosted it, is commit `08cdd59b`.
    The frontend still parses, checks and elaborates the form, and the closed build refuses it with
    `[closed_program_gap]` wherever the selected entry reaches it. Future
    direction: [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

- Workflow Lisp live-provider peer groups (v2.17)
  - `with-live-provider-peers` is a `.orc`-only form with a literal,
    authored-order list of two through eight uniquely named members. Each
    member is a direct `provider-result` or a direct call that recursively
    specializes through `defproc :lowering inline` to exactly one
    unconditional provider perform followed by a pure projection. Sibling
    results, branches, loops, residual calls, and additional member effects
    are rejected.
  - Every member result may be any transportable type. The settlement body is
    pure, may read exactly the complete member-result environment, and must
    produce a transportable value.
  - **Executor removed 2026-11-11.** The runtime that executed this form
    (the `provider_peer_group.v1` executable node, its coordinator, state and
    the member commands `peer-ready`, `peer-send`, `peer-ack` and
    `peer-finish`) was deleted; its packages are kept at git tag
    `archive/dead-executors-2026-11-11`, and the last tree with the whole runtime,
    including the step-executor bindings that hosted it, is commit `08cdd59b`.
    The frontend still parses, checks and elaborates the form, and the closed build refuses it with
    `[closed_program_gap]` wherever the selected entry reaches it. Future
    direction: [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

- Adjudicated provider prompt and evaluator delivery (v2.11)
  - The adjudicated-provider executor and its evaluator delivery were removed on 2026-11-12
    (packages kept at git tag `archive/dead-executors-2026-11-11`; the whole runtime: commit
    `08cdd59b`). See the [salvage record](../docs/design/trial_and_adjudication_salvage.md).

- Workflow Lisp trial evaluator delivery (target 2.25)
  - The trial executor and its evaluator delivery were removed on 2026-11-12 (packages kept at
    git tag `archive/dead-executors-2026-11-11`; the whole runtime: commit `08cdd59b`). See the
    [salvage record](../docs/design/trial_and_adjudication_salvage.md).

- Reusable-call provider boundary
  - `asset_file` and `asset_depends_on` resolve relative to the authored workflow file and must stay within that workflow source tree.
  - `input_file` and plain `depends_on` remain workspace-relative, even under `call`.
  - Imported workflows bring private `providers` namespaces; caller/callee provider-template name collisions do not merge unless a later contract adds explicit binding rules.
  - The first `call` tranche is inline and non-isolating: provider child processes may still perform undeclared filesystem reads/writes permitted by the OS.
  - Caller and callee are expected to use the same DSL version in the first tranche.

- Placeholder and parameter substitution
  - Substitution pipeline:
    1) Compose prompt from the selected base prompt source plus any source/workspace dependency injection.
    2) Translate any compiler-owned canonical call policy declaratively, without substitution.
    3) Merge `providers.<name>.defaults`, then `step.provider_params`, then translated canonical overrides (rightmost wins).
    4) Substitute inside the one merged parameter mapping exactly once (strings only; recursively visit arrays/objects; non-strings unchanged).
    5) Select the command variant and append any present canonical fragments in `model`, then `effort` order.
    6) Protect each selected command-template token with the provider command escape processing before any placeholder scan: escaped `$$` and `$${...}` become protected literal tokens rather than substitution candidates.
    7) Extract only unescaped placeholders from that protected representation. Provider declaration validation uses this same extraction to enforce exact binding consumption. Invocation substitutes the command template once: `${SESSION_ID}` only for a resume command, merged `${<provider_param>}` and `${run|context|loop|steps.*}` values, then literal `${PROMPT}` delivery in argv mode after other substitutions so prompt content is not rescanned.
    8) Restore the protected escaped dollar and braced-dollar literals only after command-template substitution. Any unresolved unescaped `${...}` fails validation (exit 2) and records bounded `error.context.missing_placeholders` (bare keys); `${PROMPT}` in stdin mode records `invalid_prompt_placeholder`.

- Exit codes
  - 0 = success
  - 1 = retryable API error
  - 2 = invalid input (non-retryable)
  - 124 = timeout (retryable unless a stronger boundary failure prohibits it)

- Arg length guidance
  - Large prompts or content injection may exceed argv limits; prefer `input_mode: 'stdin'` for such cases.
  - The orchestrator does not auto-fallback; input mode is explicit per template.

- Timeouts
  - When `timeout_sec` is set, the orchestrator enforces its deadline and
    records exit code `124` and timeout context. The invocation's group
    receives graceful termination followed by hard-kill escalation after a
    short grace period.
  - Every invocation owns a new session/process group: plain (streaming,
    `--quiet` and observed), metered, session-enabled and controlled calls
    alike. `ProviderInvocation.terminate_process_tree` is retained in the
    prepared invocation's shape and no longer selects anything. Cleanup never
    signals the caller's inherited group.
  - A process group of its own is not reached by the terminal's SIGINT or
    SIGHUP, so the run forwards them. While an evaluated run executes on the
    process's main thread (`execute_pure_run`), the first SIGINT, SIGTERM or
    SIGHUP latches cancellation on every running invocation, which ends its
    group with graceful termination and then a hard kill after the short
    grace, and raises in the run's main thread; an invocation the main thread
    itself runs is ended by the executor's cleanup as the interrupt passes
    through it. A second signal raises nothing: it hard-kills the remaining
    invocations of other threads at once and lets that cleanup finish; a
    third sends SIGKILL to registered groups, the main thread's own
    included, and exits the process at once (see [CLI](cli.md#diagnostics)).
    [Phased calls under the live writer](#evaluated-phased-provider-delivery-target-239)
    have separate cancellation and identity checks below. A
    signal the process ignores (for example under `nohup`) stays ignored. A
    caller in the same process, an in-process `main()` included, gets its
    previous handlers back when the run returns; only the command line's own
    process (`python -m orchestrator`, the `orchestrator` script), once a
    signal has ended a run, ignores the three signals until it exits. An interrupted attempt keeps its pending `started` row, exactly as
    an interrupt of a call that shared the terminal's group did, so `resume`
    starts its next attempt.
  - Limit: this holds for a run evaluated on the main thread of its process
    (the command line, the REPL, the Python SDK called from the main thread,
    and run-reference children), because Python installs signal handlers only
    there. A program that evaluates a run from another thread must do its own
    signal handling: a signal to the process does not end that run's calls,
    which still run in their own groups. A run-reference child is a separate
    run with its own handlers; a signal sent only to the parent process is not
    forwarded to it.
  - For an invocation-owned group, teardown succeeds only after the leader has
    been reaped, the owned group is observed empty, and every started stdin and
    stdout/stderr capture worker has joined. Leader exit alone proves none of
    the other conditions. After the graceful interval, surviving group members
    receive hard-kill escalation even if the leader has already exited.
  - Group signalling, leader reap and I/O settlement have finite cleanup
    deadlines on timeout, cancellation, exceptional exit and natural leader
    exit. A failed signal, an unproved empty group or an unjoined worker is an
    explicit cleanup failure; it cannot become a success result or an unbounded
    pipe read/join. Retain captured diagnostics and identify the failed cleanup
    condition through the existing result/error channel. Cleanup deadlines are
    separate from the authored execution timeout: after group quiescence, use
    the existing finite capture-finalization interval, allowing ordinary
    flush/fsync to finish; residual-group failure keeps its short bounded join.
  - A natural leader exit with a residual owned group is rejected even when
    subsequent cleanup succeeds. Preserve a nonzero leader status; replace a
    zero status with a failure status and explain the lingering group. Timeout
    remains exit `124` with timeout context. Controlled cancellation preserves
    its cause and reason: fully settled cancellation keeps its existing
    outcome; incomplete settlement uses the existing `boundary_failed` outcome
    with `proof_complete=False`. Attach cleanup failure information without
    relabelling those outcomes as natural success or confirmed cancellation.
    In particular, timeout `124` and its context do not replace a controlled
    failure of the final identity proof: retain the primary
    `provider_cancellation_boundary_failed` error, failed classification and
    incomplete proof, and expose no normalized provider output. The numeric
    timeout status alone cannot make that refusal retryable or promotable.
    When the final identity proof is valid but cleanup cannot settle the
    leader, group or I/O workers, retain `error.type=timeout` with
    `context.cleanup_error`; the control outcome remains `boundary_failed`
    with `proof_complete=False`.
  - These obligations apply to all affected ordinary grouped, controlled and
    session/transport paths, including asynchronous stdin and capture. Reuse
    the existing execution-control/residual-group and bounded worker-join
    owners; no additional process supervisor or public lifecycle is required.
  - Group ownership covers processes remaining in that group. Descendants can
    escape it; group cleanup is not OS confinement or a guarantee that every
    descendant has terminated. Managed guards use this same ownership limit.
    Already-submitted managed jobs are recovered from persisted managed-job
    state rather than by relaunching the provider.

- Examples
- Claude: `command: ["claude","-p","${PROMPT}","--model","${model}"]`, defaults `{ model: "claude-opus-4-6" }`.
- Claude summary alias: `command: ["claude","-p","${PROMPT}","--model","${model}"]`, defaults `{ model: "claude-sonnet-4-6" }`.
- Codex reads the prompt from stdin. The [template reference](#provider-templates--quick-reference)
  documents which built-ins bypass the CLI's permission checks.
- Canonical Codex session-capable CLI (v2.10/v2.16):
  `session_support.fresh_command: ["codex","exec","--json",...]`,
  `session_support.resume_command:
  ["codex","exec","resume","${SESSION_ID}","--json",...]`, and
  `session_support.turn_boundary_resume: true`. This is an explicit property
  of that template, not a capability inferred from the `codex` name.

## Evaluated Phased Provider Delivery (Target 2.39)

This is the selected target contract, not an implementation or qualification
claim. The [phased design](../docs/design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration)
owns architecture and required evidence; historical target-2.23 execution
remains retired. Evaluated admission adds existing `provider-result` policy
`:delivery :phased`, with literal `:materialization-attempts` in `1..3`
(default `2`). It requires a fragment-backed prompt and a generated nonempty
result-contract suffix. Omitted/explicit composed delivery remains unchanged.

Phased delivery additionally requires explicit `:timeout-sec` as a positive
`Int` literal. Source and source-free closed validation refuse omission,
booleans, nonpositive values and nonliteral operands. Reuse the existing timeout
policy field; no schema change or inherited finite default is introduced.
Composed delivery retains its optional timeout contract.

- One `provider_phased` checked effect owns one interactive attempt and one
  normal typed result. Explicit capability validation requires
  `interactive_terminal_turn_queue.v1`; absent/malformed capability never
  selects composed fallback. Agent-valued calls, capture/session publication,
  isolation/confinement, supervision/peers and reachable parallel-worker
  phased effects remain excluded.
- Compose the evaluated request once using the pinned `file/1` rendering for
  both fresh phased calls and committed replay, independently of the ordinary
  renderer's current version. Split exactly at the generated
  output-contract insertion: task bytes `T1` and separator-inclusive contract
  bytes `T2` concatenate to canonical `C`. Start one client with the separately
  framed task, queue its materialization turn, and retry only framed `T2` in
  that client. The task is offered once per attempt. Total materialization
  submissions are bounded by the authored cap. Canonical prompt bytes and
  actual-delivery bytes are separate identities.
- Preserve the shared phased submit protocol, exact-request idempotence,
  serialized candidate validation, receipt-flush-before-close ordering,
  candidate absence/reset/freeze rules and deadline/cleanup proof grammar.
  Every submit runs expected-output and structured-result validation; neither
  becomes authoritative independently. Endpoint resources are allocated only
  after successful provider start. No candidate cleanup may delete an
  unrelated or pre-existing file.
- Natural zero-exit shutdown, a naturally empty registered provider group,
  bound private-server absence and complete ingress cleanup precede frozen
  restoration/verification and evaluated preparation. The existing Timeouts
  group-ownership limit applies: escaped descendants are outside that proof.
  A natural leader exit with residual group members is failure even if forced
  cleanup later succeeds. Strengthen `proof_complete` to require group emptiness
  without changing existing natural-proof fields or ledger grammar.
  `prepare` never writes
  parent state or memo. The evaluator validates and commits the typed result
  with the versioned phased proof, then `settle` finalizes the attempt. After
  natural shutdown, failure never authorizes another abort of that client.
- One original absolute monotonic deadline bounds the live attempt through
  pre-commit preparation, including lease waits, command/pre-exec helpers,
  termination, reap and output settlement. Capture `t0` once at the start of
  live preparation, before request composition or transport allocation, and
  compute `deadline = t0 + authored_timeout_seconds`. Conversion and addition
  must be finite and yield `deadline > t0`; otherwise fail before allocation.
  Task delivery and all corrections share this deadline. Parent death,
  wrappers and phase changes never
  renew it; reserve cleanup time within its remaining interval. The evaluator
  checks it before the first memo commit. Committed settlement and
  interrupted-attempt cleanup are bounded recovery operations, not permission
  to continue an expired interactive attempt. Only a fresh K4 attempt receives
  a fresh live budget after old-attempt cleanup completes.
- New attempts use the evaluated identity, ordinal, exclusive directory,
  ordinary provider IO/result contracts and environment binding. Recovery is
  [evaluated at-least-once](state.md#evaluated-phased-provider-attempts-target-239),
  with exact prior-attempt resource/candidate ownership checked before a fresh
  attempt. No old state allocator, checkpoint, quarantine, phase-cursor
  replay or provider transcript becomes execution authority.
- When the live writer services controls during a phased call, the first
  two signals request cancellation. The worker checks for a stop before
  launch, during submission and while waiting for natural shutdown. After
  a successful start the worker registers the client group and the private
  tmux server separately. A third signal attempts SIGKILL only through a
  pinned process descriptor after rechecking the recorded start time and,
  for the group, its leader. A missing or changed identity, an unregistered
  target or an unsupported operation can leave that target alive. Never
  fall back to a numeric PID or group ID on this path. The writer exits
  immediately and recovery must still prove cleanup.
- Failed/interrupted cleanup must settle every resource-creating tmux client,
  revoke delayed provider launch, prove the owned group empty and prove the
  exact bound private server absent before candidate cleanup or redispatch.
  Unknown helper/reap state or missing socket after failed/timed-out creation
  remains unresolved; neither client exit nor socket absence proves no backend
  allocation. Foreign/replaced resources refuse cleanup. The private
  [adapter ownership protocol](../docs/design/workflow_lisp_phased_contract_delivery.md#adapter-reservation-and-resource-ownership)
  defines the durable lease, identity and guarded server checks.

## Direct CLI Integration (details)

Core provider-template mapping (schema notation, not authored workflow source):
```yaml
providers:
  claude:
    command: ["claude", "-p", "${PROMPT}", "--model", "${model}"]
    defaults:
      model: "claude-opus-4-6"
  gemini:
    command: ["gemini", "-p", "${PROMPT}"]
```

Core provider-step mapping (schema notation, not authored workflow source):
```yaml
steps:
  - name: Analyze
    provider: "claude"
    provider_params:
      model: "claude-3-5-sonnet"
    input_file: "prompts/analyze.md"
    output_file: "artifacts/architect/analysis.md"

  - name: ManualCommand
    command: ["claude", "-p", "Special prompt", "--model", "claude-opus-4-1-20250805"]

  - name: Ping
    provider: "gemini"
    input_file: "prompts/ping.md"
    output_file: "artifacts/ping_output.txt"
```

Parameter handling: If a provider template does not reference a given `provider_params` key, the parameter is ignored with a debug log entry; not a validation error.

## Provider File Operations

Providers can read and write files directly from/to the filesystem while also outputting to STDOUT. These capabilities coexist:

1. Direct File Operations: Providers may create, read, or modify files anywhere in the workspace based on prompt instructions.
2. STDOUT Capture: The `output_file` parameter captures STDOUT (typically logs, status messages, or reasoning process).
3. Simultaneous Operation: A provider invocation may write multiple files AND produce STDOUT output.

Core mapping example (schema notation, not authored workflow source):
```yaml
steps:
  - name: GenerateSystem
    agent: "architect"
    provider: "claude"
    input_file: "prompts/design.md"
    output_file: "artifacts/architect/execution_log.md"  # Captures STDOUT
    # Provider may also create files directly:
    # - artifacts/architect/system_design.md
    # - artifacts/architect/api_spec.md
    # - artifacts/architect/data_model.md
```

### Best Practices

- Use `output_file` to capture execution logs and agent reasoning for debugging.
- Design prompts to write primary outputs as files to appropriate directories.
- Use subsequent steps to discover and validate created files.
- Document expected file outputs in step comments for clarity.

## Provider Templates — Quick Reference

| Provider | Command template | Input mode | Notes |
| --- | --- | --- | --- |
| claude | `claude -p ${PROMPT} --model ${model}` | argv | Default model via provider defaults (e.g., `claude-opus-4-6`) or CLI config/env. |
| claude_sonnet_summary | `claude -p ${PROMPT} --model ${model}` | argv | Built-in observability summary alias. Default model: `claude-sonnet-4-6`. Advisory only; not for control-flow gates. |
| claude_haiku_summary | `claude -p ${PROMPT} --model ${model}` | argv | Built-in low-cost observability summary alias. Default model: `haiku` (the Claude CLI alias). Advisory only; not for control-flow gates. |
| gemini | `gemini -p ${PROMPT}` | argv | Model selection may not be supported via CLI; rely on CLI configuration if applicable. |
| codex | `codex exec --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort}` (prompt via stdin) | stdin | Reads prompt from stdin; `${PROMPT}` must not appear in template. Built-in defaults are `model: gpt-5.5`, `reasoning_effort: high` (can be overridden in workflow/defaults/provider_params). Use only for trusted workflow workspaces because it disables Codex's own approval and sandbox layer. |
| claude_unrestricted_workspace | `claude -p --model ${model} --effort ${effort} --permission-mode bypassPermissions` (prompt via stdin) | stdin | Session-capable (`claude_stream_json_stdout`); used by agent sessions at 2.38. |
| agy | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | argv | Google Antigravity CLI. Defaults `model: gemini-3.8-flash`, `effort: low`. Session-capable (`agy_stream_json_stdout`; resume by `--conversation ${SESSION_ID}`). Google key and cloud-credential variables are removed from the child environment. Trusted workspaces only (permission prompts bypassed). |
| pi | `pi --mode rpc --provider openai-codex --model ${model} --no-session` plus the context opt-outs below for ordinary calls with chat. Closed calls use `pi -p --mode json ...`. | stdin | Ephemeral, metered by default. Open RPC input accepts operator follow-ups. Native sessions support agent turns, two-turn delivery, fork and continuation. See [Pi transport and sessions](#pi-transport-and-sessions). |
| `<name>_metered` | the plain `claude*`/`codex*`/`agy`/`pi` command plus `--output-format stream-json --verbose` (Claude, after `-p`), `--json` (Codex), `--output-format stream-json` (agy, before `-p ${PROMPT}`) or `--mode json` (Pi) | as `<name>` | An explicit metered binding keeps ordinary input closed. See [Metered templates and usage](#metered-templates-and-usage). |
| `<name>_plain` | the original text command (Pi: `pi -p` with the same flags and `--no-session`) | as `<name>` | One per built-in plain `claude*`/`codex*`/`agy`/`pi` template; the explicit unmetered call: plain-text stdout, usage `unknown`. Its session commands are `<name>`'s, so an agent turn or a `:delivery :two-turn` call on it is metered. |
| checked `:delivery :two-turn` with resumable `session_support` | The task normally uses `fresh_command`. Eligible `--chat` tasks use the native terminal. An `agy` fork uses `resume_command` on the fork from launch 1. | The selected task route governs input. The contract and optional correction use closed input. | The second turn delivers the contract using `resume_command` on the task session. At most one correction resumes it again. See [Two-turn contract delivery](#two-turn-contract-delivery). |
| `claude_unrestricted_workspace` under `run` / `resume` (by default; not under `--no-chat`) | its `_metered` command plus `--input-format stream-json --replay-user-messages` | stdin, as stream input kept open | A plain call, or a two-turn call's task launch (its fresh command plus the same flags); the prompt is the first input line and the input closes by rule. See [Open-input calls](#open-input-calls-run---chat). |
| `agy` under `run` / `resume` (by default; not under `--no-chat`) | its `_metered` command with `--input-format stream-json` added and `-p ""` in place of `-p ${PROMPT}` | stdin, as stream input kept open | As the row above. |
| `claude_unrestricted_workspace`, `:delivery :two-turn`, under `run --chat` / `resume --chat` (the flag given) | its task turn: `claude --model M --effort E --permission-mode bypassPermissions --session-id ID T1` in a private tmux server; then its resume command, twice at most | `T1` as the TUI's first prompt; `T2` as for two-turn | When the call qualifies. See [Interactive task turns](#interactive-task-turns-run---chat). |
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace`, `:delivery :two-turn`, under `run --chat` / `resume --chat` (the flag given) | its task turn: `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model M --config model_reasoning_effort=E --config check_for_update_on_startup=false T1` in a private tmux server, with no session id; then its resume command on the claimed session's id, twice at most | `T1` as the TUI's first prompt; `T2` as for two-turn | When the call qualifies. See [Interactive task turns](#interactive-task-turns-run---chat). |
| `agy`, `:delivery :two-turn`, under `run --chat` / `resume --chat` (the flag given) | its task turn: `agy --model M --effort E --dangerously-skip-permissions --settings '{"trustedWorkspaces": ["<launch directory>"]}' -i T1` in a private tmux server, with no conversation id; then its resume command on the claimed conversation's id, twice at most | `T1` as the TUI's first prompt; `T2` as for two-turn | When the call qualifies (among other conditions, a `:timeout-sec`). See [Interactive task turns](#interactive-task-turns-run---chat). |
| any `claude*` / `codex*` with `:fork-session ID` | `claude ... --resume ID --fork-session`; `codex exec fork ID ... -` | as the template (Codex: stdin) | A fork of an existing session. See [Provider calls from an existing session](#provider-calls-from-an-existing-session). |
| `agy` / `agy_metered` with `:fork-session ID` | first `agy --conversation ID --settings '{"trustedWorkspaces": ["<launch directory>"]}'` in a private tmux server (the fork step, no model request; the launch directory trusted for that session only), then the template's `resume_command` on the fork's id `F` | as the template | A fork through the TUI's `/fork`; every launch of the call resumes `F`. `:continue-session ID` appends to the conversation instead. See [agy fork](#agy-fork). |

## Pi transport and sessions

For ordinary calls and sessions, install Pi 0.84.2 on `PATH` and authenticate
its `openai-codex` provider. ORC does not provision credentials. For a
[managed turn](#managed-restricted-turns-target-240), use the profile-specific
requirements and [installed checks](../docs/capability_status_matrix.md#live-workflows)
for Pi 1.10.0. The built-in `pi` requires
an explicit `:model`; optional `:effort` becomes
`--thinking` and accepts `off`, `minimal`, `low`, `medium`, `high`, `xhigh` or
`max`. It selects `--provider openai-codex`. Apart from the single
[native command](#native-provider-commands) discovery exception, every mode retains
`--system-prompt '' --append-system-prompt '' --no-context-files --no-skills
--no-prompt-templates --no-extensions --no-approve`. Global Pi configuration
and account state remain trusted; provider selection alone does not establish
billing treatment. Use trusted workspaces: Pi has no sandbox or permission prompts.

- Ordinary `pi` calls are ephemeral (`--no-session`). The default input is RPC;
  `--no-chat` uses print JSON. Explicit `pi_metered` always uses closed print JSON;
  `pi_plain` uses closed unmetered text. Workflow overrides retain their own commands.
- RPC replaces `-p --mode json` with `--mode rpc`. Before each prompt ORC sends
  `{"id": "UUID/state", "type": "get_state"}`, then
  `{"id": "UUID", "type": "prompt", "message": TEXT, "streamingBehavior": "followUp"}`.
  A successful response accepts work; it does not complete it. ORC checks one stable
  session UUID, matches distinct prompt responses, counts consumed user messages,
  and waits for `agent_settled` covering every written prompt before closing stdin.
  A message found at the closing look can start another cycle. There is no quiet
  close for unconsumed messages. Refusal or malformed transport fails visibly;
  EOF, timeout and cancellation close the mailbox through the ordinary cleanup.
- Agent turns, contract/correction turns, fork and continuation keep input closed.
  Native history is v3 JSONL under the pinned session root
  (`PI_CODING_AGENT_SESSION_DIR`, otherwise `PI_CODING_AGENT_DIR/sessions`, otherwise
  `~/.pi/agent/sessions`). Resume and fork use the exact checked absolute native
  file, after identity, lineage and closed-head validation. Missing, ambiguous,
  changed or open history refuses before another turn. `:fork-session` preserves
  the source; `:continue-session` appends and is not repeated in a run.
- `:delivery :two-turn` uses a persistent fresh task session and resumes the same
  UUID/file for the contract and optional correction. Only `pi` opens RPC input
  for a headless task by default. With `--no-chat`, or on `pi_metered` and
  `pi_plain`, headless tasks use closed JSON. Explicit `--chat` selects Pi's native TUI in the private
  tmux transport (also for `pi_metered` and `pi_plain`). It requires `:timeout-sec`, `tmux` and
  an uncapped run. The TUI has no print/RPC
  or `--no-session` flags. Only the bundled lifecycle extension is explicitly
  loaded; ambient extensions stay disabled. Uptake requires a task-start event;
  completion requires `agent_settled`, a closed native head, the quiet window and
  no writable attached client. Session switches/tree navigation fail. A client
  that never took the task may fall back once. A recorded task start or a
  native session file found after exit rules out fallback.
- Readable activity contains assistant text and bounded tool names/status, never
  thinking, arguments or tool results. Headless usage sums each assistant
  `message_end` once, including retries, by the actual response model and cache
  counters. Resumed launches report their own spend, so two-turn usage sums.
  TUI usage remains an incomplete lower bound; capped runs use headless transport.
  Dashboard chat uses the common mailbox; live terminal attach uses the common
  tmux reservation. Ended persistent calls offer a fork of the exact checked
  native file; ephemeral calls have no durable continuation command.

For this ordinary Pi 0.84.2 transport, stand-in tests cover public run/message/report,
resume, agent recovery, native history, and real-tmux TUI handoff; installed SDK
checks with a synthetic model cover JSON and queued RPC events. These establish
local mechanics, not authentication, paid-provider behavior or browser UX.
Pi does not declare the phased interactive terminal queue capability.

## Metered templates and usage

A fork ([CLI](cli.md#run-fork-and-tune-prototype)) runs its calls at the parent's
working directory, so it shares with its parent whatever an agent CLI keeps under the
home directory keyed by that directory (Claude Code has a `projects` directory there);
a fork does not restore that state, and what each CLI keeps per directory is not
established. A fork's and `tune`'s priced costs use the recorded usage and the packaged
price table at ordinary rates, as `report` does.

Every evaluated provider, agent-turn and phased attempt writes `usage.json` beside its `stdout.txt`
in `effects/<sha>/attempt-<n>/`, failed attempts included, with two exceptions: an attempt whose
process was killed before its evidence was written (it holds `prompt.txt` and the output files written
so far, [state](state.md#attempt-directories)), and one whose
`usage.json` write failed (logged as `provider_usage_unrecorded`; the call's own outcome stands).
Either reads as unmetered under a spend cap. The file is a view: no memo row, input part, effect
identity or program digest refers to it, and a run recorded before it existed has none and resumes
unchanged. Like the rest of the run tree it is trusted as found: a hand-edited `usage.json` changes
what a spend cap counts; a `usage.json` that is not a regular file reads as unmetered. It holds either
`{"status": "reported", "source", "reported_cost_usd", "complete", "rows": [{"model", "tokens": {"input", "output", "cache_read", "cache_write"}}]}`
(with `reason: "includes_session_history"` for an [upper bound](#launches-with-history)
or `reason: "codex_review"` for an [incomplete review count](#native-provider-commands))
or `{"status": "unknown", "reason": "no_transport" | "no_usage_event" | "malformed" | "baseline_above_total"}`, plus
`requested_model`, the call's policy model, when the call has one (a row's `model` is the model the
stream says answered; Claude and `agy` streams name it, a Codex row repeats the requested one). Unknown usage
is never zero, and `complete: false` marks a lower bound, not a total, except with `reason:
"includes_session_history"`, which marks an upper bound. `report` sums these files per step and
per run ([observability](observability.md#report-usage)).

- With closed input, a provider call without a session that names a built-in plain `claude*`, `codex*`,
  `agy` or `pi` template is launched through its built-in `<name>_metered` twin
  (`ProviderRegistry.plain_call`), so it records usage; the same resolution decides the spend cap's
  meterability check and the transport usage is read with. Each `<name>_metered` is `<name>` with its
  CLI's structured-output flags and a plain-call `command_metadata_mode` (`claude_stream_json_stdout`,
  `codex_exec_jsonl_stdout`, `agy_stream_json_stdout` or `pi_json_stdout`); defaults, input mode and call-policy
  bindings are unchanged. [Open input](#open-input-calls-run---chat) selects a different
  metered command on eligible base names only.
  Agent-turn attempts already use a transport and record usage from it.
- Only built-ins are redirected: a template registered under a built-in's name is launched as
  registered. Template data does not change, so program digests and agent-session pins do not; a run
  recorded under plain templates resumes unchanged, and its new attempts are metered.
- `<name>_plain` is the explicit unmetered call, e.g. `{"providers.review": "claude_plain"}` in the
  `--provider-externs-file` manifest: it prints plain text and records `unknown` / `no_transport`, as
  do `gemini`, OMP and phased providers, and a spend cap refuses it as `template_unmetered`.
- A metered attempt's `stdout.txt` is the raw transport JSON. The terminal shows what the decoder
  streams: every assistant message as it arrives, joined without a separator, and tool activity lines
  (`→ <name> <summary>` when a call starts, `✗ <name> failed` when one fails, nothing when one succeeds, and
  `Provider error: <message>` for a failure the stream reports; see [observability](observability.md)), never
  the transport lines; a `<name>_plain` template shows only the CLI's final message. The same text and lines
  are appended to the attempt's `activity.txt`, with or without `--quiet`: there each tool line, and each
  whole Claude or Codex message, starts a line of its own (an `agy` reply's deltas stay joined). A missing-result diagnostic quotes the decoded assistant text.
- For an ordinary Claude, Codex or agy file-delivery call without a session
  request, the exit code and result file decide. Unreadable transport marks
  its usage `malformed`. Pi requires valid identity and `agent_settled`
  transport evidence even for file delivery. Every [native command](#native-provider-commands)
  requires successful transport completion with final text.
- Sources (`source`):
  - `result.modelUsage`, `complete: true`: Claude's terminal `result` line, one row per model, and its
    `total_cost_usd` as `reported_cost_usd`. An empty `modelUsage` with a cost keeps the cost with no rows.
  - `assistant.message.usage`, `complete: false`: a Claude turn without a usable `result` line (killed,
    timed out, terminated, or a CLI release that drops `modelUsage`), from the last line per message
    id. It is a lower bound on output tokens: stream-json assistant lines carry the output count of
    the first streamed chunk, so recorded turns showed tens of output tokens where the `result` line
    showed thousands; input and cache counts matched.
  - `turn.completed.usage` comes from Codex's last `turn.completed`.
    A successful turn has `complete: true` except for a
    [native review](#native-provider-commands), whose nested usage is unavailable.
    The model is the call's
    policy model, and charged input is input minus cached and cache-write tokens (`turn.completed`
    reports no total; the rule is unverified for nonzero cache writes).
  - `step_update.usage`: an `agy` call, one row whose model is `init.model` (the call's policy model
    when there is no `init` line). `input`, `output` and `cache_read` are the sums over the call's
    `step_update` lines that carry `usage` (one per model request, on the `DONE` line of an
    `agent_response` step), the last such line per `step_index`; `cache_write` is 0, since `agy`
    reports no cache-write count. In every usage `agy` prints, `total_tokens` is `input_tokens` plus
    `output_tokens`, `thinking_tokens` is inside `output_tokens`, and `cache_read_tokens` is outside
    `input_tokens`; a usage whose total disagrees, or a counter that is not a non-negative integer,
    makes the attempt `malformed` rather than guessing another arithmetic. The `result` line's own
    `usage` is never the source: it is cumulative over the conversation, so a resumed call's
    `result.usage` includes every earlier turn. It is a check instead: `complete` is true only when a
    `result` line was seen, its `status` is `SUCCESS`, its usage is well formed, and, for a fresh
    conversation (`num_turns: 1`), its `input_tokens`, `output_tokens` and `cache_read_tokens` equal
    the step sums (a resumed call skips the comparison). Otherwise `complete` is false and the step
    sums are a lower bound.
  - `result.usage`, `complete: true`, no rows: an `agy` call refused before any model request (an
    unknown model, a model and effort conflict). Only this shape counts: no `init` line, one `result`
    line with a status other than `SUCCESS`, an empty `conversation_id` and all-zero usage (the CLI
    exits 1). Without step usage, any other stream reads as `unknown` / `no_usage_event`, or
    `malformed` when the `result` line's usage is malformed.
  - `not_dispatched`, `complete: true`, no rows: preparation failed and nothing was launched.
  - `result.usage` (Claude) and `turn.completed.usage-baseline` (Codex): a launch with history; see
    the next item.
- <a id="launches-with-history"></a>**Launches with history.** A launch whose session has history from
  before its attempt (a `:fork-session` or `:continue-session` call, an agent turn after the agent's
  first) is read with that history excluded (`usage_from_stdout(..., continued=True)`): only the
  launch's own usage is recorded. A two-turn call's later launches resume the attempt's own session
  and are merged instead (see [Two-turn contract delivery](#two-turn-contract-delivery)). What each
  CLI's stream reports, read from the probes' recorded streams:

  | CLI | Fresh launch | Resume of the attempt's own session (two-turn) | Fork | Agent turn after the first |
  | --- | --- | --- | --- | --- |
  | Claude | `result.modelUsage` (per model) and `total_cost_usd` are the launch's; `result.usage` equals their sum | `modelUsage` and `total_cost_usd` are the session's totals, `result.usage` the launch's own (probe T-C, `2.1.332`: launch 2 own 4 / 563 / 70,007 / 2,923, `modelUsage` launch 1's figures plus those) | the same: `modelUsage` is the launch's own `result.usage` plus the source session's, field by field (four forks of seed `580a6c1a`, `2.1.332`) | the same launch shape as a resume (unprobed for agent turns; seen in a recorded `2.1.327` stream of three resumed launches) |
  | Codex | `turn.completed.usage` is the launch's | `turn.completed.usage` is the thread's total since its start; no per-launch field (probe T-X2, `0.172.0`) | believed the same: each fork's figures exceed its seed's in every field (not measured live) | believed the same (unprobed) |
  | agy | `step_update` usages are the launch's; `result.usage` too when `num_turns` is 1 | not read: the reader sums the launch's own `step_update` usages; `result.usage` is cumulative | the same: each launch on the fork continues the source's step index without replaying it, and `result.usage` counts the source's copied turns (probe P3b, `1.5.20`: 24,988 tokens, the seed's 11,156 plus the launch's own 13,832); `result.duration_seconds` counts from the source conversation's start, so it is not the launch's duration (the live check L1) | agy has no agent turns |

  Per-model attribution: Claude's `modelUsage` is per model and `result.usage` is not, so a Claude
  launch with history records `result.usage` on the one model that answered, with no
  `reported_cost_usd` (the cost is the session's): the one model `modelUsage` names, or, when it
  names more (the session's earlier models), the one model every assistant message of this launch
  names. Otherwise the split is unknown and the launch's own assistant lines are read instead
  (`assistant.message.usage`, `complete: false`). Whether `result.usage` covers a subagent's
  requests is not measured live, so a Claude launch with history whose stream shows a subagent (any
  event with a non-null `parent_tool_use_id`) records the session total as an upper bound (below).
  Codex: the launch's own figure is its `turn.completed.usage` minus a baseline,
  the `turn.completed.usage` of the launch that last ended the session. The runtime holds one only
  for an agent turn: its committed predecessor turn's `stdout.txt`, the session's position being
  checked equal to that turn's before the launch. Without an own figure (a Codex launch without a
  baseline: a fork, a predecessor whose stream is gone or has no `turn.completed`; a Claude launch
  that ran a subagent, or has neither `result.usage` nor assistant usage) the session total the CLI reported is recorded as
  an upper bound: `complete: false` and `reason: "includes_session_history"`. The spend cap counts
  it (over-counting is its safe side, and the run goes on); `report` marks it (`upper_bound: true`,
  a leading `≤`, or `~` beside a lower bound, and a note), never as the call's own cost. A Codex
  total with a field below its baseline's is `{"status": "unknown", "reason": "baseline_above_total"}`,
  with no token or cost figure (it is no bound at all): unmetered under a spend cap
  (`spend_cap_unmetered`). The Codex
  baseline rule assumes the thread total on resume continues from the predecessor's exactly; that is
  not measured.
- `agy` and `agy_metered` calls run with the Google key and cloud-credential variables removed from
  the child environment (see the `agy` profile above). Their prompt travels as one argv string, which
  Linux caps at about 128 KB (`MAX_ARG_STRLEN`): a longer prompt fails at launch. `agy --input-format
  stream-json` might lift the cap and is not used.
- `agy` streams not observed, whose decoding and usage are therefore unverified: a turn that uses
  subagent tools (`invoke_subagent`, `browser_subagent`), a turn cut by `--print-timeout`, and a call
  that fails on a usage limit.
- Prices: `orchestrator/providers/price_table.json` (`orchestrator.providers.pricing`) is a frozen copy
  of the vendors' public list prices, with its `source`, `date` and `notes`; it is a list-price
  equivalent, not billed spend. Claude `cache_write` is the 1-hour cache-write rate (what Claude Code
  writes); OpenAI `cache_write` is the 30-minute rate. A model's optional `long_context` holds the
  rates above `above_input_tokens` prompt tokens per request: Claude Haiku 5.5 above 100,000 tokens
  (five times its ordinary rates) and the OpenAI models above 272K input tokens (input and cache
  rates twice, output one and a half times). A usage row sums its requests, so `priced` uses the
  ordinary rates and is low for long prompts; the spend cap uses `cap_cost`, the larger of the CLI's
  `reported_cost_usd` and the price at the highest tier. A model without four rates (for example
  `gpt-5.5`, `gpt-5.4`, an alias such as `haiku`, or a Gemini model: the table has no Gemini rows)
  prices as `None`, never 0, so `report` shows such an `agy` step's tokens with an unknown, partial
  cost and a spend cap refuses the call as `model_unpriced`. `agy` also serves Claude models; an `agy`
  row whose model id (`init.model`) matches a price-table row, such as `claude-sonnet-5-5`, is priced
  by that row, and since `agy` reports no cache-write count that price is a lower bound. A table is
  refused unless
  every rate is finite, nonnegative and at most USD 1 per token (`MAX_USD_PER_TOKEN`) and
  `tokens_per_unit` is at least 1.

## Native provider commands

[Workflow Lisp](../docs/lisp_workflow_drafting_guide.md#native-provider-commands)
selects this route through a [bare command in a Provider call](dsl.md#native-provider-command-syntax).
`compile` checks the expression and result contract. `run` and
`run --dry-run` also check the bound transport at every compiled site,
including untaken branches. Each new attempt checks the actual registry
before `started`, including after `resume`. An available provider template
without a route for the command reports `provider_slash_unsupported`.

The following unmodified built-ins and their metered variants supply the
native routes. Each launch sends a single closed print or exec request,
even under `--chat`, and accepts no operator messages. The command uses
the template's permission settings, the selected launch directory and the
usual model, effort and timeout rules. The adapter receives the
[canonical request](io.md#evaluated-command-and-provider-io-target-235).
It passes the argument as literal data without shell evaluation, placeholder
substitution or conversion into CLI flags. The CLI can trim or parse that data.

| Binding | Command | Native dispatch |
| --- | --- | --- |
| Claude Code (`claude*` except `_plain`) | Any valid command token, for example `/name` or `/plugin:name` | Print-mode request through the template's argv or stdin channel. The terminal `result` supplies the text. |
| Codex (`codex*` except `_plain`) | `/review` | `codex exec review --uncommitted` for no argument or the empty string. Otherwise `codex exec review -` reads the argument as custom instructions on stdin. The call pins `review_model` to its selected model. |
| Codex | `/skill:name` | The native `$name` skill mention and any argument on stdin. Names follow the [Codex mention scanner](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/skills/src/mentions.rs), excluding dotted names and reserved environment names such as `HOME`. |
| Antigravity (`agy`) | Any valid command token, for example `/name` or `/plugin:name` | One `-p` argument. A successful `result.response` supplies the complete text, which may include earlier response steps. Use `agy models` to select an available model and effort. |
| Pi (`pi`) | `/skill:name` or `/template` | Print JSON with an explicit model. A skill drops only `--no-skills`. A prompt template drops only `--no-prompt-templates`. Pi skill names have no further colon. `--no-approve` remains set, so use user-level resources. |

The `_plain` variants, `gemini`, OMP and custom templates (including
overrides of built-in names) have no native route. No terminal keystrokes
are synthesized. These headless commands use a direct Provider call with
[limited call policies](dsl.md#native-provider-command-syntax). A
[periodic skill checker](#codex-skill-checkers) instead uses
a dedicated Codex Agent with a local skill and a verified catalog entry.
Installed command definitions, CLI versions and user settings are external
to the program digest. See the
[host access boundary](security.md#provider-access-threat-model).

**Availability.** A dry run checks the dispatch route. Only the provider can
resolve its installed commands and skills. A CLI can treat an unknown name
as ordinary text and spend a turn. When [Claude Code reports its command
list](https://code.claude.com/docs/en/agent-sdk/skills#dispatch-commands-by-name)
in `system/init`, an absent name fails the attempt even if a reply follows.
This check occurs after launch. There is no equivalent catalog check for
headless Codex mentions, [agy skills](https://antigravity.google/docs/skills/) or
[Pi skills](https://github.com/badlogic/pi-mono/blob/v0.84.2/packages/coding-agent/docs/skills.md).
Success means the transport completed with a String. It cannot attest to
the specific actions taken by a skill.

**Results and cost.** Codex uses the last completed assistant reply of the
completed turn. Later work can invalidate it, including a tool call or a new
unfinished reply. Pi uses the settled assistant reply. The coordinator
exclusively creates the [JSON String result](io.md#evaluated-command-and-provider-io-target-235)
from the verified terminal reply, including when its text looks like JSON.
Usage comes from the structured transport as for other metered calls.
The outer Codex review turn omits usage of its review task, so reported usage
carries `complete: false` and `reason: "codex_review"`. `--max-cost-usd`
refuses that route before launch.

## Open-input calls (`run --chat`)

Text requires closed input. The eligible checked routes below have their own input rules.
Under `run`, `py run` or `resume`, unless the invocation passes `--no-chat` (design
[dashboard_chat](../docs/design/dashboard_chat.md) I1 to I6), a provider call is an *open-input call* when it is a plain call (no [native command](#native-provider-commands), provider session, `:fork-session` or
`:continue-session`) of a built-in name whose prompt travels on standard input, or as the trailing
`-p ${PROMPT}` of `agy`, and whose CLI has input flags (`ProviderRegistry.opens_input`). Today those are
`claude_unrestricted_workspace`, `agy` and `pi`. Pi uses the RPC framing and
settlement rules [above](#pi-transport-and-sessions); the stream-JSON rules below
apply to Claude and agy. The task launch (the first) of a `:delivery :two-turn` call bound to
any of these, when its task turn does not run in its CLI's own terminal
([Interactive task turns](#interactive-task-turns-run---chat)), is an open-input call too, by its fresh-session
command with the same input flags; its contract and correction launches are not
([Two-turn contract delivery](#two-turn-contract-delivery)). Every other call, a
template registered under one of these names, the explicit `<name>_metered` and `<name>_plain` names, and every call of an
invocation with `--no-chat` launch as described above. Agent turns, `:fork-session` and `:continue-session` calls
and phased calls never open their input, and neither do the calls of a run-reference child run, which launch with
their input closed. Open input needs no flag; `--chat` given explicitly keeps it and also
selects interactive task turns ([Interactive task turns](#interactive-task-turns-run---chat)); an experiment
launcher passes `--no-chat`.

- Command: the built-in's metered command (a two-turn task launch: its fresh-session command) with its CLI's
  input flags (`_TRANSPORTS`; `registry.open_input_argv`; `ProviderRegistry.plain_call(name, open_input=True)`):
  Claude's `--input-format stream-json --replay-user-messages` appended; `agy`'s `--input-format stream-json`
  added and `-p ""` in place of `-p ${PROMPT}`, so the prompt reaches it on standard input only. The command is
  not a registered template: template data, the program digest, a step's input digest and an agent's pin do not
  change. The choice belongs to the invocation, like `--quiet`: it is not stored, and a run started under
  `--no-chat` can be resumed without it, and the reverse.
- The prompt is the first input line: one JSON object and a newline. Claude:
  `{"type": "user", "message": {"role": "user", "content": PROMPT}, "parent_tool_use_id": null, "uuid": UUID}`
  with a new UUID. `agy`: `{"event": "user", "message": {"content": PROMPT}}`, with no id. `prompt.txt` holds the
  same bytes as for a call under `--no-chat` (a two-turn task launch writes its task slice as the line). A failure to write it is
  handled as the one-shot prompt's. The runtime then keeps the pipe.
- The input closes at the first `result` line of the stream when nothing but the prompt was written; at a `result`
  line once every written line is acknowledged (Claude: its `uuid` has appeared in a `result` line's
  `user_message_uuids`; `agy`, whose lines run one turn each, each beginning with a `user_input` step: at a
  `result` line the first `k` lines written are acknowledged, `k` the `user_input` steps seen in the launch, so a
  turn the CLI started by itself acknowledges none), after the last look for messages found nothing new; for
  Claude only, 30 seconds after
  the last stream line once a `result` line has been seen, and at once when the stream becomes unreadable (the
  call then ends as a one-shot call: its exit code and result file decide). The attempt's `messages/closed` is
  created before the input closes ([state](state.md#attempt-directories)). The lines written after the prompt
  are operator messages (`orchestrator message`, [CLI](cli.md)): the runtime looks for new message files twice a
  second while the input is open and once more after creating `closed`, writes each as one user line of the same
  shape, and a line written at that last look keeps the input open until it is acknowledged or (Claude) the
  stream is quiet. A failure to write an operator line never fails the call (its outcome is `offer_failed`,
  `write_failed`); an `offered` outcome that cannot be recorded cancels it.
- `agy` has no quiet close while a written line is unacknowledged: that line's own turn is still to end in a
  `result`, and a tool in it may be silent for longer than 30 seconds (G2 saw 15). The unreadable-stream close,
  `:timeout-sec` and the process's own exit still bound the call. For `agy`, `offered` means the line was written
  to the input; it runs as a turn of its own after the running one. On a path that ends the launch first (an
  unreadable stream, an error `result` that ends the launch, the call's timeout) an offered line may never have
  run.
- After the close the CLI exits by itself, and its exit code and result file decide the outcome as for any call.
  The CLI may go on printing after the close (turns it starts on its own); the 10-second grace counts from the
  later of the close and the last stream line. A process still alive and silent for 10 seconds after its input
  closed is ended as a timeout ends it (its process group is signalled), and the call fails with the error type
  `provider_open_input_not_exited`. `:timeout-sec` bounds the whole call, the open input included.
- Usage is read as for the metered call, complete: Claude's from the stream's last `result` line; `agy`'s from
  the launch's `step_update` usages, which sum to its last `result` line's cumulative usage (both G2 captures,
  `tests/fixtures/providers/agy_stream_input/`). An `agy` message runs a turn of its own after the running turn,
  which may rewrite the result bundle; the result is read after the process exits, as for any call. Claude:
  in a recorded one-shot stream with three `result` lines (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`) each later line's `modelUsage` and `total_cost_usd` are running
  totals over the call. With `claude` 2.1.332, a line written while a turn runs joins that turn: the stream has
  one `result` line, which acknowledges both lines and whose usage covers the whole call. What a line written after
  a `result` line does (whether it starts a turn with a second `result` line, and whether the totals then run
  across it) is not established.
- Covered by stand-in tests, and verified against `claude` 2.1.332: the input line, its re-emission and the
  acknowledgment by a scripted call, and through `run --chat` an unattended call (its input closed at its one
  `result` line) and a call that received `orchestrator message` mid-turn and acted on it. Verified against
  `agy` 1.5.20 by a scripted launch (gate G2) only: `-p ""` with the input flags, the line shape, a turn and a
  `result` per line (a line written mid-turn queued), cumulative `result` usage, exit at end of input; and by one
  `run --chat` of a two-turn call messaged in its task turn (the message `offered`, run as a turn of its own, the
  input closed after that turn's `result`, the contract launch resuming the same conversation, complete usage). A
  plain `agy` call under `run --chat` and a two-turn Claude task launch are covered by stand-ins only.

Exit code mapping:
- 0 = Success
- 1 = Retryable API error
- 2 = Invalid input (non-retryable)
- 124 = Timeout (retryable)

## Provider calls from an existing session

A `provider-result` may start from the conversation of a session named by its id
([design](../docs/design/provider_call_fork_session.md)). `:fork-session ID` forks a Claude Code, Codex,
`agy` or Pi session and leaves it as it was; `:continue-session ID` appends to an `agy` or Pi conversation.
Pi uses the checked native-file rules [above](#pi-transport-and-sessions). The two
are mutually exclusive, take an inline `String` (a literal, a name or a field, so a workflow input
works), and are refused at compile time on an agent turn, with `:delivery :phased`, and
(`:continue-session`) in a parallel-map worker, also through called helpers and by the independent
checker (`parallel_session_append_boundary`). `:continue-session` with `:delivery :two-turn` is refused
at compile time; `:fork-session` with it is decided at preflight by the bound template
([two-turn](#two-turn-contract-delivery)).

- **Fork argv**, from the template's own command and its policy fragments, by `command[0]`
  (`orchestrator/providers/registry.py`, `fork_argv`): `claude` appends `--resume ID --fork-session`;
  `codex` with `command[1] == "exec"` becomes `codex exec fork ID <options> -`, the prompt on stdin.
  No session request is made, so stdout parsing, usage, result delivery and failure handling are the
  template's; the fork's stdout names its new session id.
- **Codex options.** `codex exec fork` takes a subset of `codex exec`'s options. A template carrying any
  other token is refused naming it: the allowlist is the options of `codex exec fork --help` in
  `codex-cli 0.172.0` less `-i/--image` (it takes several values). `exec fork` has no `-s/--sandbox`,
  and whether a sandbox passed by `-c`/`--config` (`sandbox_mode`, `sandbox_permissions`, ...) applies
  to a fork is not verified, so a template that configures one is refused too. Every built-in Codex
  template passes.
- **agy append.** On a template whose `command[0]` is `agy` with a `resume_command` (`agy`,
  `agy_metered`), `:continue-session C` sends the resume request (`--conversation C`), and the stream
  must name conversation `C` or the call fails. The closed node is `repeat: never`: after any earlier
  attempt of the step a retry or `resume` is refused `lexical_restore_pending_effect_unsafe` before
  launch (an attempt cut off between launch and commit is not adopted either), an edited-program plan
  may not cancel its commit, and `invalidate` of an earlier step whose range holds it is refused
  `invalidate_must_not_repeat_committed` ([CLI](cli.md)). `invalidate` of the step itself lets the next
  `resume` append exactly once more. A second `orchestrator run` is a new set of effects and appends
  again. Two runs appending to one conversation at the same time can interleave their turns: nothing
  serializes appends across runs.
- <a id="agy-fork"></a>**agy fork.** `agy` forks only in its TUI (`/fork` is refused in print mode, and
  `agy acp` has no fork). On a template whose `command[0]` is `agy` with a `resume_command` (`agy`,
  `agy_metered`), `:fork-session S` runs a *fork step* inside the attempt, before its first launch, with
  no model request (`orchestrator/providers/agy_fork.py`, design D9):
  1. `agy --version` (its output is recorded; a failure records `null`), the file names in
     `$HOME/.gemini/antigravity-cli/conversations/`, and the size and mtime of `<S>.db` and `<S>.db-wal`.
  2. A private tmux namespace under `/tmp`, a server started with the launch's environment (the
     executor's builder: the template's `env_unset` applied, the result locator and the site key set, the
     launch's `PATH`), and one pane, 160 by 45, running exactly
     `agy --conversation S --settings '{"trustedWorkspaces": ["<D>"]}'` in the call's launch directory `<D>`
     (an absolute real path, JSON-encoded): the directory trusted for this session only, as the interactive task
     turn trusts it, with nothing written to the owner's settings; no model, effort or other flag, no prompt.
  The screen is read as rows with surrounding spaces stripped; blank rows, rows of only `─` (the rules
  above and below the input line) and tmux's dead-pane notice are dropped, so "directly below" always
  means the next row with content.
  3. *Ready*: within the last 5 rows of the screen, an empty input line (`>` alone) and a status line
     beginning `? for shortcuts`, within 60 s; anything above may be anything (the transcript's tail, the
     "Conversation already open" notice, the promotional box). The trust dialog ("Do you trust the
     contents of this project?"), shown all the same despite the setting, is refused on sight
     (`trust_dialog`) and never answered.
  4. The keys `/fork`, typed (`send-keys -l`); then, once the screen shows the vendor's completion row (a
     line beginning `> /fork  Create a branch of the current conversation`) and its hint
     (`↑/↓ Navigate · enter Select · tab Complete`) within 5 s, a separate Enter. The row must be
     directly below the input line (the last line that is exactly `> /fork`), the hint after it, and no
     other `>`-led row below the input line, so a menu quoted in the transcript never counts. Any other
     row, or no hint, refuses before Enter (`unexpected_screen`). The trust dialog is refused wherever
     it appears, in this and every later condition.
  5. Within 120 s, the two rows directly below the last line that is exactly `> /fork` are
     `Forked conversation.` and `To go back, use: /resume S` (a leading `⎿` and indentation allowed),
     and the first `>`-led row after them is the emptied input line `>` (`fork_not_confirmed`
     otherwise, or when the TUI exits first). A confirmation block from the transcript that a later
     turn follows does not count. One that ends the source's last screen does: with a fork that
     silently did nothing it is read as confirmed, only `/exit` follows, and step 7's checks refuse the
     launch.
  6. The keys `/exit`; then, before Enter, within 5 s, a screen that holds still across two reads with
     the input line (the last line that is exactly `> /exit`) and either no `>`-led row below it or one
     directly below it that is a completion row for `/exit` itself (`> /exit`, alone or followed by a
     space). Any other screen refuses before Enter (`unexpected_screen`). The TUI must then exit 0
     within 30 s (`exit_not_seen`).
  7. The exit pair: the last two rows of the exited pane (tmux's dead-pane notice removed) are exactly
     `Resume with -c (or command below):` and `agy --conversation=F` (`no_fork_id` otherwise). `F`
     must be a canonical UUID (`no_fork_id`), not `S` (`fork_is_source`), and a `<F>.db` that was not
     among the names of step 1 (`fork_not_new`). The store is read by file name only.
  8. On every path, the cleanup: SIGTERM to the TUI's process group, SIGKILL after a short grace, the
     guarded kill of the tmux server, the proof that both are gone, then the namespace removed. A
     cleanup that cannot prove absence is logged and keeps the namespace; the step's outcome stands.

  Nothing but `/fork`, an Enter bound to the vendor's `/fork` row, `/exit` and an Enter is ever typed,
  and each only at its point; every other path goes to the cleanup, whose signals discard any text the
  TUI did not submit. The call then launches as a resume of `F`
  (`ProviderSessionRequest(RESUME, F)`), so every launch names `--conversation F`, a stream naming
  another conversation fails the call, and no launch names `S`.
- **agy fork screens and versions.** The screen conditions are those `agy 1.5.20` showed (captured by
  hand), and the step ran unchanged on `agy 1.5.23` (`registry.AGY_FORK_VERIFIED`, the last release the
  step was verified against). There is no version pin: a release whose screens differ is refused at
  no cost, and the message of a screen refusal (`unexpected_screen`, `fork_not_confirmed`,
  `exit_not_seen`, `no_fork_id`) names the version seen and `AGY_FORK_VERIFIED`, and says to run the live
  check of the [plan](../docs/plans/2026-11-30-agy-fork-session-plan.md#l1) again. No message quotes the
  screen, which shows the source's transcript, and no screen text is recorded. On `agy 1.5.23` a TUI started
  with no prompt shows a notice ("Auto is now the default agent mode … esc to dismiss") about 1.9 s after
  the start, on three rows directly above the input line's upper rule; the ready check still matches with
  it on screen. Not established: a slow start that puts the notice on screen during `/fork`.
- **agy fork failures.** A step that fails after `started` fails the attempt `provider_preparation_failed`
  with `exit_info.error` `{"type": "agy_fork_failed", "reason": R}`, `R` one of `tmux_failed`,
  `trust_dialog`, `unexpected_screen`, `fork_not_confirmed`, `exit_not_seen`, `no_fork_id`,
  `fork_is_source`, `fork_not_new`, `interrupted` (a run-ending signal reached a parallel item's step).
  `resume` retries the attempt with a new step. The message for `trust_dialog` names the directory: open
  `agy` there once and answer the dialog, then resume.
- **agy fork signals.** The step registers its control, bound to the TUI's process-group leader, as a
  live invocation through its cleanup. The first run-ending signal ends the step (on the main thread
  `RunSignal` passes through it; a parallel item's step polls its cancellation) and the cleanup runs; a
  cleanup that the first signal cuts short runs once more, still registered.
  The third SIGKILLs the TUI's group and exits without cleanup, which leaves the tmux server; the
  server carries the attempt's result locator, so `resume` and `invalidate` refuse
  `resume_attempt_process_alive`, naming its pid, until the operator ends it.
- **agy fork result path.** Where a fork's model places a relative path is not stable: a fork launched
  from another directory has written into the source's workspace (probe P3b) and into its own launch
  directory (the live check L1). Its result path is therefore rendered absolute: a fresh attempt of an agy fork call
  renders the `file/2` text with the result file's absolute path on its `- path:` line, recorded as the
  rendering `file/2-absolute` in the step's `delivery` input part ([state](state.md)). Every other call
  keeps its rendering. Such a step's input digest holds the workspace's absolute location, so a run
  moved or copied whole sees a committed agy fork step's input as changed. Authors write the paths in
  the prompt as absolute paths: relative ones, declared output slots included, and files the model
  chooses to write may land in either directory. Running the call from the source's
  workspace is advice, not a requirement: the step trusts its launch directory for the TUI's session, so a
  directory the TUI has never trusted shows no dialog.
- **agy fork limits.**
  - Opening the source in a second TUI is what the vendor does to it. Verified by hand (probes P3b,
    P3c) for an idle source and for a source mid-turn on a background shell task in another TUI; not
    established for a source with an active `/goal`, one whose owning process crashed mid-turn, or one
    with a queued-message file from an unclean shutdown, where opening it might start work in it.
  - The step runs before the call's launches and before two-turn fixes its deadline, so it is outside
    `:timeout-sec`: its bounds and cleanup can add about four minutes.
  - Forks are kept: each attempt leaves a fork the size of the source in the store, named in its
    `session_source.json`. A step that ends after its Enter on `/fork` without naming the fork (a
    refusal `fork_not_confirmed`, `exit_not_seen` or `no_fork_id`, a run-ending signal, or a crash) can
    leave a fork that no record names; `agy conversations list` shows it. Remove forks with
    `agy conversations clean <id>…`.
  - A fork becomes the most recent conversation of the source's workspace, so `agy -c` there resumes
    the fork. A fork references the source's artifact folder; whether its model can write there is not
    established.
  - Not verified against the real CLI: the fork time of a large source (such as a 50 MB conversation)
    against the step's bounds; a source mid-turn through the built step (that check was by hand); a
    correction launch on a fork.
  - The step reads its own 160-by-45 pane. The confirmation block must be on that screen; in a much
    smaller pane the block scrolls off before it is read, and the step refuses `fork_not_confirmed`.
  - Each step needs `tmux` on the `PATH`. Two steps may open one source at once (a parallel map); each
    takes its own exit pair and newness check, so each item gets its own fork.
- **agy workspace.** Run a `:continue-session` step from the workspace the conversation was started
  in. From another directory, the conversation's earlier paths can pull the model's writes back to
  the first workspace. The step then fails closed with a missing result (`provider_result_missing`),
  and files may have been written outside the run's workspace. The runtime cannot know a
  conversation's first workspace, so nothing is refused before launch.
- **Run references.** No run-reference child reaches such a call: a path child must be effect-free
  and is compiled without provider externs (refused `trial_candidate_environment_not_admissible`
  before its run starts, and again on a retry of the parent), and a confined child refuses every
  provider effect before `started`.
- **Preflight**, before `started` (no memo row; the run stays resumable), through the executor's
  template lookup (`ProviderExecutor.session_preflight`):

  | Condition | Code |
  | --- | --- |
  | a Claude or Codex id that is not a canonical lowercase UUID; an agy id not `[A-Za-z0-9][A-Za-z0-9_-]*` | `provider_session_id_invalid` |
  | `:fork-session` on another CLI, or a Codex template with an option fork does not take; an agy fork when `tmux` is not on the `PATH`; a Claude or Codex fork with `:delivery :two-turn` (the message names two-turn) | `provider_session_fork_unsupported` |
  | `:continue-session` on a template that is not `agy` with a `resume_command` | `provider_session_continue_unsupported` |
  | no session with that id in the store of `CLAUDE_CONFIG_DIR` / `CODEX_HOME` (or `~/.claude`, `~/.codex`): unknown id, another provider's, another home; or its file cannot be read. For an agy fork: no readable `<id>.db` in `$HOME/.gemini/antigravity-cli/conversations/` | `provider_session_not_found`, naming the CLI and the home |
  | more than one file matches (a copied session file) | `provider_session_ambiguous` |

  The order: a two-turn call's template capability (`provider_two_turn_unsupported`, so plain `claude`
  gets that code), then the spend cap, then this preflight. An agy append's id is checked for its form
  only: there is no agy store reader, and an unknown conversation fails at launch with the ordinary
  launch failure code, never `provider_session_not_found` (not verified against `agy 1.5.20`). An agy
  fork's source is found by its file name, `<id>.db`, which is opened and not read.
- **Records.** The id is part of the node's `policy` and so of the step's input digest; the
  transcript is not an input. A fork attempt writes `session_source.json` beside `prompt.txt`, before
  its first launch, never naming a file's path: for Claude and Codex `cli`, `session_id`, the `home`
  searched, the source file's `size` and `sha256`, read at launch; for agy, after the fork step, `cli`,
  `session_id`, `home`, `agy_version` (`null` when unknown), `source_before` and `source_after` (for
  `db` and `wal`, each `{size, mtime}` or `null`: evidence for an operator, which gates nothing) and
  `fork_id`. A source gone or unreadable by launch fails the attempt with `provider_session_not_found`.
  A committed fork is reused without reading its source; a failed fork attempt forks the source again,
  as it is then, and an agy fork never reuses an earlier attempt's fork.
- **Paths.** The call runs in the run's workspace with the template's flags, but the copied
  conversation names the source session's directory and paths. Under a template that bypasses
  permission prompts (`claude_unrestricted_workspace`, every built-in Codex template) a fork can read
  and edit files outside the run's workspace. `claude` (launched as `claude_metered`) passes no
  bypass flag, so its default permission mode can deny the model's write of the result file (it did
  in the probe's scratch directory), and the call fails `provider_result_missing`; fork under
  `claude_unrestricted_workspace`.
- **Claude system prompt.** A fork runs under the source session's recorded system prompt (the
  CLI's default `--system-prompt-snapshot on`), not the launch's. The runtime keeps that default.
  `claude ... --resume ID --fork-session --system-prompt-snapshot off` makes the launch's prompt apply
  instead (Claude Code `2.1.332`). Project instructions travel in the copied transcript whatever the
  flag says.
- **Metering.** The call's own usage is recorded, never the source session's as the call's own
  ([launches with history](#launches-with-history)): a Claude fork's `result.usage` (the session
  total as an upper bound when it ran a subagent); a Codex fork
  has no baseline, so it records the thread's total as an upper bound (`reason:
  "includes_session_history"`), which the spend cap counts; an agy fork records each launch's own
  `step_update` usages, the fork step none. The inherited context is billed on every call, and the spend cap
  is checked before a call, not during it, so one call on a long session can overshoot the cap by
  the price of that whole context.
- **Probed** on 2026-11-29 against Claude Code `2.1.332`, `codex-cli 0.172.0` and `agy 1.5.20`:
  - A Claude or Codex fork leaves the source file's size and digest unchanged, repeats no earlier turn
    on stdout, and works from another directory than the source's.
  - An agy append names the same conversation.
  - An unknown agy id is not probed.
  - The agy fork's screens, keys, exit pair and store change were established by hand on `agy 1.5.20`
    (probes P3b and P3c, 2026-11-30): a turn on the fork recalled what only the source was told, its
    stream named the fork, and the source's `.db` digest did not change.
  - The fork step as built ran once against `agy 1.5.20` (the plan's live check L1): a two-turn
    `:fork-session` call in a `:parallel 2` map, one item launched from the source's directory and one
    from another, with an idle TUI open on the source. Each item forked once, the two forks were new
    and distinct, every launch named its own fork, the item from the other directory committed through
    the absolute result path, the source's `.db` size and mtime were unchanged, and each attempt's
    usage was complete.
  - The fork step ran again against `agy 1.5.23` with the session-only trust (live check L2,
    2026-12-03, plan ledger): two items in parallel, one in the source's directory and one in a directory
    nobody had trusted. Both steps succeeded with forks new and distinct, each TUI's argv carried
    `--settings` with that item's launch directory as a real path, both items committed, the owner's
    `settings.json` was byte-identical with its mtime and named neither directory, `session_source.json`
    recorded `agy_version` 1.5.23 with the source unchanged, usage was complete, and nothing was left.
    By hand, in the untrusted directory with the setting, no trust dialog showed. The step's own
    screens on 1.5.23 were not captured: that no dialog and no notice disturbed it is inferred from its
    success and from each step ending in about 1.4 s, before the notice shows. Not run live: a launch
    directory holding `.agents/hooks.json`.

  The [capability matrix](../docs/capability_status_matrix.md) row says what ran.

## Two-turn contract delivery

`:delivery :two-turn` on `provider-result` gives a call its output contract in a second turn of the
call's own session ([design](../docs/design/provider_two_turn_contract_delivery.md)). It is an ordinary
`provider` effect (policy `delivery: "two-turn"`). It requires a checked prompt, including through a
specialized `Prompt[T]` parameter or role. Any ordinary `:timeout-sec` form or none is allowed, including
in a parallel-map item. It is refused at compile time on an agent turn (`agent_turn_option_unsupported`),
beside `:continue-session` (`provider_result_session_two_turn_unsupported`, also by the independent
checker) and with `:materialization-attempts`, which stays a phased keyword. Beside `:fork-session` it
compiles and is decided at preflight by the bound template: an agy fork delivers in two turns, all
three launches resuming the fork ([agy fork](#agy-fork)); a Claude or Codex fork is refused
`provider_session_fork_unsupported` before `started`, the message naming two-turn. So `compile`,
`--dry-run` and the language server do not flag a Claude or Codex two-turn fork; `run` and `resume` do.

- **Capability.** The template, looked up as it will be launched, needs `session_support` with a
  `fresh_command`, a `resume_command` and the metadata mode `claude_stream_json_stdout`,
  `codex_exec_jsonl_stdout`, `agy_stream_json_stdout` or `pi_json_stdout`. Built-ins that have it:
  `claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace`,
  `codex`, `codex_gpt55`, `agy`, `pi` and their `_metered` and `_plain` twins (a twin keeps its template's
  session commands). Any other template (`claude`, `claude_sonnet_summary`, `claude_haiku_summary` and
  their twins, `gemini`, OMP) is refused `provider_two_turn_unsupported`, naming it, before `started`:
  no memo row, no launch, no one-turn fallback.
- **Launches**, one attempt, one working directory and one environment
  (`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` included). The canonical prompt `C` is cut into the task `T1`
  and the contract suffix `T2` (`T1 || T2 == C`, the bytes a composed call sends). Launch 1 sends
  `T1`. A fresh headless task uses `fresh_command` with any applicable input flags. The interactive
  route below identifies the terminal session. An `agy` fork resumes the fork with closed input
  even under `--chat`.
  Launch 2 runs the resume command with the task session id and exactly `T2`. When the result
  then fails validation, launch 3 resumes the same session
  with one line saying the result did not pass, the validator's code and message (at most 2,000
  characters), and `T2`; never `T1`. A valid result ends the sequence and commits as for any call;
  one still invalid after launch 3 fails the attempt with the validator's code
  (`provider_result_missing`, `provider_result_invalid`, ...). A launch that exits nonzero, times out,
  prints no session id, names another session on a resume, or exits 0 with its stream ending in an
  error (`is_error`, a failed turn, an agy status other than `SUCCESS`) fails the attempt
  (`provider_exit_nonzero` or `provider_timeout`) and no later launch is made.
- **Interactive (`--chat` given).** A call bound to `claude_unrestricted_workspace`, `codex_unrestricted_workspace`,
  `codex_gpt55_unrestricted_workspace`, the built-in `agy`, or `pi` (and its twins) runs its task turn in its CLI's own terminal in place of
  launch 1 when it can ([Interactive task turns](#interactive-task-turns-run---chat)).
- **Open input by default.** For a fresh headless task without `--no-chat`, launch 1 of a call bound to
  `claude_unrestricted_workspace`, `agy` or `pi` is an [open-input call](#open-input-calls-run---chat).
  The first prompt is `T1`. Pi sends a state request before each RPC prompt.
  The attempt has `messages/`. `messages/closed` is created when launch 1 ends,
  before launch 2, so an operator message reaches the task turn only and one sent later is refused
  `input_closed`. Launch 2 resumes the session id launch 1 printed (for `agy`, its `conversation_id`).
  Launches 2 and 3 never open their input. Pi requires [settlement](#pi-transport-and-sessions).
  Claude and `agy` use the last `result`, so an operator's turn
  that ends in an error fails launch 1, and the attempt, even when the first turn succeeded. Run once
  against the real `agy` (a messaged task turn, then the contract launch); otherwise covered by stand-ins.
- **A launch workspace.** In a parallel-map item with `:workspace`, the sentences saying where
  relative paths resolve stay in `T1`; the sentence naming `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` as the
  result's destination ends `T2` instead. Such a call's `C` differs from its composed twin's in that
  sentence's place only; composed calls' bytes are unchanged.
- **One deadline.** With a timeout, the deadline is taken before launch 1; each launch's process
  timeout is the whole seconds left, and no launch starts with less than one second left
  (`provider_timeout`). Without one, no launch has a timeout.
- **Records.** `prompt.txt` is `C`. `stdout.txt`, `stderr.txt` and `activity.txt` are opened once
  and every launch appends to them, so `stdout.txt` is each launch's raw stream in order. `usage.json`
  reads each launch's stdout on its own and merges them by the codec's rule
  (`orchestrator/providers/usage.py`, `MERGE_RULES`): `sum` keeps the rows of every launch that
  reported, in order; `last` keeps the last reporting launch's (a launch that reported nothing, such
  as a correction cut off, falls back to the latest one that did, never to zero). The rules, each
  from a probe (plan ledger): Claude `last`, since a resumed launch's `result.modelUsage` and
  `total_cost_usd`, which the reader takes, are the session's totals (probe T-C, Claude Code
  `2.1.332`: the contract launch reported launch 1's figures plus its own `result.usage`); Codex
  `last`, since a resumed launch's `turn.completed.usage` is the thread's total (probe T-X2,
  `codex-cli 0.172.0`: the contract launch reported 1,450 output tokens after a task launch of 1,122
  and three short commands); agy `sum`, since the reader sums the launch's own `step_update` usages
  and never the cumulative `result.usage` (probe T-G, `agy 1.5.20`). The usage is `complete` only
  when every launch reported complete usage, its `reported_cost_usd` is set only when every launch
  gave one, and it is `unknown` only when no launch reported. `last` applies to a fresh session.
  A fork or a resumed agent turn with earlier history is read
  as a [launch with history](#launches-with-history) instead.
- **Spend cap.** A two-turn call is judged by its template's session transport, so it is metered on a
  built-in name, its `_metered` twin and its `_plain` twin alike: `<name>_plain` selects the unmetered
  plain command, which a two-turn call never launches. The cap is checked once,
  before `started`; later launches are not gated, so a capped run can overshoot by a whole call, and in
  a parallel map by every item running at once.
- **Crash and `resume`.** The ordinary provider rule: an attempt interrupted before its commit, between
  launches included, is rerun on `resume` (`effect_rerun`) at the next ordinal, in a fresh session,
  with the task again, over the workspace as the first attempt left it. A committed step is reused
  without a launch. Re-sending only the contract to the old session is not done. A
  [retry inside the run](#retry-inside-a-run) reruns the whole call the same way.
- **Probed** on 2026-11-30, one run per CLI, no correction launch (plan ledger): Claude Code
  `2.1.332` under `claude_unrestricted_workspace`, `codex-cli 0.172.0` under
  `codex_unrestricted_workspace` (the resumed launch read its prompt through `-`) and `agy 1.5.20`
  under `agy`. Each committed a code word only the task launch was given, with both launches naming
  one session. Not run against the real CLIs: a correction launch, a kill between launches, a
  parallel map (except an agy fork's, [agy fork](#agy-fork)), the `_metered` and built-in `codex` templates, and agent turns on the two
  unrestricted Codex templates.

## Retry inside a run

Under `--max-retries N` ([CLI](cli.md#evaluated-execution-target-235), "Retry") the invocation that
saw an attempt fail starts the effect's next attempt itself, after a wait, at most `N` times for
one effect. The next attempt is the one `resume` would start: the next ordinal in a new attempt
directory, every check before `started` made again, a fresh session for a two-turn call, over
whatever the failed attempt left in the workspace. Nothing is rolled back, and a result file the
failed attempt left is never read as the new attempt's. No line about the retry is written into
an attempt's files.

| Class | What the runtime sees | Policy |
| --- | --- | --- |
| Transient | `provider_exit_nonzero` (any exit status, a stream that ends in an error marker, a transport failure) or `provider_timeout`, on an effect of class `provider` | Retried |
| Contract | `provider_result_missing`, `provider_result_invalid`, `provider_result_unreadable`, `provider_result_contract`, `provider_result_projection`, `provider_slash_result_invalid` | Never. A two-turn call corrects a wrong answer once inside its attempt. A phased call can correct up to `:materialization-attempts` times. |
| Permanent | `provider_final_text_unsupported`, `provider_slash_unsupported` (also after launch), every refusal before `started` (among them `provider_timeout_nonpositive`, `provider_two_turn_unsupported`, a session-source refusal, `spend_cap_reached`, `spend_cap_unmetered`, `effect_input_diverged`); `provider_preparation_failed`; a failure of the run's own records (`memo_*`, `view_write_failed`, `reserved_run_root_changed`, `effect_attempt_path_exists`, `effect_attempt_allocation_failed`) | Never |
| Usage limit | An ordinary CLI can report `provider_exit_nonzero` or exit successfully without a required result. A managed Codex usage-limit event leaves the turn pending. | Apply the policy for the observed outcome. No automatic retry of a pending turn. |

A [managed direct Codex failure](#managed-codex-workers) reaches
this table only after confirmation. Transport loss, timeout or an ambiguous
interaction leaves the native turn unresolved and cannot schedule a new one.

A code the table does not name is never retried. A transient failure is still not retried when:

- the call declares that it must not repeat (`repeat: never`, a `:continue-session` call), which
  `resume` refuses too;
- its `exit_info.error.type` is `provider_process_cleanup_failed`: the runtime could not show that
  the call's processes ended;
- a person took part in the attempt: its directory holds `interactive.json` (the task turn ran in
  the CLI's terminal), its `messages/` holds a message or cannot be opened or listed, or a managed
  turn acknowledged a human answer or steer. A lead's answer or a monitor delivery alone does
  not count as human participation. Other calls
  of the same run are retried as usual. A known limit: under `--chat` a call whose client did not
  take the task and that then failed headless keeps its `interactive.json`, so it is not retried;
- a process of the attempt may be alive: before the `failed` row is written, a live same-user
  process carries an attempt locator under the attempt's directory (the scan `resume` applies to a
  pending attempt, read from `/proc`), or the platform cannot read process environments. The
  executor has already ended the call's process group; the scan finds a descendant that left it;
- the run has a spend cap and the cap's check, made when the failure is recorded with the failed
  attempt counted, refuses: a failed attempt whose `usage.json` is not complete and priced, or spend
  at or over the cap. A capped run therefore retries seldom, since a launch that fails early reports
  no usage. An attempt that left no `usage.json` is still in flight at that moment; the retry is
  scheduled, and the check before the next `started` refuses it, leaving the run without a terminal
  row, as any refusal does.
- the decision cannot be made: the attempt's directory, the journal or a usage file cannot be read,
  or a policy value reaching the runtime has the wrong type. The failure is recorded as it is
  without retry, and one `[retry_undecided]` warning names the cause.

Only effects of class `provider` are retried: an agent turn, a phased provider call, a run reference
(and every call of its child run), a command and a host-input request keep their own rules. A
`:fork-session` call is retried, its fork made again from the unchanged source session.

## Interactive task turns (`run --chat`)

Under `run --chat` or `resume --chat`, a `:delivery :two-turn` call bound to `claude_unrestricted_workspace`,
`codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace`, the built-in `agy`, or `pi` (and its twins) runs its task turn in its
CLI's own terminal (its TUI: Claude Code's, Codex's, Antigravity's or Pi's), which a person can attach to, watch and type
into ([design](../docs/design/provider_interactive_calls.md) N1 to N12; for `agy`, "The `agy` Client", AG1 to
AG12). The contract and correction launches stay
two-turn's headless resumes of the same session. The program, its digests, the step's input digest, the effect, the
memo and the committed value are those of the same call run without the flag; only the transport of the task turn
differs. No call keyword or binding selects it, and the default of `run` and `resume` does not: the flag must be
given ([CLI](cli.md)). Without it the call keeps its headless task launch
under the [ordinary input rules](#open-input-calls-run---chat).

- **Which calls.** A call bound to a built-in with a row in `INTERACTIVE_LAUNCH`
  (`orchestrator/providers/registry.py`: `claude_unrestricted_workspace`, `codex_unrestricted_workspace`,
  `codex_gpt55_unrestricted_workspace`, `agy`, `pi`, `pi_metered` and `pi_plain`).
  Pi follows the lifecycle and limits [above](#pi-transport-and-sessions). A template a workflow registers under one of those names, the
  non-Pi `_metered` and `_plain` names (`agy_metered` and `agy_plain` included), the built-in `codex` and `codex_gpt55`
  templates, a plain (one-turn) call, an agent turn, a phased call and a call of any other CLI never run
  interactive. An `agy` or Pi call runs interactive only with a `:timeout-sec` (`interactive_no_timeout` otherwise: its
  end rule can stall). For `agy` the launch directory is trusted for the TUI session
  (below). When it falls back, a two-turn `agy` call keeps its open-input task launch. Its turn reads `/proc`, so it runs on Linux only;
  nothing refuses it on another system, where the attempt fails once the client has started. A two-turn `agy` fork
  ([agy fork](#agy-fork)) runs its fork step first, then its task launch headless, resuming the fork, with its
  input closed as every fork's: its line reads `headless [interactive_fork_session]`.
- **One line per call.** Under `--chat` (given) each two-turn call prints, as it starts, one console line (its standard
  error, labelled inside a parallel map, not under `--quiet`): `two-turn task turn: <how> [<code>] <sentence>`,
  `<how>` being `interactive`, `open input` or `headless`. The interactive line ends with the command that attaches
  to type. A call runs its task launch as two-turn does, with open input where the template opens it
  ([Open-input calls](#open-input-calls-run---chat)) and headless with its input closed otherwise
  (including Codex, `pi_metered` and `pi_plain`), for
  these reasons, checked in this order:
  - `interactive_unsupported_template`: no interactive row;
  - `interactive_capped_run`: the run has `--max-cost-usd`;
  - `interactive_task_leading_dash`: `T1` begins with `-`;
  - `interactive_task_one_word`: `T1` has no whitespace inside it once its ends are trimmed (an empty task
    included), for every row: either CLI could read a lone word that names one of its commands as that command
    (`codex logout`, `claude update`), so such a task travels on the task launch's standard input instead;
  - `interactive_tmux_unavailable`: `tmux` is not on `PATH`, or its private server's reservation or adapter cannot
    be set up (nothing has launched yet);
  - `interactive_no_timeout` (`agy` and all three Pi bindings): the call has no `:timeout-sec`;
  - `interactive_store_unsupported` (`agy`): the conversation index (`conversation_summaries.db` in the client's
    `agy` home) is missing, its table `conversation_summaries` lacks a column the turn reads
    (`conversation_id`, `status`, `not_fully_idle`, `workspace_uris`), or it could not be read: a failed read (another
    `agy` start holding the index for a moment, as the items of one map do) is tried again for about a second first;
    a missing index or column is an answer at once; no version is refused;
  - `interactive_task_too_long`: the pane command would be 16,000 bytes or more;
  - `interactive_task_not_taken`: the client did not take the task within 60 seconds of its start (a dialog at
    start, such as Claude's folder-trust question in a git repository it has never opened, or Codex's sign-in
    screen), or exited before taking it. Claude has taken it once its transcript exists; Codex once the runtime has
    claimed a root rollout the client's session holds open (the end rule, below). While a read-write client is
    attached the 60 seconds do not run out: the hold covers the start as it covers the end of a turn (below), and
    when the client detaches the 60 seconds start again; the call's timeout still bounds it. A hold tmux cannot
    answer (its client listing fails or times out) reads as held, before the task is taken as after it, so the 60
    seconds do not run out while that lasts; only `:timeout-sec` bounds it (always present for `agy` and Pi; a Claude or
    Codex call without one is not bounded). This call has printed its interactive line
    already, so it prints a second line with the fallback and this reason. Before a Codex or `agy` call falls back,
    the runtime checks the store once (below); a session it finds fails the attempt instead. `agy` has taken it once
    the runtime has claimed a conversation whose transcript holds a `USER_INPUT` row; once the client has ended, a
    claimed conversation counts as taken even before that row is read (below). The launch directory is trusted for
    the TUI's session (below), so the CLI shows no trust dialog ("Do you trust the contents of this project?"); a
    dialog shown all the same (a release that ignores the setting) is refused at once, long before the 60 seconds
    and whether or not a person is attached: the runtime ends the turn as not taken and hangs the client up as any
    ending does (below), never answers the dialog, and the line names the directory and the remedy (open `agy`
    there once and answer it). A status
    still blocked for a sign-in when the 60 seconds end makes the line say that a sign-in is needed.
- **The task turn.** For Claude the runtime pins a new session id; Codex has no flag that fixes one, so its row
  takes none. The runtime creates `interactive.json` exclusively ([state](state.md#attempt-directories)), and
  starts the row in a new tmux server on a private socket (`/tmp/orc-peer-<token>/tmux.sock`, window
  `provider-interactive`), in the launch directory:
  `claude --model M --effort E --permission-mode bypassPermissions --session-id ID T1`, or
  `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model M --config model_reasoning_effort=E --config check_for_update_on_startup=false T1`
  (`--no-daemon` keeps the session's rollout with the client's own process, not with a shared background server).
  The client's environment is the one its headless launch would get (the result locator, the site key, the
  workspace root), without the template's `env_unset` names and without the exact names a surrounding Claude Code
  session sets (`SESSION_UNSET` but the locator). `activity.txt` gets the watch and type commands. The CLI's store
  is found from the client's environment, never the orchestrator's: Claude's `CLAUDE_CONFIG_DIR`, else `.claude`
  of its `HOME`; Codex's `CODEX_HOME`, else `.codex` of its `HOME` (the first branch of each is covered by
  stand-ins only). For `agy` the store is `.gemini/antigravity-cli` of the client's `HOME`.
- **The `agy` task turn.** No flag fixes a new conversation's id, so the row pins none and `interactive.json` has
  no `session_id`. Before the start the runtime lists `<home>/conversations/` and runs `agy --version` (recorded;
  `null` when it fails). The command is
  `agy --model M --effort E --dangerously-skip-permissions --settings '{"trustedWorkspaces": ["<D>"]}' -i T1`,
  `<D>` being the launch directory as an absolute real path (a call with `:workspace`, a map item's included: that
  directory; otherwise the workspace root), JSON-encoded, so any name survives; the CLI trusts it for this session
  only and writes nothing to the owner's `settings.json` (the owner's choice; [security](security.md)). It is sent
  with `AGY_CLI_OSC7501=on` and `AGY_CLI_OSC7501_MESSAGES=brief` added to the client's environment
  and to no other launch's, so the CLI reports its status to its terminal. Right after the start the runtime pipes
  the pane's output (`tmux pipe-pane -O`) into a filter of its own
  (`python -P -m orchestrator.providers.native_store_agy <attempt>/interactive-status.jsonl`, the module found on
  the `PYTHONPATH` the runtime gives it, never in the directory the job runs in; each `#` doubled for tmux), which
  keeps nothing of the screen and appends one line per OSC 7501 sequence (its time and value, or `too_long` past
  256 bytes; the bytes after a too-long sequence's opener are searched again, so a sequence among them is found
  however the output was split into reads). The pipe is attached after the client has started, so what the CLI
  writes before it, such as the start's `blocked` status for a sign-in, can be missing from the file; the rule
  needs none of it. A line of that file that is not a JSON object (the attempt directory is the agent's to write)
  reads as an unknown status. The
  claim: the call's conversation `C` is the one canonical UUID whose `<home>/presence/<C>.lock` the pane wrapper's
  one child (the CLI's own process, never matched by its `exe` link) holds open (`/proc/<pid>/fd`) and whose
  `<C>.db` was not in the listing; two such ids fail the attempt `interactive_session_ambiguous` once the client
  is ended. Until the claim each poll looks at the pane (`capture-pane`) for the trust dialog's sentence; after it,
  the pane is not searched. The runtime types nothing into the client and ends it by the hang-up alone (below).
- **The end rule.** Every 0.5 seconds the runtime reads the session's store, as complete lines from a byte cursor,
  never the pane's text. It ends the turn only when no read-write tmux client is attached. A read-write client holds
  the turn while it is attached, before the task is taken as after (the start grace starts again when it detaches;
  a refused `agy` dialog still ends the turn at once); the runtime shows it a notice and writes one line to
  `activity.txt` when a hold starts and one when it ends. The 3-second quiet window below is counted from the end of the last hold, never
  across one.
  - *Claude.* The session's transcript (`<config home>/projects/<dir>/<ID>.jsonl`) and Claude's process registry
    (`<config home>/sessions/<pid>.json` of a pid in the client's process group). The task turn has ended when an
    end marker (`system`/`turn_duration` or an interrupt marker) follows the task's prompt row, and the registry
    names the pinned session and has read `idle` for 3 seconds in a row. The registry reads `busy` while a
    background agent runs and `shell` (in one live call `waiting` instead) while a background shell command runs, so such work holds
    the turn open (*Live*).
  - *Codex: the claim.* The runtime reads which files the processes of the client's session (the pane leader's
    session, from `/proc/<pid>/fd`) hold open under `<home>/sessions/`. The one root rollout (its `session_meta`'s
    `id` equal to its `session_id` and to the id in the file name) that they hold is the call's session: the
    runtime claims it, keeps its id for the contract launch, and from then on reads only the processes that held it.
    Two root rollouts held before any is claimed count as a switch. A held rollout that is neither of the claimed
    session nor a root is logged once (`[interactive_rollout_ignored]`) and otherwise left alone.
  - *Codex: the end.* The session's threads are the rollouts those processes hold whose `session_id` is the claimed
    id, and every thread a `SubAgentActivity` item in them names. A rollout is at rest when its last `task_started`
    has its end (`task_complete` or `turn_aborted` with the same `turn_id`) and every line after that end is a
    `thread_settings_applied` or the `item_completed` of a `CommandExecution` or a `SubAgentActivity`; any other
    line, known or unknown, keeps it open until a further end. The task turn has ended when the claimed rollout
    has a turn end after its first `UserMessage` item, the claimed rollout is still held, every thread of the
    session is held and at rest (a named thread whose rollout is not held keeps the turn open), and all of that
    has held for 3 seconds with no new line in any of those rollouts. So the call waits for sub-agents and for the
    turns a goal starts, and a sub-agent that never ends holds it until its timeout.
  - *Codex: background commands.* The rollout does not show a shell command the agent left running, and Codex
    runs the agent's commands outside the client's session, so a Codex call neither waits for such a command nor
    ends it at the hang-up. In the live check a command started in the background was never seen running after
    the tool call that started it, and the file it was to write never appeared: such a command appears to end with
    its tool call (observed in two calls; inferred). A command still running after an interrupted turn wrote no
    line and started no turn while it was watched, and was gone with the client at the hang-up; whether a command's
    finishing starts a turn is not established. A workflow must not rely on one outliving its tool call.
  - *Codex: the check before a headless run.* Once a client that took nothing has ended, and before its call runs
    headless, the runtime looks once for a session the client may have started that it could not tie to it: a
    root rollout with `originator` `codex-tui` whose `cwd` is the launch directory (real paths compared), whose
    `session_meta.timestamp` (read as UTC) is no more than one second before the client's start or cannot be
    read, which no live process with a controlling terminal holds open, and which this run has not claimed for
    another attempt. Rollouts held by such a process are left out unread; of the rest, only files written since
    about two seconds before the start are opened, and only their first line is read; a file gone, or without a
    complete first line, is skipped; any other whose first line is not a `session_meta` of its own UUID id fails
    the call `interactive_store_unreadable`. A candidate fails the attempt `interactive_client_exited` and nothing
    runs headless, so a task that may have been taken is not run twice. A rollout the client's session was seen
    holding counts as taken in the same way, claimed or not.
  - *agy.* The authority is the status the CLI writes to its own terminal; the transcript
    (`<home>/brain/C/.system_generated/logs/transcript.jsonl`, complete lines from a byte cursor, read again from
    its start when it is shorter or has another inode) and `C`'s row of the conversation index (one `mode=ro`
    connection held from the claim to the client's end, opened again when the index's inode changes; never
    `immutable=1`) are witnesses that can only keep the turn open. The task turn has ended when, at every poll for
    3 seconds: the last status whose `state` field is not `idle` has the state `done` (an `idle` after a done, as a
    key typed at the prompt gives, leaves it so; `working`, `blocked` of any kind, a state on no list, a value
    without a `state`, no status yet and a pane no longer piped, `#{pane_pipe}` 0, keep the turn open); the
    transcript's last row is a `PLANNER_RESPONSE` with status `DONE` and no tool call after a `USER_INPUT` row, or
    its last two rows are a reply whose only call is `finish` and that call's `DONE` result row, or (a transcript
    the CLI compacted after the runtime read the task's input) it holds no `USER_INPUT` row, begins with a
    `CHECKPOINT` row and ends so after it; the index row reads
    `CASCADE_RUN_STATUS_IDLE` with `not_fully_idle` 0 (a missing row, a NULL and a failed read keep it open); and
    the client's process holds `C`'s lock and no other conversation's. So the call waits for a background command,
    a subagent and a timer the agent set, for which the status reads working, and not for a daemon, for which it
    reads done. A task taken stays taken when the CLI rewrites its transcript shorter.
  - *agy: what holds the call.* A background command, a subagent and a timer the agent set hold it until the turn
    their report or the timer starts has ended; a long or recurring timer holds it to its timeout. A daemon (a
    command that never ends) does not hold it, and a task must not rely on one being alive for the contract turn.
    The CLI moves a foreground command that runs longer than about 3 seconds to the background, and its end starts
    a turn of its own, which the call waits for. A line typed during a turn runs as a turn of its own after the
    current one, and the call waits for it. A key typed at the prompt after the turn has ended, with nothing
    submitted, turns the status to `idle` and does not hold the call once nobody is attached; a submitted line
    turns it to `working` and holds the call until its turn ends. A turn interrupted with Esc never reads `done`
    (the status reads `idle` and the transcript ends on a `CANCELED` row), so the call stays open until a further
    line's turn ends or the timeout. A question the agent asks (`blocked`, kind `question`) holds the call until
    someone answers it in the terminal or the timeout.
  - *agy: notices of a stalled rule.* Once the task has been taken, each once a turn, as one line to
    `activity.txt` and one to the console, `[<code>] Interactive task turn: <sentence>` naming the `agy` version and
    the last one checked (1.5.23): `interactive_status_unseen` (no status 30 seconds after the claim),
    `interactive_status_unpiped` (the pane is no longer piped; written at once), `interactive_status_blocked` (a
    blocked status has stood 30 seconds; the line names its kind, and for `question` says where to answer),
    `interactive_status_unknown` (a state on no list, a value without a `state`, a value too long or a line that is
    not JSON has stood 30 seconds; the line names the state), `interactive_status_held` (done has stood 30 seconds
    while the transcript or the index objects; the line names which). The call still waits for its timeout.
  - *agy: stated limits.* Any process of the owner's account can write a status sequence to the pane's terminal,
    and a written done is read as the CLI's; the witnesses must still agree. An index file replaced while the old
    file's `-wal` and `-shm` stay under its name (the held connection keeps them) may be read through that stale log,
    so the index may not object when it should; it is a witness only, and the status and the transcript still
    decide. A replacement that removes the old log with the file is read correctly. Before a conversation is
    claimed, the trust dialog's sentence anywhere on the pane, the agent's own output quoting it included, ends the
    turn as not taken; the check before a headless run then finds the conversation, so the attempt fails and nothing
    runs twice. A transcript the CLI rewrites in place, with the same inode and no shorter than the cursor, is not
    read again from its start. The status filter is started with `-P`, which needs Python 3.11 or later, as the
    package does.
  - *agy: the check before a headless run.* Once a client that took nothing has ended, a claimed conversation (the
    lock comes about half a second before the prompt is stored, and its rows land up to 3 seconds late), or a
    conversation new since the listing whose transcript holds a `USER_INPUT` row and whose index row names the
    launch directory (real paths compared, the URI decoded), fails the attempt `interactive_client_exited`, so
    nothing runs twice. It reads each new conversation's transcript first and its index row only when the
    transcript holds an input. A check that cannot look fails the attempt `interactive_store_unreadable` and does
    not run headless: `conversations/` that cannot be listed, a new conversation's transcript line that is not JSON,
    or the unreadable index row (a locked index included) of a new conversation with an input. When it finds
    nothing, the call runs its open-input task launch.
- **Ending the client.** The runtime closes the pane (`kill-pane`), gives the client's process group 5 seconds to
  empty, then ends whatever is left and the server, with proof of absence (design N7). A cleanup it cannot prove
  fails the attempt `interactive_cleanup_incomplete`. It then writes `session.jsonl` and `interactive-turn.json`
  ([state](state.md#attempt-directories)) and runs the contract launch, resuming the pinned id (Claude), the
  claimed rollout's id (Codex: `codex exec resume ID - --json`) or the claimed conversation (`agy`:
  `--conversation C`), under what remains of the call's one deadline. The `agy` client is ended the same way, by
  the hang-up alone, and the status filter, a child of the tmux server, ends with it. The `agy` conversation stays
  in the owner's store, as a headless call's does (`agy conversations clean <id>` removes it, given its id).
- **Failures.** `provider_timeout` when the call's deadline passes during the turn (a hold included);
  `interactive_client_exited` when the client exits after taking the task and before the rule held (quitting
  it, for one), and, for Codex and `agy`, when the check before a headless run finds a candidate;
  `interactive_session_switched` when the client has moved to another session and no read-write client holds it
  (the old session is not resumed): for Claude the registry names another session (`/clear`, `/resume`), for Codex
  a pinned process holds a root rollout of another id (`/new` followed by a prompt, a resumed or a forked session),
  for `agy` the client's process has held another conversation's lock since the claim (`/fork`, `/resume`; a
  return to the claimed conversation does not undo it);
  `interactive_session_ambiguous` (`agy`) when the client's process holds the locks of two new conversations;
  `interactive_store_unreadable` when the store cannot be read: a line of a transcript or rollout that is not JSON
  (one of `agy`'s status file reads as an unknown status), a Codex rollout whose
  first line is not a `session_meta` of its own id or whose turn event has no `turn_id`, a store file gone or
  unreadable when it is copied, a header the check before a headless run does not recognise, or what the `agy`
  check cannot read (above). A run's signal
  ends the turn as for a headless call (see [CLI](cli.md)).
- **Typing.** A line a person submits during the task turn reaches the session as the CLI handles any typed line:
  it joins the running turn or starts a further one, and the contract waits for it (in Codex a line typed during a
  turn joins it as a further `UserMessage` item, and one typed after its end starts a new turn). The result is
  still the typed result validated against the contract, so a steered result commits as any other. Text left
  unsubmitted is lost when the client ends, and nobody can type into the contract turn. Each poll of the end rule
  appends to `activity.txt`, once and in order, `Operator (terminal): <text>` for each new line the record's
  `typed` counts on Claude, Codex and Pi. Claude uses human prompt rows and absorbed
  `queued_command` prompts. Codex uses the `content` text of `UserMessage` items after
  the task in the claimed rollout. Pi uses user messages after the initial task
  in the pinned native session. Each entry occupies one terminal-safe line.
  Task notifications, meta rows, peer messages and text injected by Codex are excluded. A Claude line shows its `text`
  blocks only, without a pasted image beside them; a line with no text the runtime can read (an image alone) is
  counted but shows nothing. A line stored in the moment between the last poll and the hang-up is counted but not
  shown. Rows the CLI writes itself may be shown as a person's line where they are stored as such, which no real
  store has been checked for: in Claude, a slash command's name and its local output if stored as `user` rows that
  are not meta; in Codex, a message another process queued (`codex queue`) if it lands as a `UserMessage` item.
  Both were already counted in `typed`. `agy` shows none: its `USER_INPUT` row holds the
  line inside text the CLI adds, whose end is not established. `orchestrator message`
  refuses such a call `no_open_input`. In `agy` a line typed during a turn runs as a turn of its own once the
  current one ends (the CLI's default), and its record's `peer` is 0. No registry announces a Codex session to
  other sessions, so its record's `peer` is 0; another process of the owner that knows the session's id can still
  queue a message for it (`codex queue`).
- **Usage.** The task turn has no stream, so `usage.json` is two-turn's merge of the contract launches, marked
  `complete: false` with `reason: interactive_task_turn`; `report` prints the step's tokens as a lower bound and
  its cost as unknown, and a later `--max-cost-usd` of the run refuses `spend_cap_unmetered` (cause
  `attempt_unmetered`). An attempt whose task turn failed or was interrupted has no contract launch: its
  `usage.json` is `{"status": "unknown", "reason": "interactive_task_turn"}`, `report` shows its cost as unknown, and
  a later `--max-cost-usd` of the run, or a capped `resume`, refuses `spend_cap_unmetered` likewise. A call that
  dispatched nothing (its interactive launch could not be prepared, or it fell back before its client started)
  keeps the usage of an attempt that dispatched nothing. An `agy` call's task turn is not metered either (its
  merge rule is `sum`, so no contract launch covers it), and under a cap a Gemini model is refused as unpriced
  before the `interactive_capped_run` line. Live, Claude's contract launch reported totals at least
  the transcript's sum for both turns, and Codex's contract launch reported the thread's running total over both
  turns, equal to the rollout's last count after the contract turn; no exact reconciliation is made, and the usage
  stays `complete: false` for both CLIs.
- **Verified** against the real `claude` 2.1.333 on 2026-11-30 (design *Live*: L0, the registry probe and L1's two
  runs, on commit `ea8b87226`), and again on 2.1.334 on 2026-12-02 by two calls of the end path as moved behind
  its reader (plan T3.0's re-check, commit `7e0abf8bf`): a background shell command holding the turn, the hang-up
  leaving nothing behind, the contract launch resuming the pinned session and committing, and the three record
  files. Covered by stand-ins only for Claude: the fallbacks other than a direct start, a timeout, a signal,
  `resume` beside a surviving client, the switched session, a peer message, the record's counts, a store that
  cannot be read, a one-word task, and a config home taken from `CLAUDE_CONFIG_DIR` (L1 used `HOME`'s `.claude`).
  **Codex:** verified against the real Codex CLI 0.172.0 with `gpt-6-luna` on 2026-12-02 (L1-Codex: one TUI turn
  by hand, then five calls through `run --chat` on the code as built; plan ledger): the claim, with the pane's own
  `codex` process holding the root rollout and its writer lock until the hang-up and no process outside the
  client's session holding either; no dialog in a new scratch directory outside git, with the prompt submitted as
  the argument; the hang-up, with the client gone within 0.2 seconds, nothing written as it exits, and no process
  of the client's session, tmux server or reservation left; the contract launch resuming the claimed session,
  appending to the same rollout and committing a word given only in the task turn; a switched session (`/new` and
  a prompt) failing `interactive_session_switched` with no contract launch; a client that took nothing falling back
  headless (`interactive_task_not_taken`) after the start grace; and the record files. A further call (2026-12-03,
  plan ledger) verified, in a call held by a read-write client: a line typed during a turn joining it as a further
  `UserMessage` item, a line typed after its end starting a new turn, an Esc giving `turn_aborted` (an end), and the
  record's `typed` reading 3 for three lines submitted; the hold and its release with typed turns; and that the
  agent's commands carry the result locator in their environment (each a child of the pane's `codex`, in a session
  and process group of its own, with no terminal), so `resume` sees one that outlives a killed run. Answered in
  part: a command left running (above). Covered by stand-in tests only: sub-agent threads; a goal's turns;
  `codex queue`; and a store home taken from `CODEX_HOME` (the live checks used `HOME`'s `.codex`).
  **agy:** verified against the real `agy` 1.5.22 with `gemini-4-hydrogen` on 2026-12-02 (L3; design *Live*,
  plan ledger). By hand, on the CLI alone: the terminal status and its values (`blocked` for a sign-in and for a
  question, `idle`, `working` through a turn and while a background command, a subagent or a timer was
  outstanding, `done` after a finished turn and with only a daemon running), a status sequence in a tool's output
  removed by the TUI before it reached the pane, the lock the CLI's own process holds and its move after `/fork`,
  the hang-up (the client gone within 0.31 seconds, the lock released) and a headless resume of the conversation
  after it. Through `run --chat` on the code as built, two calls. One unattended, whose task started a subagent and
  a daemon: the rule waited for the subagent's report turn and ended the turn with the daemon running, and half a
  second after the hang-up, and again 30 seconds later, nothing of the client was alive, the daemon included, and
  nothing carried the attempt's result locator. One held by a read-write client, with a line typed during a tool
  call, a further line after the turn's end, an Esc in a turn, and a key typed at the prompt after the end and
  deleted: nothing ended while the client was attached, the attached terminal received no status sequence, and the
  rule ended the turn about 3 seconds after the detach. In both the contract launch resumed the claimed
  conversation and committed a word given only in the task turn, and the three record files and
  `interactive-status.jsonl` were as [state](state.md#attempt-directories) states them. The session-only trust,
  against the real `agy` 1.5.23 with `gemini-4-hydrogen` on 2026-12-03 (stage D; plan ledger): by hand, with no
  model turn, a directory never trusted showed the trust dialog without `--settings` and none with it, the
  owner's `settings.json` unchanged; through `run --chat` on the code as built, unattended, in a workspace root
  the CLI had never trusted and again from a symlinked path to it: no dialog, the TUI's argv carrying `--settings`
  with the launch directory's real path before `-i`, `settings.json` byte-identical with the same mtime and the
  directory not among its trusted entries afterwards, the contract launch resuming the claimed conversation and
  committing a word given only in the task turn, nothing left at the hang-up or 30 seconds later. The runtime's
  working directory was already the real path there, so the resolving in the setting's value is pinned by a unit
  test only. The same trust through the fork step ran live on 1.5.23 too ([agy fork](#agy-fork), L2). Covered
  by stand-in tests only (`tests/fixtures/providers/fake_agy.py`): a dialog shown all the same refused through
  the built turn, a workspace holding
  `.agents/hooks.json` (no test runs hooks), a hold before the task is taken (for all three CLIs), the sign-in
  case, the notices of a stalled rule, a compacted transcript, the
  `finish` ending, a replaced index, signals and `resume` beside a client a killed run left, `/fork` through the
  built turn, two clients in one directory, and the fallbacks. Not checked by either, and stated as limits above:
  an index replaced under another database's log, the agent's output quoting the trust sentence before the claim,
  a transcript rewritten in place.

## Scoped observation adapter

The checked observer coordinator can attach an `on_progress(kind, text)` sink
before dispatch. For built-in Codex JSONL calls and agent turns the sink receives
only `progress` from native `agent_message` completion items, and `tool` with the
native tool type on its first start. Pi JSON calls emit completed public assistant
text and tool names at execution start through the same sink. It requires one observed session identity
and, on continuation, that identity must match the requested session. Missing,
conflicting or wrong identities do not supply evidence. Reasoning, user input,
tool arguments and tool results are excluded. Existing readable activity displays
retain their separate rendering. The coordinator owns activation/effect/attempt
identity and event sequencing. It adds source attempt starts, committed/failed
outcomes and supersession markers across sequential providers and commands;
late progress from a superseded attempt is tagged stale. A raw callback is not
journal authority.

Within the group, only the observed source can use ordinary text on the same verified Codex stream.
Reviewer turns require an explicit checked result and a coordinator-owned flag after checked watch
ownership. `ProviderExecutor.reviewer_preflight` rejects every provider except
an unmodified built-in metered Codex or Pi session template (`_plain` refuses); the coordinator must call it
before starting the source. Fresh and resumed Codex reviewer launches remove sandbox
bypass, put `--sandbox read-only` before the `resume` subcommand, and pass
`--output-last-message` with the absolute attempt-private result path. The
reviewer returns the required JSON as its final response, and the trusted CLI
writes it. Existing typed result validation still governs settlement. Render
`observer_reviewer_prompt` before freezing input digests; the executor does not
rewrite the prompt. Keep the result path marker in native history for recovery.
Reviewer turns use closed input and their own continuing session.

Pi reviewers retain the built-in context and ambient-extension opt-outs and add
`--tools read,grep,find,ls`. This is the trusted installed Pi 0.84.2 tool allowlist,
not OS filesystem isolation. Ambient skills also stay disabled; review criteria
must be explicit in the prompt or supplied through a readable file path.
After identity and `agent_settled` validation, the
host exclusively writes the last assistant message to the private result path;
earlier assistant prose remains activity, never part of the typed result. Native
marker and successor checks still govern continuation and recovery. An interrupted
continuation without the result fails recovery and is never silently appended again.

These profiles trust the installed CLI and the host. Codex tool sandboxing
limits writes; it is not a confidentiality boundary for workspace, native stores,
run journals or credentials. It adds no session segregation or protection against
hostile host processes. The writer retains its usual host authority, including
access to reviewer state: use trusted writers. Stand-in adapter checks cover the
launch flags, live evidence, host-owned result and continuation on Linux; they do
not independently qualify Codex's sandbox enforcement or real-provider behavior.


## Managed restricted turns (target 2.40)

Use [target 2.41](index.md) for all source in the workflow. See the
[CLI requirements](cli.md#managed-live-controls-target-240) for launch
and capacity. A [Pi lead](#scoped-pi-leads) can answer a
[Codex worker](#managed-codex-workers). A [skill checker](#codex-skill-checkers)
runs in a separate session.

Managed calls require checked results. An Agent allocation used for managed work
cannot also carry ordinary text, even outside the scope or through another binding.
The checked run writer binds access to an Agent allocation before it enters a lead scope. Preflight checks
every reachable allocation for that scope, including helper arguments and alternate bindings. The writer checks
the selected allocation again at entry. A restricted profile fixes
the command family, session transport, result channel and access ceiling for that allocation, including ordinary
program turns and continuation. A workflow provider declaration cannot register a restricted profile. If the runtime
has no qualified managed adapter or the adapter lacks the required result channel, launch and dry-run refuse before
dispatch. See the [managed interaction design](../docs/design/live_workflow_interaction.md) for rollout status.

The code-owned `pi-restricted-json.v1` profile uses the built-in metered Pi JSON session template, in closed-input
fresh and resume modes. It adds `--no-tools --no-mcp --no-themes --offline` to the built-in context exclusions and
runs under the [managed socket restriction](security.md#restricted-managed-provider-processes). A checked result
arrives as one JSON value in the final reply. The writer compares the live reply with the unique tool-free native
successor, bound to the attempt marker and previous native position. It validates the bytes against the checked
result and publishes them to the private attempt directory. A restricted profile supplies no file-write result
tool. Pi implements this checked result channel independently of question intake, reply delivery and steering.
Public managed provider dispatch depends on a qualified runtime adapter.

For [when-ready](dsl.md#checked-timing-forms-target-240) the writer
requires this tool-free profile, an exclusive fresh Pi allocation and an
explicit Bool contract. It sends the frozen condition and ordered evidence
as JSON data, with binary contents in base64. The result channel accepts
one checked Boolean from a verified native successor. A malformed result
fails the check. Only the same activation's prior checks may contribute
session history. No user input, lead tools, document reads or delegation
are available to this reviewer. Missing evidence consumes a check without
dispatch. The [journal](state.md#elapsed-deadline-records) binds the actual
prompt and snapshot to the turn. The private commit preserves the actual
terminal JSON for predicates and monitors. A valid JSON spelling can
include surrounding whitespace or Unicode escapes. The result digest
covers those exact bytes.

For [every](dsl.md#checked-timing-forms-target-240), the same tool-free
Pi profile carries checked String prompts in monitor and checker turns.
A monitor receives its saved observation as untrusted JSON data. The
writer enforces the Agent's exclusive session, advancing native predecessor,
metering, spend cap and a timeout of at most 600 seconds per turn.
A monitor failure can be advisory only when the session history is intact. A malformed result
or uncertain native append blocks continuation. Plain steering requires
the managed Codex profile with exact-turn delivery. The writer offers
bounded text through the checked delivery channel and waits for evidence
of acceptance. A headless command or a tool-enabled reviewer requires
separate admission.

### Codex skill checkers

A final checker call may use a bare `/skill:name` and an optional String
argument. A fixed skill call needs no Pi monitor. The built-in Codex
checker profile `codex-checker-skill.v1` requires a dedicated Agent, model
and effort in the invocation workspace. Before any launch the writer
checks the local skill and any literal argument. At dispatch the adapter
rechecks the exact bytes, registers the selected skill root and requires
one enabled catalog entry with the same name and path, no plugins and no
tool dependencies. Only the native Codex input uses the `$name` mention.
The writer requires the keyed user item, the separate model-input message
with the complete skill body, and matching native and live terminal text.
Each turn gets a fresh UUID. The result is the exact String reply. A native
mention by itself cannot prove delivery.

Steering with a command requires its own qualified native transport at
preflight and delivery. Codex 0.180.0 acknowledged both tested forms
without supplying the skill body to the model. Its skill steering stays
disabled. No command can use the plain steering channel or simulated keys.

### Exploratory Pi forks

The terminal navigator can offer a fork of the current closed head of a
completed tool-free managed Pi agent turn with a
[verified checkpoint](state.md#optional-pi-checkpoint-evidence). The run
must be complete and have no active writer. The adapter checks a unique
regular file under its configured session root, the full bytes, the header
identity, the exact successor of the recorded predecessor, the attempt
marker, prompt and reply. It verifies the complete `prompt.txt` against
the committed input digest. Pi 1.10.0 may omit one final LF from the
native user text. Every other byte must match. A continuation needs its
predecessor's checkpoint and the same bytes through that closed position.
Missing or changed evidence, a linked or relocated file, and additional
rows preclude the action. The navigator never truncates a later history.

After explicit confirmation of context disclosure and separate provider
spend, the adapter starts `pi --mode rpc --fork FILE` with a private copy,
a disposable working directory and a separate session root. It uses the
allocation's model and effort, the tool-free flags above and the existing
socket scope. The host CLI uses its subscription login. The child gets a
positive environment and no workflow inputs or inherited controls. The
trusted-host boundary still applies to the executable, account state and
global configuration. The tool restrictions limit model actions. The
socket scope does not confine filesystem writes by the host CLI itself.

Before accepting a prompt, the adapter requires a distinct idle session,
its own file, an exact parent copy, identical non-header bytes, consistent
entry and message lists, and no discoverable commands. It checks the
source again on use. One plain text prompt up to 8,192 UTF-8 bytes has
a 120-second deadline. The adapter verifies the terminal events, usage,
stable identity and closed successor before displaying a reply. A refused
or uncertain dispatch ends the fork without a retry. The private session
is discarded on exit. No workflow budget, result, journal or native
source changes through this route.

Pi 1.10.0 may emit one system message before the new user message to
record the clone's private working directory. Its start and end must
match. The message has exactly the system role, empty content, an integer
timestamp and a single `cwd` section containing the absolute private
directory between `<cwd>` and `</cwd>` on separate lines. The closed
file must retain the entire idle clone and append exactly the observed
messages in order. These comprise the optional directory update, one
user message and one assistant reply.

The scoped Pi lead, ordinary session continuation, Codex and agy lack
this proof. Managed profiles have no separately attachable native viewing
or typing channel. The navigator can show activity and recorded exchanges
and use the checked writer for offered controls.

### Scoped Pi leads

The code-owned `pi-scoped-lead-json.v1` profile pins a Pi lead allocation
for its entire session. It uses the same closed input and context
exclusions, with `--tools orc_steer` and one packaged extension. The
extension's startup record confirms that the registered and active tool
sets each contain only `orc_steer`. The adapter checks that record in
the attempt diagnostics. Missing or ambiguous startup evidence leaves
the result unproven. The tool-free profile remains available for checks
that require no tools.

A responder input includes a frozen map of selection keys to activation
paths for the active exposed workers granted to its scope. The
`orc_steer` tool records a proposal with a selection key and bounded
plain text. The adapter matches the marked user successor, all
assistant messages and tool results to the native session and captured
JSON events. Each call needs exact execution start, successful end and
fixed proposal result. The final assistant message supplies the checked
JSON result. All assistant calls contribute usage and the extension
declines background prompt-cache refreshes. The adapter retains
the exact closing native position, including trailing metadata.

After result verification, the writer checks the response generation,
scope and frozen selection before it offers any proposal to its still
active worker. The target adapter establishes delivery independently.
The Pi tool reports only that it recorded a proposal. Recovery can
reconstruct the checked result from retained evidence and reconciles
previous offers without submitting proposals again.

A response with a valid checked result and an unknown choice advances native history and leaves the question open
for the next responder. An unproven terminal reply or continuation leaves the native turn pending. Service turns
use the allocation's model, metering and cap. The writer bounds each responder's timeout by its assigned share of the
interaction deadline, with native timeouts dispatched in whole seconds.

### Managed Codex workers

The code-owned `codex-managed-json.v1` profile uses a keyed app-server turn
with an explicit model and effort, ChatGPT login, read-only tool sandbox,
network disabled in that sandbox and approval policy set to `never`. The
bridge disables hooks, refuses a configured notify command and disables
each MCP server found in the effective workspace configuration. Managed
turns pass no execution environments. The process tree enters the managed
socket scope. A direct worker receives a
fresh native turn. A managed Agent keeps its profile for the session and
must prove each native successor against the original request, attempt
marker, predecessor and checked terminal reply. The response to `turn/start`
and the start notification must agree on the native turn. A conflicting
identity, failure status or error prevents success. Check notices as they
arrive and wait for the matching response before granting live controls.
The writer alone validates and publishes the bounded terminal JSON.

Codex question provenance comes from the reserved `orc_ask` tool and its
checked question schema. Ordinary app-server user-input callbacks,
approvals, credential requests and other tools receive no delegated
answer. The writer's reply must match a successful native completion of
the specific tool call and includes an action key in the result. A steer
uses the active turn as `expectedTurnId`, and needs both the matching RPC
response and a same-turn user item with the exact keyed text. A tool
cleanup notice or successful turn alone gives no delivery proof. Recovery
of a managed Agent checks retained native evidence against the original
action and its reservation. An unproved action leaves the attempt
pending. The profile does not grant a lead scope or owner control.

A fresh managed direct Codex worker can settle with `provider_exit_nonzero`
after a confirmed server overload. The bridge binds the turn-start response
to the launched thread. The start notification, keyed user item, single
`error` with `willRetry: false` and `codexErrorInfo: "serverOverloaded"`, and
matching failed completion identify that same turn. The failed completion
carries no loaded items (`items: []`, `itemsView: "notLoaded"`). The start
response and notification carry empty items and a recognized view if supplied.
Both starts and the failed completion have no caller-supplied turn ID. If a
root ID is present it must equal the native turn ID. An observed user item start
must match the authorized prompt or steer and its completed item by key, item
ID and text. A callback cleanup notice must name the launched thread and
match the native turn if it supplies a turn ID. A foreign ID blocks
overload settlement even after an acknowledged reply. The server must
close stdout without further events and exit successfully. The writer
verifies the private receipt and distinct bridge exit, joined I/O and
process cleanup, and acknowledged question replies.
If the native turn closes before a queued question can open, the writer
keeps the attempt pending even when no request made it to the journal.
The receipt retains only binding identifiers and the allowlisted code. Observed
usage remains partial.

Ordinary [retry rules](#retry-inside-a-run) still govern a settled failure, including the
retry budget, spend cap, process visibility and acknowledged operator input.
An ambiguous transport, unanswered question or uncertain delivery remains
pending. Agent, checker and responder turns do not use this overload path.
Recovery cannot settle a direct failure from captured output. Closed stand-ins
have exercised this path. Installed Codex overload behavior is unverified.
